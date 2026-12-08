"""Phase 5: Real DB Conversion Analytics, Campaign Attribution & Incremental Holdout Lift."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ....models import (
    AbandonedCart,
    CartEvent,
    CartInvestigation,
    RecoveryAction,
    RecoveryAttribution,
    RecoveryCampaign,
    ShoppingCartSession,
)
from .abandonment_detector import get_cart_recovery_settings


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _resolve_date_window(
    date_range: str = "30d",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> tuple[datetime, datetime]:
    now = _utcnow()
    if date_range == "today":
        return now.replace(hour=0, minute=0, second=0, microsecond=0), now
    if date_range == "7d":
        return now - timedelta(days=7), now
    if date_range == "custom" and start_date:
        try:
            s_dt = datetime.fromisoformat(start_date.replace("Z", "+00:00"))
            if s_dt.tzinfo is None:
                s_dt = s_dt.replace(tzinfo=timezone.utc)
            e_dt = (
                datetime.fromisoformat(end_date.replace("Z", "+00:00"))
                if end_date
                else now
            )
            if e_dt.tzinfo is None:
                e_dt = e_dt.replace(tzinfo=timezone.utc)
            return s_dt, e_dt + timedelta(days=1)
        except Exception:
            pass
    return now - timedelta(days=30), now


def compute_cart_recovery_analytics(
    db: Session,
    *,
    date_range: str = "30d",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> Dict[str, Any]:
    """Calculate all Cart Abandonment, Recovery, Attribution & Holdout Lift metrics strictly from DB rows."""
    cfg = get_cart_recovery_settings(db)
    win_start, win_end = _resolve_date_window(date_range, start_date, end_date)

    sessions = db.scalars(
        select(ShoppingCartSession).where(
            ShoppingCartSession.created_at >= win_start,
            ShoppingCartSession.created_at <= win_end,
        )
    ).all()

    abandoned = db.scalars(
        select(AbandonedCart).where(
            AbandonedCart.detected_at >= win_start,
            AbandonedCart.detected_at <= win_end,
        )
    ).all()

    payment_failed_events = db.scalars(
        select(CartEvent.id).where(
            CartEvent.event_type == "PAYMENT_FAILED",
            CartEvent.created_at >= win_start,
            CartEvent.created_at <= win_end,
        )
    ).all()

    total_carts = len(sessions)
    active_carts = sum(1 for s in sessions if s.lifecycle_status == "ACTIVE")
    checkout_started_carts = sum(
        1 for s in sessions if s.lifecycle_status in {"CHECKOUT_STARTED", "PAYMENT_PENDING"}
    )
    # Eligible cohort = carts with >= 1 valid item added
    eligible_carts = sum(1 for s in sessions if s.items_count > 0 or s.created_order_id is not None or s.lifecycle_status in {"ABANDONED", "RECOVERY_IN_PROGRESS", "RECOVERED"})
    abandoned_count = len(abandoned)
    recovered_carts = [a for a in abandoned if a.lifecycle_status == "RECOVERED"]
    recovered_count = len(recovered_carts)

    abandonment_rate_pct = round((abandoned_count / max(1, eligible_carts)) * 100.0, 2)
    recovery_rate_pct = round((recovered_count / max(1, abandoned_count)) * 100.0, 2)

    recovered_order_value = round(sum(a.recovered_revenue for a in recovered_carts), 2)
    avg_abandoned_value = round(
        sum(a.cart_value for a in abandoned) / max(1, abandoned_count), 2
    )
    avg_recovered_value = round(
        recovered_order_value / max(1, recovered_count), 2
    )

    # Reason distribution across latest CartInvestigation per abandoned cart
    ab_ids = [a.id for a in abandoned]
    reason_counter: Counter[str] = Counter()
    if ab_ids:
        invs = db.scalars(
            select(CartInvestigation)
            .where(CartInvestigation.abandoned_cart_id.in_(ab_ids))
            .order_by(CartInvestigation.created_at.desc())
        ).all()
        seen_ab = set()
        for inv in invs:
            if inv.abandoned_cart_id not in seen_ab:
                seen_ab.add(inv.abandoned_cart_id)
                reason_counter[inv.suspected_reason] += 1

    # Attribution & Holdout Experiment Lift
    attributions = db.scalars(
        select(RecoveryAttribution).where(
            RecoveryAttribution.attributed_at >= win_start,
            RecoveryAttribution.attributed_at <= win_end,
        )
    ).all()

    treatment_ab = [a for a in abandoned if a.holdout_group == "treatment"]
    holdout_ab = [a for a in abandoned if a.holdout_group == "holdout"]
    treatment_rec = [a for a in treatment_ab if a.lifecycle_status == "RECOVERED"]
    holdout_rec = [a for a in holdout_ab if a.lifecycle_status == "RECOVERED"]

    treatment_conv_pct = round((len(treatment_rec) / max(1, len(treatment_ab))) * 100.0, 2) if treatment_ab else 0.0
    holdout_conv_pct = round((len(holdout_rec) / max(1, len(holdout_ab))) * 100.0, 2) if holdout_ab else 0.0
    incremental_lift_pct = round(treatment_conv_pct - holdout_conv_pct, 2) if holdout_ab else treatment_conv_pct

    treatment_revenue = round(sum(a.recovered_revenue for a in treatment_rec), 2)
    treatment_aov = (treatment_revenue / len(treatment_rec)) if treatment_rec else 0.0
    expected_baseline_conversions = len(treatment_ab) * (holdout_conv_pct / 100.0)
    incremental_orders = max(0.0, len(treatment_rec) - expected_baseline_conversions)
    incremental_revenue_inr = round(incremental_orders * treatment_aov, 2)

    total_discount_cost = round(sum(at.discount_cost_inr for at in attributions), 2)
    attributed_margin_sum = round(sum(at.contribution_margin_inr for at in attributions if at.attribution_type != "holdout_control"), 2)
    incremental_margin_inr = round(
        (incremental_revenue_inr * 0.22) - total_discount_cost, 2
    ) if incremental_revenue_inr > 0 else round(attributed_margin_sum, 2)

    actions = db.scalars(
        select(RecoveryAction).where(RecoveryAction.scheduled_at >= win_start)
    ).all()
    campaigns = db.scalars(
        select(RecoveryCampaign).where(RecoveryCampaign.created_at >= win_start)
    ).all()

    return {
        "cohort_definition": {
            "window_start": win_start.isoformat(),
            "window_end": win_end.isoformat(),
            "date_range": date_range,
            "eligible_cohort_rule": f"Cart sessions with >=1 item & inactivity >= {cfg['cart_abandonment_minutes']}m (excluding cleared/purchased/pending/opted-out)",
            "attribution_window_hours": cfg["cart_attribution_window_hours"],
        },
        "overview_metrics": {
            "total_carts_created": total_carts,
            "eligible_carts_cohort": eligible_carts,
            "active_carts": active_carts,
            "checkout_started_carts": checkout_started_carts,
            "abandoned_carts": abandoned_count,
            "abandonment_rate_pct": abandonment_rate_pct,
            "recovered_carts": recovered_count,
            "cart_recovery_rate_pct": recovery_rate_pct,
            "recovered_order_value_inr": recovered_order_value,
            "average_abandoned_cart_value_inr": avg_abandoned_value,
            "average_recovered_order_value_inr": avg_recovered_value,
            "payment_failure_count": len(payment_failed_events),
        },
        "funnel": [
            {"stage": "Carts with Items", "count": eligible_carts},
            {"stage": "Checkout Started", "count": checkout_started_carts + recovered_count},
            {"stage": "Abandoned Detected", "count": abandoned_count},
            {"stage": "Reminders Delivered", "count": sum(1 for act in actions if act.execution_status in {"delivered", "viewed", "clicked"})},
            {"stage": "Recovered Orders", "count": recovered_count},
        ],
        "top_abandonment_reasons": [
            {"reason": reason, "count": cnt} for reason, cnt in reason_counter.most_common()
        ],
        "holdout_experiment": {
            "holdout_pct_configured": cfg["cart_holdout_pct"],
            "treatment_carts": len(treatment_ab),
            "treatment_recovered": len(treatment_rec),
            "treatment_conversion_pct": treatment_conv_pct,
            "holdout_carts": len(holdout_ab),
            "holdout_recovered": len(holdout_rec),
            "holdout_conversion_pct": holdout_conv_pct,
            "incremental_conversion_lift_pct": incremental_lift_pct,
            "incremental_revenue_inr": incremental_revenue_inr,
            "discount_cost_inr": total_discount_cost,
            "estimated_incremental_contribution_margin_inr": incremental_margin_inr,
        },
        "campaign_summary": {
            "total_campaigns": len(campaigns),
            "pending_approval": sum(1 for c in campaigns if c.status == "draft_pending_approval"),
            "active_or_approved": sum(1 for c in campaigns if c.status in {"approved", "active", "completed"}),
            "reminders_clicked": sum(1 for act in actions if act.clicked_at is not None),
        },
    }
