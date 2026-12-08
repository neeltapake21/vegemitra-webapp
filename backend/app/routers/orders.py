from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..assignment_engine import dispatch_order_to_next_prep_partner, expire_stale_prep_assignments, generate_delivery_otp
from ..database import get_db
from ..helpers import compute_item_unit_price, get_delivery_fee_config, serialize_order_for_customer
from ..location_service import resolve_coordinates
from ..models import (
    Address,
    CartItem,
    Complaint,
    DeliveryOTPVerification,
    Earnings,
    Order,
    OrderItem,
    OrderStatusHistory,
    PartnerAssignment,
    Payment,
    RecoveryCampaign,
    Review,
    ShoppingCartSession,
    User,
    Vegetable,
)
from ..payment_service import confirm_simulated_upi_payment, initialize_payment_record
from ..schemas import (
    CancelOrderRequest,
    CheckoutRequest,
    ComplaintCreateRequest,
    NotificationPreferenceUpdateRequest,
    ReviewCreateRequest,
    SimulateUpiPaymentRequest,
)
from ..security import require_roles
from ..services.agents.cartRecovery.cart_event_tracker import (
    get_or_create_active_cart_session,
    record_cart_event,
)
from ..services.agents.cartRecovery.recovery_executor import attribute_order_recovery_if_applicable
from ..services.ai.agent_orchestrator import dispatch_agent_event
from ..services.retention_service import compute_customer_rfm_and_churn, get_or_create_notification_pref
from ..state_machine import OrderStatus, transition_order
from ..ws_manager import create_notification

router = APIRouter(prefix="/api/orders", tags=["Customer Orders"])


def _generate_order_code() -> str:
    now = datetime.now(timezone.utc)
    return f"VM-{now.strftime('%y%m%d')}-{uuid.uuid4().hex[:5].upper()}"


@router.post("/checkout", status_code=status.HTTP_201_CREATED)
def checkout_order(
    payload: CheckoutRequest,
    user: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    cart_items = db.scalars(
        select(CartItem)
        .options(joinedload(CartItem.vegetable))
        .where(CartItem.user_id == user.id)
    ).all()
    if not cart_items:
        raise HTTPException(status_code=400, detail="Your cart is empty.")

    lat, lng, _ = resolve_coordinates(payload.area_locality, payload.pincode)

    address = Address(
        user_id=user.id,
        label="Delivery",
        recipient_name=payload.customer_name.strip(),
        mobile=payload.mobile.strip(),
        street_address=payload.delivery_address.strip(),
        area_locality=payload.area_locality.strip(),
        landmark=payload.landmark.strip() if payload.landmark else None,
        pincode=payload.pincode.strip(),
        lat=lat,
        lng=lng,
        is_default=True,
    )
    db.add(address)
    db.flush()

    items_subtotal = 0.0
    prep_fee_total = 0.0
    max_prep_time = 10

    order_items_to_create: list[OrderItem] = []
    for ci in cart_items:
        veg: Vegetable = ci.vegetable
        if not veg.is_available:
            raise HTTPException(status_code=400, detail=f"{veg.english_name} is currently unavailable.")
        unit_price = compute_item_unit_price(veg, ci.quantity_label, ci.quantity_grams)
        line_total = round(unit_price * ci.packets, 2)
        prep_fee = round(veg.prep_fee_per_packet * ci.packets, 2)
        items_subtotal += line_total
        prep_fee_total += prep_fee
        max_prep_time = max(max_prep_time, veg.prep_time_minutes)
        order_items_to_create.append(
            OrderItem(
                vegetable_id=veg.id,
                vegetable_name_snapshot=f"{veg.english_name} ({veg.hindi_name})",
                quantity_label=ci.quantity_label,
                quantity_grams=ci.quantity_grams,
                packets=ci.packets,
                cut_preference=ci.cut_preference,
                special_instructions=ci.special_instructions,
                unit_price=unit_price,
                line_total=line_total,
                prep_fee=prep_fee,
            )
        )

    base_delivery, free_above = get_delivery_fee_config(db)
    delivery_charge = 0.0 if items_subtotal >= free_above else base_delivery
    pre_discount_total = round(items_subtotal + prep_fee_total + delivery_charge, 2)

    applied_coupon: Optional[str] = None
    discount_amount = 0.0
    if payload.coupon_code and payload.coupon_code.strip():
        code_clean = payload.coupon_code.strip().upper()
        camp = db.scalar(
            select(RecoveryCampaign).where(
                RecoveryCampaign.coupon_code == code_clean,
                RecoveryCampaign.status.in_(["approved", "active"]),
            )
        )
        if camp and (camp.customer_id is None or camp.customer_id == user.id):
            rules = json.loads(camp.eligibility_rules_json or "{}")
            min_mov = float(rules.get("min_order_inr", 199.0))
            if pre_discount_total >= min_mov:
                discount_amount = min(
                    round(pre_discount_total * (camp.discount_pct / 100.0), 2),
                    camp.discount_amount_inr or 999.0,
                )
                applied_coupon = code_clean

    total_amount = round(max(0.0, pre_discount_total - discount_amount), 2)

    initial_status = (
        OrderStatus.CREATED.value if payload.payment_method == "COD" else OrderStatus.PAYMENT_PENDING.value
    )
    initial_pay_status = "cod_pending" if payload.payment_method == "COD" else "pending"

    now = datetime.now(timezone.utc)
    order = Order(
        order_code=_generate_order_code(),
        customer_id=user.id,
        delivery_address_id=address.id,
        customer_name_snapshot=payload.customer_name.strip(),
        customer_mobile_snapshot=payload.mobile.strip(),
        delivery_address_snapshot=payload.delivery_address.strip(),
        area_locality=payload.area_locality.strip(),
        landmark=payload.landmark.strip() if payload.landmark else None,
        pincode=payload.pincode.strip(),
        delivery_lat=lat,
        delivery_lng=lng,
        delivery_instructions=payload.delivery_instructions,
        delivery_slot=payload.delivery_slot,
        status=initial_status,
        payment_method=payload.payment_method,
        payment_status=initial_pay_status,
        items_subtotal=round(items_subtotal, 2),
        prep_fee_total=round(prep_fee_total, 2),
        delivery_charge=round(delivery_charge, 2),
        coupon_code=applied_coupon,
        discount_amount=round(discount_amount, 2),
        total_amount=total_amount,
        estimated_prep_minutes=max_prep_time + 5,
        estimated_delivery_at=now + timedelta(minutes=max_prep_time + 30),
    )
    db.add(order)
    db.flush()

    for oi in order_items_to_create:
        oi.order_id = order.id
        db.add(oi)

    db.add(
        OrderStatusHistory(
            order_id=order.id,
            from_status=None,
            to_status=initial_status,
            changed_by_user_id=user.id,
            changed_by_role="customer",
            note=f"Order created via {payload.payment_method}",
        )
    )

    payment = initialize_payment_record(db, order, payload.payment_method)

    # Clear cart once order is created and sync ShoppingCartSession lifecycle
    db.query(CartItem).filter(CartItem.user_id == user.id).delete()
    cart_session, _ = get_or_create_active_cart_session(db, customer_id=user.id)

    # For COD, immediately dispatch to nearby preparation partners & run Order Management Agent
    if payload.payment_method == "COD":
        dispatch_order_to_next_prep_partner(db, order, user.id, "system")
        dispatch_agent_event(db, "order_placed", {"order_id": order.id}, actor_user_id=user.id)
        record_cart_event(
            db,
            event_type="ORDER_CREATED",
            customer_id=user.id,
            cart_session_id=cart_session.id,
            event_data={"order_id": order.id, "payment_method": "COD"},
        )
        attribute_order_recovery_if_applicable(db, order, cart_session)
    else:
        record_cart_event(
            db,
            event_type="PAYMENT_INITIATED",
            customer_id=user.id,
            cart_session_id=cart_session.id,
            event_data={"order_id": order.id, "payment_method": payload.payment_method},
        )

    db.commit()
    db.refresh(order)

    return {
        "order": serialize_order_for_customer(db, order),
        "payment_init": {
            "gateway": payment.gateway,
            "gateway_order_ref": payment.gateway_order_ref,
            "is_simulated": payment.is_simulated,
            "amount": payment.amount,
        },
    }


@router.post("/{order_id}/payment/simulate-upi")
def simulate_upi_payment(
    order_id: int,
    payload: SimulateUpiPaymentRequest,
    user: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    order = db.get(Order, order_id)
    if not order or order.customer_id != user.id:
        raise HTTPException(status_code=404, detail="Order not found.")
    if order.payment_method != "UPI_DEMO":
        raise HTTPException(status_code=400, detail="This order is not a UPI payment order.")
    if order.status not in {OrderStatus.PAYMENT_PENDING.value, OrderStatus.PAYMENT_FAILED.value}:
        raise HTTPException(status_code=400, detail=f"Cannot pay for order in status '{order.status}'.")

    payment = db.scalar(select(Payment).where(Payment.order_id == order.id))
    if not payment:
        raise HTTPException(status_code=404, detail="Payment record missing.")

    confirm_simulated_upi_payment(
        db,
        payment,
        order,
        upi_vpa_demo=payload.upi_vpa_demo,
        simulate_success=payload.simulate_success,
    )

    if payload.simulate_success:
        if order.status == OrderStatus.PAYMENT_FAILED.value:
            transition_order(db, order, OrderStatus.PAYMENT_PENDING, user.id, "customer", "Retrying simulated UPI payment")
        dispatch_order_to_next_prep_partner(db, order, user.id, "system")
        dispatch_agent_event(db, "order_placed", {"order_id": order.id}, actor_user_id=user.id)
        sess = db.scalar(
            select(ShoppingCartSession)
            .where(ShoppingCartSession.customer_id == user.id)
            .order_by(ShoppingCartSession.updated_at.desc())
        )
        if sess:
            record_cart_event(
                db,
                event_type="PAYMENT_SUCCEEDED",
                customer_id=user.id,
                cart_session_id=sess.id,
                event_data={"order_id": order.id, "payment_method": "UPI_DEMO"},
            )
            attribute_order_recovery_if_applicable(db, order, sess)
    else:
        transition_order(
            db,
            order,
            OrderStatus.PAYMENT_FAILED,
            user.id,
            "customer",
            "Simulated UPI payment marked as failed",
        )
        sess = db.scalar(
            select(ShoppingCartSession)
            .where(ShoppingCartSession.customer_id == user.id)
            .order_by(ShoppingCartSession.updated_at.desc())
        )
        if sess:
            record_cart_event(
                db,
                event_type="PAYMENT_FAILED",
                customer_id=user.id,
                cart_session_id=sess.id,
                event_data={"order_id": order.id, "payment_method": "UPI_DEMO", "gateway_status": "failed"},
            )

    db.commit()
    db.refresh(order)
    return {"order": serialize_order_for_customer(db, order)}


@router.get("")
def list_my_orders(user: User = Depends(require_roles("customer")), db: Session = Depends(get_db)):
    expire_stale_prep_assignments(db)
    db.commit()

    orders = db.scalars(
        select(Order)
        .options(joinedload(Order.items), joinedload(Order.status_history))
        .where(Order.customer_id == user.id)
        .order_by(Order.created_at.desc())
    ).unique().all()

    healed = False
    for o in orders:
        if o.status == OrderStatus.ARRIVED_AT_CUSTOMER.value:
            existing_otp = db.scalar(select(DeliveryOTPVerification).where(DeliveryOTPVerification.order_id == o.id))
            if not existing_otp:
                generate_delivery_otp(db, o)
                healed = True
    if healed:
        db.commit()

    return {"orders": [serialize_order_for_customer(db, o) for o in orders]}


@router.get("/recommendations/me")
def get_my_personalized_recommendations(
    user: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    profile = compute_customer_rfm_and_churn(db, user.id)
    pref_names = profile.get("preferred_vegetables", [])
    all_vegs = db.scalars(select(Vegetable).where(Vegetable.is_available.is_(True))).all()
    recommended = []
    seen_ids = set()
    for pname in pref_names:
        for v in all_vegs:
            if v.id not in seen_ids and (
                v.english_name.lower() in pname.lower() or pname.lower() in v.english_name.lower()
            ):
                recommended.append({
                    "id": v.id,
                    "slug": v.slug,
                    "english_name": v.english_name,
                    "hindi_name": v.hindi_name,
                    "image_url": v.image_url,
                    "base_price_250g": v.base_price_250g,
                    "reason": "Frequently ordered by you",
                })
                seen_ids.add(v.id)
    for v in all_vegs:
        if len(recommended) >= 6:
            break
        if v.is_popular and v.id not in seen_ids:
            recommended.append({
                "id": v.id,
                "slug": v.slug,
                "english_name": v.english_name,
                "hindi_name": v.hindi_name,
                "image_url": v.image_url,
                "base_price_250g": v.base_price_250g,
                "reason": "Popular in your area",
            })
            seen_ids.add(v.id)
    db.commit()
    return {
        "recommendations": recommended,
        "rfm_segment": profile["rfm"]["segment"],
        "preferred_vegetables": pref_names,
    }


@router.get("/preferences/notifications")
def get_notification_preferences(
    user: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    pref = get_or_create_notification_pref(db, user.id)
    db.commit()
    return {
        "preferences": {
            "allow_order_updates": pref.allow_order_updates,
            "allow_retention_offers": pref.allow_retention_offers,
            "allow_reorder_reminders": pref.allow_reorder_reminders,
            "allow_sms_marketing": pref.allow_sms_marketing,
            "max_weekly_promo_messages": pref.max_weekly_promo_messages,
        }
    }


@router.put("/preferences/notifications")
def update_notification_preferences(
    payload: NotificationPreferenceUpdateRequest,
    user: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    pref = get_or_create_notification_pref(db, user.id)
    for field in (
        "allow_order_updates",
        "allow_retention_offers",
        "allow_reorder_reminders",
        "allow_sms_marketing",
        "max_weekly_promo_messages",
    ):
        val = getattr(payload, field)
        if val is not None:
            setattr(pref, field, val)
    db.commit()
    return {
        "message": "Notification preferences saved.",
        "preferences": {
            "allow_order_updates": pref.allow_order_updates,
            "allow_retention_offers": pref.allow_retention_offers,
            "allow_reorder_reminders": pref.allow_reorder_reminders,
            "allow_sms_marketing": pref.allow_sms_marketing,
            "max_weekly_promo_messages": pref.max_weekly_promo_messages,
        },
    }


@router.post("/{order_id}/reorder")
def reorder_previous_order(
    order_id: int,
    user: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    order = db.scalar(select(Order).options(joinedload(Order.items)).where(Order.id == order_id))
    if not order or order.customer_id != user.id:
        raise HTTPException(status_code=404, detail="Order not found.")

    added = 0
    for item in order.items:
        veg = db.get(Vegetable, item.vegetable_id)
        if not veg or not veg.is_available:
            continue
        db.add(
            CartItem(
                user_id=user.id,
                vegetable_id=veg.id,
                quantity_label=item.quantity_label,
                quantity_grams=item.quantity_grams,
                cut_preference=item.cut_preference,
                packets=item.packets,
                special_instructions=item.special_instructions,
            )
        )
        added += 1
    db.commit()
    return {"message": f"Added {added} item(s) from {order.order_code} to your cart.", "items_added": added}


@router.get("/{order_id}")
def get_order_tracking(
    order_id: int,
    user: User = Depends(require_roles("customer", "admin")),
    db: Session = Depends(get_db),
):
    expire_stale_prep_assignments(db)
    db.commit()

    order = db.scalar(
        select(Order)
        .options(joinedload(Order.items), joinedload(Order.status_history))
        .where(Order.id == order_id)
    )
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    if user.role == "customer" and order.customer_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied.")
    if order.status == OrderStatus.ARRIVED_AT_CUSTOMER.value:
        existing_otp = db.scalar(select(DeliveryOTPVerification).where(DeliveryOTPVerification.order_id == order.id))
        if not existing_otp:
            generate_delivery_otp(db, order)
            db.commit()
    return {"order": serialize_order_for_customer(db, order, hide_raw_otp=(user.role == "admin"))}


@router.post("/{order_id}/delivery-otp/regenerate")
def regenerate_customer_delivery_otp(
    order_id: int,
    user: User = Depends(require_roles("customer", "delivery_partner")),
    db: Session = Depends(get_db),
):
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    if user.role == "customer" and order.customer_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied.")
    if user.role == "delivery_partner":
        if not order.delivery_partner or order.delivery_partner.user_id != user.id:
            raise HTTPException(status_code=403, detail="Access denied.")
    if order.status not in {OrderStatus.OUT_FOR_DELIVERY.value, OrderStatus.ARRIVED_AT_CUSTOMER.value}:
        raise HTTPException(status_code=400, detail="Delivery OTP can only be regenerated during active delivery.")

    try:
        generate_delivery_otp(db, order, is_regenerate=True)
    except ValueError as exc:
        db.commit()
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    db.commit()
    return {
        "message": "New 6-digit Delivery OTP generated and dispatched to customer.",
        "delivery_otp": (
            serialize_order_for_customer(db, order).get("delivery_otp") if user.role == "customer" else None
        ),
    }


@router.post("/{order_id}/cancel")
def cancel_order(
    order_id: int,
    payload: CancelOrderRequest,
    user: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    order = db.get(Order, order_id)
    if not order or order.customer_id != user.id:
        raise HTTPException(status_code=404, detail="Order not found.")

    cancellable = {
        OrderStatus.CREATED.value,
        OrderStatus.PAYMENT_PENDING.value,
        OrderStatus.PAYMENT_FAILED.value,
        OrderStatus.FINDING_PREP_PARTNER.value,
        OrderStatus.FAILED_ASSIGNMENT.value,
        OrderStatus.REJECTED.value,
        OrderStatus.PARTNER_ASSIGNED.value,
        OrderStatus.PARTNER_ACCEPTED.value,
    }
    if order.status not in cancellable:
        raise HTTPException(
            status_code=400,
            detail="Order cannot be cancelled once vegetable preparation has started or been picked up.",
        )

    order.cancelled_reason = payload.reason
    transition_order(db, order, OrderStatus.CANCELLED, user.id, "customer", payload.reason)

    # Cancel active assignments and locked earnings
    open_assigns = db.scalars(
        select(PartnerAssignment).where(
            PartnerAssignment.order_id == order.id,
            PartnerAssignment.status.in_(["offered", "accepted"]),
        )
    ).all()
    for pa in open_assigns:
        if pa.status == "accepted" and order.prep_partner and order.prep_partner.active_orders_count > 0:
            order.prep_partner.active_orders_count -= 1
        pa.status = "reassigned"

    for earning in db.scalars(select(Earnings).where(Earnings.order_id == order.id)).all():
        earning.status = "cancelled"

    if order.payment_status == "demo_paid":
        order.refund_status = "refund_pending"
        order.payment_status = "refund_pending"
        transition_order(
            db,
            order,
            OrderStatus.REFUND_PENDING,
            user.id,
            "system",
            "Prepaid demo order moved to refund pending",
        )
        payment = db.scalar(select(Payment).where(Payment.order_id == order.id))
        if payment:
            payment.status = "refund_pending"

    if order.prep_partner:
        create_notification(
            db,
            order.prep_partner.user_id,
            "Order Cancelled by Customer",
            f"Order {order.order_code} was cancelled ({payload.reason}).",
            "order_cancelled",
            order.id,
        )

    db.commit()
    db.refresh(order)
    return {"order": serialize_order_for_customer(db, order)}


@router.post("/{order_id}/review", status_code=status.HTTP_201_CREATED)
def submit_review(
    order_id: int,
    payload: ReviewCreateRequest,
    user: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    order = db.get(Order, order_id)
    if not order or order.customer_id != user.id:
        raise HTTPException(status_code=404, detail="Order not found.")
    if order.status != OrderStatus.DELIVERED.value:
        raise HTTPException(status_code=400, detail="You can review an order only after delivery.")
    existing = db.scalar(select(Review).where(Review.order_id == order.id))
    if existing:
        raise HTTPException(status_code=409, detail="Review already submitted for this order.")

    review = Review(
        order_id=order.id,
        customer_id=user.id,
        prep_partner_id=order.assigned_prep_partner_id,
        delivery_partner_id=order.assigned_delivery_partner_id,
        prep_rating=payload.prep_rating,
        delivery_rating=payload.delivery_rating,
        comment=payload.comment,
    )
    db.add(review)

    if order.prep_partner:
        p = order.prep_partner
        total_score = p.rating_avg * p.rating_count + payload.prep_rating
        p.rating_count += 1
        p.rating_avg = round(total_score / p.rating_count, 2)

    if order.delivery_partner:
        d = order.delivery_partner
        total_score = d.rating_avg * d.rating_count + payload.delivery_rating
        d.rating_count += 1
        d.rating_avg = round(total_score / d.rating_count, 2)

    db.commit()
    return {"message": "Thank you for rating your VegMitra experience!"}


@router.post("/complaints", status_code=status.HTTP_201_CREATED)
def create_complaint(
    payload: ComplaintCreateRequest,
    user: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    order = db.get(Order, payload.order_id)
    if not order or order.customer_id != user.id:
        raise HTTPException(status_code=404, detail="Order not found.")
    comp = Complaint(
        order_id=order.id,
        user_id=user.id,
        subject=payload.subject,
        description=payload.description,
    )
    db.add(comp)
    db.commit()
    db.refresh(comp)
    return {"complaint": {"id": comp.id, "status": comp.status, "subject": comp.subject}}
