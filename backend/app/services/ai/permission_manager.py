"""Operating modes, role/tool permission enforcement, secret redaction, and Human Approval Queue."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...config import get_settings
from ...models import (
    AIAgentPermission,
    AIApprovalRequest,
    Order,
    OrderStatusHistory,
    Payment,
    Payout,
    PlatformSetting,
    PreparationPartner,
    DeliveryPartner,
    SupportTicket,
    User,
    Vegetable,
)
from ...state_machine import OrderStatus, transition_order
from ...ws_manager import create_notification


VALID_OPERATING_MODES = {
    "ai_disabled",
    "ai_assisted",
    "agentic_mode",
    "admin_approval_required",
}

SENSITIVE_ACTION_TYPES = {
    "refund",
    "payout",
    "major_discount",
    "price_change",
    "account_suspension",
    "food_safety_policy",
    "complaint_compensation",
}

REDACT_KEYS = {"password", "password_hash", "otp", "otp_hash", "otp_demo_code", "otp_display_for_prep", "api_key", "gemini_api_key", "secret_key", "access_token"}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def redact_sensitive(data: Any) -> Any:
    """Recursively scrub passwords, OTPs, API keys, and tokens before storing audit logs."""
    if isinstance(data, dict):
        cleaned = {}
        for k, v in data.items():
            if str(k).lower() in REDACT_KEYS or "otp" in str(k).lower() or "secret" in str(k).lower() or "password" in str(k).lower():
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = redact_sensitive(v)
        return cleaned
    if isinstance(data, list):
        return [redact_sensitive(x) for x in data]
    return data


def get_operating_mode(db: Session) -> str:
    row = db.get(PlatformSetting, "ai_operating_mode")
    if row and row.value in VALID_OPERATING_MODES:
        return row.value
    settings = get_settings()
    return settings.default_operating_mode


def set_operating_mode(db: Session, mode: str, admin_user: User) -> str:
    mode_norm = mode.strip().lower()
    if mode_norm not in VALID_OPERATING_MODES:
        raise ValueError(f"Invalid AI operating mode '{mode}'. Valid modes: {sorted(VALID_OPERATING_MODES)}")
    if admin_user.role != "admin":
        raise PermissionError("Only admins can change AI operating mode.")

    row = db.get(PlatformSetting, "ai_operating_mode")
    if not row:
        row = PlatformSetting(
            key="ai_operating_mode",
            value=mode_norm,
            description="VegMitra / FreshKart AI Control Center operating mode",
        )
        db.add(row)
    else:
        row.value = mode_norm
    db.flush()
    return mode_norm


def check_tool_permission(
    db: Session,
    agent_slug: str,
    tool_name: str,
    actor_role: str = "system",
) -> Tuple[bool, str, str]:
    """Return (allowed, risk_level, reason). Never lets unknown tools or forbidden roles run."""
    perm = db.scalar(
        select(AIAgentPermission).where(
            AIAgentPermission.agent_slug == agent_slug,
            AIAgentPermission.tool_name == tool_name,
        )
    )
    if not perm:
        return False, "forbidden", f"Tool '{tool_name}' is not registered/permitted for agent '{agent_slug}'."
    if not perm.is_allowed:
        return False, perm.allowed_risk_level, f"Tool '{tool_name}' is disabled for agent '{agent_slug}'."

    try:
        allowed_roles = json.loads(perm.allowed_roles_json or "[]")
    except Exception:
        allowed_roles = ["admin", "system"]

    if actor_role not in allowed_roles and actor_role != "system":
        return False, "forbidden", f"Role '{actor_role}' is not authorized to invoke '{tool_name}'."

    mode = get_operating_mode(db)
    if mode == "ai_disabled" and perm.allowed_risk_level != "read_only":
        return False, perm.allowed_risk_level, "AI operating mode is 'ai_disabled'; autonomous mutations paused."

    if perm.allowed_risk_level == "sensitive_requires_approval":
        return False, perm.allowed_risk_level, "Sensitive operation requires Human Approval Queue."

    if mode == "admin_approval_required" and perm.allowed_risk_level != "read_only":
        return False, perm.allowed_risk_level, "Operating mode is 'admin_approval_required'; mutating actions require Admin approval."

    if mode == "ai_assisted" and perm.allowed_risk_level == "low_risk":
        return False, perm.allowed_risk_level, "Operating mode is 'ai_assisted'; recommendation logged without auto-execution."

    return True, perm.allowed_risk_level, "Authorized"


def queue_human_approval(
    db: Session,
    *,
    agent_slug: str,
    action_type: str,
    title: str,
    description: str,
    payload: Dict[str, Any],
    estimated_impact_inr: Optional[float] = None,
    requested_by_user_id: Optional[int] = None,
    related_order_id: Optional[int] = None,
    related_user_id: Optional[int] = None,
) -> AIApprovalRequest:
    if action_type not in SENSITIVE_ACTION_TYPES:
        raise ValueError(f"Unsupported sensitive action_type: {action_type}")
    req = AIApprovalRequest(
        agent_slug=agent_slug,
        action_type=action_type,
        title=title[:180],
        description=description,
        payload_json=json.dumps(redact_sensitive(payload)),
        estimated_impact_inr=estimated_impact_inr,
        status="pending",
        requested_by_user_id=requested_by_user_id,
        related_order_id=related_order_id,
        related_user_id=related_user_id,
    )
    db.add(req)
    db.flush()

    admins = db.scalars(select(User).where(User.role == "admin")).all()
    for adm in admins:
        create_notification(
            db,
            adm.id,
            f"AI Approval Needed: {title[:90]}",
            description[:240],
            "ai_approval_required",
            related_order_id,
        )
    return req


def process_human_approval(
    db: Session,
    approval_id: int,
    admin_user: User,
    decision: str,  # approve | reject
    review_note: str = "",
) -> AIApprovalRequest:
    if admin_user.role != "admin":
        raise PermissionError("Only admins can approve or reject AI action requests.")
    req = db.get(AIApprovalRequest, approval_id)
    if not req:
        raise LookupError("Approval request not found.")
    if req.status != "pending":
        raise ValueError(f"Approval request already in status '{req.status}'.")

    dec = decision.strip().lower()
    if dec not in {"approve", "reject"}:
        raise ValueError("Decision must be 'approve' or 'reject'.")

    now = _utcnow()
    req.reviewed_by_admin_id = admin_user.id
    req.review_note = review_note
    req.reviewed_at = now

    if dec == "reject":
        req.status = "rejected"
        # Update linked support ticket if any
        ticket = db.scalar(select(SupportTicket).where(SupportTicket.escalated_approval_id == req.id))
        if ticket:
            ticket.status = "in_review"
            ticket.ai_reply = (ticket.ai_reply or "") + f"\n[Ops Review]: Request declined ({review_note or 'Reviewed by admin'})."
        db.flush()
        return req

    # Execute approved action strictly via backend rules
    payload = json.loads(req.payload_json or "{}")
    if req.action_type == "refund":
        order = db.get(Order, req.related_order_id or payload.get("order_id"))
        if not order:
            raise LookupError("Order for refund approval not found.")
        payment = db.scalar(select(Payment).where(Payment.order_id == order.id))
        if order.status not in {
            OrderStatus.CANCELLED.value,
            OrderStatus.QUALITY_ISSUE.value,
            OrderStatus.FAILED_ASSIGNMENT.value,
            OrderStatus.REFUND_PENDING.value,
            OrderStatus.DELIVERED.value,
        }:
            transition_order(db, order, OrderStatus.CANCELLED, admin_user.id, "admin", review_note or "Approved refund cancellation")
        if order.status != OrderStatus.REFUND_PENDING.value and order.status != OrderStatus.REFUNDED.value:
            if order.status == OrderStatus.DELIVERED.value:
                # For delivered compensation refunds, log history without violating strict terminal state
                db.add(
                    OrderStatusHistory(
                        order_id=order.id,
                        from_status=order.status,
                        to_status=order.status,
                        changed_by_user_id=admin_user.id,
                        changed_by_role="admin",
                        note=f"Post-delivery refund approved: {review_note or req.title}",
                    )
                )
            else:
                transition_order(db, order, OrderStatus.REFUND_PENDING, admin_user.id, "admin", "Refund queued after Admin approval")
        if order.status == OrderStatus.REFUND_PENDING.value:
            transition_order(db, order, OrderStatus.REFUNDED, admin_user.id, "admin", review_note or "Approved refund completed")
        order.refund_status = "refunded"
        order.payment_status = "refunded"
        if payment:
            payment.status = "refunded"
        create_notification(
            db,
            order.customer_id,
            "Refund Approved & Processed",
            f"Admin approved your refund request for {order.order_code}.",
            "refund_update",
            order.id,
        )
    elif req.action_type == "payout":
        payout = db.get(Payout, payload.get("payout_id"))
        if payout and payout.status == "pending":
            payout.status = "completed"
            payout.processed_at = now
    elif req.action_type == "price_change":
        veg = db.get(Vegetable, payload.get("vegetable_id"))
        if veg:
            for field in ("base_price_250g", "base_price_500g", "base_price_1kg", "price_per_kg_custom"):
                if field in payload and payload[field] is not None:
                    setattr(veg, field, float(payload[field]))
    elif req.action_type == "account_suspension":
        target_user = db.get(User, req.related_user_id or payload.get("user_id"))
        if target_user:
            target_user.is_active = False
            pp = db.scalar(select(PreparationPartner).where(PreparationPartner.user_id == target_user.id))
            if pp:
                pp.is_online = False
                pp.verification_status = "rejected"
            dp = db.scalar(select(DeliveryPartner).where(DeliveryPartner.user_id == target_user.id))
            if dp:
                dp.is_online = False
                dp.verification_status = "rejected"
    elif req.action_type == "major_discount":
        # Dispatch approved retention winback coupon respecting customer consent
        from ..services.retention_service import dispatch_retention_campaign

        cust_id = int(req.related_user_id or payload.get("customer_id"))
        dispatch_retention_campaign(
            db,
            customer_id=cust_id,
            campaign_type=payload.get("campaign_type", "winback_coupon"),
            message=payload.get("message", req.description),
            discount_pct=float(payload.get("discount_pct", 15.0)),
            created_by_agent=req.agent_slug,
        )
    elif req.action_type == "food_safety_policy":
        key = payload.get("setting_key")
        val = payload.get("setting_value")
        if key and val is not None:
            row = db.get(PlatformSetting, str(key))
            if row:
                row.value = str(val)

    ticket = db.scalar(select(SupportTicket).where(SupportTicket.escalated_approval_id == req.id))
    if ticket:
        ticket.status = "resolved"
        ticket.resolved_at = now
        ticket.ai_reply = (ticket.ai_reply or "") + f"\n[Ops Approved]: Executed ({review_note or 'Approved by admin'})."

    req.status = "executed"
    db.flush()
    return req
