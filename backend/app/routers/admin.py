from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from ..assignment_engine import (
    admin_reassign_prep_partner,
    claim_delivery_order,
    dispatch_order_to_next_prep_partner,
    expire_stale_prep_assignments,
)
from ..database import get_db
from ..helpers import serialize_order_for_customer, serialize_vegetable
from ..models import (
    CODCollection,
    Complaint,
    DeliveryPartner,
    Earnings,
    Order,
    Payment,
    Payout,
    PlatformSetting,
    PreparationPartner,
    StorageRecord,
    User,
    Vegetable,
)
from ..schemas import (
    AdminAssignDeliveryRequest,
    AdminComplaintResolveRequest,
    AdminPartnerVerifyRequest,
    AdminReassignRequest,
    AdminRefundRequest,
    AdminSettingUpdateRequest,
    AdminVegetableUpsertRequest,
)
from ..security import require_roles
from ..state_machine import OrderStatus, transition_order
from ..ws_manager import create_notification

router = APIRouter(prefix="/api/admin", tags=["Admin Dashboard"])


def _slugify(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return s or "vegetable"


@router.get("/overview")
def get_admin_overview(
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    expire_stale_prep_assignments(db)
    db.commit()

    orders = db.scalars(select(Order)).all()
    total_orders = len(orders)
    delivered_orders = [o for o in orders if o.status == OrderStatus.DELIVERED.value]
    active_orders = [
        o
        for o in orders
        if o.status
        not in {
            OrderStatus.DELIVERED.value,
            OrderStatus.CANCELLED.value,
            OrderStatus.REFUNDED.value,
        }
    ]
    gmv = round(sum(o.total_amount for o in orders if o.status not in {OrderStatus.CANCELLED.value, OrderStatus.REFUNDED.value}), 2)

    prep_partners = db.scalars(select(PreparationPartner).options(joinedload(PreparationPartner.user))).all()
    delivery_partners = db.scalars(select(DeliveryPartner).options(joinedload(DeliveryPartner.user))).all()
    customers_count = db.query(User).filter(User.role == "customer").count()
    open_complaints = db.query(Complaint).filter(Complaint.status != "resolved").count()
    pending_payouts = db.query(Payout).filter(Payout.status == "pending").count()
    storage_alerts = db.query(StorageRecord).filter(StorageRecord.temperature_alert.is_(True)).count()
    cod_exceptions = db.query(CODCollection).filter(
        CODCollection.collection_status.in_(["partial", "unpaid_exception"])
    ).count()

    status_breakdown: dict[str, int] = {}
    for o in orders:
        status_breakdown[o.status] = status_breakdown.get(o.status, 0) + 1

    valid_orders = [o for o in orders if o.status not in {OrderStatus.CANCELLED.value, OrderStatus.REFUNDED.value}]
    commission_revenue = round(sum(o.items_subtotal * 0.15 for o in valid_orders), 2)
    delivery_fees_collected = round(sum(o.delivery_charge for o in valid_orders), 2)
    prep_payouts_total = round(sum(o.prep_fee_total for o in valid_orders), 2)
    estimated_rider_cost = round(len(valid_orders) * 35.0, 2)
    payment_support_cost = round(len(valid_orders) * 15.0, 2)
    net_contribution = round(
        commission_revenue + delivery_fees_collected - estimated_rider_cost - payment_support_cost, 2
    )
    avg_basket = round(gmv / len(valid_orders), 2) if valid_orders else 0.0

    # Repeat customer rate (customers with > 1 order)
    customer_order_counts: dict[int, int] = {}
    for o in valid_orders:
        customer_order_counts[o.customer_id] = customer_order_counts.get(o.customer_id, 0) + 1
    repeat_customers = sum(1 for c in customer_order_counts.values() if c > 1)
    repeat_rate_pct = round((repeat_customers / len(customer_order_counts)) * 100.0, 1) if customer_order_counts else 0.0

    verified_sellers = sum(1 for p in prep_partners if p.verification_status == "approved")
    verified_riders = sum(1 for d in delivery_partners if d.verification_status == "approved")

    return {
        "metrics": {
            "total_orders": total_orders,
            "active_orders": len(active_orders),
            "delivered_orders": len(delivered_orders),
            "total_gmv": gmv,
            "total_customers": customers_count,
            "prep_partners_total": len(prep_partners),
            "prep_partners_online": sum(1 for p in prep_partners if p.is_online and p.verification_status == "approved"),
            "prep_partners_pending": sum(1 for p in prep_partners if p.verification_status == "pending"),
            "delivery_partners_total": len(delivery_partners),
            "delivery_partners_online": sum(1 for d in delivery_partners if d.is_online and d.verification_status == "approved"),
            "delivery_partners_pending": sum(1 for d in delivery_partners if d.verification_status == "pending"),
            "open_complaints": open_complaints,
            "pending_payouts": pending_payouts,
            "storage_alerts": storage_alerts,
            "cod_exceptions": cod_exceptions,
        },
        "unit_economics": {
            "avg_basket_inr": avg_basket,
            "marketplace_commission_inr": commission_revenue,
            "delivery_fees_inr": delivery_fees_collected,
            "prep_partner_fees_inr": prep_payouts_total,
            "estimated_rider_cost_inr": estimated_rider_cost,
            "payment_support_cost_inr": payment_support_cost,
            "net_contribution_inr": net_contribution,
            "repeat_rate_pct": repeat_rate_pct,
            "benchmark_basket": {
                "basket_inr": 300,
                "marketplace_revenue_inr": 45,
                "delivery_fee_inr": 25,
                "rider_cost_inr": 35,
                "payment_support_inr": 15,
                "contribution_before_fixed_inr": 20,
            },
        },
        "pilot_stages": [
            {"step": "01", "title": "Design", "status": "completed", "detail": "Menu combos, pack sizes & SLA tolerances locked"},
            {"step": "02", "title": "Validate", "status": "completed", "detail": f"{verified_sellers} verified women sellers & hygiene SOP ready"},
            {"step": "03", "title": "Pune Pilot", "status": "active", "detail": f"{len(valid_orders)} orders across Kothrud / Karve Nagar / Baner"},
            {"step": "04", "title": "Scale Gates", "status": "gated", "detail": f"Expand when {verified_riders}+ riders, repeat >35%, complaints <2%"},
        ],
        "status_breakdown": status_breakdown,
    }


@router.get("/orders")
def admin_list_orders(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    location: Optional[str] = Query(default=None),
    payment_method: Optional[str] = Query(default=None),
    date: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    expire_stale_prep_assignments(db)
    db.commit()

    stmt = (
        select(Order)
        .options(joinedload(Order.items), joinedload(Order.status_history))
        .order_by(Order.created_at.desc())
    )
    if status_filter:
        stmt = stmt.where(Order.status == status_filter)
    if location:
        stmt = stmt.where(Order.area_locality.ilike(f"%{location.strip()}%"))
    if payment_method:
        stmt = stmt.where(Order.payment_method == payment_method)
    if date:
        stmt = stmt.where(func.date(Order.created_at) == date)

    orders = db.scalars(stmt).unique().all()
    return {"orders": [serialize_order_for_customer(db, o, hide_raw_otp=True) for o in orders]}


@router.post("/orders/{order_id}/reassign")
def admin_reassign_order(
    order_id: int,
    payload: AdminReassignRequest,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    partner = db.get(PreparationPartner, payload.prep_partner_id)
    if not partner:
        raise HTTPException(status_code=404, detail="Preparation partner not found.")
    try:
        assignment = admin_reassign_prep_partner(db, order, partner, user, payload.note)
        db.commit()
        return {"message": f"Order reassigned to {partner.user.full_name}.", "assignment_id": assignment.id}
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/orders/{order_id}/assign-delivery")
def admin_assign_delivery(
    order_id: int,
    payload: AdminAssignDeliveryRequest,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    dp = db.get(DeliveryPartner, payload.delivery_partner_id)
    if not dp:
        raise HTTPException(status_code=404, detail="Delivery partner not found.")
    try:
        da = claim_delivery_order(db, order_id, dp)
        db.commit()
        return {"message": f"Rider {dp.user.full_name} assigned to order.", "delivery_assignment_id": da.id}
    except (PermissionError, ValueError) as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/orders/{order_id}/auto-dispatch")
def admin_auto_dispatch(
    order_id: int,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    assignment = dispatch_order_to_next_prep_partner(db, order, user.id, "admin")
    db.commit()
    if not assignment:
        raise HTTPException(status_code=409, detail="No verified online preparation partner currently available.")
    return {"message": f"Dispatched to {assignment.partner.user.full_name}.", "assignment_id": assignment.id}


@router.post("/orders/{order_id}/refund")
def admin_manage_refund(
    order_id: int,
    payload: AdminRefundRequest,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    payment = db.scalar(select(Payment).where(Payment.order_id == order.id))

    if payload.action == "mark_refund_pending":
        if order.status not in {OrderStatus.CANCELLED.value, OrderStatus.QUALITY_ISSUE.value, OrderStatus.FAILED_ASSIGNMENT.value}:
            transition_order(db, order, OrderStatus.CANCELLED, user.id, "admin", payload.note or "Cancelled by Admin")
        transition_order(db, order, OrderStatus.REFUND_PENDING, user.id, "admin", payload.note or "Refund initiated by Admin")
        order.refund_status = "refund_pending"
        order.payment_status = "refund_pending"
        if payment:
            payment.status = "refund_pending"
    else:
        if order.status == OrderStatus.CANCELLED.value:
            transition_order(db, order, OrderStatus.REFUND_PENDING, user.id, "admin", "Refund queued")
        transition_order(db, order, OrderStatus.REFUNDED, user.id, "admin", payload.note or "Refund completed")
        order.refund_status = "refunded"
        order.payment_status = "refunded"
        if payment:
            payment.status = "refunded"

    create_notification(
        db,
        order.customer_id,
        "Order Refund Update",
        f"Order {order.order_code} refund status updated to {order.refund_status.replace('_', ' ').title()}.",
        "refund_update",
        order.id,
    )
    db.commit()
    return {"order": serialize_order_for_customer(db, order)}


@router.get("/customers")
def admin_list_customers(
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    customers = db.scalars(
        select(User).options(joinedload(User.customer_profile)).where(User.role == "customer").order_by(User.created_at.desc())
    ).all()
    order_counts = dict(
        db.query(Order.customer_id, func.count(Order.id)).group_by(Order.customer_id).all()
    )
    return {
        "customers": [
            {
                "id": c.id,
                "full_name": c.full_name,
                "mobile": c.mobile,
                "email": c.email,
                "locality": c.customer_profile.preferred_locality if c.customer_profile else "",
                "pincode": c.customer_profile.preferred_pincode if c.customer_profile else "",
                "orders_count": order_counts.get(c.id, 0),
                "created_at": c.created_at.isoformat(),
            }
            for c in customers
        ]
    }


@router.get("/partners/prep")
def admin_list_prep_partners(
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    partners = db.scalars(
        select(PreparationPartner).options(joinedload(PreparationPartner.user)).order_by(PreparationPartner.created_at.desc())
    ).all()
    earnings_map: dict[int, float] = {}
    for uid, total in db.query(Earnings.user_id, func.sum(Earnings.amount)).filter(
        Earnings.role == "prep_partner", Earnings.status == "released"
    ).group_by(Earnings.user_id).all():
        earnings_map[uid] = round(float(total or 0.0), 2)

    return {
        "partners": [
            {
                "id": p.id,
                "user_id": p.user_id,
                "full_name": p.user.full_name,
                "store_name": p.store_name,
                "fssai_reg_no": p.fssai_reg_no,
                "cold_storage_verified": p.cold_storage_verified,
                "mobile": p.user.mobile,
                "locality": p.locality,
                "pincode": p.pincode,
                "residential_address": p.residential_address,
                "verification_status": p.verification_status,
                "hygiene_training_status": p.hygiene_training_status,
                "payout_method": p.payout_method,
                "payout_destination_masked": p.payout_upi_or_bank_masked,
                "is_online": p.is_online,
                "active_orders_count": p.active_orders_count,
                "max_active_orders": p.max_active_orders,
                "total_completed": p.total_completed,
                "rating_avg": p.rating_avg,
                "total_earnings_released": earnings_map.get(p.user_id, 0.0),
                "admin_notes": p.admin_notes,
            }
            for p in partners
        ]
    }


@router.patch("/partners/prep/{partner_id}/verify")
def admin_verify_prep_partner(
    partner_id: int,
    payload: AdminPartnerVerifyRequest,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    partner = db.get(PreparationPartner, partner_id)
    if not partner:
        raise HTTPException(status_code=404, detail="Preparation partner not found.")
    partner.verification_status = payload.verification_status
    if payload.hygiene_training_status:
        partner.hygiene_training_status = payload.hygiene_training_status
    if payload.admin_notes is not None:
        partner.admin_notes = payload.admin_notes
    if payload.verification_status != "approved":
        partner.is_online = False

    create_notification(
        db,
        partner.user_id,
        "Seller Verification Update",
        f"Your VegMitra Women Seller account status is now: {payload.verification_status.upper()}.",
        "verification_update",
    )
    db.commit()
    return {"message": f"Preparation partner status updated to {payload.verification_status}."}


@router.get("/partners/delivery")
def admin_list_delivery_partners(
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    partners = db.scalars(
        select(DeliveryPartner).options(joinedload(DeliveryPartner.user)).order_by(DeliveryPartner.created_at.desc())
    ).all()
    earnings_map: dict[int, float] = {}
    for uid, total in db.query(Earnings.user_id, func.sum(Earnings.amount)).filter(
        Earnings.role == "delivery_partner", Earnings.status == "released"
    ).group_by(Earnings.user_id).all():
        earnings_map[uid] = round(float(total or 0.0), 2)

    return {
        "partners": [
            {
                "id": d.id,
                "user_id": d.user_id,
                "full_name": d.user.full_name,
                "mobile": d.user.mobile,
                "service_area": d.service_area,
                "pincode": d.pincode,
                "vehicle_type": d.vehicle_type,
                "driving_licence_no": d.driving_licence_no,
                "driving_licence_verified": d.driving_licence_verified,
                "identity_verified": d.identity_verified,
                "verification_status": d.verification_status,
                "is_online": d.is_online,
                "active_deliveries_count": d.active_deliveries_count,
                "total_deliveries": d.total_deliveries,
                "rating_avg": d.rating_avg,
                "total_earnings_released": earnings_map.get(d.user_id, 0.0),
                "admin_notes": d.admin_notes,
            }
            for d in partners
        ]
    }


@router.patch("/partners/delivery/{dp_id}/verify")
def admin_verify_delivery_partner(
    dp_id: int,
    payload: AdminPartnerVerifyRequest,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    dp = db.get(DeliveryPartner, dp_id)
    if not dp:
        raise HTTPException(status_code=404, detail="Delivery partner not found.")
    dp.verification_status = payload.verification_status
    if payload.driving_licence_verified is not None:
        dp.driving_licence_verified = payload.driving_licence_verified
    if payload.identity_verified is not None:
        dp.identity_verified = payload.identity_verified
    if payload.admin_notes is not None:
        dp.admin_notes = payload.admin_notes
    if payload.verification_status != "approved":
        dp.is_online = False

    create_notification(
        db,
        dp.user_id,
        "Delivery Verification Update",
        f"Your VegMitra Rider account status is now: {payload.verification_status.upper()}.",
        "verification_update",
    )
    db.commit()
    return {"message": f"Delivery partner status updated to {payload.verification_status}."}


@router.post("/vegetables", status_code=status.HTTP_201_CREATED)
def admin_create_vegetable(
    payload: AdminVegetableUpsertRequest,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    base_slug = _slugify(payload.english_name)
    slug = base_slug
    idx = 2
    while db.scalar(select(Vegetable).where(Vegetable.slug == slug)):
        slug = f"{base_slug}-{idx}"
        idx += 1

    veg = Vegetable(
        category_id=payload.category_id,
        slug=slug,
        english_name=payload.english_name.strip(),
        hindi_name=payload.hindi_name.strip(),
        marathi_name=payload.marathi_name.strip() if payload.marathi_name else None,
        keywords=payload.keywords,
        description=payload.description,
        image_url=payload.image_url or "/vegetables/default-veg.svg",
        available_cut_options_json=json.dumps(payload.available_cut_options),
        available_quantities_json=json.dumps(payload.available_quantities),
        base_price_250g=payload.base_price_250g,
        base_price_500g=payload.base_price_500g,
        base_price_1kg=payload.base_price_1kg,
        price_per_kg_custom=payload.price_per_kg_custom,
        prep_fee_per_packet=payload.prep_fee_per_packet,
        prep_time_minutes=payload.prep_time_minutes,
        is_available=payload.is_available,
        is_popular=payload.is_popular,
    )
    db.add(veg)
    db.commit()
    db.refresh(veg)
    return {"vegetable": serialize_vegetable(veg)}


@router.put("/vegetables/{veg_id}")
def admin_update_vegetable(
    veg_id: int,
    payload: AdminVegetableUpsertRequest,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    veg = db.get(Vegetable, veg_id)
    if not veg:
        raise HTTPException(status_code=404, detail="Vegetable not found.")

    veg.category_id = payload.category_id
    veg.english_name = payload.english_name.strip()
    veg.hindi_name = payload.hindi_name.strip()
    veg.marathi_name = payload.marathi_name.strip() if payload.marathi_name else None
    veg.keywords = payload.keywords
    veg.description = payload.description
    if payload.image_url:
        veg.image_url = payload.image_url
    veg.available_cut_options_json = json.dumps(payload.available_cut_options)
    veg.available_quantities_json = json.dumps(payload.available_quantities)
    veg.base_price_250g = payload.base_price_250g
    veg.base_price_500g = payload.base_price_500g
    veg.base_price_1kg = payload.base_price_1kg
    veg.price_per_kg_custom = payload.price_per_kg_custom
    veg.prep_fee_per_packet = payload.prep_fee_per_packet
    veg.prep_time_minutes = payload.prep_time_minutes
    veg.is_available = payload.is_available
    veg.is_popular = payload.is_popular

    db.commit()
    db.refresh(veg)
    return {"vegetable": serialize_vegetable(veg)}


@router.delete("/vegetables/{veg_id}")
def admin_delete_vegetable(
    veg_id: int,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    veg = db.get(Vegetable, veg_id)
    if not veg:
        raise HTTPException(status_code=404, detail="Vegetable not found.")
    # Soft-disable if referenced by historical orders, else hard delete
    from ..models import OrderItem
    has_orders = db.query(OrderItem).filter(OrderItem.vegetable_id == veg.id).count() > 0
    if has_orders:
        veg.is_available = False
        db.commit()
        return {"message": f"{veg.english_name} marked unavailable (referenced by past orders)."}
    db.delete(veg)
    db.commit()
    return {"message": f"{veg.english_name} deleted from catalogue."}


@router.get("/settings")
def admin_get_settings(
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    rows = db.scalars(select(PlatformSetting)).all()
    return {"settings": [{"key": r.key, "value": r.value, "description": r.description} for r in rows]}


@router.patch("/settings/{key}")
def admin_update_setting(
    key: str,
    payload: AdminSettingUpdateRequest,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    setting = db.get(PlatformSetting, key)
    if not setting:
        raise HTTPException(status_code=404, detail="Setting not found.")
    setting.value = payload.value.strip()
    db.commit()
    return {"key": setting.key, "value": setting.value}


@router.get("/transactions")
def admin_list_transactions(
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    payments = db.scalars(
        select(Payment).options(joinedload(Payment.order)).order_by(Payment.created_at.desc())
    ).all()
    return {
        "transactions": [
            {
                "id": p.id,
                "order_id": p.order_id,
                "order_code": p.order.order_code if p.order else "",
                "method": p.method,
                "gateway": p.gateway,
                "gateway_order_ref": p.gateway_order_ref,
                "gateway_payment_ref": p.gateway_payment_ref,
                "amount": p.amount,
                "status": p.status,
                "is_simulated": p.is_simulated,
                "created_at": p.created_at.isoformat(),
            }
            for p in payments
        ]
    }


@router.get("/payouts")
def admin_list_payouts(
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    payouts = db.scalars(select(Payout).order_by(Payout.requested_at.desc())).all()
    users = {u.id: u.full_name for u in db.scalars(select(User)).all()}
    return {
        "payouts": [
            {
                "id": p.id,
                "user_id": p.user_id,
                "partner_name": users.get(p.user_id, "Partner"),
                "role": p.role,
                "amount": p.amount,
                "reference": p.payout_reference,
                "destination_masked": p.destination_masked,
                "status": p.status,
                "requested_at": p.requested_at.isoformat(),
                "processed_at": p.processed_at.isoformat() if p.processed_at else None,
            }
            for p in payouts
        ]
    }


@router.post("/payouts/{payout_id}/process")
def admin_process_payout(
    payout_id: int,
    action: str = Query(..., pattern="^(complete|reject)$"),
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    payout = db.get(Payout, payout_id)
    if not payout:
        raise HTTPException(status_code=404, detail="Payout not found.")
    if payout.status != "pending":
        raise HTTPException(status_code=400, detail="Payout is already processed.")

    payout.status = "completed" if action == "complete" else "rejected"
    payout.processed_at = datetime.now(timezone.utc)
    payout.processed_by_admin_id = user.id

    create_notification(
        db,
        payout.user_id,
        "Payout Processed",
        f"Your payout {payout.payout_reference} for ₹{payout.amount:.2f} was marked {payout.status.upper()}.",
        "payout_processed",
    )
    db.commit()
    return {"message": f"Payout {payout.payout_reference} marked {payout.status}."}


@router.get("/complaints")
def admin_list_complaints(
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    rows = db.scalars(select(Complaint).order_by(Complaint.created_at.desc())).all()
    orders = {o.id: o.order_code for o in db.scalars(select(Order)).all()}
    users = {u.id: u.full_name for u in db.scalars(select(User)).all()}
    return {
        "complaints": [
            {
                "id": c.id,
                "order_id": c.order_id,
                "order_code": orders.get(c.order_id, ""),
                "customer_name": users.get(c.user_id, ""),
                "subject": c.subject,
                "description": c.description,
                "status": c.status,
                "resolution_note": c.resolution_note,
                "created_at": c.created_at.isoformat(),
            }
            for c in rows
        ]
    }


@router.patch("/complaints/{complaint_id}")
def admin_resolve_complaint(
    complaint_id: int,
    payload: AdminComplaintResolveRequest,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    comp = db.get(Complaint, complaint_id)
    if not comp:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    comp.status = payload.status
    comp.resolution_note = payload.resolution_note
    if payload.status == "resolved":
        comp.resolved_at = datetime.now(timezone.utc)

    create_notification(
        db,
        comp.user_id,
        "Support Ticket Update",
        f"Your complaint '{comp.subject}' has been updated: {payload.resolution_note}",
        "complaint_resolved",
        comp.order_id,
    )
    db.commit()
    return {"message": "Complaint updated."}
