"""Schema-validated, permission-checked backend tool registry for Gemini function calling & deterministic agents."""
from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ...assignment_engine import find_eligible_delivery_partners, find_eligible_prep_partners
from ...maps_service import compute_route
from ...models import (
    DeliveryPartner,
    Order,
    PartnerAssignment,
    PreparationPartner,
    PreparationTask,
    StorageRecord,
    SupportTicket,
    User,
)
from ...services.bi_service import compute_bi_metrics
from ...services.retention_service import compute_customer_rfm_and_churn, dispatch_retention_campaign
from ...ws_manager import create_notification
from .permission_manager import check_tool_permission, queue_human_approval


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


# --- Explicit Tool Input Schemas (Phase 5) ---
class OrderIdInput(BaseModel):
    order_id: int = Field(gt=0)


class PartnerIdInput(BaseModel):
    order_id: int = Field(gt=0)
    prep_partner_id: Optional[int] = Field(default=None, gt=0)


class NotifyAdminInput(BaseModel):
    title: str = Field(min_length=3, max_length=140)
    message: str = Field(min_length=3, max_length=500)
    order_id: Optional[int] = Field(default=None, gt=0)


class RouteEtaInput(BaseModel):
    origin_lat: float = Field(ge=-90, le=90)
    origin_lng: float = Field(ge=-180, le=180)
    dest_lat: float = Field(ge=-90, le=90)
    dest_lng: float = Field(ge=-180, le=180)


class CustomerIdInput(BaseModel):
    customer_id: int = Field(gt=0)


class CouponRecommendInput(BaseModel):
    customer_id: int = Field(gt=0)
    campaign_type: str = Field(pattern="^(reorder_reminder|personalized_bundle|subscription_offer|winback_coupon|feedback_request|support_followup)$")
    message: str = Field(min_length=5, max_length=400)
    discount_pct: float = Field(default=0.0, ge=0.0, le=50.0)


class EmptyInput(BaseModel):
    pass


class CreateSupportTicketInput(BaseModel):
    customer_id: int = Field(gt=0)
    order_id: Optional[int] = Field(default=None, gt=0)
    category: str = Field(default="general", min_length=2, max_length=48)
    subject: str = Field(min_length=3, max_length=160)
    description: str = Field(min_length=5, max_length=1000)


class FlagRefundApprovalInput(BaseModel):
    customer_id: int = Field(gt=0)
    order_id: int = Field(gt=0)
    reason: str = Field(min_length=5, max_length=500)
    estimated_amount_inr: float = Field(ge=0.0)


# --- Tool Implementations (Always backend-validated; NEVER bypass state machine / OTP / RBAC) ---
def _tool_find_available_partners(db: Session, args: OrderIdInput, _ctx: Dict[str, Any]) -> Dict[str, Any]:
    order = db.get(Order, args.order_id)
    if not order:
        return {"error": "Order not found."}
    candidates = find_eligible_prep_partners(db, order)
    return {
        "order_id": order.id,
        "order_code": order.order_code,
        "eligible_count": len(candidates),
        "candidates": [
            {
                "prep_partner_id": p.id,
                "name": p.user.full_name,
                "store_name": p.store_name,
                "locality": p.locality,
                "distance_km": dist,
                "active_orders": p.active_orders_count,
                "max_active_orders": p.max_active_orders,
                "rating_avg": p.rating_avg,
                "can_handle_leafy": p.can_handle_leafy,
            }
            for p, dist in candidates[:5]
        ],
    }


def _tool_recommend_partner(db: Session, args: PartnerIdInput, _ctx: Dict[str, Any]) -> Dict[str, Any]:
    order = db.get(Order, args.order_id)
    if not order:
        return {"error": "Order not found."}
    candidates = find_eligible_prep_partners(db, order)
    if not candidates:
        return {"order_id": order.id, "recommended": None, "reason": "No eligible online verified preparation partner within service radius."}
    chosen, dist = candidates[0]
    if args.prep_partner_id:
        for p, d in candidates:
            if p.id == args.prep_partner_id:
                chosen, dist = p, d
                break
    return {
        "order_id": order.id,
        "recommended": {
            "prep_partner_id": chosen.id,
            "name": chosen.user.full_name,
            "store_name": chosen.store_name,
            "distance_km": dist,
            "active_orders": chosen.active_orders_count,
            "rating_avg": chosen.rating_avg,
        },
        "reason": f"Selected {chosen.store_name} ({dist} km away, {chosen.active_orders_count}/{chosen.max_active_orders} active load, rating {chosen.rating_avg}).",
    }


def _tool_recommend_reassignment(db: Session, args: OrderIdInput, _ctx: Dict[str, Any]) -> Dict[str, Any]:
    order = db.get(Order, args.order_id)
    if not order:
        return {"error": "Order not found."}
    now = _utcnow()
    offered = db.scalar(
        select(PartnerAssignment)
        .where(PartnerAssignment.order_id == order.id, PartnerAssignment.status == "offered")
        .order_by(PartnerAssignment.id.desc())
    )
    is_expired = False
    if offered and offered.expires_at:
        exp = _aware(offered.expires_at)
        is_expired = bool(exp and exp < now)
    return {
        "order_id": order.id,
        "order_code": order.order_code,
        "status": order.status,
        "pending_offer_expired": is_expired,
        "recommendation": "Reassign to next verified online partner via dispatch engine." if is_expired else "Offer still active within SLA window.",
    }


def _tool_check_preparation_delay(db: Session, args: OrderIdInput, _ctx: Dict[str, Any]) -> Dict[str, Any]:
    order = db.get(Order, args.order_id)
    if not order:
        return {"error": "Order not found."}
    task = db.scalar(select(PreparationTask).where(PreparationTask.order_id == order.id))
    storage = db.scalar(select(StorageRecord).where(StorageRecord.order_id == order.id))
    now = _utcnow()
    overdue = False
    if task and task.prep_deadline_at and not task.completed_at:
        overdue = now > _aware(task.prep_deadline_at)
    return {
        "order_id": order.id,
        "order_code": order.order_code,
        "status": order.status,
        "prep_substage": order.prep_substage,
        "hygiene_confirmed": order.hygiene_confirmed,
        "overdue": overdue,
        "storage_logged": bool(storage and storage.is_refrigerated_confirmed),
        "storage_temp_alert": bool(storage and storage.temperature_alert),
    }


def _tool_notify_admin(db: Session, args: NotifyAdminInput, _ctx: Dict[str, Any]) -> Dict[str, Any]:
    admins = db.scalars(select(User).where(User.role == "admin")).all()
    for a in admins:
        create_notification(db, a.id, args.title, args.message, "ai_ops_alert", args.order_id)
    db.flush()
    return {"notified_admins": len(admins), "title": args.title}


def _tool_find_available_riders(db: Session, args: OrderIdInput, _ctx: Dict[str, Any]) -> Dict[str, Any]:
    order = db.get(Order, args.order_id)
    if not order:
        return {"error": "Order not found."}
    candidates = find_eligible_delivery_partners(db, order)
    return {
        "order_id": order.id,
        "order_code": order.order_code,
        "eligible_count": len(candidates),
        "riders": [
            {
                "delivery_partner_id": dp.id,
                "name": dp.user.full_name,
                "vehicle_type": dp.vehicle_type,
                "distance_to_pickup_km": dist,
                "active_deliveries": dp.active_deliveries_count,
                "rating_avg": dp.rating_avg,
            }
            for dp, dist in candidates[:5]
        ],
    }


def _tool_get_route_eta(_db: Session, args: RouteEtaInput, _ctx: Dict[str, Any]) -> Dict[str, Any]:
    return compute_route(args.origin_lat, args.origin_lng, args.dest_lat, args.dest_lng)


def _tool_get_customer_rfm(db: Session, args: CustomerIdInput, _ctx: Dict[str, Any]) -> Dict[str, Any]:
    return compute_customer_rfm_and_churn(db, args.customer_id)


def _tool_get_customer_order_history(db: Session, args: CustomerIdInput, ctx: Dict[str, Any]) -> Dict[str, Any]:
    actor_user_id = ctx.get("actor_user_id")
    actor_role = ctx.get("actor_role", "system")
    if actor_role == "customer" and actor_user_id != args.customer_id:
        return {"error": "Forbidden: Customers may only access their own order history."}
    orders = db.scalars(
        select(Order)
        .options(joinedload(Order.items))
        .where(Order.customer_id == args.customer_id)
        .order_by(Order.created_at.desc())
        .limit(10)
    ).unique().all()
    return {
        "customer_id": args.customer_id,
        "orders": [
            {
                "order_id": o.id,
                "order_code": o.order_code,
                "status": o.status,
                "total_amount": o.total_amount,
                "payment_method": o.payment_method,
                "payment_status": o.payment_status,
                "items": [f"{i.vegetable_name_snapshot} ({i.quantity_label}, {i.cut_preference})" for i in o.items],
                "created_at": o.created_at.isoformat(),
            }
            for o in orders
        ],
    }


def _tool_create_coupon_recommendation(db: Session, args: CouponRecommendInput, ctx: Dict[str, Any]) -> Dict[str, Any]:
    # Major discounts (>12%) MUST enter Human Approval Queue rather than auto-sending!
    if args.discount_pct > 12.0:
        req = queue_human_approval(
            db,
            agent_slug=ctx.get("agent_slug", "customer_retention"),
            action_type="major_discount",
            title=f"Approve {int(args.discount_pct)}% Win-Back Offer for Customer #{args.customer_id}",
            description=args.message,
            payload={
                "customer_id": args.customer_id,
                "campaign_type": args.campaign_type,
                "message": args.message,
                "discount_pct": args.discount_pct,
            },
            estimated_impact_inr=round(args.discount_pct * 3.0, 2),
            requested_by_user_id=ctx.get("actor_user_id"),
            related_user_id=args.customer_id,
        )
        return {"queued_for_approval": True, "approval_request_id": req.id}

    camp = dispatch_retention_campaign(
        db,
        customer_id=args.customer_id,
        campaign_type=args.campaign_type,
        message=args.message,
        discount_pct=args.discount_pct,
        created_by_agent=ctx.get("agent_slug", "customer_retention"),
    )
    return {"campaign_id": camp.id, "status": camp.status, "coupon_code": camp.coupon_code}


def _tool_get_daily_revenue(db: Session, _args: EmptyInput, _ctx: Dict[str, Any]) -> Dict[str, Any]:
    bi = compute_bi_metrics(db)
    return {"order_windows": bi["order_windows"], "top_weekly_vegetables": bi["top_weekly_vegetables"]}


def _tool_get_contribution_margin(db: Session, _args: EmptyInput, _ctx: Dict[str, Any]) -> Dict[str, Any]:
    bi = compute_bi_metrics(db)
    return {"financials": bi["financials"], "operations_sla": bi["operations_sla"]}


def _tool_create_support_ticket(db: Session, args: CreateSupportTicketInput, ctx: Dict[str, Any]) -> Dict[str, Any]:
    actor_user_id = ctx.get("actor_user_id")
    actor_role = ctx.get("actor_role", "system")
    if actor_role == "customer" and actor_user_id != args.customer_id:
        return {"error": "Forbidden: Cannot create ticket on behalf of another customer."}
    ticket = SupportTicket(
        ticket_code=f"TKT-{secrets.token_hex(3).upper()}",
        user_id=args.customer_id,
        order_id=args.order_id,
        category=args.category,
        subject=args.subject,
        description=args.description,
        status="open",
        created_by_agent=True,
    )
    db.add(ticket)
    db.flush()
    return {"ticket_id": ticket.id, "ticket_code": ticket.ticket_code, "status": ticket.status}


def _tool_flag_refund_approval(db: Session, args: FlagRefundApprovalInput, ctx: Dict[str, Any]) -> Dict[str, Any]:
    order = db.get(Order, args.order_id)
    if not order or order.customer_id != args.customer_id:
        return {"error": "Order not found for customer."}
    req = queue_human_approval(
        db,
        agent_slug=ctx.get("agent_slug", "customer_support"),
        action_type="refund",
        title=f"Refund Review: {order.order_code} (₹{args.estimated_amount_inr})",
        description=args.reason,
        payload={
            "order_id": order.id,
            "order_code": order.order_code,
            "customer_id": args.customer_id,
            "reason": args.reason,
        },
        estimated_impact_inr=args.estimated_amount_inr,
        requested_by_user_id=ctx.get("actor_user_id"),
        related_order_id=order.id,
        related_user_id=args.customer_id,
    )
    return {"queued_for_approval": True, "approval_request_id": req.id, "order_code": order.order_code}


TOOL_REGISTRY: Dict[str, Dict[str, Any]] = {
    "find_available_partners": {
        "schema": OrderIdInput,
        "handler": _tool_find_available_partners,
        "description": "Find verified, online preparation partners near an order location.",
    },
    "recommend_partner": {
        "schema": PartnerIdInput,
        "handler": _tool_recommend_partner,
        "description": "Recommend the best verified preparation partner for an order.",
    },
    "recommend_reassignment": {
        "schema": OrderIdInput,
        "handler": _tool_recommend_reassignment,
        "description": "Check if a pending preparation assignment offer expired and needs reassignment.",
    },
    "check_preparation_delay": {
        "schema": OrderIdInput,
        "handler": _tool_check_preparation_delay,
        "description": "Check preparation task SLA deadline, checklist progress, and cold-storage compliance.",
    },
    "notify_admin": {
        "schema": NotifyAdminInput,
        "handler": _tool_notify_admin,
        "description": "Send operational alert notification to Admin users.",
    },
    "find_available_riders": {
        "schema": OrderIdInput,
        "handler": _tool_find_available_riders,
        "description": "Find verified, online delivery partners near the preparation partner pickup hub.",
    },
    "get_route_eta": {
        "schema": RouteEtaInput,
        "handler": _tool_get_route_eta,
        "description": "Compute route distance in km and travel ETA minutes between origin and destination.",
    },
    "get_customer_rfm": {
        "schema": CustomerIdInput,
        "handler": _tool_get_customer_rfm,
        "description": "Compute customer RFM scores, behavioral friction stats, CLV, and churn risk.",
    },
    "get_customer_order_history": {
        "schema": CustomerIdInput,
        "handler": _tool_get_customer_order_history,
        "description": "Retrieve authorized customer recent order history and item breakdown.",
    },
    "create_coupon_recommendation": {
        "schema": CouponRecommendInput,
        "handler": _tool_create_coupon_recommendation,
        "description": "Send consent-checked win-back or reorder campaign; >12% requires Admin approval.",
    },
    "get_daily_revenue": {
        "schema": EmptyInput,
        "handler": _tool_get_daily_revenue,
        "description": "Get verified daily/weekly/monthly GMV and top vegetable demand from DB.",
    },
    "get_contribution_margin": {
        "schema": EmptyInput,
        "handler": _tool_get_contribution_margin,
        "description": "Get verified unit contribution margin, costs, and SLA performance.",
    },
    "create_support_ticket": {
        "schema": CreateSupportTicketInput,
        "handler": _tool_create_support_ticket,
        "description": "Create an auditable customer support ticket linked to user/order.",
    },
    "flag_refund_approval": {
        "schema": FlagRefundApprovalInput,
        "handler": _tool_flag_refund_approval,
        "description": "Submit a customer refund request to the Admin Human Approval Queue (never auto-refunds).",
    },
}


def get_gemini_declarations_for_tools(tool_names: List[str]) -> List[Dict[str, Any]]:
    decls = []
    for name in tool_names:
        spec = TOOL_REGISTRY.get(name)
        if not spec:
            continue
        decls.append(
            {
                "name": name,
                "description": spec["description"],
                "parameters": spec["schema"].model_json_schema(),
            }
        )
    return decls


def execute_validated_tool(
    db: Session,
    agent_slug: str,
    tool_name: str,
    raw_args: Dict[str, Any],
    actor_user_id: Optional[int] = None,
    actor_role: str = "system",
    allow_read_only_bypass_mode: bool = False,
) -> Dict[str, Any]:
    """Validate input schema, check permission + operating mode, execute, and return structured status."""
    spec = TOOL_REGISTRY.get(tool_name)
    if not spec:
        return {"ok": False, "status": "blocked", "error": f"Unknown tool '{tool_name}'."}

    try:
        validated = spec["schema"](**(raw_args or {}))
    except ValidationError as exc:
        return {"ok": False, "status": "blocked", "error": f"Invalid tool arguments: {exc.errors()[0].get('msg')}"}

    allowed, risk_level, reason = check_tool_permission(db, agent_slug, tool_name, actor_role=actor_role)
    if not allowed and not (allow_read_only_bypass_mode and risk_level == "read_only"):
        return {
            "ok": False,
            "status": "queued_for_approval" if "approval" in reason.lower() else "blocked",
            "risk_level": risk_level,
            "error": reason,
        }

    ctx = {
        "agent_slug": agent_slug,
        "actor_user_id": actor_user_id,
        "actor_role": actor_role,
    }
    handler: Callable[[Session, Any, Dict[str, Any]], Dict[str, Any]] = spec["handler"]
    res = handler(db, validated, ctx)
    if "error" in res:
        return {"ok": False, "status": "error", "error": res["error"]}
    return {"ok": True, "status": "success", "risk_level": risk_level, "data": res}
