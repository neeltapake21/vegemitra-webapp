"""FreshKart / VegMitra AI Control Center, Retention & BI Ops Router (Admin-only)."""
from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import AIAgent, AIAgentExecutionLog, AIApprovalRequest, OTPAuditLog, PlatformSetting, User
from ..schemas import (
    AIAgentRunRequest,
    AIAgentToggleRequest,
    AIApprovalDecisionRequest,
    AIOperatingModeRequest,
    RetentionCampaignCreateRequest,
    RetentionConfigUpdateRequest,
)
from ..security import require_roles
from ..services.ai.agent_orchestrator import dispatch_agent_event
from ..services.ai.agent_registry import list_registered_agents, seed_ai_registry
from ..services.ai.gemini_client import gemini_client
from ..services.ai.permission_manager import get_operating_mode, process_human_approval, queue_human_approval, set_operating_mode
from ..services.bi_service import compute_bi_metrics
from ..services.retention_service import (
    compute_retention_overview,
    dispatch_retention_campaign,
    ensure_default_churn_settings,
)

router = APIRouter(prefix="/api/ai", tags=["AI Control Center & Analytics"])


@router.get("/control-center")
def get_ai_control_center(
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    seed_ai_registry(db)
    db.commit()

    agents = list_registered_agents(db)
    mode = get_operating_mode(db)
    logs = db.scalars(
        select(AIAgentExecutionLog).order_by(AIAgentExecutionLog.created_at.desc()).limit(60)
    ).all()
    approvals = db.scalars(
        select(AIApprovalRequest).order_by(AIApprovalRequest.created_at.desc()).limit(40)
    ).all()
    otp_audits = db.scalars(
        select(OTPAuditLog).order_by(OTPAuditLog.created_at.desc()).limit(30)
    ).all()

    return {
        "gemini_status": gemini_client.get_status(),
        "operating_mode": mode,
        "operating_modes_available": [
            {"id": "ai_disabled", "label": "AI Disabled", "detail": "Deterministic backend logic only."},
            {"id": "ai_assisted", "label": "AI Assisted", "detail": "Gemini analyzes & recommends; humans/rules decide execution."},
            {"id": "agentic_mode", "label": "Agentic Mode", "detail": "Authorized agents auto-execute validated low-risk tools; sensitive actions queue for Admin approval."},
            {"id": "admin_approval_required", "label": "Admin Approval Required", "detail": "All mutating agent tool actions held for Admin approval."},
        ],
        "agents": agents,
        "execution_logs": [
            {
                "id": l.id,
                "trigger_event": l.trigger_event,
                "agent_slug": l.agent_slug,
                "operating_mode": l.operating_mode,
                "action_requested": l.action_requested,
                "tool_name": l.tool_name,
                "tool_args": json.loads(l.tool_args_json) if l.tool_args_json else None,
                "action_executed": l.action_executed,
                "execution_result": l.execution_result,
                "summary": l.summary,
                "reasoning": l.reasoning,
                "model_used": l.model_used,
                "tokens_used": l.tokens_used,
                "latency_ms": l.latency_ms,
                "approval_status": l.approval_status,
                "approval_request_id": l.approval_request_id,
                "error_detail": l.error_detail,
                "related_order_id": l.related_order_id,
                "created_at": l.created_at.isoformat(),
            }
            for l in logs
        ],
        "approvals": [
            {
                "id": a.id,
                "agent_slug": a.agent_slug,
                "action_type": a.action_type,
                "title": a.title,
                "description": a.description,
                "payload": json.loads(a.payload_json or "{}"),
                "estimated_impact_inr": a.estimated_impact_inr,
                "status": a.status,
                "review_note": a.review_note,
                "related_order_id": a.related_order_id,
                "related_user_id": a.related_user_id,
                "created_at": a.created_at.isoformat(),
                "reviewed_at": a.reviewed_at.isoformat() if a.reviewed_at else None,
            }
            for a in approvals
        ],
        "otp_audit_logs": [
            {
                "id": o.id,
                "otp_stage": o.otp_stage,
                "order_id": o.order_id,
                "event_type": o.event_type,
                "detail": o.detail,
                "created_at": o.created_at.isoformat(),
            }
            for o in otp_audits
        ],
    }


@router.post("/operating-mode")
def update_operating_mode(
    payload: AIOperatingModeRequest,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    seed_ai_registry(db)
    prev_mode = get_operating_mode(db)
    try:
        new_mode = set_operating_mode(db, payload.mode, user)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    db.add(
        AIAgentExecutionLog(
            trigger_event="admin_mode_switch",
            agent_slug="control_center",
            operating_mode=new_mode,
            action_requested=f"switch_operating_mode:{prev_mode}->{new_mode}",
            tool_name="set_operating_mode",
            tool_args_json=json.dumps({"previous_mode": prev_mode, "new_mode": new_mode}),
            action_executed=f"operating_mode_set:{new_mode}",
            execution_result="success",
            summary=f"Admin {user.full_name} switched AI Control Center mode from '{prev_mode}' to '{new_mode}'.",
            approval_status="approved",
            actor_user_id=user.id,
        )
    )
    db.commit()
    return {"operating_mode": new_mode, "message": f"AI operating mode updated to {new_mode}."}


@router.post("/agents/{slug}/toggle")
def toggle_agent(
    slug: str,
    payload: AIAgentToggleRequest,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    seed_ai_registry(db)
    agent = db.scalar(select(AIAgent).where(AIAgent.slug == slug))
    if not agent:
        raise HTTPException(status_code=404, detail="AI Agent not found.")
    agent.is_enabled = payload.is_enabled
    agent.operational_state = "idle" if payload.is_enabled else "disabled"
    db.add(
        AIAgentExecutionLog(
            trigger_event="admin_agent_toggle",
            agent_slug=slug,
            operating_mode=get_operating_mode(db),
            action_requested=f"set_enabled:{payload.is_enabled}",
            action_executed=f"agent_{'enabled' if payload.is_enabled else 'disabled'}",
            execution_result="success",
            summary=f"Admin {user.full_name} {'enabled' if payload.is_enabled else 'disabled'} {agent.name}.",
            approval_status="approved",
            actor_user_id=user.id,
        )
    )
    db.commit()
    return {"slug": agent.slug, "is_enabled": agent.is_enabled, "operational_state": agent.operational_state}


@router.post("/agents/{slug}/run")
def run_agent_manually(
    slug: str,
    payload: AIAgentRunRequest,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    default_events = {
        "order_management": "order_assignment_timeout_check",
        "preparation_monitoring": "prep_step_updated",
        "delivery_optimization": "delivery_delay_check",
        "customer_retention": "retention_sweep",
        "business_intelligence": "bi_analysis_requested",
        "customer_support": "customer_support_message",
    }
    event_name = payload.event or default_events.get(slug)
    if not event_name:
        raise HTTPException(status_code=404, detail="Unknown agent slug.")
    try:
        res = dispatch_agent_event(
            db,
            event_name,
            payload.payload,
            agent_slug_override=slug,
            actor_user_id=user.id,
        )
        db.commit()
        return {"result": res}
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/approvals/{approval_id}/decide")
def decide_human_approval(
    approval_id: int,
    payload: AIApprovalDecisionRequest,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    try:
        req = process_human_approval(db, approval_id, user, payload.decision, payload.note)
        db.add(
            AIAgentExecutionLog(
                trigger_event="admin_approval_decision",
                agent_slug=req.agent_slug,
                operating_mode=get_operating_mode(db),
                action_requested=f"approval:{req.action_type}:{req.id}",
                action_executed=f"{payload.decision}:{req.status}",
                execution_result="success",
                summary=f"Admin {user.full_name} marked approval #{req.id} ({req.title}) as '{req.status}'.",
                approval_status="approved" if payload.decision == "approve" else "rejected",
                approval_request_id=req.id,
                actor_user_id=user.id,
                related_order_id=req.related_order_id,
            )
        )
        db.commit()
        return {"id": req.id, "status": req.status, "message": f"Approval request #{req.id} {req.status}."}
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc))
    except (PermissionError, ValueError) as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/retention/overview")
def get_retention_dashboard(
    period_days: int = Query(default=30, ge=7, le=365),
    _user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    overview = compute_retention_overview(db, period_days=period_days)
    db.commit()
    return overview


@router.post("/retention/config")
def update_retention_config(
    payload: RetentionConfigUpdateRequest,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    ensure_default_churn_settings(db)
    updates = {
        "churn_medium_days": payload.churn_medium_days,
        "churn_high_days": payload.churn_high_days,
        "churn_inactive_days": payload.churn_inactive_days,
        "winback_default_discount_pct": payload.winback_default_discount_pct,
    }
    for k, v in updates.items():
        if v is not None:
            row = db.get(PlatformSetting, k)
            if row:
                row.value = str(v)
    db.commit()
    return compute_retention_overview(db, period_days=30)


@router.post("/retention/campaigns")
def trigger_retention_campaign(
    payload: RetentionCampaignCreateRequest,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    # Major discounts (>15%) require explicit approval queue if triggered agentically; admin direct <= 25% ok, > 25% queued
    if payload.discount_pct > 25.0:
        req = queue_human_approval(
            db,
            agent_slug="customer_retention",
            action_type="major_discount",
            title=f"Approve {int(payload.discount_pct)}% Retention Coupon for Customer #{payload.customer_id}",
            description=payload.message,
            payload=payload.model_dump(),
            estimated_impact_inr=round(payload.discount_pct * 3.0, 2),
            requested_by_user_id=user.id,
            related_user_id=payload.customer_id,
        )
        db.commit()
        return {"queued_for_approval": True, "approval_request_id": req.id, "message": "Discount >25% queued for Human Approval."}

    camp = dispatch_retention_campaign(
        db,
        customer_id=payload.customer_id,
        campaign_type=payload.campaign_type,
        message=payload.message,
        discount_pct=payload.discount_pct,
        created_by_agent="admin_retention_ops",
    )
    db.commit()
    return {
        "campaign": {
            "id": camp.id,
            "customer_id": camp.customer_id,
            "status": camp.status,
            "coupon_code": camp.coupon_code,
            "discount_pct": camp.discount_pct,
        }
    }


@router.get("/bi/overview")
def get_bi_dashboard(
    question: Optional[str] = Query(default=None),
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    bi = compute_bi_metrics(db)
    agent_out = None
    if question:
        agent_out = dispatch_agent_event(
            db,
            "bi_analysis_requested",
            {"question": question},
            actor_user_id=user.id,
        )
    db.commit()
    return {
        "bi": bi,
        "agent_insight": agent_out,
    }
