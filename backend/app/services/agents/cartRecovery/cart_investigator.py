"""Phase 2: Evidence-backed Cart Investigation Agent + Scoped Gemini Function Calling."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ....helpers import get_delivery_fee_config
from ....models import (
    AbandonedCart,
    CartEvent,
    CartInvestigation,
    Order,
    Payment,
    RecoveryFeedback,
    ShoppingCartSession,
    Vegetable,
)
from ...ai.gemini_client import gemini_client

REASON_CATEGORIES = {
    "DELIVERY_COST_CONCERN",
    "PAYMENT_FAILURE",
    "PRODUCT_UNAVAILABLE",
    "DELIVERY_TIME_CONCERN",
    "PRICE_CONCERN",
    "CHECKOUT_ERROR",
    "GENERAL_BROWSING",
    "REPEATED_ABANDONMENT",
    "UNKNOWN",
}


class CartIdInput(BaseModel):
    abandoned_cart_id: int = Field(gt=0)


def _gather_observed_signals(db: Session, ab: AbandonedCart) -> Dict[str, Any]:
    sess = db.get(ShoppingCartSession, ab.cart_session_id)
    events = db.scalars(
        select(CartEvent)
        .where(CartEvent.cart_session_id == ab.cart_session_id)
        .order_by(CartEvent.created_at.asc())
    ).all()

    event_types = [e.event_type for e in events]
    base_delivery, free_above = get_delivery_fee_config(db)

    try:
        items_snapshot = json.loads(sess.items_snapshot_json if sess else "[]")
    except Exception:
        items_snapshot = []

    # C. Real-time stock / availability check & genuine alternatives
    unavailable_items: List[Dict[str, Any]] = []
    available_alternatives: List[Dict[str, Any]] = []
    for item in items_snapshot:
        vid = item.get("vegetable_id")
        veg = db.get(Vegetable, int(vid)) if vid else None
        if veg and not veg.is_available:
            unavailable_items.append({"vegetable_id": veg.id, "name": veg.english_name})
            alts = db.scalars(
                select(Vegetable)
                .where(
                    Vegetable.category_id == veg.category_id,
                    Vegetable.is_available.is_(True),
                    Vegetable.id != veg.id,
                )
                .limit(2)
            ).all()
            for alt in alts:
                available_alternatives.append(
                    {
                        "replaces": veg.english_name,
                        "vegetable_id": alt.id,
                        "name": alt.english_name,
                        "base_price_250g": alt.base_price_250g,
                    }
                )

    # B. Actual gateway payment failure check (NEVER infer from inactivity)
    failed_payments = 0
    if "PAYMENT_FAILED" in event_types:
        failed_payments += event_types.count("PAYMENT_FAILED")
    if ab.customer_id and sess:
        db_failed_orders = db.scalars(
            select(Order).where(
                Order.customer_id == ab.customer_id,
                Order.status == "payment_failed",
                Order.created_at >= sess.created_at,
            )
        ).all()
        failed_payments += len(db_failed_orders)

    # F. Checkout usability / validation error events
    checkout_errors: List[str] = []
    price_signals = 0
    delivery_time_signals = 0
    for ev in events:
        try:
            ed = json.loads(ev.event_data_json or "{}")
        except Exception:
            ed = {}
        if ed.get("validation_error") or ed.get("api_error") or ed.get("address_error"):
            checkout_errors.append(str(ed.get("validation_error") or ed.get("api_error") or ed.get("address_error")))
        if ed.get("coupon_rejected") or ed.get("price_increased"):
            price_signals += 1
        if ed.get("slot_unavailable") or ed.get("eta_exceeded_preference"):
            delivery_time_signals += 1

    # G. Customer history & repeated abandonments
    past_orders_count = 0
    past_abandonments_count = 0
    if ab.customer_id:
        past_orders_count = len(
            db.scalars(
                select(Order.id).where(
                    Order.customer_id == ab.customer_id,
                    Order.status.notin_(["cancelled", "payment_failed"]),
                )
            ).all()
        )
        past_abandonments_count = len(
            db.scalars(
                select(AbandonedCart.id).where(
                    AbandonedCart.customer_id == ab.customer_id,
                    AbandonedCart.id != ab.id,
                )
            ).all()
        )

    # Voluntary feedback if any
    feedbacks = db.scalars(
        select(RecoveryFeedback)
        .where(
            (RecoveryFeedback.abandoned_cart_id == ab.id)
            | (RecoveryFeedback.cart_session_id == ab.cart_session_id)
        )
        .order_by(RecoveryFeedback.created_at.desc())
    ).all()

    delivery_fee_seen = sess.delivery_fee_seen if sess else None
    if delivery_fee_seen is None and "DELIVERY_FEE_DISPLAYED" in event_types:
        delivery_fee_seen = 0.0 if ab.cart_value >= free_above else base_delivery

    delivery_fee_ratio = round((delivery_fee_seen or 0.0) / max(1.0, ab.cart_value), 3)

    observed_facts: List[str] = []
    if items_snapshot:
        observed_facts.append(f"Customer added {ab.product_summary} (cart value ₹{ab.cart_value:.2f}).")
    if "CHECKOUT_STARTED" in event_types:
        observed_facts.append("Customer started checkout.")
    else:
        observed_facts.append("Customer did not start checkout after adding items.")
    if "DELIVERY_FEE_DISPLAYED" in event_types:
        observed_facts.append(
            f"Delivery fee ₹{(delivery_fee_seen or 0.0):.0f} was displayed (free delivery threshold: ₹{free_above:.0f})."
        )
    if failed_payments > 0:
        observed_facts.append(f"Payment gateway recorded {failed_payments} explicit payment failure(s).")
    elif "PAYMENT_INITIATED" not in event_types:
        observed_facts.append("No payment attempt occurred.")
    if unavailable_items:
        observed_facts.append(
            "Unavailable item(s) detected: " + ", ".join(u["name"] for u in unavailable_items)
        )
    if checkout_errors:
        observed_facts.append("Checkout friction recorded: " + "; ".join(checkout_errors[:2]))
    if delivery_time_signals > 0:
        observed_facts.append("Customer encountered delivery slot or ETA mismatch signal.")
    if feedbacks:
        observed_facts.append(f"Customer submitted feedback: '{feedbacks[0].selected_reason}'.")

    return {
        "abandoned_cart_id": ab.id,
        "cart_ref": ab.cart_ref,
        "cart_value": ab.cart_value,
        "base_delivery_fee": base_delivery,
        "free_delivery_threshold": free_above,
        "delivery_fee_seen": delivery_fee_seen,
        "delivery_fee_ratio": delivery_fee_ratio,
        "last_checkout_stage": ab.last_checkout_stage,
        "event_sequence": event_types[-15:],
        "failed_payments": failed_payments,
        "unavailable_items": unavailable_items,
        "available_alternatives": available_alternatives,
        "checkout_errors": checkout_errors,
        "price_signals": price_signals,
        "delivery_time_signals": delivery_time_signals,
        "past_orders_count": past_orders_count,
        "past_abandonments_count": past_abandonments_count,
        "customer_feedback": [
            {"selected_reason": f.selected_reason, "comment": f.optional_comment} for f in feedbacks[:3]
        ],
        "observed_facts": observed_facts,
    }


def _rule_based_classify(sig: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministic evidence-first classifier; separates observed facts from hypothesis."""
    evs: List[str] = []
    alts: List[str] = []

    if sig["failed_payments"] > 0:
        evs.append("Explicit PAYMENT_FAILED / failed gateway status confirmed after initiation.")
        if sig["unavailable_items"]:
            alts.append("PRODUCT_UNAVAILABLE")
        return {
            "suspected_reason": "PAYMENT_FAILURE",
            "confidence_score": 0.94,
            "supporting_evidence": evs,
            "alternative_explanations": alts,
            "recommended_strategy": "payment_assistance",
            "requires_human_approval": False,
            "ai_hypothesis_summary": "Confirmed payment failure prevented checkout completion; recommend non-discount retry/COD assistance.",
        }

    if sig["unavailable_items"]:
        evs.append("One or more items in cart snapshot are currently out of stock.")
        return {
            "suspected_reason": "PRODUCT_UNAVAILABLE",
            "confidence_score": 0.91,
            "supporting_evidence": evs,
            "alternative_explanations": ["GENERAL_BROWSING"],
            "recommended_strategy": "product_alternative",
            "requires_human_approval": False,
            "ai_hypothesis_summary": "Item became unavailable before completion; suggest available fresh-cut alternative without altering cart automatically.",
        }

    if sig["checkout_errors"]:
        evs.append(f"Checkout API/validation error logged: {sig['checkout_errors'][0]}")
        return {
            "suspected_reason": "CHECKOUT_ERROR",
            "confidence_score": 0.88,
            "supporting_evidence": evs,
            "alternative_explanations": ["GENERAL_BROWSING"],
            "recommended_strategy": "admin_insight_and_reminder",
            "requires_human_approval": False,
            "ai_hypothesis_summary": "Technical or address validation friction interrupted checkout flow.",
        }

    events = sig["event_sequence"]
    if (
        "DELIVERY_FEE_DISPLAYED" in events
        and "PAYMENT_INITIATED" not in events
        and (sig["delivery_fee_seen"] or 0.0) > 0
        and sig["delivery_fee_ratio"] >= 0.08
    ):
        evs.append(
            f"Abandonment occurred after ₹{sig['delivery_fee_seen']:.0f} delivery charge displayed ({sig['delivery_fee_ratio']*100:.1f}% of cart) with zero payment attempt."
        )
        alts = ["GENERAL_BROWSING", "DELIVERY_TIME_CONCERN"]
        return {
            "suspected_reason": "DELIVERY_COST_CONCERN",
            "confidence_score": 0.78,
            "supporting_evidence": evs,
            "alternative_explanations": alts,
            "recommended_strategy": "delivery_threshold_guidance",
            "requires_human_approval": False,
            "ai_hypothesis_summary": "Hypothesis: possible delivery-cost friction after delivery fee was displayed (no payment attempted).",
        }

    if sig["delivery_time_signals"] > 0:
        evs.append("Delivery slot unavailable or ETA mismatch signal observed.")
        return {
            "suspected_reason": "DELIVERY_TIME_CONCERN",
            "confidence_score": 0.76,
            "supporting_evidence": evs,
            "alternative_explanations": ["GENERAL_BROWSING"],
            "recommended_strategy": "delivery_slot_suggestion",
            "requires_human_approval": False,
            "ai_hypothesis_summary": "Hypothesis: expected delivery window did not match customer timing preference.",
        }

    if sig["price_signals"] > 0:
        evs.append("Promo/coupon rejection or price change occurred during checkout.")
        return {
            "suspected_reason": "PRICE_CONCERN",
            "confidence_score": 0.74,
            "supporting_evidence": evs,
            "alternative_explanations": ["GENERAL_BROWSING"],
            "recommended_strategy": "conditional_discount_evaluation",
            "requires_human_approval": False,
            "ai_hypothesis_summary": "Hypothesis: customer sensitivity after price/discount change during checkout.",
        }

    if sig["past_abandonments_count"] >= 2:
        evs.append(f"Customer has {sig['past_abandonments_count']} prior abandoned carts on record.")
        return {
            "suspected_reason": "REPEATED_ABANDONMENT",
            "confidence_score": 0.8,
            "supporting_evidence": evs,
            "alternative_explanations": ["GENERAL_BROWSING", "PRICE_CONCERN"],
            "recommended_strategy": "feedback_and_admin_insight",
            "requires_human_approval": False,
            "ai_hypothesis_summary": "Pattern of repeated abandonments without completion; collect voluntary feedback and flag recurring friction to Admin.",
        }

    if "CHECKOUT_STARTED" not in events and len(events) >= 1:
        evs.append("Customer added item(s) to cart and exited without starting checkout.")
        return {
            "suspected_reason": "GENERAL_BROWSING",
            "confidence_score": 0.68,
            "supporting_evidence": evs,
            "alternative_explanations": ["UNKNOWN"],
            "recommended_strategy": "simple_cart_reminder",
            "requires_human_approval": False,
            "ai_hypothesis_summary": "Hypothesis: early-stage browsing / meal planning without immediate checkout intent.",
        }

    return {
        "suspected_reason": "UNKNOWN",
        "confidence_score": 0.45,
        "supporting_evidence": ["Insufficient distinguishing friction signals in journey log."],
        "alternative_explanations": ["GENERAL_BROWSING"],
        "recommended_strategy": "simple_cart_reminder",
        "requires_human_approval": False,
        "ai_hypothesis_summary": "Insufficient behavioural evidence to assign a specific friction cause; treating cautiously as UNKNOWN.",
    }


def investigate_abandoned_cart(
    db: Session,
    abandoned_cart_id: int,
    *,
    use_gemini: bool = True,
) -> CartInvestigation:
    """
    Investigate an AbandonedCart using strictly scoped read tools + Gemini reasoning (if enabled)
    with deterministic rule fallback. Persists CartInvestigation distinguishing facts vs hypothesis.
    """
    ab = db.get(AbandonedCart, abandoned_cart_id)
    if not ab:
        raise LookupError(f"AbandonedCart {abandoned_cart_id} not found.")

    signals = _gather_observed_signals(db, ab)
    rule_out = _rule_based_classify(signals)

    model_version = "deterministic_evidence_v1"
    final_reason = rule_out["suspected_reason"]
    confidence = rule_out["confidence_score"]
    evidence = rule_out["supporting_evidence"]
    alternatives = rule_out["alternative_explanations"]
    strategy = rule_out["recommended_strategy"]
    hypothesis_summary = rule_out["ai_hypothesis_summary"]

    # Optional Gemini reasoning using strictly scoped read-only tool handlers
    if use_gemini:
        tool_decls = [
            {
                "name": "get_cart_details",
                "description": "Retrieve verified snapshot details, cart value, and delivery threshold for the abandoned cart.",
                "parameters": {
                    "type": "object",
                    "properties": {"abandoned_cart_id": {"type": "integer"}},
                    "required": ["abandoned_cart_id"],
                },
            },
            {
                "name": "get_cart_event_history",
                "description": "Retrieve chronological sanitized behavioral events and observed facts for the abandoned cart.",
                "parameters": {
                    "type": "object",
                    "properties": {"abandoned_cart_id": {"type": "integer"}},
                    "required": ["abandoned_cart_id"],
                },
            },
            {
                "name": "get_product_availability",
                "description": "Check live stock availability and genuine category substitutes for cart items.",
                "parameters": {
                    "type": "object",
                    "properties": {"abandoned_cart_id": {"type": "integer"}},
                    "required": ["abandoned_cart_id"],
                },
            },
        ]

        def _exec_scoped_tool(tname: str, _args: Dict[str, Any]) -> Dict[str, Any]:
            if tname == "get_cart_details":
                return {
                    "cart_ref": signals["cart_ref"],
                    "cart_value": signals["cart_value"],
                    "delivery_fee_seen": signals["delivery_fee_seen"],
                    "free_delivery_threshold": signals["free_delivery_threshold"],
                    "last_checkout_stage": signals["last_checkout_stage"],
                }
            if tname == "get_cart_event_history":
                return {
                    "event_sequence": signals["event_sequence"],
                    "observed_facts": signals["observed_facts"],
                    "failed_payments": signals["failed_payments"],
                    "customer_feedback": signals["customer_feedback"],
                }
            if tname == "get_product_availability":
                return {
                    "unavailable_items": signals["unavailable_items"],
                    "available_alternatives": signals["available_alternatives"],
                }
            return {"error": "Tool not authorized"}

        prompt = (
            f"Investigate abandoned cart id={ab.id} (value INR {ab.cart_value}).\n"
            f"Use the provided read tools to verify facts first, then reply ONLY with strict JSON matching:\n"
            '{"suspected_reason":"DELIVERY_COST_CONCERN|PAYMENT_FAILURE|PRODUCT_UNAVAILABLE|DELIVERY_TIME_CONCERN|PRICE_CONCERN|CHECKOUT_ERROR|GENERAL_BROWSING|REPEATED_ABANDONMENT|UNKNOWN",'
            '"confidence_score":0.0,"supporting_evidence":["..."],"alternative_explanations":["..."],"hypothesis_summary":"..."}'
        )
        gem = gemini_client.generate_with_tools(
            system_instruction=(
                "You are VeggieMitra's Cart Abandonment Investigation Analyst. Never invent facts, never claim "
                "payment failed without PAYMENT_FAILED evidence, distinguish observed facts from hypotheses, "
                "and output UNKNOWN if evidence is insufficient."
            ),
            prompt=prompt,
            tool_declarations=tool_decls,
            tool_runner=_exec_scoped_tool,
        )
        if gem.get("used_gemini") and gem.get("text"):
            raw = gem["text"].strip()
            # Safely extract JSON if wrapped in code fences
            if "{" in raw and "}" in raw:
                raw_json = raw[raw.find("{") : raw.rfind("}") + 1]
                try:
                    parsed = json.loads(raw_json)
                    cand_reason = str(parsed.get("suspected_reason", "")).strip().upper()
                    # Guardrail: Gemini must NEVER claim PAYMENT_FAILURE unless actual gateway failure occurred
                    if cand_reason == "PAYMENT_FAILURE" and signals["failed_payments"] == 0:
                        cand_reason = rule_out["suspected_reason"]
                    if cand_reason in REASON_CATEGORIES:
                        final_reason = cand_reason
                    conf_val = float(parsed.get("confidence_score", confidence))
                    confidence = round(max(0.1, min(0.99, conf_val)), 2)
                    if isinstance(parsed.get("supporting_evidence"), list) and parsed["supporting_evidence"]:
                        evidence = [str(x)[:200] for x in parsed["supporting_evidence"][:4]]
                    if isinstance(parsed.get("alternative_explanations"), list):
                        alternatives = [str(x)[:64] for x in parsed["alternative_explanations"][:3]]
                    if parsed.get("hypothesis_summary"):
                        hypothesis_summary = str(parsed["hypothesis_summary"])[:320]
                    model_version = str(gem.get("model") or "gemini-2.5-flash")
                except Exception:
                    pass

    inv = CartInvestigation(
        abandoned_cart_id=ab.id,
        observed_signals_json=json.dumps(signals),
        observed_facts_json=json.dumps(signals["observed_facts"]),
        suspected_reason=final_reason,
        confidence_score=confidence,
        supporting_evidence_json=json.dumps(evidence),
        alternative_explanations_json=json.dumps(alternatives),
        recommended_strategy=strategy,
        requires_human_approval=rule_out["requires_human_approval"],
        ai_hypothesis_summary=hypothesis_summary,
        model_version=model_version,
    )
    db.add(inv)
    db.flush()
    return inv
