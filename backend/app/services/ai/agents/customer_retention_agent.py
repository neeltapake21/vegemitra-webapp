"""Agent 4: Customer Retention & Churn Prediction Agent."""
from __future__ import annotations

from typing import Any, Dict

from sqlalchemy import select
from sqlalchemy.orm import Session

from ....models import User
from ..gemini_client import gemini_client
from ..permission_manager import get_operating_mode
from ..tool_executor import execute_validated_tool, get_gemini_declarations_for_tools


AGENT_SLUG = "customer_retention"


def run_customer_retention_agent(db: Session, event: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    mode = get_operating_mode(db)
    customer_id = payload.get("customer_id")
    auto_dispatch = bool(payload.get("auto_dispatch", False))

    if customer_id:
        rfm_res = execute_validated_tool(
            db, AGENT_SLUG, "get_customer_rfm", {"customer_id": int(customer_id)}, actor_role="system", allow_read_only_bypass_mode=True
        )
        profiles = [rfm_res["data"]] if rfm_res.get("ok") else []
    else:
        custs = db.scalars(select(User).where(User.role == "customer").order_by(User.id.asc())).all()
        profiles = []
        for u in custs:
            r = execute_validated_tool(
                db, AGENT_SLUG, "get_customer_rfm", {"customer_id": u.id}, actor_role="system", allow_read_only_bypass_mode=True
            )
            if r.get("ok"):
                profiles.append(r["data"])

    at_risk = [p for p in profiles if p["churn_risk"]["risk_level"] in {"High Risk", "Inactive / Potentially Lost", "Medium Risk"}]
    dispatched = []
    if auto_dispatch and mode == "agentic_mode":
        for p in at_risk:
            recs = p["churn_risk"].get("recommended_actions", [])
            if not recs:
                continue
            top_rec = recs[0]
            if top_rec["campaign_type"] in {"winback_coupon", "reorder_reminder", "subscription_offer"}:
                c_res = execute_validated_tool(
                    db,
                    AGENT_SLUG,
                    "create_coupon_recommendation",
                    {
                        "customer_id": p["user_id"],
                        "campaign_type": top_rec["campaign_type"],
                        "message": f"Hi {p['full_name']}, {top_rec['title']} — ready in 45 mins fresh from your local clean hub.",
                        "discount_pct": float(top_rec.get("discount_pct", 0.0)),
                    },
                    actor_role="system",
                )
                dispatched.append({"user_id": p["user_id"], "result": c_res})

    det_summary = (
        f"Evaluated {len(profiles)} customer profile(s) via RFM & behavioral churn rules. "
        f"At-risk/medium customers identified: {len(at_risk)}. Campaigns processed: {len(dispatched)}."
    )

    gemini_out: Dict[str, Any] = {"used_gemini": False, "text": None, "tokens_used": 0, "latency_ms": 0}
    if mode != "ai_disabled":
        decls = get_gemini_declarations_for_tools(["get_customer_rfm", "get_customer_order_history"])
        snapshot = [
            {
                "user_id": p["user_id"],
                "name": p["full_name"],
                "rfm": p["rfm"],
                "risk": p["churn_risk"]["risk_level"],
                "score": p["churn_risk"]["risk_score"],
                "days_since_last": p["days_since_last_order"],
                "open_complaints": p["open_complaints_count"],
                "preferred_vegetables": p["preferred_vegetables"][:3],
            }
            for p in profiles[:8]
        ]
        gemini_out = gemini_client.generate_with_tools(
            system_instruction=(
                "You are the VegMitra Customer Retention Agent. Analyze RFM & churn risk accurately without inventing stats. "
                "Do not recommend aggressive discounting when unresolved complaints exist."
            ),
            prompt=f"Event: {event}\nVerified customer retention profiles: {snapshot}\nSummarize retention priorities cleanly.",
            tool_declarations=decls,
            on_tool_call=lambda name, args: execute_validated_tool(db, AGENT_SLUG, name, args, actor_role="system"),
        )

    return {
        "action_requested": f"evaluate_customer_retention:{event}",
        "tool_name": "get_customer_rfm",
        "tool_args": {"customer_id": customer_id} if customer_id else {"scope": "all_customers"},
        "action_executed": "rfm_churn_scored_and_recommended",
        "execution_result": "success" if gemini_out.get("used_gemini") else "fallback_deterministic",
        "summary": gemini_out.get("text") or det_summary,
        "reasoning": det_summary,
        "model_used": gemini_out.get("model"),
        "tokens_used": gemini_out.get("tokens_used", 0),
        "latency_ms": gemini_out.get("latency_ms", 0),
        "at_risk_count": len(at_risk),
        "campaigns_triggered": dispatched,
    }
