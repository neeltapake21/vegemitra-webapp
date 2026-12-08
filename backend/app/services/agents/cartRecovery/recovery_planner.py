"""Phase 3: Personalized Recovery Strategy & Contribution-Margin-Aware Discount Engine."""
from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ....models import (
    AbandonedCart,
    AIApprovalRequest,
    CartInvestigation,
    NotificationPreference,
    RecoveryAction,
    RecoveryCampaign,
    ShoppingCartSession,
)
from ....ws_manager import create_notification
from .abandonment_detector import get_cart_recovery_settings

# Unit economics assumptions consistent with bi_service / Indian hyperlocal fresh-cut ops
EST_PROCUREMENT_RATIO = 0.50
EST_PACKAGING_INR = 8.0
EST_DELIVERY_COST_INR = 24.0
EST_GATEWAY_FEE_RATIO = 0.015


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def calculate_discount_margin_impact(
    db: Session,
    cart_value_inr: float,
    discount_pct: float,
) -> Dict[str, Any]:
    """
    Evaluate customer cart economics after discount:
    Checks min order value, max discount ceiling, and contribution margin.
    """
    cfg = get_cart_recovery_settings(db)
    min_order = float(cfg["cart_min_order_for_discount_inr"])
    max_pct = float(cfg["cart_max_discount_pct"])
    auto_pct = float(cfg["cart_auto_approve_discount_pct"])

    pct = round(max(0.0, min(discount_pct, max_pct)), 2)
    discount_inr = round(cart_value_inr * (pct / 100.0), 2)
    net_revenue = max(0.0, cart_value_inr - discount_inr)

    procurement = round(cart_value_inr * EST_PROCUREMENT_RATIO, 2)
    prep_and_pack = round(cart_value_inr * 0.14 + EST_PACKAGING_INR, 2)
    gateway_fee = round(net_revenue * EST_GATEWAY_FEE_RATIO, 2)
    margin_after = round(
        net_revenue - procurement - prep_and_pack - EST_DELIVERY_COST_INR - gateway_fee,
        2,
    )

    eligible_mov = cart_value_inr >= min_order
    margin_positive = margin_after >= 10.0
    requires_admin_approval = (pct > auto_pct) or (not margin_positive)

    return {
        "eligible_min_order": eligible_mov,
        "min_order_inr": min_order,
        "requested_pct": discount_pct,
        "capped_pct": pct,
        "discount_amount_inr": discount_inr,
        "estimated_procurement_inr": procurement,
        "estimated_prep_pack_inr": prep_and_pack,
        "estimated_delivery_cost_inr": EST_DELIVERY_COST_INR,
        "estimated_margin_after_discount_inr": margin_after,
        "margin_positive": margin_positive,
        "requires_admin_approval": requires_admin_approval,
    }


def check_customer_recovery_eligibility(db: Session, ab: AbandonedCart) -> Dict[str, Any]:
    """Enforce opt-out, consent, holdout group, and daily/weekly frequency limits."""
    sess = db.get(ShoppingCartSession, ab.cart_session_id)
    if not sess or sess.opted_out or not sess.consent_granted:
        return {"eligible": False, "suppression_reason": "cancelled_opted_out"}

    if ab.holdout_group == "holdout":
        return {"eligible": False, "suppression_reason": "suppressed_holdout"}

    if ab.customer_id:
        pref = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == ab.customer_id))
        if pref and not pref.allow_retention_offers and not pref.allow_reorder_reminders:
            return {"eligible": False, "suppression_reason": "cancelled_opted_out"}

        cap = pref.max_weekly_promo_messages if pref else 2
        recent_delivered = db.scalars(
            select(RecoveryAction).where(
                RecoveryAction.customer_id == ab.customer_id,
                RecoveryAction.execution_status.in_(["delivered", "viewed", "clicked"]),
            )
        ).all()
        if len(recent_delivered) >= cap:
            return {"eligible": False, "suppression_reason": "suppressed_frequency_cap"}

    return {"eligible": True, "suppression_reason": None}


def build_personalized_recovery_plan(
    db: Session,
    ab: AbandonedCart,
    investigation: CartInvestigation,
    *,
    discount_pct_override: Optional[float] = None,
) -> Dict[str, Any]:
    """
    First attempt non-discount scenario-matched recovery.
    Only propose discounts when evidence justifies an incentive and margin/eligibility rules pass.
    """
    cfg = get_cart_recovery_settings(db)
    signals = json.loads(investigation.observed_signals_json or "{}")
    reason = investigation.suspected_reason
    free_threshold = float(signals.get("free_delivery_threshold") or 299.0)
    avail_alts = signals.get("available_alternatives") or []

    suggested_alt_veg_id: Optional[int] = None
    action_type = "cart_reminder"
    subject = "Your fresh-cut vegetables are waiting"
    message_body = (
        f"Your selected items ({ab.product_summary}) are saved in your VeggieMitra cart. "
        "Complete checkout anytime for freshly washed & cut doorstep prep."
    )
    proposed_discount_pct = 0.0

    # Non-discount scenario-matched recovery FIRST
    if reason == "PAYMENT_FAILURE":
        action_type = "payment_assistance"
        subject = "Complete your VegMitra payment safely"
        message_body = (
            "It looks like your payment didn't complete. You can safely try again or switch to Cash on Delivery in your cart."
        )
    elif reason == "PRODUCT_UNAVAILABLE":
        action_type = "product_alternative"
        if avail_alts:
            alt = avail_alts[0]
            suggested_alt_veg_id = int(alt["vegetable_id"])
            subject = f"Fresh alternative ready for {alt['replaces']}"
            message_body = (
                f"{alt['replaces']} is currently unavailable. Freshly cut {alt['name']} (₹{alt['base_price_250g']}/250g) "
                "is in stock if you'd like to swap it in."
            )
        else:
            subject = "Item availability update in your cart"
            message_body = "One item in your cart went out of stock. Review fresh alternatives inside VeggieMitra."
    elif reason == "DELIVERY_COST_CONCERN":
        action_type = "delivery_info"
        gap = max(0.0, round(free_threshold - ab.cart_value, 0))
        if gap > 0:
            subject = f"Free delivery threshold is ₹{free_threshold:.0f}"
            message_body = (
                f"Your fresh-cut vegetables are still in your cart. Add ₹{gap:.0f} more to qualify for free delivery "
                f"(orders ₹{free_threshold:.0f}+), or choose your preferred slot at checkout."
            )
        else:
            subject = "Check delivery options for your cart"
            message_body = "Your selected fresh-cut vegetables are still in your cart. Check out to see available delivery options."
    elif reason == "DELIVERY_TIME_CONCERN":
        action_type = "delivery_slot_suggestion"
        subject = "Pick a more convenient delivery slot"
        message_body = "Need a different prep window? Choose Express or Evening scheduled delivery directly inside checkout."
    elif reason in {"PRICE_CONCERN", "REPEATED_ABANDONMENT"} or discount_pct_override is not None:
        # Consider disciplined incentive only when price/repeat friction signals exist AND MOV qualifies
        proposed_discount_pct = discount_pct_override if discount_pct_override is not None else 5.0
        action_type = "coupon_offer"

    margin_check = calculate_discount_margin_impact(db, ab.cart_value, proposed_discount_pct)
    coupon_code: Optional[str] = None
    discount_inr = 0.0
    campaign_status = "approved"
    approval_status = "not_required"
    approval_req_id: Optional[int] = None

    if proposed_discount_pct > 0 and margin_check["eligible_min_order"] and margin_check["margin_positive"]:
        coupon_code = f"FRESH{int(margin_check['capped_pct'])}-{secrets.token_hex(2).upper()}"
        discount_inr = margin_check["discount_amount_inr"]
        subject = f"Save {margin_check['capped_pct']:.0f}% (₹{discount_inr:.0f} off) on your fresh cuts"
        message_body = (
            f"Use code {coupon_code} at checkout to save ₹{discount_inr:.0f} on your ₹{ab.cart_value:.0f} fresh-cut basket."
        )
        # Enforce mode & auto-approval threshold
        mode = cfg["cart_recovery_agent_mode"]
        if mode != "semi_autonomous" or margin_check["requires_admin_approval"]:
            campaign_status = "draft_pending_approval"
            approval_status = "pending"
    elif proposed_discount_pct > 0:
        # Not eligible for discount (low MOV or negative margin) -> fall back safely to non-discount reminder
        proposed_discount_pct = 0.0
        action_type = "cart_reminder"

    # For REPEATED_ABANDONMENT alert Ops Admins once without spamming customer
    if reason == "REPEATED_ABANDONMENT":
        for admin_id in db.scalars(select(ShoppingCartSession.customer_id)).all()[:0]:
            _ = admin_id
        from ....models import User
        admins = db.scalars(select(User).where(User.role == "admin")).all()
        for adm in admins:
            create_notification(
                db,
                adm.id,
                f"Repeated Cart Abandonment ({ab.cart_ref})",
                f"Customer #{ab.customer_id or 'Guest'} repeatedly abandoned ₹{ab.cart_value:.0f} cart.",
                notification_type="ai_cart_recovery_insight",
            )

    campaign = RecoveryCampaign(
        campaign_name=f"Recovery: {reason.replace('_', ' ').title()} ({ab.cart_ref})",
        campaign_type=action_type,
        abandoned_cart_id=ab.id,
        customer_id=ab.customer_id,
        target_reason=reason,
        coupon_code=coupon_code,
        discount_pct=margin_check["capped_pct"] if coupon_code else 0.0,
        discount_amount_inr=discount_inr,
        expected_margin_after_discount_inr=margin_check["estimated_margin_after_discount_inr"],
        eligibility_rules_json=json.dumps({"min_order_inr": margin_check["min_order_inr"], "holdout": ab.holdout_group}),
        incentive_rules_json=json.dumps(margin_check),
        template_subject=subject,
        template_body=message_body,
        status=campaign_status,
        budget_limit_inr=max(100.0, discount_inr * 2.0),
        approved_at=_utcnow() if campaign_status == "approved" else None,
    )
    db.add(campaign)
    db.flush()

    if campaign_status == "draft_pending_approval" and coupon_code:
        req = AIApprovalRequest(
            agent_slug="cart_recovery",
            action_type="major_discount",
            title=f"Approve {campaign.discount_pct:.0f}% Recovery Coupon ({coupon_code}) for {ab.cart_ref}",
            description=(
                f"Cart value ₹{ab.cart_value:.0f}; discount ₹{discount_inr:.0f}; "
                f"projected post-discount contribution margin ₹{margin_check['estimated_margin_after_discount_inr']:.2f}."
            ),
            payload_json=json.dumps(
                {
                    "campaign_id": campaign.id,
                    "abandoned_cart_id": ab.id,
                    "coupon_code": coupon_code,
                    "discount_pct": campaign.discount_pct,
                }
            ),
            estimated_impact_inr=discount_inr,
            status="pending",
            related_user_id=ab.customer_id,
        )
        db.add(req)
        db.flush()
        campaign.approval_request_id = req.id
        approval_req_id = req.id

    return {
        "campaign": campaign,
        "action_type": action_type,
        "subject": subject,
        "message_body": message_body,
        "coupon_code": coupon_code,
        "discount_amount_inr": discount_inr,
        "suggested_alternative_veg_id": suggested_alt_veg_id,
        "approval_status": approval_status,
        "approval_request_id": approval_req_id,
        "margin_check": margin_check,
    }
