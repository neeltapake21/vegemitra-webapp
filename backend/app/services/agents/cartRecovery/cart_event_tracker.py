"""Phase 1: Privacy-conscious Customer Journey Event Tracking & Cart Session Lifecycle."""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ....helpers import compute_item_unit_price
from ....models import (
    AbandonedCart,
    CartEvent,
    CartItem,
    NotificationPreference,
    Order,
    RecoveryAction,
    ShoppingCartSession,
    Vegetable,
)

VALID_EVENT_TYPES = {
    # Product discovery
    "PRODUCT_VIEWED",
    "PRODUCT_SEARCHED",
    "CATEGORY_VIEWED",
    "PRODUCT_ADDED_TO_CART",
    # Cart activity
    "CART_CREATED",
    "CART_VIEWED",
    "CART_ITEM_ADDED",
    "CART_ITEM_REMOVED",
    "CART_QUANTITY_UPDATED",
    "CART_CLEARED",
    # Checkout activity
    "CHECKOUT_STARTED",
    "DELIVERY_ADDRESS_VIEWED",
    "DELIVERY_ADDRESS_SELECTED",
    "DELIVERY_FEE_DISPLAYED",
    "DELIVERY_SLOT_SELECTED",
    "PAYMENT_METHOD_SELECTED",
    "PAYMENT_INITIATED",
    "PAYMENT_FAILED",
    "PAYMENT_SUCCEEDED",
    "ORDER_CREATED",
    # Customer engagement
    "CART_REMINDER_VIEWED",
    "CART_REMINDER_CLICKED",
    "RECOVERY_OFFER_VIEWED",
    "RECOVERY_OFFER_APPLIED",
    "RECOVERY_FEEDBACK_SUBMITTED",
    "NOTIFICATION_UNSUBSCRIBED",
}

SENSITIVE_KEY_SUBSTRINGS = (
    "password",
    "pass",
    "pin",
    "otp",
    "cvv",
    "cvc",
    "card_number",
    "card",
    "token",
    "secret",
    "api_key",
    "authorization",
    "upi_pin",
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def sanitize_event_data(raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Never record payment credentials, full card numbers, UPI PINs, passwords, or OTPs."""
    if not isinstance(raw, dict):
        return {}
    cleaned: Dict[str, Any] = {}
    for k, v in raw.items():
        kl = str(k).lower()
        if any(bad in kl for bad in SENSITIVE_KEY_SUBSTRINGS):
            continue
        if isinstance(v, dict):
            cleaned[str(k)[:64]] = sanitize_event_data(v)
        elif isinstance(v, list):
            cleaned[str(k)[:64]] = v[:30]
        elif isinstance(v, (str, int, float, bool)) or v is None:
            cleaned[str(k)[:64]] = v[:300] if isinstance(v, str) else v
    return cleaned


def _assign_holdout_group(cart_ref: str, holdout_pct: float = 20.0) -> str:
    digest = hashlib.sha256(cart_ref.encode("utf-8")).hexdigest()
    bucket = int(digest[:8], 16) % 100
    return "holdout" if bucket < int(round(holdout_pct)) else "treatment"


def get_or_create_active_cart_session(
    db: Session,
    *,
    customer_id: Optional[int] = None,
    session_id: Optional[str] = None,
    holdout_pct: float = 20.0,
) -> Tuple[ShoppingCartSession, bool]:
    """Locate open ShoppingCartSession for customer or guest; creates one only if needed."""
    session: Optional[ShoppingCartSession] = None
    open_statuses = (
        "ACTIVE",
        "CHECKOUT_STARTED",
        "PAYMENT_PENDING",
        "ABANDONMENT_CANDIDATE",
        "ABANDONED",
        "RECOVERY_IN_PROGRESS",
    )
    if customer_id:
        session = db.scalar(
            select(ShoppingCartSession)
            .where(
                ShoppingCartSession.customer_id == customer_id,
                ShoppingCartSession.lifecycle_status.in_(open_statuses),
                ShoppingCartSession.created_order_id.is_(None),
            )
            .order_by(ShoppingCartSession.updated_at.desc())
        )
    if not session and session_id:
        session = db.scalar(
            select(ShoppingCartSession)
            .where(
                ShoppingCartSession.session_id == session_id,
                ShoppingCartSession.lifecycle_status.in_(open_statuses),
                ShoppingCartSession.created_order_id.is_(None),
            )
            .order_by(ShoppingCartSession.updated_at.desc())
        )

    if session:
        if customer_id and not session.customer_id:
            session.customer_id = customer_id
        return session, False

    cart_ref = f"CART-{uuid.uuid4().hex[:10].upper()}"
    pref_opt_out = False
    if customer_id:
        pref = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == customer_id))
        if pref and not pref.allow_retention_offers and not pref.allow_reorder_reminders:
            pref_opt_out = True

    session = ShoppingCartSession(
        cart_ref=cart_ref,
        customer_id=customer_id,
        session_id=session_id,
        lifecycle_status="ACTIVE",
        holdout_group=_assign_holdout_group(cart_ref, holdout_pct),
        consent_granted=True,
        opted_out=pref_opt_out,
        last_activity_at=_utcnow(),
    )
    db.add(session)
    db.flush()
    return session, True


def sync_cart_snapshot_for_user(db: Session, user_id: int) -> ShoppingCartSession:
    """Keep active ShoppingCartSession aligned with backend CartItem rows."""
    cart_session, _ = get_or_create_active_cart_session(db, customer_id=user_id)
    items = db.scalars(
        select(CartItem)
        .options(joinedload(CartItem.vegetable))
        .where(CartItem.user_id == user_id)
        .order_by(CartItem.created_at.asc())
    ).all()

    total_val = 0.0
    total_packets = 0
    snapshot: List[Dict[str, Any]] = []
    for ci in items:
        veg: Vegetable = ci.vegetable
        unit_price = compute_item_unit_price(veg, ci.quantity_label, ci.quantity_grams)
        line_total = round(unit_price * ci.packets, 2)
        prep_fee = round(veg.prep_fee_per_packet * ci.packets, 2)
        total_val += line_total + prep_fee
        total_packets += ci.packets
        snapshot.append(
            {
                "vegetable_id": veg.id,
                "name": veg.english_name,
                "slug": veg.slug,
                "quantity_label": ci.quantity_label,
                "quantity_grams": ci.quantity_grams,
                "cut_preference": ci.cut_preference,
                "packets": ci.packets,
                "unit_price": unit_price,
                "line_total": line_total,
                "prep_fee": prep_fee,
                "is_available": veg.is_available,
            }
        )

    cart_session.cart_value = round(total_val, 2)
    cart_session.items_count = total_packets
    cart_session.items_snapshot_json = json.dumps(snapshot)
    cart_session.last_activity_at = _utcnow()
    if total_packets == 0 and cart_session.lifecycle_status in {"ACTIVE", "CHECKOUT_STARTED"} and not cart_session.created_order_id:
        cart_session.lifecycle_status = "DISMISSED"
        cart_session.cleared_at = _utcnow()
    db.flush()
    return cart_session


def record_cart_event(
    db: Session,
    *,
    event_type: str,
    customer_id: Optional[int] = None,
    session_id: Optional[str] = None,
    cart_session_id: Optional[int] = None,
    event_id: Optional[str] = None,
    product_ids: Optional[List[int]] = None,
    quantities: Optional[List[float]] = None,
    prices: Optional[List[float]] = None,
    checkout_stage: Optional[str] = None,
    device_category: Optional[str] = None,
    source_page: Optional[str] = None,
    campaign_attribution: Optional[str] = None,
    event_data: Optional[Dict[str, Any]] = None,
    cart_snapshot: Optional[List[Dict[str, Any]]] = None,
    cart_value: Optional[float] = None,
) -> Dict[str, Any]:
    """Idempotently record a sanitized customer journey event and update cart lifecycle."""
    etype = event_type.strip().upper()
    if etype not in VALID_EVENT_TYPES:
        raise ValueError(f"Unsupported cart event type '{event_type}'.")

    eid = (event_id or uuid.uuid4().hex).strip()[:64]
    existing_ev = db.scalar(select(CartEvent).where(CartEvent.event_id == eid))
    if existing_ev:
        return {
            "duplicate": True,
            "event_id": existing_ev.event_id,
            "cart_session_id": existing_ev.cart_session_id,
        }

    cart_session: Optional[ShoppingCartSession] = None
    if cart_session_id:
        cart_session = db.get(ShoppingCartSession, cart_session_id)
    if not cart_session:
        cart_session, created_new = get_or_create_active_cart_session(
            db, customer_id=customer_id, session_id=session_id
        )
        if created_new and etype != "CART_CREATED":
            db.add(
                CartEvent(
                    event_id=f"auto-{uuid.uuid4().hex[:16]}",
                    cart_session_id=cart_session.id,
                    customer_id=customer_id,
                    session_id=session_id,
                    event_type="CART_CREATED",
                    source_page=source_page,
                    device_category=device_category,
                    event_data_json=json.dumps({"auto_initialized_by": etype}),
                )
            )

    clean_data = sanitize_event_data(event_data)
    now = _utcnow()

    ev = CartEvent(
        event_id=eid,
        cart_session_id=cart_session.id,
        customer_id=customer_id or cart_session.customer_id,
        session_id=session_id or cart_session.session_id,
        event_type=etype,
        product_ids_json=json.dumps([int(x) for x in (product_ids or [])]),
        quantities_json=json.dumps(quantities or []),
        prices_json=json.dumps(prices or []),
        checkout_stage=checkout_stage or cart_session.last_checkout_stage,
        device_category=device_category[:32] if device_category else None,
        source_page=source_page[:160] if source_page else None,
        campaign_attribution=campaign_attribution[:120] if campaign_attribution else None,
        event_data_json=json.dumps(clean_data),
        created_at=now,
    )
    db.add(ev)

    # Update cart session metadata safely
    cart_session.last_activity_at = now
    if cart_snapshot is not None:
        cart_session.items_snapshot_json = json.dumps(cart_snapshot)
        cart_session.items_count = sum(int(i.get("packets", 1) or 1) for i in cart_snapshot)
    if cart_value is not None:
        cart_session.cart_value = round(float(cart_value), 2)
    if checkout_stage:
        cart_session.last_checkout_stage = checkout_stage[:64]

    if etype == "CHECKOUT_STARTED":
        cart_session.lifecycle_status = "CHECKOUT_STARTED"
        cart_session.last_checkout_stage = checkout_stage or "checkout_started"
    elif etype == "DELIVERY_ADDRESS_SELECTED":
        cart_session.last_checkout_stage = "address_selected"
        if clean_data.get("area_locality"):
            cart_session.selected_locality = str(clean_data["area_locality"])[:100]
    elif etype == "DELIVERY_FEE_DISPLAYED":
        cart_session.last_checkout_stage = "delivery_fee_viewed"
        if "delivery_charge" in clean_data:
            cart_session.delivery_fee_seen = float(clean_data["delivery_charge"])
    elif etype == "DELIVERY_SLOT_SELECTED":
        cart_session.last_checkout_stage = "delivery_slot_selected"
        if clean_data.get("delivery_slot"):
            cart_session.selected_slot = str(clean_data["delivery_slot"])[:80]
    elif etype == "PAYMENT_METHOD_SELECTED":
        cart_session.last_checkout_stage = "payment_method_selected"
        if clean_data.get("payment_method"):
            cart_session.selected_payment_method = str(clean_data["payment_method"])[:32]
    elif etype == "PAYMENT_INITIATED":
        cart_session.lifecycle_status = "PAYMENT_PENDING"
        cart_session.last_checkout_stage = "payment_initiated"
    elif etype == "PAYMENT_FAILED":
        # Track gateway failure explicitly without classifying mere inactivity as failed payment
        cart_session.lifecycle_status = "CHECKOUT_STARTED"
        cart_session.last_checkout_stage = "payment_failed"
    elif etype == "CART_CLEARED":
        cart_session.lifecycle_status = "DISMISSED"
        cart_session.cleared_at = now
        cart_session.items_count = 0
        cart_session.cart_value = 0.0
        cart_session.items_snapshot_json = "[]"
        cancel_pending_recovery_actions(db, cart_session.id, reason="cancelled_cleared")
    elif etype == "NOTIFICATION_UNSUBSCRIBED":
        cart_session.opted_out = True
        cancel_pending_recovery_actions(db, cart_session.id, reason="cancelled_opted_out")
    elif etype in {"PAYMENT_SUCCEEDED", "ORDER_CREATED"}:
        oid = clean_data.get("order_id")
        mark_cart_recovered_on_purchase(db, cart_session, int(oid) if oid else None, campaign_attribution)

    # Clear active candidate flags if customer actively resumed shopping
    if etype in {"CART_ITEM_ADDED", "CART_QUANTITY_UPDATED", "PRODUCT_ADDED_TO_CART"} and cart_session.lifecycle_status in {
        "ABANDONMENT_CANDIDATE",
        "DISMISSED",
    }:
        cart_session.lifecycle_status = "ACTIVE"
        cart_session.cleared_at = None

    db.flush()
    return {
        "duplicate": False,
        "event_id": ev.event_id,
        "event_type": ev.event_type,
        "cart_session_id": cart_session.id,
        "cart_ref": cart_session.cart_ref,
        "lifecycle_status": cart_session.lifecycle_status,
    }


def merge_guest_session_into_customer(
    db: Session,
    *,
    customer_id: int,
    guest_session_id: str,
    consent_confirmed: bool = True,
) -> Dict[str, Any]:
    """
    Documented, privacy-compliant guest-to-customer identity merge on login:
    Only transfers open unpurchased guest session events/cart when consent_confirmed=True
    and guest_session_id is explicitly provided by the authenticated client session.
    """
    if not consent_confirmed or not guest_session_id or len(guest_session_id.strip()) < 6:
        return {"merged": False, "reason": "consent_or_session_missing"}

    sid = guest_session_id.strip()[:96]
    guest_sessions = db.scalars(
        select(ShoppingCartSession).where(
            ShoppingCartSession.session_id == sid,
            ShoppingCartSession.customer_id.is_(None),
            ShoppingCartSession.created_order_id.is_(None),
        )
    ).all()

    customer_session, _ = get_or_create_active_cart_session(db, customer_id=customer_id, session_id=sid)
    merged_events = 0
    for gs in guest_sessions:
        if gs.id == customer_session.id:
            gs.customer_id = customer_id
            continue
        events = db.scalars(select(CartEvent).where(CartEvent.cart_session_id == gs.id)).all()
        for ev in events:
            ev.cart_session_id = customer_session.id
            ev.customer_id = customer_id
            merged_events += 1
        if gs.cart_value > 0 and customer_session.cart_value == 0:
            customer_session.cart_value = gs.cart_value
            customer_session.items_count = gs.items_count
            customer_session.items_snapshot_json = gs.items_snapshot_json
        if gs.last_checkout_stage and not customer_session.last_checkout_stage:
            customer_session.last_checkout_stage = gs.last_checkout_stage
        gs.lifecycle_status = "DISMISSED"

    # Also associate any orphan guest events bearing that session_id
    orphan_events = db.scalars(
        select(CartEvent).where(CartEvent.session_id == sid, CartEvent.customer_id.is_(None))
    ).all()
    for ev in orphan_events:
        ev.customer_id = customer_id
        if not ev.cart_session_id:
            ev.cart_session_id = customer_session.id
        merged_events += 1

    db.flush()
    return {
        "merged": True,
        "cart_session_id": customer_session.id,
        "cart_ref": customer_session.cart_ref,
        "merged_events": merged_events,
    }


def cancel_pending_recovery_actions(db: Session, cart_session_id: int, reason: str = "cancelled_purchased") -> int:
    """Immediately cancel scheduled reminders for an abandoned cart session."""
    ab = db.scalar(select(AbandonedCart).where(AbandonedCart.cart_session_id == cart_session_id))
    if not ab:
        return 0
    pending = db.scalars(
        select(RecoveryAction).where(
            RecoveryAction.abandoned_cart_id == ab.id,
            RecoveryAction.execution_status == "scheduled",
        )
    ).all()
    for act in pending:
        act.execution_status = reason
    if reason == "cancelled_cleared" and ab.lifecycle_status not in {"RECOVERED", "DISMISSED"}:
        ab.lifecycle_status = "DISMISSED"
    elif reason == "cancelled_opted_out" and ab.lifecycle_status not in {"RECOVERED", "DISMISSED"}:
        ab.lifecycle_status = "DISMISSED"
    db.flush()
    return len(pending)


def mark_cart_recovered_on_purchase(
    db: Session,
    cart_session: ShoppingCartSession,
    order_id: Optional[int],
    campaign_attribution: Optional[str] = None,
) -> Optional[AbandonedCart]:
    """Mark cart & any associated AbandonedCart RECOVERED and cancel pending reminders."""
    now = _utcnow()
    if order_id:
        cart_session.created_order_id = order_id
    cart_session.lifecycle_status = "RECOVERED"

    ab = db.scalar(select(AbandonedCart).where(AbandonedCart.cart_session_id == cart_session.id))
    if ab:
        ab.lifecycle_status = "RECOVERED"
        ab.recovered_order_id = order_id
        ab.recovered_at = now
        if order_id:
            order = db.get(Order, order_id)
            if order:
                ab.recovered_revenue = round(float(order.total_amount), 2)
        cancel_pending_recovery_actions(db, cart_session.id, reason="cancelled_purchased")
    db.flush()
    return ab
