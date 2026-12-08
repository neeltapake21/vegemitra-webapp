"""Agent 2: Preparation & Quality Monitoring Agent."""
from __future__ import annotations

from typing import Any, Dict

from sqlalchemy.orm import Session

from ..gemini_client import gemini_client
from ..permission_manager import get_operating_mode
from ..tool_executor import execute_validated_tool, get_gemini_declarations_for_tools


AGENT_SLUG = "preparation_monitoring"


def run_preparation_agent(db: Session, event: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    order_id = int(payload["order_id"])
    mode = get_operating_mode(db)

    delay_res = execute_validated_tool(
        db, AGENT_SLUG, "check_preparation_delay", {"order_id": order_id}, actor_role="system", allow_read_only_bypass_mode=True
    )
    info = delay_res.get("data", {})

    alerts = []
    if info.get("overdue"):
        alerts.append("Preparation deadline overdue.")
    if info.get("storage_temp_alert"):
        alerts.append("Cold-storage temperature outside 1°C-5°C safe band.")

    if alerts and mode == "agentic_mode":
        execute_validated_tool(
            db,
            AGENT_SLUG,
            "notify_admin",
            {
                "title": f"Prep SLA/Storage Alert: {info.get('order_code', order_id)}",
                "message": " ".join(alerts),
                "order_id": order_id,
            },
            actor_role="system",
        )

    det_summary = (
        f"Prep status for {info.get('order_code')}: step={info.get('prep_substage') or info.get('status')}, "
        f"hygiene={'confirmed' if info.get('hygiene_confirmed') else 'pending'}, "
        f"cold_storage={'logged' if info.get('storage_logged') else 'pending'}. "
        + ("ALERTS: " + " ".join(alerts) if alerts else "Checklist and cold-chain SLA on track.")
    )

    gemini_out: Dict[str, Any] = {"used_gemini": False, "text": None, "tokens_used": 0, "latency_ms": 0}
    if mode != "ai_disabled":
        decls = get_gemini_declarations_for_tools(["check_preparation_delay"])
        gemini_out = gemini_client.generate_with_tools(
            system_instruction=(
                "You are the VegMitra Preparation & Quality Monitoring Agent. Remind kitchens of washing, chopping, sealing, and 1°C-5°C storage checks. "
                "Never claim AI certifies food safety."
            ),
            prompt=f"Event: {event}\nVerified checklist state: {info}\nSummarize prep compliance and any corrective action cleanly.",
            tool_declarations=decls,
            on_tool_call=lambda name, args: execute_validated_tool(db, AGENT_SLUG, name, args, actor_role="system"),
        )

    return {
        "action_requested": f"monitor_preparation:{event}",
        "tool_name": "check_preparation_delay",
        "tool_args": {"order_id": order_id},
        "action_executed": "alerted_admin" if (alerts and mode == "agentic_mode") else "audited_prep_state",
        "execution_result": "success" if gemini_out.get("used_gemini") else "fallback_deterministic",
        "summary": gemini_out.get("text") or det_summary,
        "reasoning": det_summary,
        "model_used": gemini_out.get("model"),
        "tokens_used": gemini_out.get("tokens_used", 0),
        "latency_ms": gemini_out.get("latency_ms", 0),
        "checklist_state": info,
    }
