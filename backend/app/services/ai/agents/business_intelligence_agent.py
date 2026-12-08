"""Agent 5: Business Intelligence & Operations Agent."""
from __future__ import annotations

from typing import Any, Dict

from sqlalchemy.orm import Session

from ....services.bi_service import compute_bi_metrics
from ..gemini_client import gemini_client
from ..permission_manager import get_operating_mode
from ..tool_executor import execute_validated_tool, get_gemini_declarations_for_tools


AGENT_SLUG = "business_intelligence"


def run_business_intelligence_agent(db: Session, event: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    mode = get_operating_mode(db)
    bi = compute_bi_metrics(db)
    det_summary = " ".join(bi["deterministic_insights"])

    gemini_out: Dict[str, Any] = {"used_gemini": False, "text": None, "tokens_used": 0, "latency_ms": 0}
    if mode != "ai_disabled":
        decls = get_gemini_declarations_for_tools(["get_daily_revenue", "get_contribution_margin"])
        gemini_out = gemini_client.generate_with_tools(
            system_instruction=(
                "You are the VegMitra Business Intelligence Agent. Explain ONLY the verified numbers provided from backend DB queries. "
                "NEVER invent financial figures, revenues, or margins."
            ),
            prompt=(
                f"Event: {event}\nQuestion/Focus: {payload.get('question', 'Summarize unit economics, demand spikes, and operational bottlenecks')}\n"
                f"Verified BI Snapshot: {bi}\nProvide 3 concise, actionable bullet insights."
            ),
            tool_declarations=decls,
            on_tool_call=lambda name, args: execute_validated_tool(db, AGENT_SLUG, name, args, actor_role="system"),
        )

    return {
        "action_requested": f"generate_bi_insights:{event}",
        "tool_name": "get_contribution_margin",
        "tool_args": {},
        "action_executed": "computed_verified_bi_snapshot",
        "execution_result": "success" if gemini_out.get("used_gemini") else "fallback_deterministic",
        "summary": gemini_out.get("text") or det_summary,
        "reasoning": det_summary,
        "model_used": gemini_out.get("model"),
        "tokens_used": gemini_out.get("tokens_used", 0),
        "latency_ms": gemini_out.get("latency_ms", 0),
        "bi_metrics": bi,
    }
