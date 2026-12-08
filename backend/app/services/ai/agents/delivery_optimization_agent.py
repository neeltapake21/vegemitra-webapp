"""Agent 3: Smart Delivery Optimization Agent."""
from __future__ import annotations

from typing import Any, Dict

from sqlalchemy.orm import Session

from ....models import Order
from ..gemini_client import gemini_client
from ..permission_manager import get_operating_mode
from ..tool_executor import execute_validated_tool, get_gemini_declarations_for_tools


AGENT_SLUG = "delivery_optimization"


def run_delivery_optimization_agent(db: Session, event: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    order_id = int(payload["order_id"])
    mode = get_operating_mode(db)

    riders_res = execute_validated_tool(
        db, AGENT_SLUG, "find_available_riders", {"order_id": order_id}, actor_role="system", allow_read_only_bypass_mode=True
    )
    info = riders_res.get("data", {})
    riders = info.get("riders", [])
    top_rider = riders[0] if riders else None

    order = db.get(Order, order_id)
    route_info = None
    if order and order.prep_partner:
        eta_res = execute_validated_tool(
            db,
            AGENT_SLUG,
            "get_route_eta",
            {
                "origin_lat": order.prep_partner.lat,
                "origin_lng": order.prep_partner.lng,
                "dest_lat": order.delivery_lat,
                "dest_lng": order.delivery_lng,
            },
            actor_role="system",
            allow_read_only_bypass_mode=True,
        )
        route_info = eta_res.get("data")

    det_summary = (
        f"Evaluated {len(riders)} online verified rider(s) for {info.get('order_code')}. "
        + (
            f"Best rider: {top_rider['name']} ({top_rider['vehicle_type']}, {top_rider['distance_to_pickup_km']} km to pickup)."
            if top_rider
            else "No online riders currently nearby."
        )
        + (f" Trip ETA: ~{route_info['duration_minutes']} mins ({route_info['distance_km']} km, mode={route_info['mode']})." if route_info else "")
    )

    if not riders and mode == "agentic_mode":
        execute_validated_tool(
            db,
            AGENT_SLUG,
            "notify_admin",
            {
                "title": f"No Nearby Rider for {info.get('order_code', order_id)}",
                "message": "Order marked Ready for Pickup but no verified online riders found in zone.",
                "order_id": order_id,
            },
            actor_role="system",
        )

    gemini_out: Dict[str, Any] = {"used_gemini": False, "text": None, "tokens_used": 0, "latency_ms": 0}
    if mode != "ai_disabled":
        decls = get_gemini_declarations_for_tools(["find_available_riders", "get_route_eta"])
        gemini_out = gemini_client.generate_with_tools(
            system_instruction="You are the VegMitra Smart Delivery Optimization Agent. Recommend rider selection & ETA watch cleanly without simulating GPS coordinates or overriding OTP verification.",
            prompt=f"Event: {event}\nRider pool: {info}\nRoute info: {route_info}\nProvide concise dispatch guidance.",
            tool_declarations=decls,
            on_tool_call=lambda name, args: execute_validated_tool(db, AGENT_SLUG, name, args, actor_role="system"),
        )

    return {
        "action_requested": f"optimize_delivery_dispatch:{event}",
        "tool_name": "find_available_riders",
        "tool_args": {"order_id": order_id},
        "action_executed": "recommended_rider" if top_rider else "flagged_rider_shortage",
        "execution_result": "success" if gemini_out.get("used_gemini") or top_rider else "fallback_deterministic",
        "summary": gemini_out.get("text") or det_summary,
        "reasoning": det_summary,
        "model_used": gemini_out.get("model"),
        "tokens_used": gemini_out.get("tokens_used", 0),
        "latency_ms": gemini_out.get("latency_ms", 0),
        "recommended_rider": top_rider,
        "route_eta": route_info,
    }
