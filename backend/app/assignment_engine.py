from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple

from sqlalchemy import and_, select, update
from sqlalchemy.orm import Session

from .config import get_settings
from .location_service import haversine_km
from .maps_service import compute_route
from .models import (
    CODCollection,
    DeliveryAssignment,
    DeliveryOTPVerification,
    DeliveryPartner,
    Earnings,
    HandoverOTPVerification,
    OTPAuditLog,
    Order,
    OrderItem,
    PartnerAssignment,
    Payment,
    PlatformSetting,
    PreparationPartner,
    PreparationTask,
    StorageRecord,
    User,
    Vegetable,
    VegetableCategory,
)
from .security import hash_secret, verify_secret
from .sms_service import send_otp_sms
from .state_machine import OrderStatus, transition_order
from .ws_manager import create_notification


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def get_platform_float(db: Session, key: str, default: float) -> float:
    setting = db.get(PlatformSetting, key)
    if not setting:
        return default
    try:
        return float(setting.value)
    except ValueError:
        return default


def order_requires_leafy_handling(db: Session, order: Order) -> bool:
    items = db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)).all()
    if not items:
        return False
    veg_ids = [item.vegetable_id for item in items]
    leafy_count = db.query(Vegetable).join(VegetableCategory).filter(
        Vegetable.id.in_(veg_ids),
        VegetableCategory.is_leafy.is_(True),
    ).count()
    return leafy_count > 0


def find_eligible_prep_partners(
    db: Session,
    order: Order,
    exclude_partner_ids: Optional[List[int]] = None,
) -> List[Tuple[PreparationPartner, float]]:
    settings = get_settings()
    max_platform_radius = get_platform_float(db, "service_radius_km", settings.DEFAULT_SERVICE_RADIUS_KM)
    needs_leafy = order_requires_leafy_handling(db, order)

    excluded = set(exclude_partner_ids or [])
    prior_attempts = db.scalars(
        select(PartnerAssignment.partner_id).where(
            PartnerAssignment.order_id == order.id,
            PartnerAssignment.status.in_(["rejected", "expired", "reassigned"]),
        )
    ).all()
    excluded.update(prior_attempts)

    candidates = db.scalars(
        select(PreparationPartner).where(
            PreparationPartner.verification_status == "approved",
            PreparationPartner.is_online.is_(True),
            PreparationPartner.hygiene_training_status == "completed",
            PreparationPartner.active_orders_count < PreparationPartner.max_active_orders,
        )
    ).all()

    scored: List[Tuple[float, PreparationPartner, float]] = []
    for partner in candidates:
        if partner.id in excluded:
            continue
        if needs_leafy and not partner.can_handle_leafy:
            continue
        dist = haversine_km(order.delivery_lat, order.delivery_lng, partner.lat, partner.lng)
        allowed_radius = min(partner.service_radius_km, max_platform_radius)
        if dist <= allowed_radius:
            score = dist + (partner.active_orders_count * 1.5) - (partner.rating_avg * 0.2)
            scored.append((score, partner, dist))

    scored.sort(key=lambda row: row[0])
    return [(partner, dist) for _, partner, dist in scored]


def calculate_prep_earnings(order: Order) -> float:
    # Base share: 80% of prep_fee_total + minimum Rs. 15 task incentive
    return round(max(15.0, order.prep_fee_total * 0.85), 2)


def calculate_delivery_earnings(order: Order, distance_km: float) -> float:
    base = max(20.0, order.delivery_charge * 0.85)
    distance_bonus = round(distance_km * 4.0, 2)
    return round(base + distance_bonus, 2)


def dispatch_order_to_next_prep_partner(
    db: Session,
    order: Order,
    actor_user_id: Optional[int] = None,
    actor_role: str = "system",
) -> Optional[PartnerAssignment]:
    settings = get_settings()
    if order.status in {OrderStatus.CREATED.value, OrderStatus.PAYMENT_PENDING.value}:
        transition_order(
            db,
            order,
            OrderStatus.FINDING_PREP_PARTNER,
            actor_user_id,
            actor_role,
            "Searching for nearby verified preparation partners",
        )
    elif order.status in {OrderStatus.FAILED_ASSIGNMENT.value, OrderStatus.REJECTED.value, OrderStatus.PARTNER_ASSIGNED.value}:
        transition_order(
            db,
            order,
            OrderStatus.FINDING_PREP_PARTNER,
            actor_user_id,
            actor_role,
            "Re-searching for an eligible preparation partner",
        )

    eligible = find_eligible_prep_partners(db, order)
    if not eligible:
        if order.status != OrderStatus.FAILED_ASSIGNMENT.value:
            transition_order(
                db,
                order,
                OrderStatus.FAILED_ASSIGNMENT,
                actor_user_id,
                actor_role,
                "No verified online preparation partner currently available within service radius",
            )
        create_notification(
            db,
            order.customer_id,
            "Searching for Preparation Partner",
            f"All nearby partners for {order.order_code} are busy right now. Our team has been alerted to assign a partner.",
            "assignment_delayed",
            order.id,
        )
        return None

    partner, dist = eligible[0]
    expiry_secs = int(get_platform_float(db, "assignment_expiry_seconds", float(settings.ASSIGNMENT_EXPIRY_SECONDS)))
    now = _utcnow()
    prep_earnings = calculate_prep_earnings(order)

    assignment = PartnerAssignment(
        order_id=order.id,
        partner_id=partner.id,
        status="offered",
        distance_km=dist,
        prep_earnings=prep_earnings,
        offered_at=now,
        expires_at=now + timedelta(seconds=expiry_secs),
    )
    db.add(assignment)
    transition_order(
        db,
        order,
        OrderStatus.PARTNER_ASSIGNED,
        actor_user_id,
        actor_role,
        f"Preparation offer sent to nearby verified partner ({dist} km away)",
    )
    db.flush()

    create_notification(
        db,
        partner.user_id,
        "New Preparation Request!",
        f"Order {order.order_code} in {order.area_locality} ({dist} km away). Earn ₹{prep_earnings:.0f}. Accept before expiry!",
        "prep_offer",
        order.id,
    )
    return assignment


def accept_prep_assignment(db: Session, assignment_id: int, partner: PreparationPartner) -> Order:
    if partner.verification_status != "approved":
        raise PermissionError("Only admin-verified preparation partners can accept orders.")
    if not partner.is_online:
        raise PermissionError("You must be Online to accept preparation tasks.")
    if partner.active_orders_count >= partner.max_active_orders:
        raise ValueError("You have reached your maximum concurrent active orders limit.")

    assignment = db.get(PartnerAssignment, assignment_id)
    if not assignment or assignment.partner_id != partner.id:
        raise LookupError("Preparation assignment not found for your account.")
    if assignment.status != "offered":
        raise ValueError(f"Assignment is no longer open (current status: {assignment.status}).")

    now = _utcnow()
    exp = assignment.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < now:
        assignment.status = "expired"
        assignment.responded_at = now
        db.flush()
        raise ValueError("This preparation request has expired.")

    # Atomic claim on the order: prevents two partners from ever claiming the same order concurrently
    claim_stmt = (
        update(Order)
        .where(
            and_(
                Order.id == assignment.order_id,
                Order.assigned_prep_partner_id.is_(None),
                Order.status.in_([OrderStatus.FINDING_PREP_PARTNER.value, OrderStatus.PARTNER_ASSIGNED.value]),
            )
        )
        .values(assigned_prep_partner_id=partner.id)
    )
    res = db.execute(claim_stmt)
    if res.rowcount != 1:
        raise ValueError("This order has already been claimed by another partner or cancelled.")

    # Atomically mark this assignment accepted and cancel any stray open offers for the same order
    assign_stmt = (
        update(PartnerAssignment)
        .where(and_(PartnerAssignment.id == assignment.id, PartnerAssignment.status == "offered"))
        .values(status="accepted", responded_at=now)
    )
    if db.execute(assign_stmt).rowcount != 1:
        raise ValueError("Assignment state changed concurrently.")

    db.execute(
        update(PartnerAssignment)
        .where(
            and_(
                PartnerAssignment.order_id == assignment.order_id,
                PartnerAssignment.id != assignment.id,
                PartnerAssignment.status == "offered",
            )
        )
        .values(status="reassigned", responded_at=now)
    )

    order = db.get(Order, assignment.order_id)
    assert order is not None
    db.refresh(order)

    partner.active_orders_count += 1
    order.prep_substage = "accepted"

    existing_task = db.scalar(select(PreparationTask).where(PreparationTask.order_id == order.id))
    if not existing_task:
        db.add(
            PreparationTask(
                order_id=order.id,
                prep_partner_id=partner.id,
                workflow_step="accepted",
                prep_deadline_at=now + timedelta(minutes=order.estimated_prep_minutes),
            )
        )

    transition_order(
        db,
        order,
        OrderStatus.PARTNER_ACCEPTED,
        partner.user_id,
        "prep_partner",
        f"Accepted by {partner.user.full_name}",
    )

    # Create locked earning record (NOT released until delivery completion)
    existing_earning = db.scalar(
        select(Earnings).where(
            Earnings.user_id == partner.user_id,
            Earnings.order_id == order.id,
            Earnings.role == "prep_partner",
        )
    )
    if not existing_earning:
        db.add(
            Earnings(
                user_id=partner.user_id,
                role="prep_partner",
                order_id=order.id,
                amount=assignment.prep_earnings,
                status="locked",
            )
        )

    create_notification(
        db,
        order.customer_id,
        "Preparation Partner Assigned",
        f"{partner.user.full_name} has accepted your order {order.order_code} and will begin washing & chopping shortly.",
        "prep_accepted",
        order.id,
    )
    db.flush()
    return order


def reject_prep_assignment(
    db: Session,
    assignment_id: int,
    partner: PreparationPartner,
    reason: str = "Busy at the moment",
) -> Optional[PartnerAssignment]:
    assignment = db.get(PartnerAssignment, assignment_id)
    if not assignment or assignment.partner_id != partner.id:
        raise LookupError("Preparation assignment not found.")
    if assignment.status != "offered":
        raise ValueError(f"Cannot reject assignment in status '{assignment.status}'.")

    assignment.status = "rejected"
    assignment.responded_at = _utcnow()
    assignment.rejection_reason = reason

    order = db.get(Order, assignment.order_id)
    assert order is not None
    transition_order(
        db,
        order,
        OrderStatus.REJECTED,
        partner.user_id,
        "prep_partner",
        f"Rejected by partner: {reason}",
    )
    db.flush()

    return dispatch_order_to_next_prep_partner(
        db,
        order,
        actor_user_id=None,
        actor_role="system",
    )


def expire_stale_prep_assignments(db: Session) -> int:
    now = _utcnow()
    offered = db.scalars(
        select(PartnerAssignment).where(PartnerAssignment.status == "offered")
    ).all()

    reassigned_count = 0
    for assignment in offered:
        exp = assignment.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < now:
            assignment.status = "expired"
            assignment.responded_at = now
            assignment.rejection_reason = "Timed out without response"
            order = db.get(Order, assignment.order_id)
            if order and order.assigned_prep_partner_id is None and order.status == OrderStatus.PARTNER_ASSIGNED.value:
                dispatch_order_to_next_prep_partner(db, order, None, "system")
                reassigned_count += 1
    db.flush()
    return reassigned_count


def admin_reassign_prep_partner(
    db: Session,
    order: Order,
    new_partner: PreparationPartner,
    admin_user: User,
    note: str = "Manual reassignment by Admin",
) -> PartnerAssignment:
    if new_partner.verification_status != "approved":
        raise ValueError("Target preparation partner must be verified.")
    if order.status in {
        OrderStatus.PICKED_UP.value,
        OrderStatus.OUT_FOR_DELIVERY.value,
        OrderStatus.DELIVERED.value,
        OrderStatus.CANCELLED.value,
        OrderStatus.REFUNDED.value,
    }:
        raise ValueError(f"Cannot reassign preparation partner when order is '{order.status}'.")

    now = _utcnow()
    # Close previous partner's open assignment and adjust active count if previously accepted
    if order.assigned_prep_partner_id and order.assigned_prep_partner_id != new_partner.id:
        old_partner = db.get(PreparationPartner, order.assigned_prep_partner_id)
        if old_partner and old_partner.active_orders_count > 0:
            old_partner.active_orders_count -= 1
        # Cancel old locked earning
        db.execute(
            update(Earnings)
            .where(
                Earnings.order_id == order.id,
                Earnings.role == "prep_partner",
                Earnings.status == "locked",
            )
            .values(status="cancelled")
        )

    db.execute(
        update(PartnerAssignment)
        .where(
            PartnerAssignment.order_id == order.id,
            PartnerAssignment.status.in_(["offered", "accepted"]),
        )
        .values(status="reassigned", responded_at=now)
    )

    order.assigned_prep_partner_id = None
    order.prep_substage = None
    if order.status not in {OrderStatus.FINDING_PREP_PARTNER.value}:
        transition_order(db, order, OrderStatus.FINDING_PREP_PARTNER, admin_user.id, "admin", note)

    dist = haversine_km(order.delivery_lat, order.delivery_lng, new_partner.lat, new_partner.lng)
    earnings = calculate_prep_earnings(order)
    expiry_secs = int(get_platform_float(db, "assignment_expiry_seconds", 180.0))
    assignment = PartnerAssignment(
        order_id=order.id,
        partner_id=new_partner.id,
        status="offered",
        distance_km=dist,
        prep_earnings=earnings,
        offered_at=now,
        expires_at=now + timedelta(seconds=expiry_secs),
    )
    db.add(assignment)
    transition_order(
        db,
        order,
        OrderStatus.PARTNER_ASSIGNED,
        admin_user.id,
        "admin",
        f"Manually assigned to {new_partner.user.full_name}: {note}",
    )
    create_notification(
        db,
        new_partner.user_id,
        "Order Assigned by VegMitra Cloud Ops",
        f"Order {order.order_code} has been assigned to you. Please accept to start preparation.",
        "admin_reassignment",
        order.id,
    )
    db.flush()
    return assignment


def find_eligible_delivery_partners(db: Session, order: Order) -> List[Tuple[DeliveryPartner, float]]:
    if not order.prep_partner:
        return []
    candidates = db.scalars(
        select(DeliveryPartner).where(
            DeliveryPartner.verification_status == "approved",
            DeliveryPartner.is_online.is_(True),
        )
    ).all()
    scored: List[Tuple[float, DeliveryPartner, float]] = []
    for dp in candidates:
        dist = haversine_km(order.prep_partner.lat, order.prep_partner.lng, dp.lat, dp.lng)
        score = dist + (dp.active_deliveries_count * 2.0)
        scored.append((score, dp, dist))
    scored.sort(key=lambda r: r[0])
    return [(dp, dist) for _, dp, dist in scored]


def _log_otp_event(
    db: Session,
    otp_stage: str,
    order_id: int,
    event_type: str,
    detail: str,
    actor_user_id: Optional[int] = None,
) -> None:
    """Append tamper-evident OTP audit event (NEVER log raw OTP values)."""
    db.add(
        OTPAuditLog(
            otp_stage=otp_stage,
            order_id=order_id,
            actor_user_id=actor_user_id,
            event_type=event_type,
            detail=detail[:255],
        )
    )


def generate_handover_otp(db: Session, order: Order, delivery_assignment_id: Optional[int] = None, is_regenerate: bool = False) -> HandoverOTPVerification:
    settings = get_settings()
    now = _utcnow()
    existing = db.scalar(select(HandoverOTPVerification).where(HandoverOTPVerification.order_id == order.id))
    if existing and is_regenerate:
        exp = existing.expires_at.replace(tzinfo=timezone.utc) if existing.expires_at.tzinfo is None else existing.expires_at
        unexpired = exp > now
        below_max = existing.attempts < existing.max_attempts
        if unexpired and below_max and existing.last_resent_at:
            last_r = existing.last_resent_at.replace(tzinfo=timezone.utc) if existing.last_resent_at.tzinfo is None else existing.last_resent_at
            elapsed = (now - last_r).total_seconds()
            if elapsed < settings.OTP_RESEND_COOLDOWN_SECONDS:
                wait_s = max(1, int(settings.OTP_RESEND_COOLDOWN_SECONDS - elapsed))
                _log_otp_event(db, "handover", order.id, "cooldown_blocked", f"Handover OTP resend blocked by {wait_s}s cooldown")
                db.flush()
                raise ValueError(f"Please wait {wait_s}s before regenerating another Handover OTP.")

    otp_code = f"{secrets.randbelow(1_000_000):06d}"  # Cryptographically secure 6-digit handover OTP
    expires_at = now + timedelta(minutes=settings.HANDOVER_OTP_EXPIRY_MINUTES)

    if existing:
        existing.otp_hash = hash_secret(otp_code)
        existing.otp_display_for_prep = otp_code
        existing.expires_at = expires_at
        existing.attempts = 0
        existing.is_verified = False
        existing.verified_at = None
        existing.verified_by_delivery_partner_id = None
        if delivery_assignment_id is not None:
            existing.delivery_assignment_id = delivery_assignment_id
        if is_regenerate:
            existing.regenerated_count += 1
            existing.last_resent_at = now
            _log_otp_event(db, "handover", order.id, "regenerated", f"Handover OTP regenerated (count={existing.regenerated_count})")
        else:
            _log_otp_event(db, "handover", order.id, "generated", "Handover OTP generated at ready_for_pickup")
        db.flush()
        return existing

    otp = HandoverOTPVerification(
        order_id=order.id,
        delivery_assignment_id=delivery_assignment_id,
        otp_hash=hash_secret(otp_code),
        otp_display_for_prep=otp_code,
        expires_at=expires_at,
    )
    db.add(otp)
    _log_otp_event(db, "handover", order.id, "generated", "Handover OTP generated at ready_for_pickup")
    db.flush()
    return otp


def generate_delivery_otp(db: Session, order: Order, is_regenerate: bool = False) -> DeliveryOTPVerification:
    settings = get_settings()
    now = _utcnow()
    existing = db.scalar(select(DeliveryOTPVerification).where(DeliveryOTPVerification.order_id == order.id))
    if existing and is_regenerate:
        exp = existing.expires_at.replace(tzinfo=timezone.utc) if existing.expires_at.tzinfo is None else existing.expires_at
        unexpired = exp > now
        below_max = existing.attempts < existing.max_attempts
        if unexpired and below_max and existing.last_resent_at:
            last_r = existing.last_resent_at.replace(tzinfo=timezone.utc) if existing.last_resent_at.tzinfo is None else existing.last_resent_at
            elapsed = (now - last_r).total_seconds()
            if elapsed < settings.OTP_RESEND_COOLDOWN_SECONDS:
                wait_s = max(1, int(settings.OTP_RESEND_COOLDOWN_SECONDS - elapsed))
                _log_otp_event(db, "delivery", order.id, "cooldown_blocked", f"Delivery OTP resend blocked by {wait_s}s cooldown")
                db.flush()
                raise ValueError(f"Please wait {wait_s}s before requesting another Delivery OTP.")

    otp_code = f"{secrets.randbelow(1_000_000):06d}"  # Cryptographically secure 6-digit delivery OTP
    expires_at = now + timedelta(minutes=settings.OTP_EXPIRY_MINUTES)
    sms_res = send_otp_sms(order.customer_mobile_snapshot, otp_code, order.order_code, purpose="delivery")

    if existing:
        existing.otp_hash = hash_secret(otp_code)
        existing.otp_demo_code = otp_code
        existing.sms_status = sms_res["sms_status"]
        existing.sms_provider = sms_res["sms_provider"]
        existing.expires_at = expires_at
        existing.attempts = 0
        existing.is_verified = False
        existing.verified_at = None
        if is_regenerate:
            existing.regenerated_count += 1
            existing.last_resent_at = now
            _log_otp_event(db, "delivery", order.id, "regenerated", f"Delivery OTP regenerated (count={existing.regenerated_count})")
        else:
            _log_otp_event(db, "delivery", order.id, "generated", "Delivery OTP generated on arrival")
        db.flush()
        return existing

    otp = DeliveryOTPVerification(
        order_id=order.id,
        otp_hash=hash_secret(otp_code),
        otp_demo_code=otp_code,
        sms_status=sms_res["sms_status"],
        sms_provider=sms_res["sms_provider"],
        expires_at=expires_at,
    )
    db.add(otp)
    _log_otp_event(db, "delivery", order.id, "generated", "Delivery OTP generated on arrival")
    db.flush()
    return otp


def notify_delivery_partners_order_ready(db: Session, order: Order) -> None:
    if order.status != OrderStatus.READY_FOR_PICKUP.value:
        raise ValueError("Order must be Ready for Pickup before notifying delivery partners.")
    eligible = find_eligible_delivery_partners(db, order)
    for dp, dist in eligible[:3]:
        create_notification(
            db,
            dp.user_id,
            "Pickup Ready Nearby!",
            f"Order {order.order_code} ready at {order.prep_partner.locality if order.prep_partner else order.area_locality} ({dist} km). Tap to claim pickup.",
            "delivery_available",
            order.id,
        )


def claim_delivery_order(db: Session, order_id: int, dp: DeliveryPartner) -> DeliveryAssignment:
    if dp.verification_status != "approved":
        raise PermissionError("Only verified delivery partners can accept deliveries.")
    if not dp.is_online:
        raise PermissionError("Go Online to claim delivery tasks.")

    order = db.get(Order, order_id)
    if not order:
        raise LookupError("Order not found.")
    if order.status != OrderStatus.READY_FOR_PICKUP.value:
        raise ValueError("Delivery can only be assigned after preparation is marked Ready for Pickup.")

    # Atomic claim
    claim_stmt = (
        update(Order)
        .where(
            and_(
                Order.id == order_id,
                Order.assigned_delivery_partner_id.is_(None),
                Order.status == OrderStatus.READY_FOR_PICKUP.value,
            )
        )
        .values(assigned_delivery_partner_id=dp.id, delivery_substage="delivery_assigned")
    )
    res = db.execute(claim_stmt)
    if res.rowcount != 1:
        raise ValueError("Delivery already claimed by another delivery partner.")

    db.refresh(order)
    prep_partner = order.prep_partner
    pickup_addr = prep_partner.residential_address if prep_partner else order.area_locality
    pickup_loc = prep_partner.locality if prep_partner else order.area_locality
    trip_dist = haversine_km(
        prep_partner.lat if prep_partner else order.delivery_lat,
        prep_partner.lng if prep_partner else order.delivery_lng,
        order.delivery_lat,
        order.delivery_lng,
    )
    route_info = compute_route(
        prep_partner.lat if prep_partner else order.delivery_lat,
        prep_partner.lng if prep_partner else order.delivery_lng,
        order.delivery_lat,
        order.delivery_lng,
    )
    deliv_earnings = calculate_delivery_earnings(order, route_info["distance_km"])

    assignment = DeliveryAssignment(
        order_id=order.id,
        delivery_partner_id=dp.id,
        status="delivery_assigned",
        delivery_earnings=deliv_earnings,
        pickup_address_snapshot=pickup_addr,
        pickup_locality=pickup_loc,
        distance_km=trip_dist,
        estimated_distance_km=route_info["distance_km"],
        estimated_duration_min=route_info["duration_minutes"],
        route_polyline=route_info.get("encoded_polyline"),
    )
    db.add(assignment)
    db.flush()

    # Link existing Handover OTP to this DeliveryAssignment
    handover_otp = db.scalar(select(HandoverOTPVerification).where(HandoverOTPVerification.order_id == order.id))
    if handover_otp:
        handover_otp.delivery_assignment_id = assignment.id
    else:
        generate_handover_otp(db, order, delivery_assignment_id=assignment.id)

    if order.payment_method == "COD":
        existing_cod = db.scalar(select(CODCollection).where(CODCollection.order_id == order.id))
        if existing_cod:
            existing_cod.delivery_partner_id = dp.id
        else:
            db.add(
                CODCollection(
                    order_id=order.id,
                    delivery_partner_id=dp.id,
                    amount_due=order.total_amount,
                    amount_collected=0.0,
                    collection_status="pending",
                )
            )

    dp.active_deliveries_count += 1
    transition_order(
        db,
        order,
        OrderStatus.DELIVERY_ASSIGNED,
        dp.user_id,
        "delivery_partner",
        f"Delivery partner {dp.user.full_name} assigned ({dp.vehicle_type})",
    )

    # Create locked earning for delivery partner
    existing_earning = db.scalar(
        select(Earnings).where(
            Earnings.user_id == dp.user_id,
            Earnings.order_id == order.id,
            Earnings.role == "delivery_partner",
        )
    )
    if not existing_earning:
        db.add(
            Earnings(
                user_id=dp.user_id,
                role="delivery_partner",
                order_id=order.id,
                amount=deliv_earnings,
                status="locked",
            )
        )

    create_notification(
        db,
        order.customer_id,
        "Delivery Partner Assigned",
        f"{dp.user.full_name} is heading to pick up your freshly chopped order {order.order_code}.",
        "delivery_assigned",
        order.id,
    )
    if prep_partner:
        create_notification(
            db,
            prep_partner.user_id,
            "Delivery Partner Assigned — Handover OTP Ready",
            f"{dp.user.full_name} ({dp.vehicle_type}) will arrive to collect {order.order_code}. Share the 6-digit Handover OTP at pickup.",
            "pickup_partner_assigned",
            order.id,
        )
    db.flush()
    return assignment


def verify_handover_otp_and_pickup(
    db: Session,
    order: Order,
    dp: DeliveryPartner,
    otp_input: str,
) -> Order:
    if order.assigned_delivery_partner_id != dp.id:
        raise PermissionError("You are not assigned to this pickup.")
    if order.status != OrderStatus.ARRIVED_AT_PICKUP.value:
        raise ValueError("Please select 'Arrived at Pickup' at the seller location before verifying the Handover OTP.")

    otp_rec = db.scalar(select(HandoverOTPVerification).where(HandoverOTPVerification.order_id == order.id))
    if not otp_rec:
        raise ValueError("Handover OTP has not been generated for this order.")
    if otp_rec.is_verified:
        raise ValueError("Handover OTP already used.")
    if otp_rec.attempts >= otp_rec.max_attempts:
        _log_otp_event(db, "handover", order.id, "max_attempts_blocked", "Handover OTP blocked at max attempts", dp.user_id)
        raise ValueError("Maximum handover OTP attempts exceeded. Ask the seller to regenerate the Handover OTP.")

    now = _utcnow()
    exp = otp_rec.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < now:
        _log_otp_event(db, "handover", order.id, "expired_blocked", "Handover OTP rejected as expired", dp.user_id)
        raise ValueError("Handover OTP has expired. Ask the preparation partner to regenerate it.")

    if not verify_secret(otp_input.strip(), otp_rec.otp_hash):
        otp_rec.attempts += 1
        _log_otp_event(db, "handover", order.id, "verify_failed", f"Invalid handover OTP (attempt {otp_rec.attempts}/{otp_rec.max_attempts})", dp.user_id)
        db.flush()
        remaining = max(0, otp_rec.max_attempts - otp_rec.attempts)
        raise ValueError(f"Invalid Handover OTP. {remaining} attempt(s) remaining.")

    claim_ho = db.execute(
        update(HandoverOTPVerification)
        .where(HandoverOTPVerification.id == otp_rec.id, HandoverOTPVerification.is_verified.is_(False))
        .values(is_verified=True, verified_at=now, verified_by_delivery_partner_id=dp.id)
    )
    if claim_ho.rowcount == 0:
        raise ValueError("Handover OTP already used.")
    _log_otp_event(db, "handover", order.id, "verify_success", "Handover OTP verified atomically by rider", dp.user_id)

    transition_order(
        db,
        order,
        OrderStatus.HANDOVER_OTP_VERIFIED,
        dp.user_id,
        "delivery_partner",
        "Handover OTP verified between Preparation Partner and Delivery Partner",
    )
    order.delivery_substage = "picked_up"
    transition_order(
        db,
        order,
        OrderStatus.PICKED_UP,
        dp.user_id,
        "delivery_partner",
        "Package collected after Handover OTP verification",
    )

    da = db.scalar(
        select(DeliveryAssignment).where(
            DeliveryAssignment.order_id == order.id,
            DeliveryAssignment.delivery_partner_id == dp.id,
        )
    )
    if da:
        da.status = "picked_up"
        da.handover_verified_at = now
        da.picked_up_at = now

    storage = db.scalar(select(StorageRecord).where(StorageRecord.order_id == order.id))
    if storage and not storage.released_at:
        storage.released_at = now

    dp.tracking_active_order_id = order.id

    create_notification(
        db,
        order.customer_id,
        "Order Picked Up & Live Tracking Active",
        f"Your fresh-cut order {order.order_code} has been verified at handover and picked up by {dp.user.full_name}.",
        "picked_up",
        order.id,
    )
    if order.prep_partner:
        create_notification(
            db,
            order.prep_partner.user_id,
            "Handover Verified & Package Picked Up",
            f"Handover OTP verified for {order.order_code}. Package is now with {dp.user.full_name}.",
            "handover_verified",
            order.id,
        )
    db.flush()
    return order


def verify_delivery_otp_and_complete(
    db: Session,
    order: Order,
    dp: DeliveryPartner,
    otp_input: str,
    cod_cash_collected: bool = False,
    cod_amount_collected: Optional[float] = None,
    cod_exception_note: Optional[str] = None,
) -> Order:
    if order.assigned_delivery_partner_id != dp.id:
        raise PermissionError("You are not assigned to this delivery.")
    if order.status not in {OrderStatus.ARRIVED_AT_CUSTOMER.value, OrderStatus.OUT_FOR_DELIVERY.value}:
        raise ValueError("Please mark 'Arrived at Customer Location' before verifying customer delivery OTP.")

    otp_rec = db.scalar(select(DeliveryOTPVerification).where(DeliveryOTPVerification.order_id == order.id))
    if not otp_rec:
        raise ValueError("Customer delivery OTP has not been generated yet. Mark 'Arrived at Customer Location' first.")
    if otp_rec.is_verified:
        raise ValueError("Delivery OTP already verified.")
    if otp_rec.attempts >= otp_rec.max_attempts:
        _log_otp_event(db, "delivery", order.id, "max_attempts_blocked", "Delivery OTP blocked at max attempts", dp.user_id)
        raise ValueError("Maximum OTP verification attempts exceeded. Regenerate OTP or contact Admin support.")

    now = _utcnow()
    exp = otp_rec.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < now:
        _log_otp_event(db, "delivery", order.id, "expired_blocked", "Delivery OTP rejected as expired", dp.user_id)
        raise ValueError("Customer delivery OTP has expired. Tap Regenerate Delivery OTP.")

    if not verify_secret(otp_input.strip(), otp_rec.otp_hash):
        otp_rec.attempts += 1
        _log_otp_event(db, "delivery", order.id, "verify_failed", f"Invalid delivery OTP (attempt {otp_rec.attempts}/{otp_rec.max_attempts})", dp.user_id)
        db.flush()
        remaining = max(0, otp_rec.max_attempts - otp_rec.attempts)
        raise ValueError(f"Invalid customer delivery OTP. {remaining} attempt(s) remaining.")

    # Enforce separate COD collection audit & exception handling
    if order.payment_method == "COD":
        cod_rec = db.scalar(select(CODCollection).where(CODCollection.order_id == order.id))
        if not cod_cash_collected:
            raise ValueError("Please confirm COD cash collection from the customer (or log a COD exception) before completing delivery.")
        collected_amt = float(cod_amount_collected) if cod_amount_collected is not None else order.total_amount
        if collected_amt < order.total_amount:
            if cod_rec:
                cod_rec.amount_collected = collected_amt
                cod_rec.collection_status = "partial" if collected_amt > 0 else "unpaid_exception"
                cod_rec.exception_note = cod_exception_note or "Partial/unpaid COD logged at verification"
                cod_rec.collected_at = now
            raise ValueError(
                f"Collected amount ₹{collected_amt:.2f} is less than due ₹{order.total_amount:.2f}. "
                "Log a COD exception for Ops Admin review."
            )
        order.cod_cash_collected = True
        order.payment_status = "cod_collected"
        payment = db.scalar(select(Payment).where(Payment.order_id == order.id))
        if payment:
            payment.status = "cod_collected"
        if cod_rec:
            cod_rec.amount_collected = collected_amt
            cod_rec.collection_status = "collected"
            cod_rec.collected_at = now
        else:
            db.add(
                CODCollection(
                    order_id=order.id,
                    delivery_partner_id=dp.id,
                    amount_due=order.total_amount,
                    amount_collected=collected_amt,
                    collection_status="collected",
                    collected_at=now,
                )
            )

    claim_do = db.execute(
        update(DeliveryOTPVerification)
        .where(DeliveryOTPVerification.id == otp_rec.id, DeliveryOTPVerification.is_verified.is_(False))
        .values(is_verified=True, verified_at=now)
    )
    if claim_do.rowcount == 0:
        raise ValueError("Delivery OTP already verified.")
    _log_otp_event(db, "delivery", order.id, "verify_success", "Customer Delivery OTP verified atomically", dp.user_id)

    transition_order(
        db,
        order,
        OrderStatus.CUSTOMER_OTP_VERIFIED,
        dp.user_id,
        "delivery_partner",
        "Customer delivery OTP verified",
    )

    order.delivery_substage = "delivered"
    if dp.tracking_active_order_id == order.id:
        dp.tracking_active_order_id = None

    transition_order(
        db,
        order,
        OrderStatus.DELIVERED,
        dp.user_id,
        "delivery_partner",
        "Order delivered and confirmed via Customer OTP; GPS tracking stopped",
    )

    # Update assignment & partner counters
    deliv_assign = db.scalar(
        select(DeliveryAssignment).where(
            DeliveryAssignment.order_id == order.id,
            DeliveryAssignment.delivery_partner_id == dp.id,
        )
    )
    if deliv_assign:
        deliv_assign.status = "delivered"
        deliv_assign.delivered_at = now

    if dp.active_deliveries_count > 0:
        dp.active_deliveries_count -= 1
    dp.total_deliveries += 1

    if order.prep_partner:
        if order.prep_partner.active_orders_count > 0:
            order.prep_partner.active_orders_count -= 1
        order.prep_partner.total_completed += 1

    prep_assign = db.scalar(
        select(PartnerAssignment).where(
            PartnerAssignment.order_id == order.id,
            PartnerAssignment.status == "accepted",
        )
    )
    if prep_assign:
        prep_assign.status = "completed"

    # Rule 6: Release partner earnings ONLY upon completion condition (delivered)
    locked_earnings = db.scalars(
        select(Earnings).where(
            Earnings.order_id == order.id,
            Earnings.status == "locked",
        )
    ).all()
    for earning in locked_earnings:
        earning.status = "released"
        earning.released_at = now
        create_notification(
            db,
            earning.user_id,
            "Earnings Released!",
            f"₹{earning.amount:.2f} released for completed order {order.order_code}.",
            "earnings_released",
            order.id,
        )

    create_notification(
        db,
        order.customer_id,
        "Order Delivered!",
        f"Your fresh-cut vegetables ({order.order_code}) have been delivered. Enjoy cooking!",
        "order_delivered",
        order.id,
    )
    db.flush()
    return order
