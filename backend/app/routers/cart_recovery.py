"""Customer Tracking, Feedback, Opt-Out & Admin Cart Recovery Intelligence Router."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (
    AbandonedCart,
    AIAgent,
    AIAgentExecutionLog,
    AIApprovalRequest,
    CartEvent,
    CartInvestigation,
    Order,
    PlatformSetting,
    RecoveryAction,
    RecoveryAttribution,
    RecoveryCampaign,
    RecoveryFeedback,
    ShoppingCartSession,
    User,
    Vegetable,
)
from ..security import get_optional_user, require_roles
from ..services.ai.gemini_client import gemini_client
from ..services.agents.cartRecovery.abandonment_detector import (
    ensure_default_cart_recovery_settings,
    get_cart_recovery_settings,
)
from ..services.agents.cartRecovery.cart_event_tracker import (
    cancel_pending_recovery_actions,
    merge_guest_session_into_customer,
    record_cart_event,
)
from ..services.agents.cartRecovery.cart_investigator import investigate_abandoned_cart
from ..services.agents.cartRecovery.cart_recovery_agent import run_cart_recovery_cycle
from ..services.agents.cartRecovery.recovery_analytics import compute_cart_recovery_analytics
from ..services.agents.cartRecovery.recovery_executor import (
    execute_due_recovery_actions,
    schedule_recovery_actions,
)
from ..services.agents.cartRecovery.recovery_planner import build_personalized_recovery_plan
from ..services.retention_service import get_or_create_notification_pref

router = APIRouter(tags=["Cart Abandonment & Recovery"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TrackCartEventRequest(BaseModel):
    event_id: Optional[str] = Field(default=None, max_length=64)
    event_type: str = Field(..., min_length=3, max_length=64)
    session_id: Optional[str] = Field(default=None, max_length=96)
    cart_session_id: Optional[int] = Field(default=None, gt=0)
    product_ids: List[int] = []
    quantities: List[float] = []
    prices: List[float] = []
    checkout_stage: Optional[str] = Field(default=None, max_length=64)
    device_category: Optional[str] = Field(default=None, max_length=32)
    source_page: Optional[str] = Field(default=None, max_length=160)
    campaign_attribution: Optional[str] = Field(default=None, max_length=120)
    event_data: Dict[str, Any] = {}
    cart_snapshot: Optional[List[Dict[str, Any]]] = None
    cart_value: Optional[float] = None


class MergeGuestSessionRequest(BaseModel):
    guest_session_id: str = Field(..., min_length=6, max_length=96)
    consent_confirmed: bool = True


class RecoveryFeedbackRequest(BaseModel):
    cart_session_id: Optional[int] = None
    abandoned_cart_id: Optional[int] = None
    session_id: Optional[str] = None
    selected_reason: str = Field(..., min_length=2, max_length=80)
    optional_comment: Optional[str] = Field(default=None, max_length=500)


class RecoveryActionInteractionRequest(BaseModel):
    recovery_action_id: int = Field(..., gt=0)
    interaction: str = Field(..., pattern="^(viewed|clicked|offer_viewed|offer_applied)$")


class ValidateCouponRequest(BaseModel):
    coupon_code: str = Field(..., min_length=3, max_length=32)
    cart_value: float = Field(..., ge=0.0)


class UnsubscribeRequest(BaseModel):
    session_id: Optional[str] = None
    reason: Optional[str] = None


class SweepTriggerRequest(BaseModel):
    schedule_immediate_step1: bool = False
    use_gemini: bool = True


class CampaignDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(approve|reject|pause|resume)$")
    note: Optional[str] = Field(default=None, max_length=400)


class CartRecoverySettingsUpdateRequest(BaseModel):
    cart_recovery_agent_mode: Optional[str] = Field(default=None, pattern="^(disabled|ai_assisted|semi_autonomous)$")
    cart_abandonment_minutes: Optional[int] = Field(default=None, ge=1, le=1440)
    cart_first_reminder_minutes: Optional[int] = Field(default=None, ge=1, le=1440)
    cart_second_reminder_hours: Optional[int] = Field(default=None, ge=1, le=168)
    cart_max_daily_notifications: Optional[int] = Field(default=None, ge=1, le=500)
    cart_max_discount_pct: Optional[float] = Field(default=None, ge=0.0, le=50.0)
    cart_auto_approve_discount_pct: Optional[float] = Field(default=None, ge=0.0, le=30.0)
    cart_min_order_for_discount_inr: Optional[float] = Field(default=None, ge=0.0, le=5000.0)
    cart_holdout_pct: Optional[float] = Field(default=None, ge=0.0, le=50.0)


# =========================================================================
# CUSTOMER / GUEST TELEMETRY & RECOVERY INTERACTION ENDPOINTS
# =========================================================================
@router.post("/api/cart-recovery/events", status_code=status.HTTP_201_CREATED)
def track_cart_journey_event(
    payload: TrackCartEventRequest,
    x_guest_session: Optional[str] = Header(default=None, alias="X-Guest-Session"),
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    sid = payload.session_id or x_guest_session
    cust_id = user.id if (user and user.role == "customer") else None
    if not cust_id and not sid:
        raise HTTPException(status_code=400, detail="Either authenticated customer or guest session_id is required.")

    try:
        res = record_cart_event(
            db,
            event_type=payload.event_type,
            customer_id=cust_id,
            session_id=sid,
            cart_session_id=payload.cart_session_id,
            event_id=payload.event_id,
            product_ids=payload.product_ids,
            quantities=payload.quantities,
            prices=payload.prices,
            checkout_stage=payload.checkout_stage,
            device_category=payload.device_category,
            source_page=payload.source_page,
            campaign_attribution=payload.campaign_attribution,
            event_data=payload.event_data,
            cart_snapshot=payload.cart_snapshot,
            cart_value=payload.cart_value,
        )
        db.commit()
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/cart-recovery/merge-guest")
def merge_guest_history(
    payload: MergeGuestSessionRequest,
    user: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    res = merge_guest_session_into_customer(
        db,
        customer_id=user.id,
        guest_session_id=payload.guest_session_id,
        consent_confirmed=payload.consent_confirmed,
    )
    db.commit()
    return res


@router.get("/api/cart-recovery/active-prompt")
def get_active_recovery_prompt(
    session_id: Optional[str] = Query(default=None),
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    """Return personalized non-blocking recovery prompt & optional survey for returning customer."""
    cust_id = user.id if (user and user.role == "customer") else None
    if not cust_id and not session_id:
        return {"prompt": None, "feedback_submitted": False}

    ab: Optional[AbandonedCart] = None
    if cust_id:
        ab = db.scalar(
            select(AbandonedCart)
            .where(
                AbandonedCart.customer_id == cust_id,
                AbandonedCart.lifecycle_status.in_(["ABANDONED", "RECOVERY_IN_PROGRESS"]),
                AbandonedCart.holdout_group != "holdout",
            )
            .order_by(AbandonedCart.detected_at.desc())
        )
    if not ab and session_id:
        ab = db.scalar(
            select(AbandonedCart)
            .where(
                AbandonedCart.session_id == session_id,
                AbandonedCart.lifecycle_status.in_(["ABANDONED", "RECOVERY_IN_PROGRESS"]),
                AbandonedCart.holdout_group != "holdout",
            )
            .order_by(AbandonedCart.detected_at.desc())
        )

    if not ab:
        return {"prompt": None, "feedback_submitted": False}

    sess = db.get(ShoppingCartSession, ab.cart_session_id)
    if not sess or sess.opted_out or sess.created_order_id is not None:
        return {"prompt": None, "feedback_submitted": False}

    existing_fb = db.scalar(
        select(RecoveryFeedback).where(RecoveryFeedback.abandoned_cart_id == ab.id)
    )
    action = db.scalar(
        select(RecoveryAction)
        .where(
            RecoveryAction.abandoned_cart_id == ab.id,
            RecoveryAction.execution_status.in_(["delivered", "viewed", "clicked"]),
        )
        .order_by(RecoveryAction.executed_at.desc())
    )
    inv = db.scalar(
        select(CartInvestigation)
        .where(CartInvestigation.abandoned_cart_id == ab.id)
        .order_by(CartInvestigation.created_at.desc())
    )

    alt_veg = None
    if action and action.suggested_alternative_veg_id:
        veg = db.get(Vegetable, action.suggested_alternative_veg_id)
        if veg and veg.is_available:
            alt_veg = {
                "id": veg.id,
                "slug": veg.slug,
                "english_name": veg.english_name,
                "base_price_250g": veg.base_price_250g,
                "available_cut_options": json.loads(veg.available_cut_options_json),
            }

    return {
        "prompt": {
            "abandoned_cart_id": ab.id,
            "cart_session_id": ab.cart_session_id,
            "cart_ref": ab.cart_ref,
            "cart_value": ab.cart_value,
            "suspected_reason": inv.suspected_reason if inv else "GENERAL_BROWSING",
            "recovery_action_id": action.id if action else None,
            "action_type": action.action_type if action else "cart_reminder",
            "title": action.subject if action else "Continue your fresh-cut order",
            "message": action.message_body
            if action
            else f"Your selected items ({ab.product_summary}) are still saved in your cart.",
            "coupon_code": action.coupon_code if (action and action.approval_status != "pending") else None,
            "discount_amount_inr": action.discount_amount_inr if (action and action.approval_status != "pending") else 0.0,
            "alternative_vegetable": alt_veg,
        },
        "feedback_submitted": bool(existing_fb),
    }


@router.post("/api/cart-recovery/action-event")
def record_action_interaction(
    payload: RecoveryActionInteractionRequest,
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    act = db.get(RecoveryAction, payload.recovery_action_id)
    if not act:
        raise HTTPException(status_code=404, detail="Recovery action not found.")
    if user and act.customer_id and user.role == "customer" and act.customer_id != user.id:
        raise HTTPException(status_code=403, detail="Not allowed for another customer's action.")

    now = _utcnow()
    ev_type = "CART_REMINDER_VIEWED"
    if payload.interaction in {"viewed", "offer_viewed"}:
        if not act.viewed_at:
            act.viewed_at = now
        if act.execution_status == "delivered":
            act.execution_status = "viewed"
        ev_type = "RECOVERY_OFFER_VIEWED" if payload.interaction == "offer_viewed" else "CART_REMINDER_VIEWED"
    else:
        act.clicked_at = now
        act.execution_status = "clicked"
        ev_type = "RECOVERY_OFFER_APPLIED" if payload.interaction == "offer_applied" else "CART_REMINDER_CLICKED"

    ab = db.get(AbandonedCart, act.abandoned_cart_id)
    record_cart_event(
        db,
        event_type=ev_type,
        customer_id=act.customer_id,
        cart_session_id=ab.cart_session_id if ab else None,
        campaign_attribution=f"campaign:{act.campaign_id}" if act.campaign_id else None,
        event_data={"recovery_action_id": act.id},
    )
    db.commit()
    return {"status": "recorded", "execution_status": act.execution_status}


@router.post("/api/cart-recovery/feedback", status_code=status.HTTP_201_CREATED)
def submit_recovery_feedback(
    payload: RecoveryFeedbackRequest,
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    cust_id = user.id if (user and user.role == "customer") else None
    fb = RecoveryFeedback(
        cart_session_id=payload.cart_session_id,
        abandoned_cart_id=payload.abandoned_cart_id,
        customer_id=cust_id,
        session_id=payload.session_id,
        selected_reason=payload.selected_reason.strip(),
        optional_comment=payload.optional_comment.strip() if payload.optional_comment else None,
    )
    db.add(fb)
    record_cart_event(
        db,
        event_type="RECOVERY_FEEDBACK_SUBMITTED",
        customer_id=cust_id,
        session_id=payload.session_id,
        cart_session_id=payload.cart_session_id,
        event_data={"selected_reason": payload.selected_reason},
    )
    db.commit()
    return {"status": "thank_you", "feedback_id": fb.id}


@router.post("/api/cart-recovery/validate-coupon")
def validate_recovery_coupon(
    payload: ValidateCouponRequest,
    user: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    code = payload.coupon_code.strip().upper()
    camp = db.scalar(
        select(RecoveryCampaign).where(
            RecoveryCampaign.coupon_code == code,
            RecoveryCampaign.status.in_(["approved", "active"]),
        )
    )
    if not camp:
        raise HTTPException(status_code=404, detail="Coupon code is invalid or expired.")
    if camp.customer_id and camp.customer_id != user.id:
        raise HTTPException(status_code=403, detail="This recovery coupon belongs to a different account.")
    rules = json.loads(camp.eligibility_rules_json or "{}")
    min_mov = float(rules.get("min_order_inr", 199.0))
    if payload.cart_value < min_mov:
        raise HTTPException(status_code=400, detail=f"Minimum order value ₹{min_mov:.0f} required for this coupon.")

    discount_inr = min(round(payload.cart_value * (camp.discount_pct / 100.0), 2), camp.discount_amount_inr or 999.0)
    return {
        "valid": True,
        "coupon_code": code,
        "campaign_id": camp.id,
        "discount_pct": camp.discount_pct,
        "discount_amount_inr": round(discount_inr, 2),
    }


@router.post("/api/cart-recovery/unsubscribe")
def unsubscribe_cart_recovery(
    payload: UnsubscribeRequest,
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    cust_id = user.id if (user and user.role == "customer") else None
    if cust_id:
        pref = get_or_create_notification_pref(db, cust_id)
        pref.allow_retention_offers = False
        pref.allow_reorder_reminders = False
        sessions = db.scalars(
            select(ShoppingCartSession).where(ShoppingCartSession.customer_id == cust_id)
        ).all()
        for s in sessions:
            s.opted_out = True
            cancel_pending_recovery_actions(db, s.id, reason="cancelled_opted_out")
    if payload.session_id:
        sessions = db.scalars(
            select(ShoppingCartSession).where(ShoppingCartSession.session_id == payload.session_id)
        ).all()
        for s in sessions:
            s.opted_out = True
            cancel_pending_recovery_actions(db, s.id, reason="cancelled_opted_out")
    if cust_id or payload.session_id:
        record_cart_event(
            db,
            event_type="NOTIFICATION_UNSUBSCRIBED",
            customer_id=cust_id,
            session_id=payload.session_id,
            event_data={"reason": payload.reason or "customer_requested"},
        )
    db.commit()
    return {"status": "unsubscribed"}


# =========================================================================
# ADMIN CART RECOVERY INTELLIGENCE CONTROL CENTER ENDPOINTS
# =========================================================================
@router.get("/api/admin/cart-recovery/overview")
def admin_cart_recovery_overview(
    date_range: str = Query(default="30d", pattern="^(today|7d|30d|custom)$"),
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    analytics = compute_cart_recovery_analytics(
        db, date_range=date_range, start_date=start_date, end_date=end_date
    )
    settings = get_cart_recovery_settings(db)
    agent = db.scalar(select(AIAgent).where(AIAgent.slug == "cart_recovery"))
    return {
        **analytics,
        "settings": settings,
        "agent_status": {
            "enabled": agent.is_enabled if agent else True,
            "operational_state": agent.operational_state if agent else "idle",
            "tasks_processed": agent.tasks_processed if agent else 0,
            "last_executed_at": agent.last_executed_at.isoformat() if (agent and agent.last_executed_at) else None,
        },
        "gemini_status": gemini_client.get_status(),
    }


@router.get("/api/admin/cart-recovery/carts")
def admin_list_abandoned_carts(
    status_filter: Optional[str] = Query(default=None),
    reason_filter: Optional[str] = Query(default=None),
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    stmt = select(AbandonedCart).order_by(AbandonedCart.detected_at.desc()).limit(100)
    if status_filter:
        stmt = stmt.where(AbandonedCart.lifecycle_status == status_filter)
    carts = db.scalars(stmt).all()

    rows = []
    for ab in carts:
        cust = db.get(User, ab.customer_id) if ab.customer_id else None
        inv = db.scalar(
            select(CartInvestigation)
            .where(CartInvestigation.abandoned_cart_id == ab.id)
            .order_by(CartInvestigation.created_at.desc())
        )
        if reason_filter and (not inv or inv.suspected_reason != reason_filter):
            continue
        act = db.scalar(
            select(RecoveryAction)
            .where(RecoveryAction.abandoned_cart_id == ab.id)
            .order_by(RecoveryAction.id.desc())
        )
        rows.append(
            {
                "id": ab.id,
                "cart_ref": ab.cart_ref,
                "customer_id": ab.customer_id,
                "customer_name": cust.full_name if cust else f"Guest ({(ab.session_id or '')[:8]})",
                "cart_value": ab.cart_value,
                "items_count": ab.items_count,
                "product_summary": ab.product_summary,
                "last_activity_at": ab.last_activity_at.isoformat(),
                "detected_at": ab.detected_at.isoformat(),
                "last_checkout_stage": ab.last_checkout_stage,
                "lifecycle_status": ab.lifecycle_status,
                "holdout_group": ab.holdout_group,
                "recovered_revenue": ab.recovered_revenue,
                "investigation_status": "investigated" if inv else "pending",
                "suspected_reason": inv.suspected_reason if inv else "UNKNOWN",
                "confidence_score": inv.confidence_score if inv else 0.0,
                "recommended_strategy": inv.recommended_strategy if inv else "pending",
                "last_recovery_action": f"{act.action_type} ({act.execution_status})" if act else "none",
            }
        )
    return {"abandoned_carts": rows}


@router.get("/api/admin/cart-recovery/carts/{abandoned_cart_id}")
def admin_get_cart_investigation_detail(
    abandoned_cart_id: int,
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    ab = db.get(AbandonedCart, abandoned_cart_id)
    if not ab:
        raise HTTPException(status_code=404, detail="Abandoned cart not found.")
    cust = db.get(User, ab.customer_id) if ab.customer_id else None
    inv = db.scalar(
        select(CartInvestigation)
        .where(CartInvestigation.abandoned_cart_id == ab.id)
        .order_by(CartInvestigation.created_at.desc())
    )
    events = db.scalars(
        select(CartEvent)
        .where(CartEvent.cart_session_id == ab.cart_session_id)
        .order_by(CartEvent.created_at.asc())
    ).all()
    actions = db.scalars(
        select(RecoveryAction)
        .where(RecoveryAction.abandoned_cart_id == ab.id)
        .order_by(RecoveryAction.scheduled_at.asc())
    ).all()
    feedbacks = db.scalars(
        select(RecoveryFeedback)
        .where(
            (RecoveryFeedback.abandoned_cart_id == ab.id)
            | (RecoveryFeedback.cart_session_id == ab.cart_session_id)
        )
        .order_by(RecoveryFeedback.created_at.desc())
    ).all()
    campaigns = db.scalars(
        select(RecoveryCampaign).where(RecoveryCampaign.abandoned_cart_id == ab.id)
    ).all()

    return {
        "cart": {
            "id": ab.id,
            "cart_ref": ab.cart_ref,
            "customer_id": ab.customer_id,
            "customer_name": cust.full_name if cust else "Guest Visitor",
            "cart_value": ab.cart_value,
            "product_summary": ab.product_summary,
            "last_checkout_stage": ab.last_checkout_stage,
            "lifecycle_status": ab.lifecycle_status,
            "holdout_group": ab.holdout_group,
            "detected_at": ab.detected_at.isoformat(),
            "recovered_order_id": ab.recovered_order_id,
            "recovered_revenue": ab.recovered_revenue,
        },
        "investigation": {
            "observed_facts": json.loads(inv.observed_facts_json) if inv else [],
            "observed_signals": json.loads(inv.observed_signals_json) if inv else {},
            "suspected_reason": inv.suspected_reason if inv else "UNKNOWN",
            "confidence_score": inv.confidence_score if inv else 0.0,
            "supporting_evidence": json.loads(inv.supporting_evidence_json) if inv else [],
            "alternative_explanations": json.loads(inv.alternative_explanations_json) if inv else [],
            "recommended_strategy": inv.recommended_strategy if inv else "reminder",
            "requires_human_approval": inv.requires_human_approval if inv else False,
            "ai_hypothesis_summary": inv.ai_hypothesis_summary if inv else "",
            "model_version": inv.model_version if inv else "none",
        },
        "journey_events": [
            {
                "event_id": e.event_id,
                "event_type": e.event_type,
                "checkout_stage": e.checkout_stage,
                "source_page": e.source_page,
                "device_category": e.device_category,
                "event_data": json.loads(e.event_data_json or "{}"),
                "created_at": e.created_at.isoformat(),
            }
            for e in events
        ],
        "recovery_actions": [
            {
                "id": a.id,
                "reminder_step": a.reminder_step,
                "action_type": a.action_type,
                "channel": a.channel,
                "subject": a.subject,
                "message_body": a.message_body,
                "coupon_code": a.coupon_code,
                "discount_amount_inr": a.discount_amount_inr,
                "approval_status": a.approval_status,
                "execution_status": a.execution_status,
                "delivery_provider_status": a.delivery_provider_status,
                "scheduled_at": a.scheduled_at.isoformat(),
                "executed_at": a.executed_at.isoformat() if a.executed_at else None,
                "viewed_at": a.viewed_at.isoformat() if a.viewed_at else None,
                "clicked_at": a.clicked_at.isoformat() if a.clicked_at else None,
            }
            for a in actions
        ],
        "campaigns": [
            {
                "id": c.id,
                "campaign_name": c.campaign_name,
                "coupon_code": c.coupon_code,
                "discount_pct": c.discount_pct,
                "discount_amount_inr": c.discount_amount_inr,
                "expected_margin_after_discount_inr": c.expected_margin_after_discount_inr,
                "status": c.status,
            }
            for c in campaigns
        ],
        "feedback": [
            {
                "id": f.id,
                "selected_reason": f.selected_reason,
                "optional_comment": f.optional_comment,
                "created_at": f.created_at.isoformat(),
            }
            for f in feedbacks
        ],
    }


@router.post("/api/admin/cart-recovery/sweep")
def admin_trigger_recovery_sweep(
    payload: SweepTriggerRequest,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    res = run_cart_recovery_cycle(
        db,
        schedule_immediate_step1=payload.schedule_immediate_step1,
        execute_due_now=True,
        use_gemini=payload.use_gemini,
        actor_user_id=admin.id,
    )
    db.commit()
    return res


@router.post("/api/admin/cart-recovery/carts/{abandoned_cart_id}/investigate")
def admin_reinvestigate_cart(
    abandoned_cart_id: int,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    try:
        inv = investigate_abandoned_cart(db, abandoned_cart_id, use_gemini=True)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    ab = db.get(AbandonedCart, abandoned_cart_id)
    plan = build_personalized_recovery_plan(db, ab, inv)
    schedule_recovery_actions(db, ab, plan, schedule_immediate_step1=True)
    execute_due_recovery_actions(db, bypass_quiet_hours=True)
    db.add(
        AIAgentExecutionLog(
            trigger_event="admin_manual_reinvestigate",
            agent_slug="cart_recovery",
            operating_mode=get_cart_recovery_settings(db)["cart_recovery_agent_mode"],
            action_requested=f"reinvestigate:{ab.cart_ref}",
            tool_name="classify_abandonment_reason",
            action_executed=f"{inv.suspected_reason} -> {plan['action_type']}",
            execution_result="success",
            summary=f"Manual Admin investigation classified {ab.cart_ref} as {inv.suspected_reason}.",
            reasoning=inv.ai_hypothesis_summary,
            model_used=inv.model_version,
            actor_user_id=admin.id,
        )
    )
    db.commit()
    return {
        "suspected_reason": inv.suspected_reason,
        "confidence_score": inv.confidence_score,
        "model_version": inv.model_version,
        "recommended_strategy": inv.recommended_strategy,
    }


@router.get("/api/admin/cart-recovery/campaigns")
def admin_list_recovery_campaigns(
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    camps = db.scalars(
        select(RecoveryCampaign).order_by(RecoveryCampaign.created_at.desc()).limit(60)
    ).all()
    return {
        "campaigns": [
            {
                "id": c.id,
                "campaign_name": c.campaign_name,
                "campaign_type": c.campaign_type,
                "abandoned_cart_id": c.abandoned_cart_id,
                "target_reason": c.target_reason,
                "coupon_code": c.coupon_code,
                "discount_pct": c.discount_pct,
                "discount_amount_inr": c.discount_amount_inr,
                "expected_margin_after_discount_inr": c.expected_margin_after_discount_inr,
                "template_subject": c.template_subject,
                "template_body": c.template_body,
                "status": c.status,
                "spent_inr": c.spent_inr,
                "created_at": c.created_at.isoformat(),
            }
            for c in camps
        ]
    }


@router.post("/api/admin/cart-recovery/campaigns/{campaign_id}/decision")
def admin_decide_recovery_campaign(
    campaign_id: int,
    payload: CampaignDecisionRequest,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    camp = db.get(RecoveryCampaign, campaign_id)
    if not camp:
        raise HTTPException(status_code=404, detail="Campaign not found.")

    now = _utcnow()
    if payload.decision == "approve":
        camp.status = "approved"
        camp.approved_at = now
        actions = db.scalars(
            select(RecoveryAction).where(RecoveryAction.campaign_id == camp.id)
        ).all()
        for a in actions:
            a.approval_status = "approved"
        execute_due_recovery_actions(db, bypass_quiet_hours=True)
    elif payload.decision == "reject":
        camp.status = "rejected"
        actions = db.scalars(
            select(RecoveryAction).where(RecoveryAction.campaign_id == camp.id)
        ).all()
        for a in actions:
            a.approval_status = "rejected"
            if a.execution_status == "scheduled":
                a.execution_status = "cancelled_cleared"
    elif payload.decision == "pause":
        camp.status = "paused"
    elif payload.decision == "resume":
        camp.status = "active"

    if camp.approval_request_id:
        req = db.get(AIApprovalRequest, camp.approval_request_id)
        if req and payload.decision in {"approve", "reject"}:
            req.status = "approved" if payload.decision == "approve" else "rejected"
            req.reviewed_by_admin_id = admin.id
            req.reviewed_at = now
            req.review_note = payload.note

    db.add(
        AIAgentExecutionLog(
            trigger_event="admin_campaign_decision",
            agent_slug="cart_recovery",
            operating_mode=get_cart_recovery_settings(db)["cart_recovery_agent_mode"],
            action_requested=f"{payload.decision}_campaign:{camp.id}",
            action_executed=f"campaign_status={camp.status}",
            execution_result="success",
            summary=f"Admin {payload.decision}d campaign '{camp.campaign_name}'.",
            approval_status=camp.status,
            actor_user_id=admin.id,
        )
    )
    db.commit()
    return {"campaign_id": camp.id, "status": camp.status}


@router.get("/api/admin/cart-recovery/settings")
def admin_get_cart_recovery_settings(
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return {"settings": get_cart_recovery_settings(db)}


@router.post("/api/admin/cart-recovery/settings")
def admin_update_cart_recovery_settings(
    payload: CartRecoverySettingsUpdateRequest,
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    ensure_default_cart_recovery_settings(db)
    updates = payload.model_dump(exclude_none=True)
    for key, val in updates.items():
        row = db.get(PlatformSetting, key)
        if row:
            row.value = str(val)
        else:
            db.add(PlatformSetting(key=key, value=str(val), description=f"Cart recovery config: {key}"))
    db.commit()
    return {"settings": get_cart_recovery_settings(db)}


@router.get("/api/admin/cart-recovery/logs")
def admin_get_cart_recovery_logs(
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    logs = db.scalars(
        select(AIAgentExecutionLog)
        .where(AIAgentExecutionLog.agent_slug == "cart_recovery")
        .order_by(AIAgentExecutionLog.created_at.desc())
        .limit(80)
    ).all()
    return {
        "logs": [
            {
                "id": l.id,
                "trigger_event": l.trigger_event,
                "operating_mode": l.operating_mode,
                "action_requested": l.action_requested,
                "tool_name": l.tool_name,
                "action_executed": l.action_executed,
                "execution_result": l.execution_result,
                "summary": l.summary,
                "reasoning": l.reasoning,
                "model_used": l.model_used,
                "approval_status": l.approval_status,
                "error_detail": l.error_detail,
                "created_at": l.created_at.isoformat(),
            }
            for l in logs
        ]
    }
