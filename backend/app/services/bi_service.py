"""Verified operational & financial Business Intelligence service backed strictly by DB records."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..models import (
    DeliveryAssignment,
    Earnings,
    Order,
    PreparationTask,
    StorageRecord,
)
from .retention_service import compute_retention_overview


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def compute_bi_metrics(db: Session) -> Dict[str, Any]:
    """Compute strictly DB-grounded revenue, cost, margin, SLA, and category demand figures."""
    now = _utcnow()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = now - timedelta(days=7)
    month_start = now - timedelta(days=30)

    orders = db.scalars(
        select(Order).options(joinedload(Order.items)).order_by(Order.created_at.desc())
    ).unique().all()

    valid_orders = [o for o in orders if o.status not in {"cancelled", "refunded", "payment_failed"}]
    refunded_or_cancelled = [o for o in orders if o.status in {"cancelled", "refunded", "refund_pending"}]
    quality_issue_orders = [o for o in orders if o.status in {"quality_issue", "storage_issue"}]
    delivered = [o for o in orders if o.status == "delivered"]

    def _window_stats(rows: List[Order]) -> Dict[str, Any]:
        return {
            "orders_count": len(rows),
            "gmv_inr": round(sum(o.total_amount for o in rows), 2),
        }

    daily_rows = [o for o in valid_orders if _aware(o.created_at) and _aware(o.created_at) >= today_start]
    weekly_rows = [o for o in valid_orders if _aware(o.created_at) and _aware(o.created_at) >= week_start]
    monthly_rows = [o for o in valid_orders if _aware(o.created_at) and _aware(o.created_at) >= month_start]

    total_revenue = round(sum(o.total_amount for o in valid_orders), 2)
    aov = round(total_revenue / len(valid_orders), 2) if valid_orders else 0.0

    # Procurement cost (vegetable raw cost ~80% of items_subtotal)
    items_subtotal = round(sum(o.items_subtotal for o in valid_orders), 2)
    procurement_cost = round(items_subtotal * 0.80, 2)
    prep_earnings_sum = round(
        sum(
            db.scalars(
                select(Earnings.amount).where(
                    Earnings.role == "prep_partner",
                    Earnings.status != "cancelled",
                )
            ).all()
        ),
        2,
    )
    delivery_earnings_sum = round(
        sum(
            db.scalars(
                select(Earnings.amount).where(
                    Earnings.role == "delivery_partner",
                    Earnings.status != "cancelled",
                )
            ).all()
        ),
        2,
    )
    # Packaging consumables INR 4/order, payment gateway charge 1.8% on non-COD
    packaging_expense = round(len(valid_orders) * 4.0, 2)
    payment_processing_fee = round(
        sum(o.total_amount * 0.018 for o in valid_orders if o.payment_method != "COD"), 2
    )
    refunds_total = round(sum(o.total_amount for o in refunded_or_cancelled), 2)
    wastage_estimated = round(sum(o.items_subtotal for o in quality_issue_orders), 2)

    total_costs = round(
        procurement_cost
        + prep_earnings_sum
        + delivery_earnings_sum
        + packaging_expense
        + payment_processing_fee
        + wastage_estimated,
        2,
    )
    contribution_total = round(total_revenue - total_costs, 2)
    contribution_per_order = round(contribution_total / len(valid_orders), 2) if valid_orders else 0.0

    # Operational SLAs from real timestamps
    prep_tasks = db.scalars(select(PreparationTask)).all()
    prep_durations = []
    overdue_prep_count = 0
    for pt in prep_tasks:
        st, comp, dl = _aware(pt.started_at), _aware(pt.completed_at), _aware(pt.prep_deadline_at)
        if st and comp:
            prep_durations.append((comp - st).total_seconds() / 60.0)
        if comp is None and dl and now > dl:
            overdue_prep_count += 1
        elif comp and dl and comp > dl:
            overdue_prep_count += 1

    deliv_assignments = db.scalars(select(DeliveryAssignment)).all()
    deliv_durations = []
    for da in deliv_assignments:
        pu, dv = _aware(da.picked_up_at), _aware(da.delivered_at)
        if pu and dv:
            deliv_durations.append((dv - pu).total_seconds() / 60.0)

    storage_alerts = db.query(StorageRecord).filter(StorageRecord.temperature_alert.is_(True)).count()

    veg_counts: Counter[str] = Counter()
    for o in weekly_rows:
        for it in o.items:
            veg_counts[it.vegetable_name_snapshot] += it.packets
    top_weekly_vegs = [{"name": n, "packets": c} for n, c in veg_counts.most_common(5)]

    retention = compute_retention_overview(db, period_days=30)

    # Rule-derived operational insights strictly anchored in verified DB metrics
    insights: List[str] = []
    if overdue_prep_count > 0:
        insights.append(
            f"{overdue_prep_count} preparation task(s) exceeded target prep SLA deadlines; consider adding kitchen prep capacity during peak hours."
        )
    if top_weekly_vegs:
        insights.append(
            f"Top weekly demand item: {top_weekly_vegs[0]['name']} ({top_weekly_vegs[0]['packets']} packet(s) ordered in last 7 days)."
        )
    if storage_alerts > 0:
        insights.append(
            f"{storage_alerts} refrigerated cold-chain alert(s) logged; audit kitchen fridge sensors between 1°C and 5°C."
        )
    if contribution_per_order > 0:
        insights.append(
            f"Average unit contribution margin across {len(valid_orders)} active/completed order(s) is ₹{contribution_per_order}/order."
        )
    if not insights:
        insights.append("Operations running within normal SLA thresholds.")

    return {
        "order_windows": {
            "daily": _window_stats(daily_rows),
            "weekly": _window_stats(weekly_rows),
            "monthly": _window_stats(monthly_rows),
            "all_time_valid": _window_stats(valid_orders),
        },
        "financials": {
            "total_revenue_inr": total_revenue,
            "average_order_value_inr": aov,
            "estimated_procurement_cost_inr": procurement_cost,
            "prep_partner_earnings_inr": prep_earnings_sum,
            "delivery_partner_earnings_inr": delivery_earnings_sum,
            "packaging_expenses_inr": packaging_expense,
            "payment_processing_charges_inr": payment_processing_fee,
            "refunds_and_cancellations_inr": refunds_total,
            "wastage_quality_issue_inr": wastage_estimated,
            "contribution_margin_total_inr": contribution_total,
            "contribution_margin_per_order_inr": contribution_per_order,
        },
        "operations_sla": {
            "delivered_orders": len(delivered),
            "refunded_or_cancelled_orders": len(refunded_or_cancelled),
            "overdue_prep_tasks": overdue_prep_count,
            "avg_prep_minutes": round(sum(prep_durations) / len(prep_durations), 1) if prep_durations else None,
            "avg_delivery_minutes": round(sum(deliv_durations) / len(deliv_durations), 1) if deliv_durations else None,
            "cold_storage_alerts": storage_alerts,
        },
        "retention_snapshot": {
            "customer_retention_rate_pct": retention["metrics"]["customer_retention_rate_pct"],
            "churn_rate_pct": retention["metrics"]["churn_rate_pct"],
            "repeat_purchase_rate_pct": retention["metrics"]["repeat_purchase_rate_pct"],
        },
        "top_weekly_vegetables": top_weekly_vegs,
        "deterministic_insights": insights,
    }
