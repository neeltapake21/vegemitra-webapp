from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..assignment_engine import (
    accept_prep_assignment,
    expire_stale_prep_assignments,
    generate_handover_otp,
    notify_delivery_partners_order_ready,
    reject_prep_assignment,
)
from ..config import BASE_DIR, get_settings
from ..database import get_db
from ..helpers import serialize_order_for_prep_partner
from ..models import (
    Earnings,
    Order,
    OrderItem,
    PackageRecord,
    PartnerAssignment,
    Payout,
    PreparationPartner,
    PreparationTask,
    QualityInspection,
    Review,
    StorageRecord,
    User,
)
from ..schemas import (
    PrepChecklistUpdateRequest,
    PrepIssueReportRequest,
    PrepSubstageUpdateRequest,
    QualityInspectionRequest,
    RejectAssignmentRequest,
    StorageRecordRequest,
)
from ..security import require_roles
from ..services.ai.agent_orchestrator import dispatch_agent_event
from ..services.ai.gemini_client import gemini_client
from ..state_machine import InvalidOrderTransition, OrderStatus, transition_order
from ..ws_manager import create_notification

router = APIRouter(prefix="/api/prep-partner", tags=["Preparation Partner"])

UPLOAD_DIR = BASE_DIR / "uploads" / "packaging"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def _get_partner(user: User, db: Session) -> PreparationPartner:
    partner = db.scalar(select(PreparationPartner).where(PreparationPartner.user_id == user.id))
    if not partner:
        raise HTTPException(status_code=404, detail="Preparation partner profile not found.")
    return partner


@router.get("/dashboard")
def get_prep_dashboard(
    user: User = Depends(require_roles("prep_partner")),
    db: Session = Depends(get_db),
):
    expire_stale_prep_assignments(db)
    db.commit()

    partner = _get_partner(user, db)
    now = datetime.now(timezone.utc)
    week_ago = now - timedelta(days=7)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    # Incoming offered assignments
    offered_rows = db.scalars(
        select(PartnerAssignment)
        .options(joinedload(PartnerAssignment.order).joinedload(Order.items))
        .where(
            PartnerAssignment.partner_id == partner.id,
            PartnerAssignment.status == "offered",
        )
        .order_by(PartnerAssignment.offered_at.desc())
    ).unique().all()

    incoming_requests = []
    for pa in offered_rows:
        order_data = serialize_order_for_prep_partner(pa.order, db)
        incoming_requests.append(
            {
                "assignment_id": pa.id,
                "distance_km": pa.distance_km,
                "prep_earnings": pa.prep_earnings,
                "offered_at": pa.offered_at.isoformat(),
                "expires_at": pa.expires_at.isoformat(),
                "order": order_data,
            }
        )

    # Active orders assigned to this partner
    active_orders = db.scalars(
        select(Order)
        .options(joinedload(Order.items))
        .where(
            Order.assigned_prep_partner_id == partner.id,
            Order.status.in_(
                [
                    OrderStatus.PARTNER_ACCEPTED.value,
                    OrderStatus.PREPARATION_STARTED.value,
                    OrderStatus.QUALITY_CHECK_COMPLETED.value,
                    OrderStatus.PACKAGING_COMPLETED.value,
                    OrderStatus.READY_FOR_STORAGE.value,
                    OrderStatus.STORED.value,
                    OrderStatus.READY_FOR_PICKUP.value,
                    OrderStatus.DELIVERY_ASSIGNED.value,
                    OrderStatus.GOING_TO_PICKUP.value,
                    OrderStatus.ARRIVED_AT_PICKUP.value,
                    OrderStatus.HANDOVER_OTP_VERIFIED.value,
                ]
            ),
        )
        .order_by(Order.created_at.desc())
    ).unique().all()

    # Completed / history orders
    history_orders = db.scalars(
        select(Order)
        .options(joinedload(Order.items))
        .where(
            Order.assigned_prep_partner_id == partner.id,
            Order.status.in_(
                [
                    OrderStatus.PICKED_UP.value,
                    OrderStatus.OUT_FOR_DELIVERY.value,
                    OrderStatus.ARRIVED_AT_CUSTOMER.value,
                    OrderStatus.CUSTOMER_OTP_VERIFIED.value,
                    OrderStatus.OTP_VERIFIED.value,
                    OrderStatus.DELIVERED.value,
                    OrderStatus.QUALITY_ISSUE.value,
                    OrderStatus.STORAGE_ISSUE.value,
                ]
            ),
        )
        .order_by(Order.updated_at.desc())
        .limit(30)
    ).unique().all()

    # Earnings scoped strictly to this partner's user_id
    earnings_rows = db.scalars(
        select(Earnings).where(Earnings.user_id == user.id, Earnings.role == "prep_partner")
    ).all()
    payouts_rows = db.scalars(
        select(Payout).where(Payout.user_id == user.id, Payout.role == "prep_partner").order_by(Payout.requested_at.desc())
    ).all()

    def _to_utc(dt: datetime) -> datetime:
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)

    released_earnings = [e for e in earnings_rows if e.status == "released"]
    locked_total = round(sum(e.amount for e in earnings_rows if e.status == "locked"), 2)
    total_earned = round(sum(e.amount for e in released_earnings), 2)
    daily_earned = round(
        sum(e.amount for e in released_earnings if e.released_at and _to_utc(e.released_at) >= today_start), 2
    )
    weekly_earned = round(
        sum(e.amount for e in released_earnings if e.released_at and _to_utc(e.released_at) >= week_ago), 2
    )
    monthly_earned = round(
        sum(e.amount for e in released_earnings if e.released_at and _to_utc(e.released_at) >= month_start), 2
    )
    completed_payouts = round(sum(p.amount for p in payouts_rows if p.status == "completed"), 2)
    pending_payouts = round(sum(p.amount for p in payouts_rows if p.status == "pending"), 2)
    withdrawable_balance = round(max(0.0, total_earned - completed_payouts - pending_payouts), 2)

    reviews = db.scalars(
        select(Review)
        .where(Review.prep_partner_id == partner.id)
        .order_by(Review.created_at.desc())
        .limit(10)
    ).all()

    earning_by_order = {e.order_id: {"amount": e.amount, "status": e.status} for e in earnings_rows}

    return {
        "profile": {
            "id": partner.id,
            "full_name": user.full_name,
            "store_name": partner.store_name,
            "fssai_reg_no": partner.fssai_reg_no,
            "cold_storage_verified": partner.cold_storage_verified,
            "mobile": user.mobile,
            "locality": partner.locality,
            "pincode": partner.pincode,
            "verification_status": partner.verification_status,
            "hygiene_training_status": partner.hygiene_training_status,
            "payout_method": partner.payout_method,
            "payout_destination_masked": partner.payout_upi_or_bank_masked,
            "is_online": partner.is_online,
            "preferred_working_hours": partner.preferred_working_hours,
            "rating_avg": partner.rating_avg,
            "rating_count": partner.rating_count,
            "total_completed": partner.total_completed,
            "active_orders_count": partner.active_orders_count,
            "max_active_orders": partner.max_active_orders,
        },
        "incoming_requests": incoming_requests,
        "active_orders": [
            {
                **serialize_order_for_prep_partner(o, db),
                "earning": earning_by_order.get(o.id),
            }
            for o in active_orders
        ],
        "history_orders": [
            {
                **serialize_order_for_prep_partner(o, db),
                "earning": earning_by_order.get(o.id),
            }
            for o in history_orders
        ],
        "earnings": {
            "daily": daily_earned,
            "weekly": weekly_earned,
            "monthly": monthly_earned,
            "total_released": total_earned,
            "locked_in_progress": locked_total,
            "withdrawable_balance": withdrawable_balance,
            "pending_payouts": pending_payouts,
            "completed_payouts": completed_payouts,
            "payouts": [
                {
                    "id": p.id,
                    "amount": p.amount,
                    "reference": p.payout_reference,
                    "destination_masked": p.destination_masked,
                    "status": p.status,
                    "requested_at": p.requested_at.isoformat(),
                }
                for p in payouts_rows
            ],
        },
        "reviews": [
            {"id": r.id, "rating": r.prep_rating, "comment": r.comment, "created_at": r.created_at.isoformat()}
            for r in reviews
        ],
    }


@router.post("/availability")
def toggle_availability(
    is_online: bool,
    user: User = Depends(require_roles("prep_partner")),
    db: Session = Depends(get_db),
):
    partner = _get_partner(user, db)
    if is_online and partner.verification_status != "approved":
        raise HTTPException(
            status_code=403,
            detail="Your seller account must be approved by VegMitra Cloud Admin before going online.",
        )
    partner.is_online = is_online
    db.commit()
    return {"is_online": partner.is_online}


@router.post("/assignments/{assignment_id}/accept")
def accept_assignment(
    assignment_id: int,
    user: User = Depends(require_roles("prep_partner")),
    db: Session = Depends(get_db),
):
    partner = _get_partner(user, db)
    try:
        order = accept_prep_assignment(db, assignment_id, partner)
        dispatch_agent_event(db, "prep_accepted", {"order_id": order.id}, actor_user_id=user.id)
        db.commit()
        return {"message": "Order accepted!", "order": serialize_order_for_prep_partner(order, db)}
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/assignments/{assignment_id}/reject")
def reject_assignment(
    assignment_id: int,
    payload: RejectAssignmentRequest,
    user: User = Depends(require_roles("prep_partner")),
    db: Session = Depends(get_db),
):
    partner = _get_partner(user, db)
    try:
        next_assign = reject_prep_assignment(db, assignment_id, partner, payload.reason)
        db.commit()
        return {
            "message": "Request declined and reassigned.",
            "reassigned": next_assign is not None,
        }
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/orders/{order_id}/checklist")
def update_item_checklist(
    order_id: int,
    payload: PrepChecklistUpdateRequest,
    user: User = Depends(require_roles("prep_partner")),
    db: Session = Depends(get_db),
):
    partner = _get_partner(user, db)
    order = db.get(Order, order_id)
    if not order or order.assigned_prep_partner_id != partner.id:
        raise HTTPException(status_code=404, detail="Order not found for your account.")

    item = db.get(OrderItem, payload.item_id)
    if not item or item.order_id != order.id:
        raise HTTPException(status_code=404, detail="Order item not found.")

    item.is_prepped_checked = payload.is_prepped_checked
    db.commit()
    db.refresh(order)
    return {"order": serialize_order_for_prep_partner(order, db)}


@router.post("/orders/{order_id}/packaging-photo")
async def upload_packaging_photo(
    order_id: int,
    file: UploadFile = File(...),
    user: User = Depends(require_roles("prep_partner")),
    db: Session = Depends(get_db),
):
    partner = _get_partner(user, db)
    order = db.get(Order, order_id)
    if not order or order.assigned_prep_partner_id != partner.id:
        raise HTTPException(status_code=404, detail="Order not found.")

    suffix = Path(file.filename or "photo.jpg").suffix.lower()
    if suffix not in {".jpg", ".jpeg", ".png", ".webp"}:
        raise HTTPException(status_code=400, detail="Only JPG, PNG, or WEBP photos are supported.")

    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image size must be under 5 MB.")

    filename = f"order_{order.id}_{uuid.uuid4().hex[:8]}{suffix}"
    dest = UPLOAD_DIR / filename
    dest.write_bytes(content)

    order.packaging_photo_url = f"/uploads/packaging/{filename}"
    db.commit()
    return {"packaging_photo_url": order.packaging_photo_url}


@router.post("/orders/{order_id}/substage")
def update_prep_substage(
    order_id: int,
    payload: PrepSubstageUpdateRequest,
    user: User = Depends(require_roles("prep_partner")),
    db: Session = Depends(get_db),
):
    partner = _get_partner(user, db)
    order = db.get(Order, order_id)
    if not order or order.assigned_prep_partner_id != partner.id:
        raise HTTPException(status_code=404, detail="Order not found.")

    substage = payload.substage
    valid_substages = {
        "inspection",
        "prep_started",
        "washing",
        "cutting_sorting",
        "packaging_completed",
        "ready_for_storage",
        "ready_for_pickup",
    }
    if substage not in valid_substages:
        raise HTTPException(status_code=400, detail="Invalid preparation substage.")

    task = db.scalar(select(PreparationTask).where(PreparationTask.order_id == order.id))
    if not task:
        task = PreparationTask(order_id=order.id, prep_partner_id=partner.id, workflow_step="accepted")
        db.add(task)
        db.flush()

    if payload.hygiene_confirmed is not None:
        order.hygiene_confirmed = payload.hygiene_confirmed
    if payload.packaging_photo_url is not None:
        order.packaging_photo_url = payload.packaging_photo_url
    if payload.ingredient_verified is not None:
        task.ingredient_verified = payload.ingredient_verified
    if payload.potable_wash_confirmed is not None:
        task.potable_wash_confirmed = payload.potable_wash_confirmed
    if payload.cutting_weighted_confirmed is not None:
        task.cutting_weighted_confirmed = payload.cutting_weighted_confirmed

    now = datetime.now(timezone.utc)
    if substage in {"inspection", "prep_started", "washing", "cutting_sorting"}:
        if order.status == OrderStatus.PARTNER_ACCEPTED.value:
            transition_order(
                db,
                order,
                OrderStatus.PREPARATION_STARTED,
                user.id,
                "prep_partner",
                f"Preparation step: {substage.replace('_', ' ').title()}",
            )
            task.started_at = now
        if substage == "inspection":
            task.ingredient_verified = True
        elif substage == "washing":
            task.potable_wash_confirmed = True
        elif substage == "cutting_sorting":
            task.cutting_weighted_confirmed = True
        task.workflow_step = substage
        order.prep_substage = substage
    elif substage == "packaging_completed":
        if not order.hygiene_confirmed:
            raise HTTPException(
                status_code=400,
                detail="Please confirm food hygiene & clean packaging checklist before marking Packaging Completed.",
            )
        if not order.batch_code:
            order.batch_code = f"VM-B-{order.id:03d}-{partner.id:02d}"
        order.prep_completed_at = now
        if order.status == OrderStatus.PARTNER_ACCEPTED.value:
            transition_order(db, order, OrderStatus.PREPARATION_STARTED, user.id, "prep_partner", "Preparation started")
        if order.status in {OrderStatus.PREPARATION_STARTED.value, OrderStatus.QUALITY_CHECK_COMPLETED.value}:
            transition_order(
                db,
                order,
                OrderStatus.PACKAGING_COMPLETED,
                user.id,
                "prep_partner",
                "Vegetables sealed in food-grade hygienic packs with batch label",
            )
        pkg = db.scalar(select(PackageRecord).where(PackageRecord.order_id == order.id))
        label_summary = ", ".join(
            f"{i.vegetable_name_snapshot} ({i.quantity_label}, {i.cut_preference})" for i in order.items
        )
        if not pkg:
            pkg = PackageRecord(
                order_id=order.id,
                prep_partner_id=partner.id,
                package_code=order.batch_code,
                packet_count=sum(i.packets for i in order.items),
                label_summary=label_summary,
                packaging_photo_url=order.packaging_photo_url,
            )
            db.add(pkg)
        else:
            pkg.packaging_photo_url = order.packaging_photo_url or pkg.packaging_photo_url
        task.workflow_step = "packaging"
        order.prep_substage = "packaging_completed"
        create_notification(
            db,
            order.customer_id,
            "Packaging Completed",
            f"Your vegetables for {order.order_code} are sealed and batch-labelled ({order.batch_code}).",
            "packaging_completed",
            order.id,
        )
    elif substage == "ready_for_storage":
        if order.status == OrderStatus.PARTNER_ACCEPTED.value:
            transition_order(db, order, OrderStatus.PREPARATION_STARTED, user.id, "prep_partner", "Preparation started")
        if order.status in {OrderStatus.PREPARATION_STARTED.value, OrderStatus.QUALITY_CHECK_COMPLETED.value}:
            transition_order(db, order, OrderStatus.PACKAGING_COMPLETED, user.id, "prep_partner", "Packaging completed")
        if order.status == OrderStatus.PACKAGING_COMPLETED.value:
            transition_order(
                db,
                order,
                OrderStatus.READY_FOR_STORAGE,
                user.id,
                "prep_partner",
                "Package ready for refrigerated cold storage",
            )
        task.workflow_step = "ready_for_storage"
        order.prep_substage = "ready_for_storage"
    elif substage == "ready_for_pickup":
        if not order.hygiene_confirmed:
            raise HTTPException(
                status_code=400,
                detail="Hygiene & packaging confirmation is required before marking Ready for Pickup.",
            )
        qi = db.scalar(select(QualityInspection).where(QualityInspection.order_id == order.id))
        if not qi or not qi.passed:
            raise HTTPException(
                status_code=400,
                detail="Complete the 7-point Quality Verification checklist before marking Ready for Pickup.",
            )
        storage = db.scalar(select(StorageRecord).where(StorageRecord.order_id == order.id))
        if not storage or not storage.is_refrigerated_confirmed:
            raise HTTPException(
                status_code=400,
                detail="Record Refrigerated Storage unit & temperature reading before marking Ready for Pickup.",
            )
        if storage.temperature_alert:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot mark Ready for Pickup while a storage temperature alert is active ({storage.alert_reason}).",
            )

        if not order.batch_code:
            order.batch_code = f"VM-B-{order.id:03d}-{partner.id:02d}"
        if not order.prep_completed_at:
            order.prep_completed_at = now
        task.completed_at = now
        task.workflow_step = "ready_for_pickup"

        transition_order(
            db,
            order,
            OrderStatus.READY_FOR_PICKUP,
            user.id,
            "prep_partner",
            f"Order stored in {storage.storage_unit_id} ({storage.temperature_c}°C) and marked Ready for Pickup",
        )
        order.prep_substage = "ready_for_pickup"
        generate_handover_otp(db, order)
        notify_delivery_partners_order_ready(db, order)
        create_notification(
            db,
            order.customer_id,
            "Stored & Ready for Pickup!",
            f"Your fresh-cut order {order.order_code} passed quality & cold-storage checks and is awaiting rider pickup.",
            "ready_for_pickup",
            order.id,
        )
        dispatch_agent_event(db, "ready_for_pickup", {"order_id": order.id}, actor_user_id=user.id)

    db.commit()
    db.refresh(order)
    return {"order": serialize_order_for_prep_partner(order, db)}


@router.post("/orders/{order_id}/quality-check")
def submit_quality_inspection(
    order_id: int,
    payload: QualityInspectionRequest,
    user: User = Depends(require_roles("prep_partner")),
    db: Session = Depends(get_db),
):
    partner = _get_partner(user, db)
    order = db.get(Order, order_id)
    if not order or order.assigned_prep_partner_id != partner.id:
        raise HTTPException(status_code=404, detail="Order not found.")

    all_passed = all(
        [
            payload.correct_vegetable,
            payload.correct_quantity,
            payload.correct_cutting_preference,
            payload.clean_preparation,
            payload.properly_sealed_packaging,
            payload.no_visible_contamination,
            payload.correct_order_label,
        ]
    )
    if not all_passed:
        raise HTTPException(
            status_code=400,
            detail="All 7 quality verification checks must pass before completing Quality Verification.",
        )

    qi = db.scalar(select(QualityInspection).where(QualityInspection.order_id == order.id))
    now = datetime.now(timezone.utc)
    if not qi:
        qi = QualityInspection(
            order_id=order.id,
            prep_partner_id=partner.id,
            correct_vegetable=payload.correct_vegetable,
            correct_quantity=payload.correct_quantity,
            correct_cutting_preference=payload.correct_cutting_preference,
            clean_preparation=payload.clean_preparation,
            properly_sealed_packaging=payload.properly_sealed_packaging,
            no_visible_contamination=payload.no_visible_contamination,
            correct_order_label=payload.correct_order_label,
            passed=True,
            inspector_notes=payload.inspector_notes,
            inspected_at=now,
        )
        db.add(qi)
    else:
        qi.correct_vegetable = payload.correct_vegetable
        qi.correct_quantity = payload.correct_quantity
        qi.correct_cutting_preference = payload.correct_cutting_preference
        qi.clean_preparation = payload.clean_preparation
        qi.properly_sealed_packaging = payload.properly_sealed_packaging
        qi.no_visible_contamination = payload.no_visible_contamination
        qi.correct_order_label = payload.correct_order_label
        qi.passed = True
        qi.inspector_notes = payload.inspector_notes
        qi.inspected_at = now

    if order.status == OrderStatus.PARTNER_ACCEPTED.value:
        transition_order(db, order, OrderStatus.PREPARATION_STARTED, user.id, "prep_partner", "Preparation started")
    if order.status == OrderStatus.PREPARATION_STARTED.value:
        transition_order(
            db,
            order,
            OrderStatus.QUALITY_CHECK_COMPLETED,
            user.id,
            "prep_partner",
            "7-point quality verification passed",
        )

    task = db.scalar(select(PreparationTask).where(PreparationTask.order_id == order.id))
    if task:
        task.workflow_step = "quality_check"
    order.prep_substage = "quality_check_completed"
    db.commit()
    db.refresh(order)
    return {"order": serialize_order_for_prep_partner(order, db)}


@router.post("/orders/{order_id}/storage")
def record_refrigerated_storage(
    order_id: int,
    payload: StorageRecordRequest,
    user: User = Depends(require_roles("prep_partner")),
    db: Session = Depends(get_db),
):
    partner = _get_partner(user, db)
    order = db.get(Order, order_id)
    if not order or order.assigned_prep_partner_id != partner.id:
        raise HTTPException(status_code=404, detail="Order not found.")

    settings = get_settings()
    min_c = settings.STORAGE_TEMP_MIN_C
    max_c = settings.STORAGE_TEMP_MAX_C
    temp = payload.temperature_c

    if not payload.confirm_refrigerated:
        raise HTTPException(status_code=400, detail="Operational refrigeration confirmation is required.")

    temp_alert = False
    alert_reason = None
    if temp is None:
        temp_alert = True
        alert_reason = f"Missing temperature reading (must be {min_c}°C - {max_c}°C)."
    elif temp < min_c or temp > max_c:
        temp_alert = True
        alert_reason = f"Temperature {temp}°C is outside safe refrigerated range ({min_c}°C - {max_c}°C)."

    now = datetime.now(timezone.utc)
    storage = db.scalar(select(StorageRecord).where(StorageRecord.order_id == order.id))
    if not storage:
        storage = StorageRecord(
            order_id=order.id,
            prep_partner_id=partner.id,
            storage_unit_id=payload.storage_unit_id.strip(),
            temperature_c=temp,
            target_min_c=min_c,
            target_max_c=max_c,
            max_storage_minutes=settings.MAX_STORAGE_DURATION_MINUTES,
            is_refrigerated_confirmed=not temp_alert,
            temperature_alert=temp_alert,
            alert_reason=alert_reason,
            stored_at=now if not temp_alert else None,
        )
        db.add(storage)
    else:
        storage.storage_unit_id = payload.storage_unit_id.strip()
        storage.temperature_c = temp
        storage.is_refrigerated_confirmed = not temp_alert
        storage.temperature_alert = temp_alert
        storage.alert_reason = alert_reason
        if not temp_alert:
            storage.stored_at = now

    if temp_alert:
        if order.status in {OrderStatus.PACKAGING_COMPLETED.value, OrderStatus.READY_FOR_STORAGE.value, OrderStatus.STORED.value}:
            transition_order(
                db,
                order,
                OrderStatus.STORAGE_ISSUE,
                user.id,
                "prep_partner",
                alert_reason,
            )
        db.commit()
        raise HTTPException(status_code=400, detail=alert_reason)

    if order.status == OrderStatus.PARTNER_ACCEPTED.value:
        transition_order(db, order, OrderStatus.PREPARATION_STARTED, user.id, "prep_partner", "Preparation started")
    if order.status in {OrderStatus.PREPARATION_STARTED.value, OrderStatus.QUALITY_CHECK_COMPLETED.value}:
        transition_order(db, order, OrderStatus.PACKAGING_COMPLETED, user.id, "prep_partner", "Packaging completed")
    if order.status in {OrderStatus.PACKAGING_COMPLETED.value, OrderStatus.STORAGE_ISSUE.value}:
        transition_order(db, order, OrderStatus.READY_FOR_STORAGE, user.id, "prep_partner", "Moved to cold storage zone")
    transition_order(
        db,
        order,
        OrderStatus.STORED,
        user.id,
        "prep_partner",
        f"Stored in {storage.storage_unit_id} at {temp}°C",
    )

    task = db.scalar(select(PreparationTask).where(PreparationTask.order_id == order.id))
    if task:
        task.workflow_step = "stored"
    order.prep_substage = "stored"
    db.commit()
    db.refresh(order)
    return {"order": serialize_order_for_prep_partner(order, db)}


@router.post("/orders/{order_id}/handover-otp/regenerate")
def regenerate_prep_handover_otp(
    order_id: int,
    user: User = Depends(require_roles("prep_partner")),
    db: Session = Depends(get_db),
):
    partner = _get_partner(user, db)
    order = db.get(Order, order_id)
    if not order or order.assigned_prep_partner_id != partner.id:
        raise HTTPException(status_code=404, detail="Order not found.")
    if order.status not in {
        OrderStatus.READY_FOR_PICKUP.value,
        OrderStatus.DELIVERY_ASSIGNED.value,
        OrderStatus.GOING_TO_PICKUP.value,
        OrderStatus.ARRIVED_AT_PICKUP.value,
    }:
        raise HTTPException(status_code=400, detail="Handover OTP can only be regenerated before pickup completion.")
    try:
        generate_handover_otp(db, order, is_regenerate=True)
    except ValueError as exc:
        db.commit()
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    db.commit()
    db.refresh(order)
    return {"message": "New 6-digit Handover OTP generated.", "order": serialize_order_for_prep_partner(order, db)}


@router.post("/orders/{order_id}/report-issue")
def report_ingredient_issue(
    order_id: int,
    payload: PrepIssueReportRequest,
    user: User = Depends(require_roles("prep_partner")),
    db: Session = Depends(get_db),
):
    partner = _get_partner(user, db)
    order = db.get(Order, order_id)
    if not order or order.assigned_prep_partner_id != partner.id:
        raise HTTPException(status_code=404, detail="Order not found.")

    issue_note = (payload.issue_note or "").strip()
    if not issue_note:
        raise HTTPException(status_code=400, detail="Please enter a brief description of the unavailable item or issue.")

    item_label = None
    if payload.item_id:
        item = db.get(OrderItem, payload.item_id)
        if not item or item.order_id != order.id:
            raise HTTPException(status_code=404, detail="Order item not found.")
        item.issue_reported = issue_note
        item_label = item.vegetable_name_snapshot

    formatted_note = f"{item_label}: {issue_note}" if item_label else issue_note
    order.ingredient_issue_note = formatted_note
    if order.status != OrderStatus.QUALITY_ISSUE:
        try:
            transition_order(
                db,
                order,
                OrderStatus.QUALITY_ISSUE,
                user.id,
                "prep_partner",
                f"Partner reported ingredient/quality issue: {formatted_note}",
            )
        except InvalidOrderTransition as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    create_notification(
        db,
        order.customer_id,
        "Order Quality Check Notice",
        f"Our preparation partner flagged an ingredient availability note on {order.order_code}: {formatted_note}",
        "quality_issue",
        order.id,
    )
    db.commit()
    db.refresh(order)
    return {"order": serialize_order_for_prep_partner(order, db)}


@router.post("/orders/{order_id}/ai-quality-assist")
def ai_visual_quality_assist(
    order_id: int,
    user: User = Depends(require_roles("prep_partner")),
    db: Session = Depends(get_db),
):
    """Optional advisory visual inspection on uploaded package photo; never replaces human certification."""
    partner = _get_partner(user, db)
    order = db.get(Order, order_id)
    if not order or order.assigned_prep_partner_id != partner.id:
        raise HTTPException(status_code=404, detail="Order not found.")
    if not order.packaging_photo_url:
        raise HTTPException(status_code=400, detail="Upload a package photo first before running advisory AI inspection.")

    rel_name = Path(order.packaging_photo_url).name
    img_path = UPLOAD_DIR / rel_name
    if not img_path.exists():
        return {
            "used_gemini": False,
            "advisory_note": "Package photo reference recorded; image bytes unavailable for pixel analysis. Complete mandatory 7-point human checklist.",
            "disclaimer": "AI observation is strictly advisory and never certifies food safety.",
        }

    ext = img_path.suffix.lower()
    mime = "image/png" if ext == ".png" else ("image/webp" if ext == ".webp" else "image/jpeg")
    res = gemini_client.analyze_packaging_image(img_path.read_bytes(), mime, order.order_code)
    dispatch_agent_event(db, "prep_step_updated", {"order_id": order.id}, actor_user_id=user.id)
    db.commit()
    return res


@router.post("/payouts/request")
def request_prep_payout(
    user: User = Depends(require_roles("prep_partner")),
    db: Session = Depends(get_db),
):
    partner = _get_partner(user, db)
    released = sum(
        e.amount
        for e in db.scalars(
            select(Earnings).where(Earnings.user_id == user.id, Earnings.role == "prep_partner", Earnings.status == "released")
        ).all()
    )
    existing_payouts = sum(
        p.amount
        for p in db.scalars(
            select(Payout).where(Payout.user_id == user.id, Payout.role == "prep_partner", Payout.status.in_(["pending", "completed"]))
        ).all()
    )
    available = round(released - existing_payouts, 2)
    if available < 50:
        raise HTTPException(status_code=400, detail="Minimum ₹50 released balance required to request payout.")

    payout = Payout(
        user_id=user.id,
        role="prep_partner",
        amount=available,
        payout_reference=f"PAY-PREP-{uuid.uuid4().hex[:8].upper()}",
        destination_masked=partner.payout_upi_or_bank_masked,
        status="pending",
    )
    db.add(payout)
    db.commit()
    return {"message": f"Payout request for ₹{available:.2f} submitted.", "payout_reference": payout.payout_reference}
