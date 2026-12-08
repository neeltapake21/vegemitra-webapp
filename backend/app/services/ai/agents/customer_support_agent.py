"""Agent 6: Customer Support Agent (authorized lookup + ticket/refund escalation via approval queue)."""
from __future__ import annotations

import secrets
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from ....models import Order, SupportTicket, User
from ..gemini_client import gemini_client
from ..permission_manager import get_operating_mode, queue_human_approval
from ..tool_executor import execute_validated_tool, get_gemini_declarations_for_tools


AGENT_SLUG = "customer_support"


def _classify_category(text: str) -> str:
    low = text.lower()
    if "refund" in low or "money back" in low or "cancel" in low:
        return "refund_request"
    if "missing" in low or "short" in low:
        return "missing_item"
    if "damage" in low or "torn" in low or "seal" in low or "spoil" in low:
        return "damaged_packaging"
    if "cut" in low or "chop" in low or "dice" in low or "peel" in low:
        return "cutting_issue"
    if "late" in low or "delay" in low or "slow" in low or "prep" in low:
        return "prep_delay"
    if "track" in low or "where" in low or "rider" in low or "otp" in low:
        return "delivery_tracking"
    if "status" in low or "order" in low:
        return "order_status"
    return "general"


def run_customer_support_agent(db: Session, event: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    customer_id = int(payload["customer_id"])
    message_text = str(payload.get("message") or "").strip()
    order_id: Optional[int] = int(payload["order_id"]) if payload.get("order_id") else None
    create_ticket_flag = bool(payload.get("create_ticket", False))
    request_refund_flag = bool(payload.get("request_refund", False))

    customer = db.get(User, customer_id)
    if not customer:
        return {
            "action_requested": "customer_support_inquiry",
            "tool_name": "get_customer_order_history",
            "tool_args": {"customer_id": customer_id},
            "action_executed": "rejected_unknown_customer",
            "execution_result": "error",
            "summary": "Customer record not found.",
        }

    order_ctx = None
    if order_id:
        order = db.get(Order, order_id)
        if not order or order.customer_id != customer_id:
            return {
                "action_requested": "customer_support_inquiry",
                "tool_name": "get_customer_order_history",
                "tool_args": {"customer_id": customer_id, "order_id": order_id},
                "action_executed": "blocked_unauthorized_order_access",
                "execution_result": "blocked",
                "summary": "Access denied: Order does not belong to this authenticated customer.",
            }
        order_ctx = {
            "order_id": order.id,
            "order_code": order.order_code,
            "status": order.status,
            "payment_method": order.payment_method,
            "payment_status": order.payment_status,
            "total_amount": order.total_amount,
            "prep_partner": order.prep_partner.store_name if order.prep_partner else "Matching kitchen",
            "delivery_partner": order.delivery_partner.user.full_name if order.delivery_partner else "Not assigned yet",
        }

    hist_res = execute_validated_tool(
        db,
        AGENT_SLUG,
        "get_customer_order_history",
        {"customer_id": customer_id},
        actor_user_id=customer_id,
        actor_role="customer",
        allow_read_only_bypass_mode=True,
    )
    history = hist_res.get("data", {}).get("orders", [])
    category = _classify_category(message_text)

    det_reply = (
        f"Hi {customer.full_name.split()[0]}, "
        + (
            f"your order {order_ctx['order_code']} is currently '{order_ctx['status'].replace('_', ' ')}' "
            f"(Prep hub: {order_ctx['prep_partner']}, Delivery: {order_ctx['delivery_partner']}). "
            if order_ctx
            else f"you have {len(history)} recent order(s) on your VegMitra account. "
        )
    )
    if category == "refund_request" or request_refund_flag:
        det_reply += "Refund & compensation requests require Admin review and approval—we cannot issue automatic refunds directly, so we can queue your request for Ops Admin."
    elif category in {"missing_item", "damaged_packaging", "cutting_issue"}:
        det_reply += "We take fresh-cut quality and hygienic sealing seriously and can log a support ticket with the prep hub details right away."

    approval_req = None
    ticket = None
    if (request_refund_flag or category == "refund_request") and order_ctx:
        approval_req = queue_human_approval(
            db,
            agent_slug=AGENT_SLUG,
            action_type="refund",
            title=f"Customer Refund Request: {order_ctx['order_code']} (₹{order_ctx['total_amount']})",
            description=message_text or "Customer requested refund via AI Support.",
            payload={
                "order_id": order_ctx["order_id"],
                "order_code": order_ctx["order_code"],
                "customer_id": customer_id,
                "reason": message_text,
            },
            estimated_impact_inr=order_ctx["total_amount"],
            requested_by_user_id=customer_id,
            related_order_id=order_ctx["order_id"],
            related_user_id=customer_id,
        )

    if create_ticket_flag or approval_req is not None or category in {"missing_item", "damaged_packaging", "cutting_issue"}:
        ticket = SupportTicket(
            ticket_code=f"TKT-{secrets.token_hex(3).upper()}",
            user_id=customer_id,
            order_id=order_ctx["order_id"] if order_ctx else None,
            category=category,
            subject=payload.get("subject") or f"Support: {category.replace('_', ' ').title()}",
            description=message_text or "Customer support inquiry",
            ai_reply=det_reply,
            status="awaiting_approval" if approval_req else "open",
            escalated_approval_id=approval_req.id if approval_req else None,
            created_by_agent=True,
        )
        db.add(ticket)
        db.flush()

    mode = get_operating_mode(db)
    gemini_out: Dict[str, Any] = {"used_gemini": False, "text": None, "tokens_used": 0, "latency_ms": 0}
    if mode != "ai_disabled":
        decls = get_gemini_declarations_for_tools(["get_customer_order_history"])
        gemini_out = gemini_client.generate_with_tools(
            system_instruction=(
                "You are the VegMitra Customer Support Assistant. Answer politely using ONLY the customer's verified order context. "
                "NEVER reveal OTPs, passwords, or internal partner home addresses, and NEVER promise instant refunds without Admin approval."
            ),
            prompt=f"Customer message: {message_text}\nSelected order: {order_ctx}\nRecent orders: {history[:3]}",
            tool_declarations=decls,
            on_tool_call=lambda name, args: execute_validated_tool(
                db, AGENT_SLUG, name, args, actor_user_id=customer_id, actor_role="customer"
            ),
        )
        if ticket and gemini_out.get("text"):
            ticket.ai_reply = gemini_out["text"]
            db.flush()

    final_reply = gemini_out.get("text") or det_reply
    return {
        "action_requested": f"support_chat:{category}",
        "tool_name": "flag_refund_approval" if approval_req else ("create_support_ticket" if ticket else "get_customer_order_history"),
        "tool_args": {"customer_id": customer_id, "order_id": order_id},
        "action_executed": "queued_refund_approval" if approval_req else ("created_support_ticket" if ticket else "answered_inquiry"),
        "execution_result": "queued_for_approval" if approval_req else ("success" if gemini_out.get("used_gemini") else "fallback_deterministic"),
        "approval_status": "pending" if approval_req else "not_required",
        "approval_request_id": approval_req.id if approval_req else None,
        "summary": final_reply,
        "reply": final_reply,
        "ticket": (
            {
                "id": ticket.id,
                "ticket_code": ticket.ticket_code,
                "category": ticket.category,
                "status": ticket.status,
                "escalated_approval_id": ticket.escalated_approval_id,
            }
            if ticket
            else None
        ),
        "model_used": gemini_out.get("model"),
        "tokens_used": gemini_out.get("tokens_used", 0),
        "latency_ms": gemini_out.get("latency_ms", 0),
    }
