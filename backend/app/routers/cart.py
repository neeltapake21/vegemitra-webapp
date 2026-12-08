from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..database import get_db
from ..helpers import compute_item_unit_price, get_delivery_fee_config, serialize_vegetable
from ..models import CartItem, User, Vegetable
from ..schemas import CartItemAddRequest, CartItemUpdateRequest
from ..security import require_roles
from ..services.agents.cartRecovery.cart_event_tracker import (
    record_cart_event,
    sync_cart_snapshot_for_user,
)

router = APIRouter(prefix="/api/cart", tags=["Cart"])


def _build_cart_response(db: Session, user_id: int) -> dict:
    items = db.scalars(
        select(CartItem)
        .options(joinedload(CartItem.vegetable).joinedload(Vegetable.category))
        .where(CartItem.user_id == user_id)
        .order_by(CartItem.created_at.asc())
    ).all()

    items_subtotal = 0.0
    prep_fee_total = 0.0
    total_packets = 0
    serialized = []

    for ci in items:
        veg = ci.vegetable
        unit_price = compute_item_unit_price(veg, ci.quantity_label, ci.quantity_grams)
        line_total = round(unit_price * ci.packets, 2)
        prep_fee = round(veg.prep_fee_per_packet * ci.packets, 2)
        items_subtotal += line_total
        prep_fee_total += prep_fee
        total_packets += ci.packets
        serialized.append(
            {
                "id": ci.id,
                "vegetable_id": veg.id,
                "vegetable": serialize_vegetable(veg),
                "quantity_label": ci.quantity_label,
                "quantity_grams": ci.quantity_grams,
                "cut_preference": ci.cut_preference,
                "packets": ci.packets,
                "special_instructions": ci.special_instructions,
                "unit_price": unit_price,
                "line_total": line_total,
                "prep_fee": prep_fee,
            }
        )

    base_delivery, free_above = get_delivery_fee_config(db)
    delivery_charge = 0.0 if (items_subtotal == 0 or items_subtotal >= free_above) else base_delivery
    final_total = round(items_subtotal + prep_fee_total + delivery_charge, 2)

    return {
        "items": serialized,
        "summary": {
            "total_packets": total_packets,
            "items_subtotal": round(items_subtotal, 2),
            "prep_fee_total": round(prep_fee_total, 2),
            "delivery_charge": round(delivery_charge, 2),
            "free_delivery_threshold": free_above,
            "final_total": final_total,
        },
    }


@router.get("")
def get_cart(user: User = Depends(require_roles("customer")), db: Session = Depends(get_db)):
    return _build_cart_response(db, user.id)


@router.post("/items", status_code=status.HTTP_201_CREATED)
def add_to_cart(
    payload: CartItemAddRequest,
    user: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    veg = db.get(Vegetable, payload.vegetable_id)
    if not veg or not veg.is_available:
        raise HTTPException(status_code=404, detail="Vegetable is currently unavailable.")

    allowed_cuts = json.loads(veg.available_cut_options_json)
    if payload.cut_preference not in allowed_cuts:
        raise HTTPException(
            status_code=400,
            detail=f"Cut option '{payload.cut_preference}' not supported for {veg.english_name}.",
        )

    existing = db.scalar(
        select(CartItem).where(
            CartItem.user_id == user.id,
            CartItem.vegetable_id == veg.id,
            CartItem.quantity_label == payload.quantity_label,
            CartItem.quantity_grams == payload.quantity_grams,
            CartItem.cut_preference == payload.cut_preference,
        )
    )
    if existing:
        existing.packets = min(20, existing.packets + payload.packets)
        if payload.special_instructions:
            existing.special_instructions = payload.special_instructions
    else:
        db.add(
            CartItem(
                user_id=user.id,
                vegetable_id=veg.id,
                quantity_label=payload.quantity_label,
                quantity_grams=payload.quantity_grams,
                cut_preference=payload.cut_preference,
                packets=payload.packets,
                special_instructions=payload.special_instructions,
            )
        )
    db.flush()
    sess = sync_cart_snapshot_for_user(db, user.id)
    record_cart_event(
        db,
        event_type="CART_ITEM_ADDED",
        customer_id=user.id,
        cart_session_id=sess.id,
        product_ids=[veg.id],
        quantities=[float(payload.packets)],
        prices=[float(veg.base_price_250g)],
        source_page="/cart",
        event_data={"quantity_label": payload.quantity_label, "cut_preference": payload.cut_preference},
    )
    db.commit()
    return _build_cart_response(db, user.id)


@router.patch("/items/{item_id}")
def update_cart_item(
    item_id: int,
    payload: CartItemUpdateRequest,
    user: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    item = db.get(CartItem, item_id)
    if not item or item.user_id != user.id:
        raise HTTPException(status_code=404, detail="Cart item not found.")

    if payload.quantity_label is not None:
        item.quantity_label = payload.quantity_label
    if payload.quantity_grams is not None:
        item.quantity_grams = payload.quantity_grams
    if payload.cut_preference is not None:
        allowed_cuts = json.loads(item.vegetable.available_cut_options_json)
        if payload.cut_preference not in allowed_cuts:
            raise HTTPException(status_code=400, detail="Invalid cutting option for this vegetable.")
        item.cut_preference = payload.cut_preference
    if payload.packets is not None:
        item.packets = payload.packets
    if payload.special_instructions is not None:
        item.special_instructions = payload.special_instructions

    db.flush()
    sess = sync_cart_snapshot_for_user(db, user.id)
    record_cart_event(
        db,
        event_type="CART_QUANTITY_UPDATED",
        customer_id=user.id,
        cart_session_id=sess.id,
        product_ids=[item.vegetable_id],
        quantities=[float(item.packets)],
        source_page="/cart",
    )
    db.commit()
    return _build_cart_response(db, user.id)


@router.delete("/items/{item_id}")
def delete_cart_item(
    item_id: int,
    user: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    item = db.get(CartItem, item_id)
    if not item or item.user_id != user.id:
        raise HTTPException(status_code=404, detail="Cart item not found.")
    veg_id = item.vegetable_id
    db.delete(item)
    db.flush()
    sess = sync_cart_snapshot_for_user(db, user.id)
    record_cart_event(
        db,
        event_type="CART_ITEM_REMOVED",
        customer_id=user.id,
        cart_session_id=sess.id,
        product_ids=[veg_id],
        source_page="/cart",
    )
    db.commit()
    return _build_cart_response(db, user.id)


@router.delete("")
def clear_cart(user: User = Depends(require_roles("customer")), db: Session = Depends(get_db)):
    db.query(CartItem).filter(CartItem.user_id == user.id).delete()
    db.flush()
    sess = sync_cart_snapshot_for_user(db, user.id)
    record_cart_event(
        db,
        event_type="CART_CLEARED",
        customer_id=user.id,
        cart_session_id=sess.id,
        source_page="/cart",
    )
    db.commit()
    return _build_cart_response(db, user.id)
