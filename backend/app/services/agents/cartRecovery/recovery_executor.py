"""Phase 3 & 5: Recovery Action Scheduler, Delivery Executor, Quiet Hours, Frequency Caps & Attribution."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ....config import get_settings
from ....models import (
    AbandonedCart,
    Order,
    RecoveryAction,
    RecoveryAttribution,
    RecoveryCampaign,
    ShoppingCartSession,
)
from ....ws_manager import create_notification
from .abandonment_detector import get_cart_recovery_settings
from .recovery_planner import (
    EST_DELIVERY_COST_INR,
    EST_GATEWAY_FEE_RATIO,
    EST_PACKAGING_INR,
    EST_PROCUREMENT_RATIO,
    check_customer_recovery_eligibility,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _in_quiet_hours(now_dt: datetime, quiet_start: int, quiet_end: int) -> bool:
    hour = now_dt.hour
    if quiet_start == quiet_end:
        return False
    if quiet_start < quiet_end:
        return quiet_start <= hour < quiet_end
    return hour >= quiet_start or hour < quiet_end


def schedule_recovery_actions(
    db: Session,
    ab: AbandonedCart,
    plan: Dict[str, Any],
    *,
    now_override: Optional[datetime] = None,
    schedule_immediate_step1: bool = False,
) -> List[RecoveryAction]:
    """
    Create Reminder #1 (default +1h) and optional Reminder #2 (+24h), strictly deduplicated
    by (abandoned_cart_id, reminder_step, channel).
    """
    cfg = get_cart_recovery_settings(db)
    now = now_override or _utcnow()
    eligibility = check_customer_recovery_eligibility(db, ab)
    campaign: RecoveryCampaign = plan["campaign"]

    first_at = now if schedule_immediate_step1 else now + timedelta(minutes=int(cfg["cart_first_reminder_minutes"]))
    second_at = first_at + timedelta(hours=int(cfg["cart_second_reminder_hours"]))

    created: List[RecoveryAction] = []
    # Schedule up to 2 reminders (Step 1: +1h, Step 2: +24h non-discount reminder)
    for step, sched_time in [(1, first_at), (2, second_at)]:
        existing = db.scalar(
            select(RecoveryAction).where(
                RecoveryAction.abandoned_cart_id == ab.id,
                RecoveryAction.reminder_step == step,
                RecoveryAction.channel == "in_app",
            )
        )
        if existing:
            continue

        exec_status = "scheduled"
        if not eligibility["eligible"]:
            exec_status = eligibility["suppression_reason"] or "suppressed_frequency_cap"
        elif step == 2 and plan["action_type"] == "payment_assistance":
            # Avoid repetitive payment failure reminders after 24h unless re-approved
            continue

        act = RecoveryAction(
            abandoned_cart_id=ab.id,
            campaign_id=campaign.id,
            customer_id=ab.customer_id,
            action_type=plan["action_type"],
            channel="in_app",
            reminder_step=step,
            subject=plan["subject"],
            message_body=plan["message_body"],
            coupon_code=plan["coupon_code"] if step == 1 else None,
            discount_amount_inr=plan["discount_amount_inr"] if step == 1 else 0.0,
            suggested_alternative_veg_id=plan["suggested_alternative_veg_id"],
            approval_status=plan["approval_status"],
            execution_status=exec_status,
            delivery_provider_status="holdout_suppressed" if exec_status == "suppressed_holdout" else "in_app_queued",
            scheduled_at=sched_time,
        )
        db.add(act)
        db.flush()
        created.append(act)

    if ab.lifecycle_status == "ABANDONED" and any(a.execution_status == "scheduled" for a in created):
        ab.lifecycle_status = "RECOVERY_IN_PROGRESS"
        sess = db.get(ShoppingCartSession, ab.cart_session_id)
        if sess and sess.lifecycle_status == "ABANDONED":
            sess.lifecycle_status = "RECOVERY_IN_PROGRESS"

    db.flush()
    return created


def execute_due_recovery_actions(
    db: Session,
    *,
    now_override: Optional[datetime] = None,
    bypass_quiet_hours: bool = False,
) -> Dict[str, Any]:
    """
    Dispatch scheduled recovery actions whose scheduled_at <= now.
    Re-checks cart purchase state, cleared state, opt-out, global daily cap, quiet hours,
    approval state, and retry limits before sending.
    """
    cfg = get_cart_recovery_settings(db)
    if cfg["cart_recovery_agent_mode"] == "disabled":
        return {"delivered": 0, "cancelled": 0, "skipped_reason": "agent_disabled"}

    now = now_override or _utcnow()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    daily_sent = len(
        db.scalars(
            select(RecoveryAction.id).where(
                RecoveryAction.execution_status.in_(["delivered", "viewed", "clicked"]),
                RecoveryAction.executed_at >= today_start,
            )
        ).all()
    )
    max_daily = int(cfg["cart_max_daily_notifications"])

    due_actions = db.scalars(
        select(RecoveryAction)
        .where(
            RecoveryAction.execution_status == "scheduled",
            RecoveryAction.scheduled_at <= now,
        )
        .order_by(RecoveryAction.scheduled_at.asc())
    ).all()

    delivered = 0
    cancelled = 0
    deferred = 0

    for act in due_actions:
        ab = db.get(AbandonedCart, act.abandoned_cart_id)
        if not ab:
            act.execution_status = "cancelled_cleared"
            cancelled += 1
            continue

        sess = db.get(ShoppingCartSession, ab.cart_session_id)

        # Cancel immediately if purchased, cleared, or invalid
        if ab.lifecycle_status == "RECOVERED" or (sess and sess.created_order_id is not None):
            act.execution_status = "cancelled_purchased"
            cancelled += 1
            continue
        if not sess or sess.cleared_at is not None or sess.items_count <= 0 or ab.lifecycle_status in {"DISMISSED", "EXPIRED"}:
            act.execution_status = "cancelled_cleared"
            cancelled += 1
            continue

        eligibility = check_customer_recovery_eligibility(db, ab)
        if not eligibility["eligible"]:
            act.execution_status = eligibility["suppression_reason"] or "suppressed_frequency_cap"
            cancelled += 1
            continue

        # Enforce approval gate if coupon/action awaits Admin approval
        if act.approval_status == "pending":
            deferred += 1
            continue
        if act.approval_status == "rejected":
            act.execution_status = "cancelled_cleared"
            cancelled += 1
            continue

        # Check quiet hours & daily frequency ceiling
        if not bypass_quiet_hours and _in_quiet_hours(now, int(cfg["cart_quiet_hours_start"]), int(cfg["cart_quiet_hours_end"])):
            deferred += 1
            continue
        if daily_sent >= max_daily:
            act.execution_status = "suppressed_frequency_cap"
            cancelled += 1
            continue

        # Channel dispatch honesty: in_app is real & active; external SMS/email only if configured
        channel_used = act.channel
        provider_status = "in_app_delivered"
        if channel_used == "sms" and not get_settings().is_sms_configured:
            channel_used = "in_app"
            provider_status = "sms_unconfigured_fallback_in_app"

        try:
            if act.customer_id:
                create_notification(
                    db,
                    act.customer_id,
                    act.subject or "VegMitra Cart Reminder",
                    act.message_body,
                    notification_type=f"cart_recovery_{act.action_type}",
                    related_order_id=None,
                )
            act.channel = channel_used
            act.execution_status = "delivered"
            act.delivery_provider_status = provider_status
            act.executed_at = now
            delivered += 1
            daily_sent += 1
        except Exception as exc:
            act.retry_count += 1
            act.error_detail = str(exc)[:240]
            if act.retry_count >= 3:
                act.execution_status = "failed"

    db.flush()
    return {"delivered": delivered, "cancelled": cancelled, "deferred": deferred}


def attribute_order_recovery_if_applicable(
    db: Session,
    order: Order,
    cart_session: Optional[ShoppingCartSession],
) -> Optional[RecoveryAttribution]:
    """
    Documented attribution logic:
    - Idempotent per order_id (unique constraint prevents duplicate attribution across campaigns).
    - Checks whether order occurred within attribution window after a detected AbandonedCart.
    - Distinguishes treatment reminder/coupon attribution vs holdout_control conversion vs organic_recovery.
    """
    if not cart_session:
        return None
    existing = db.scalar(select(RecoveryAttribution).where(RecoveryAttribution.order_id == order.id))
    if existing:
        return existing

    ab = db.scalar(select(AbandonedCart).where(AbandonedCart.cart_session_id == cart_session.id))
    if not ab:
        return None

    cfg = get_cart_recovery_settings(db)
    window_cutoff = _utcnow() - timedelta(hours=int(cfg["cart_attribution_window_hours"]))
    ab_detected = _aware(ab.detected_at) or _utcnow()

    if ab_detected < window_cutoff:
        return None

    latest_delivered = db.scalar(
        select(RecoveryAction)
        .where(
            RecoveryAction.abandoned_cart_id == ab.id,
            RecoveryAction.execution_status.in_(["delivered", "viewed", "clicked"]),
        )
        .order_by(RecoveryAction.executed_at.desc())
    )

    attr_type = "organic_recovery"
    campaign_id = None
    action_id = None
    discount_cost = float(getattr(order, "discount_amount", 0.0) or 0.0)

    if ab.holdout_group == "holdout":
        attr_type = "holdout_control"
    elif latest_delivered:
        action_id = latest_delivered.id
        campaign_id = latest_delivered.campaign_id
        if latest_delivered.coupon_code and discount_cost > 0:
            attr_type = "coupon_assisted"
        else:
            attr_type = "reminder_assisted"

    val = float(order.total_amount)
    net = max(0.0, val - discount_cost)
    est_margin = round(
        net - (val * EST_PROCUREMENT_RATIO) - (order.prep_fee_total * 0.78 + EST_PACKAGING_INR) - EST_DELIVERY_COST_INR - (net * EST_GATEWAY_FEE_RATIO),
        2,
    )

    attr = RecoveryAttribution(
        cart_session_id=cart_session.id,
        abandoned_cart_id=ab.id,
        campaign_id=campaign_id,
        recovery_action_id=action_id,
        order_id=order.id,
        attribution_type=attr_type,
        order_value_inr=round(val, 2),
        discount_cost_inr=round(discount_cost, 2),
        contribution_margin_inr=est_margin,
    )
    db.add(attr)

    ab.lifecycle_status = "RECOVERED"
    ab.recovered_order_id = order.id
    ab.recovered_at = _utcnow()
    ab.recovered_revenue = round(val, 2)
    cart_session.lifecycle_status = "RECOVERED"
    cart_session.created_order_id = order.id

    # Mark campaign budget/spent
    if campaign_id:
        camp = db.get(RecoveryCampaign, campaign_id)
        if camp:
            camp.spent_inr = round(camp.spent_inr + discount_cost, 2)
            camp.status = "completed"

    db.flush()
    return attr
