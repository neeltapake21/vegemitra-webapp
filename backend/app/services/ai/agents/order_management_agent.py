"""Agent 1: Intelligent Order Management Agent."""
from __future__ import annotations

from typing import Any, Dict

from sqlalchemy.orm import Session

from ..gemini_client import gemini_client
from ..permission_manager import get_operating_mode
from ..tool_executor import execute_validated_tool, get_gemini_declarations_for_tools


AGENT_SLUG = "order_management"


def run_order_management_agent(db: Session, event: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    order_id = int(payload["order_id"])
    mode = get_operating_mode(db)

    candidates_res = execute_validated_tool(
        db, AGENT_SLUG, "find_available_partners", {"order_id": order_id}, actor_role="system", allow_read_only_bypass_mode=True
    )
    reassignment_res = execute_validated_tool(
        db, AGENT_SLUG, "recommend_reassignment", {"order_id": order_id}, actor_role="system", allow_read_only_bypass_mode=True
    )

    data = candidates_res.get("data", {})
    candidates = data.get("candidates", [])
    best = candidates[0] if candidates else None
    det_summary = (
        f"Evaluated {len(candidates)} nearby verified prep hub(s) for {data.get('order_code')}. "
        + (f"Recommended {best['store_name']} ({best['distance_km']} km, load {best['active_orders']}/{best['max_active_orders']})." if best else "No online prep hub currently available; queued alert for Ops Admin.")
    )

    rec_res = None
    if best and mode == "agentic_mode":
        rec_res = execute_validated_tool(
            db,
            AGENT_SLUG,
            "recommend_partner",
            {"order_id": order_id, "prep_partner_id": best["prep_partner_id"]},
            actor_role="system",
        )
    elif not best and mode == "agentic_mode":
        execute_validated_tool(
            db,
            AGENT_SLUG,
            "notify_admin",
            {
                "title": f"Order {data.get('order_code', order_id)} Needs Prep Partner",
                "message": "No online verified preparation partner matched automatically. Please inspect Ops dispatch queue.",
                "order_id": order_id,
            },
            actor_role="system",
        )

    gemini_out: Dict[str, Any] = {"used_gemini": False, "text": None, "tokens_used": 0, "latency_ms": 0}
    if mode != "ai_disabled":
        decls = get_gemini_declarations_for_tools(["find_available_partners", "recommend_reassignment"])
        prompt = (
            f"Event: {event}\nOrder context: {data}\nReassignment check: {reassignment_res.get('data')}\n"
            "Provide a concise 2-sentence operational recommendation for partner assignment or SLA watch. Never invent partner IDs or override backend status."
        )
        gemini_out = gemini_client.generate_with_tools(
            system_instruction="You are the VegMitra Intelligent Order Management Agent.",
            prompt=prompt,
            tool_declarations=decls,
            on_tool_call=lambda name, args: execute_validated_tool(db, AGENT_SLUG, name, args, actor_role="system"),
        )

    return {
        "action_requested": f"evaluate_prep_assignment:{event}",
        "tool_name": "recommend_partner" if best else "find_available_partners",
        "tool_args": {"order_id": order_id, "prep_partner_id": best["prep_partner_id"] if best else None},
        "action_executed": "recommended_verified_partner" if best else "flagged_no_partner",
        "execution_result": "success" if gemini_out.get("used_gemini") or best else "fallback_deterministic",
        "summary": gemini_out.get("text") or det_summary,
        "reasoning": (rec_res or {}).get("data", {}).get("reason", det_summary),
        "model_used": gemini_out.get("model"),
        "tokens_used": gemini_out.get("tokens_used", 0),
        "latency_ms": gemini_out.get("latency_ms", 0),
        "recommended_partner": best,
        "reassignment": reassignment_res.get("data"),
    }
