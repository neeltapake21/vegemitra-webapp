"""Centralized AI Orchestrator coordinating all 6 agents, modes, permissions, and immutable audit logs."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import AIAgent, AIAgentExecutionLog
from .agent_registry import seed_ai_registry
from .agents.business_intelligence_agent import run_business_intelligence_agent
from .agents.customer_retention_agent import run_customer_retention_agent
from .agents.customer_support_agent import run_customer_support_agent
from .agents.delivery_optimization_agent import run_delivery_optimization_agent
from .agents.order_management_agent import run_order_management_agent
from .agents.preparation_agent import run_preparation_agent
from .permission_manager import get_operating_mode, redact_sensitive


AGENT_RUNNERS: Dict[str, Callable[[Session, str, Dict[str, Any]], Dict[str, Any]]] = {
    "order_management": run_order_management_agent,
    "preparation_monitoring": run_preparation_agent,
    "delivery_optimization": run_delivery_optimization_agent,
    "customer_retention": run_customer_retention_agent,
    "business_intelligence": run_business_intelligence_agent,
    "customer_support": run_customer_support_agent,
}

EVENT_TO_AGENT: Dict[str, str] = {
    "order_placed": "order_management",
    "order_assignment_timeout_check": "order_management",
    "prep_accepted": "preparation_monitoring",
    "prep_step_updated": "preparation_monitoring",
    "ready_for_pickup": "delivery_optimization",
    "delivery_delay_check": "delivery_optimization",
    "order_delivered": "customer_retention",
    "retention_sweep": "customer_retention",
    "bi_analysis_requested": "business_intelligence",
    "customer_support_message": "customer_support",
}


def dispatch_agent_event(
    db: Session,
    event: str,
    payload: Optional[Dict[str, Any]] = None,
    *,
    agent_slug_override: Optional[str] = None,
    actor_user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Route a verified business event to its agent, enforce mode/enablement, execute safely, and audit log."""
    seed_ai_registry(db)
    payload_dict = dict(payload or {})
    agent_slug = agent_slug_override or EVENT_TO_AGENT.get(event)
    if not agent_slug or agent_slug not in AGENT_RUNNERS:
        raise ValueError(f"No agent registered for event '{event}'.")

    mode = get_operating_mode(db)
    agent = db.scalar(select(AIAgent).where(AIAgent.slug == agent_slug))
    now = datetime.now(timezone.utc)
    order_id = payload_dict.get("order_id")

    if agent and not agent.is_enabled:
        log = AIAgentExecutionLog(
            trigger_event=event,
            agent_slug=agent_slug,
            operating_mode=mode,
            action_requested=f"handle:{event}",
            tool_name=None,
            tool_args_json=json.dumps(redact_sensitive(payload_dict)),
            action_executed="skipped_agent_disabled",
            execution_result="blocked",
            summary=f"Agent '{agent.name}' is disabled by Admin; deterministic backend logic handled workflow.",
            approval_status="not_required",
            actor_user_id=actor_user_id,
            related_order_id=int(order_id) if order_id else None,
        )
        db.add(log)
        db.flush()
        return {"status": "blocked", "reason": "agent_disabled", "log_id": log.id, "summary": log.summary}

    if agent:
        agent.operational_state = "active"
        agent.tasks_processed += 1
        agent.last_executed_at = now

    try:
        result = AGENT_RUNNERS[agent_slug](db, event, payload_dict)
        exec_res = result.get("execution_result", "success")
        if agent:
            agent.operational_state = "idle"
            if exec_res == "error":
                agent.failed_actions += 1
            else:
                agent.successful_actions += 1
                agent.last_error = None

        log = AIAgentExecutionLog(
            trigger_event=event,
            agent_slug=agent_slug,
            operating_mode=mode,
            action_requested=str(result.get("action_requested", event))[:140],
            tool_name=result.get("tool_name"),
            tool_args_json=json.dumps(redact_sensitive(result.get("tool_args", payload_dict))),
            action_executed=str(result.get("action_executed", "completed"))[:140],
            execution_result=exec_res,
            summary=str(result.get("summary", ""))[:2000],
            reasoning=str(result.get("reasoning", ""))[:2000] if result.get("reasoning") else None,
            model_used=result.get("model_used"),
            tokens_used=int(result.get("tokens_used", 0) or 0),
            latency_ms=int(result.get("latency_ms", 0) or 0),
            approval_status=str(result.get("approval_status", "not_required")),
            approval_request_id=result.get("approval_request_id"),
            actor_user_id=actor_user_id,
            related_order_id=int(order_id) if order_id else None,
        )
        db.add(log)
        db.flush()
        result["log_id"] = log.id
        result["operating_mode"] = mode
        return result
    except Exception as exc:
        err_str = f"{type(exc).__name__}: {str(exc)[:220]}"
        if agent:
            agent.operational_state = "error"
            agent.failed_actions += 1
            agent.last_error = err_str
        log = AIAgentExecutionLog(
            trigger_event=event,
            agent_slug=agent_slug,
            operating_mode=mode,
            action_requested=f"handle:{event}",
            tool_name=None,
            tool_args_json=json.dumps(redact_sensitive(payload_dict)),
            action_executed="agent_exception_fallback",
            execution_result="error",
            summary="Agent execution encountered an internal error; deterministic core workflow unaffected.",
            error_detail=err_str,
            approval_status="not_required",
            actor_user_id=actor_user_id,
            related_order_id=int(order_id) if order_id else None,
        )
        db.add(log)
        db.flush()
        return {"status": "error", "error": err_str, "log_id": log.id}
