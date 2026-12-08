"""Unified Autonomous Cart Abandonment & Recovery Agent (OBSERVE -> DETECT -> INVESTIGATE -> PLAN -> EXECUTE -> MEASURE)."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ....models import (
    AbandonedCart,
    AIAgent,
    AIAgentExecutionLog,
    CartInvestigation,
)
from ...ai.agent_registry import seed_ai_registry
from .abandonment_detector import detect_abandoned_carts, get_cart_recovery_settings
from .cart_investigator import investigate_abandoned_cart
from .recovery_executor import execute_due_recovery_actions, schedule_recovery_actions
from .recovery_planner import build_personalized_recovery_plan


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def run_cart_recovery_cycle(
    db: Session,
    *,
    now_override: Optional[datetime] = None,
    schedule_immediate_step1: bool = False,
    execute_due_now: bool = True,
    use_gemini: bool = True,
    actor_user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Execute one full idempotent autonomous sweep:
    1. Detect eligible newly abandoned carts.
    2. Investigate each new cart (evidence vs AI hypothesis via Gemini / fallback).
    3. Plan scenario-matched recovery + margin check.
    4. Schedule 1h / 24h actions (suppressing holdouts, opt-outs, and frequency-capped users).
    5. Execute any due scheduled reminders (cancelling purchased/cleared ones first).
    6. Record auditable AIAgentExecutionLog entries (no sensitive customer data).
    """
    seed_ai_registry(db)
    cfg = get_cart_recovery_settings(db)
    mode = cfg["cart_recovery_agent_mode"]
    agent = db.scalar(select(AIAgent).where(AIAgent.slug == "cart_recovery"))

    if mode == "disabled" or (agent and not agent.is_enabled):
        return {
            "status": "disabled",
            "detected_count": 0,
            "investigated_count": 0,
            "scheduled_count": 0,
            "delivered_count": 0,
        }

    if agent:
        agent.operational_state = "active"
        agent.last_executed_at = _utcnow()

    execution_id = f"CR-{uuid.uuid4().hex[:8].upper()}"
    detection = detect_abandoned_carts(db, now_override=now_override)
    detected_carts = detection["detected"]

    investigated_count = 0
    scheduled_count = 0

    for ab in detected_carts:
        # Ensure we don't re-investigate if one already exists
        existing_inv = db.scalar(
            select(CartInvestigation).where(CartInvestigation.abandoned_cart_id == ab.id)
        )
        inv = existing_inv or investigate_abandoned_cart(db, ab.id, use_gemini=use_gemini)
        investigated_count += 1

        plan = build_personalized_recovery_plan(db, ab, inv)
        actions = schedule_recovery_actions(
            db,
            ab,
            plan,
            now_override=now_override,
            schedule_immediate_step1=schedule_immediate_step1,
        )
        scheduled_count += len(actions)

        db.add(
            AIAgentExecutionLog(
                trigger_event="cart_abandonment_detected",
                agent_slug="cart_recovery",
                operating_mode=mode,
                action_requested=f"investigate_and_plan:{ab.cart_ref}",
                tool_name="classify_abandonment_reason",
                tool_args_json=json.dumps(
                    {"execution_id": execution_id, "abandoned_cart_id": ab.id, "holdout": ab.holdout_group}
                ),
                action_executed=f"{inv.suspected_reason} -> {plan['action_type']}",
                execution_result="queued_for_approval" if plan["approval_status"] == "pending" else "success",
                summary=(
                    f"Cart {ab.cart_ref} (₹{ab.cart_value:.0f}) investigated as {inv.suspected_reason} "
                    f"({inv.confidence_score*100:.0f}% conf). Strategy: {plan['action_type']}."
                ),
                reasoning=inv.ai_hypothesis_summary,
                model_used=inv.model_version,
                approval_status=plan["approval_status"],
                approval_request_id=plan["approval_request_id"],
                actor_user_id=actor_user_id,
            )
        )

    exec_stats = {"delivered": 0, "cancelled": 0, "deferred": 0}
    if execute_due_now:
        exec_stats = execute_due_recovery_actions(
            db,
            now_override=now_override,
            bypass_quiet_hours=schedule_immediate_step1,
        )

    if agent:
        agent.operational_state = "idle"
        agent.tasks_processed += max(1, len(detected_carts))
        agent.successful_actions += len(detected_carts) + exec_stats["delivered"]

    db.flush()
    return {
        "status": "completed",
        "execution_id": execution_id,
        "mode": mode,
        "detected_count": len(detected_carts),
        "expired_count": detection["expired"],
        "investigated_count": investigated_count,
        "scheduled_count": scheduled_count,
        "delivered_count": exec_stats["delivered"],
        "cancelled_count": exec_stats["cancelled"],
        "deferred_count": exec_stats["deferred"],
        "detected_ids": detection.get("detected_ids", []),
    }
