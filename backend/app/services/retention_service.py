"""Customer RFM segmentation, churn risk assessment, cohort retention, and campaign automation."""
from __future__ import annotations

import json
import secrets
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..models import (
    CartItem,
    ChurnRiskAssessment,
    Complaint,
    CustomerRFMMetric,
    DeliveryAssignment,
    NotificationPreference,
    Order,
    PlatformSetting,
    RetentionCampaign,
    Review,
    User,
)
from ..ws_manager import create_notification


DEFAULT_CHURN_CONFIG = {
    "churn_medium_days": 14,
    "churn_high_days": 21,
    "churn_inactive_days": 30,
    "churn_min_orders_for_cadence": 2,
    "winback_default_discount_pct": 10.0,
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def get_churn_config(db: Session) -> Dict[str, Any]:
    cfg = dict(DEFAULT_CHURN_CONFIG)
    for key, default_val in DEFAULT_CHURN_CONFIG.items():
        row = db.get(PlatformSetting, key)
        if row:
            try:
                cfg[key] = float(row.value) if isinstance(default_val, float) else int(float(row.value))
            except (TypeError, ValueError):
                pass
    return cfg


def ensure_default_churn_settings(db: Session) -> None:
    descriptions = {
        "churn_medium_days": ("14", "Days since last order or cadence threshold for Medium Churn Risk"),
        "churn_high_days": ("21", "Days since last order threshold for High Churn Risk"),
        "churn_inactive_days": ("30", "Days since last order threshold for Inactive / Potentially Lost"),
        "churn_min_orders_for_cadence": ("2", "Minimum historical orders required before cadence-based churn classification"),
        "winback_default_discount_pct": ("10", "Default win-back coupon percentage for retention recommendations"),
    }
    for key, (val, desc) in descriptions.items():
        if not db.get(PlatformSetting, key):
            db.add(PlatformSetting(key=key, value=val, description=desc))
    db.flush()


def get_or_create_notification_pref(db: Session, user_id: int) -> NotificationPreference:
    pref = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == user_id))
    if not pref:
        pref = NotificationPreference(user_id=user_id)
        db.add(pref)
        db.flush()
    return pref


def _score_quintile(value: float, thresholds: List[float], reverse: bool = False) -> int:
    # thresholds sorted ascending: [t1, t2, t3, t4]
    score = 1
    for t in thresholds:
        if value >= t:
            score += 1
    if reverse:
        return 6 - score
    return score


def compute_customer_rfm_and_churn(db: Session, user_id: int) -> Dict[str, Any]:
    """Compute real RFM + behavioral metrics and rule-based churn risk for a single customer."""
    user = db.get(User, user_id)
    if not user or user.role != "customer":
        raise LookupError("Customer not found.")

    ensure_default_churn_settings(db)
    cfg = get_churn_config(db)
    now = _utcnow()

    orders = db.scalars(
        select(Order)
        .options(joinedload(Order.items))
        .where(Order.customer_id == user_id)
        .order_by(Order.created_at.asc())
    ).unique().all()

    valid_orders = [
        o for o in orders if o.status not in {"cancelled", "refunded", "payment_failed"}
    ]
    delivered_orders = [o for o in orders if o.status == "delivered"]
    cancelled_orders = [o for o in orders if o.status == "cancelled"]
    refunded_orders = [o for o in orders if o.status in {"refunded", "refund_pending"}]

    # Delivery delays: actual delivered > estimated_delivery_at + 10 mins
    assignments = db.scalars(
        select(DeliveryAssignment).where(
            DeliveryAssignment.order_id.in_([o.id for o in orders] or [-1])
        )
    ).all()
    da_by_order = {a.order_id: a for a in assignments}
    late_deliveries = 0
    for o in delivered_orders:
        da = da_by_order.get(o.id)
        if da and da.delivered_at and o.estimated_delivery_at:
            if _aware(da.delivered_at) > _aware(o.estimated_delivery_at) + timedelta(minutes=10):
                late_deliveries += 1

    complaints = db.scalars(select(Complaint).where(Complaint.user_id == user_id)).all()
    open_complaints = [c for c in complaints if c.status != "resolved"]

    reviews = db.scalars(select(Review).where(Review.customer_id == user_id)).all()
    avg_rating = (
        round(sum((r.prep_rating + r.delivery_rating) / 2.0 for r in reviews) / len(reviews), 2)
        if reviews
        else None
    )

    cart_items = db.scalars(select(CartItem).where(CartItem.user_id == user_id)).all()
    abandoned_cart_items = sum(
        1 for ci in cart_items if _aware(ci.created_at) and (now - _aware(ci.created_at)) > timedelta(hours=12)
    )

    last_order_at = _aware(valid_orders[-1].created_at) if valid_orders else None
    days_since_last = max(0, int((now - last_order_at).total_seconds() // 86400)) if last_order_at else None

    total_spent = round(sum(o.total_amount for o in valid_orders), 2)
    aov = round(total_spent / len(valid_orders), 2) if valid_orders else 0.0

    # Average cadence between consecutive valid orders
    avg_cadence = None
    if len(valid_orders) >= 2:
        gaps = []
        for idx in range(1, len(valid_orders)):
            prev_t = _aware(valid_orders[idx - 1].created_at)
            cur_t = _aware(valid_orders[idx].created_at)
            if prev_t and cur_t:
                gaps.append(max(0.5, (cur_t - prev_t).total_seconds() / 86400.0))
        if gaps:
            avg_cadence = round(sum(gaps) / len(gaps), 1)

    veg_counter: Counter[str] = Counter()
    for o in valid_orders:
        for it in o.items:
            veg_counter[it.vegetable_name_snapshot] += it.packets
    preferred_vegs = [name for name, _ in veg_counter.most_common(5)]

    discount_orders = sum(1 for o in valid_orders if getattr(o, "delivery_charge", 25.0) == 0.0)

    # Cohort month based on user signup or first order
    cohort_dt = _aware(valid_orders[0].created_at) if valid_orders else _aware(user.created_at)
    cohort_month = cohort_dt.strftime("%Y-%m") if cohort_dt else now.strftime("%Y-%m")

    # RFM scores (1..5)
    r_score = _score_quintile(float(days_since_last if days_since_last is not None else 999), [4, 10, 18, 30], reverse=True)
    f_score = _score_quintile(float(len(valid_orders)), [1, 2, 4, 7], reverse=False) if valid_orders else 1
    m_score = _score_quintile(total_spent, [150, 350, 750, 1500], reverse=False) if total_spent > 0 else 1

    if len(valid_orders) == 0:
        rfm_segment = "New / No Orders Yet"
    elif r_score >= 4 and f_score >= 4 and m_score >= 4:
        rfm_segment = "Champions"
    elif f_score >= 3 and r_score >= 3:
        rfm_segment = "Loyal Weekly Buyers"
    elif r_score >= 4 and len(valid_orders) == 1:
        rfm_segment = "Recent First-Timers"
    elif r_score <= 2 and f_score >= 3:
        rfm_segment = "At-Risk Regulars"
    elif r_score == 1:
        rfm_segment = "Hibernating / Inactive"
    else:
        rfm_segment = "Promising / Occasional"

    # Explicit CLV assumption:
    # Assumed monthly order contribution margin (22% gross-to-contribution on AOV over 6-month horizon scaled by cadence)
    est_monthly_freq = (30.0 / avg_cadence) if avg_cadence and avg_cadence > 0 else (1.0 if valid_orders else 0.0)
    estimated_clv = round(total_spent * 0.22 + (aov * 0.22 * min(6.0, est_monthly_freq) * 3.0), 2)

    # Upsert CustomerRFMMetric
    rfm_row = db.scalar(select(CustomerRFMMetric).where(CustomerRFMMetric.user_id == user_id))
    if not rfm_row:
        rfm_row = CustomerRFMMetric(user_id=user_id, cohort_month=cohort_month)
        db.add(rfm_row)
    rfm_row.cohort_month = cohort_month
    rfm_row.last_order_at = last_order_at
    rfm_row.days_since_last_order = days_since_last
    rfm_row.total_orders = len(orders)
    rfm_row.delivered_orders = len(delivered_orders)
    rfm_row.cancelled_orders = len(cancelled_orders)
    rfm_row.refunded_orders = len(refunded_orders)
    rfm_row.late_deliveries = late_deliveries
    rfm_row.complaints_count = len(complaints)
    rfm_row.avg_rating = avg_rating
    rfm_row.abandoned_cart_items = abandoned_cart_items
    rfm_row.avg_order_value = aov
    rfm_row.total_spent = total_spent
    rfm_row.avg_days_between_orders = avg_cadence
    rfm_row.discount_orders_count = discount_orders
    rfm_row.preferred_vegetables_json = json.dumps(preferred_vegs)
    rfm_row.recency_score = r_score
    rfm_row.frequency_score = f_score
    rfm_row.monetary_score = m_score
    rfm_row.rfm_segment = rfm_segment
    rfm_row.estimated_clv_inr = estimated_clv

    # Transparent Rule-Based Churn Risk Classification
    reasons: List[str] = []
    recommendations: List[Dict[str, Any]] = []
    risk_score = 10.0

    min_orders = int(cfg["churn_min_orders_for_cadence"])
    med_days = int(cfg["churn_medium_days"])
    high_days = int(cfg["churn_high_days"])
    inact_days = int(cfg["churn_inactive_days"])

    if len(valid_orders) == 0:
        if abandoned_cart_items > 0:
            risk_level = "Medium Risk"
            risk_score = 45.0
            reasons.append(f"Has {abandoned_cart_items} abandoned cart item(s) without completing checkout.")
            recommendations.append({
                "campaign_type": "reorder_reminder",
                "title": "Nudge Abandoned Fresh-Cut Cart",
                "discount_pct": 0.0,
                "reason": "Remind customer of ready-to-cook convenience with 45-min local prep.",
            })
        else:
            risk_level = "Insufficient History"
            risk_score = 15.0
            reasons.append("No completed historical orders yet; rule-based churn risk requires order cadence.")
    else:
        # Factor 1: Recency vs admin-configured thresholds AND personal cadence
        effective_high = max(high_days, int((avg_cadence or 7.0) * 2.5)) if len(valid_orders) >= min_orders else high_days
        effective_med = max(med_days, int((avg_cadence or 7.0) * 1.6)) if len(valid_orders) >= min_orders else med_days

        if days_since_last is not None:
            if days_since_last >= inact_days:
                risk_score += 55.0
                reasons.append(f"Inactive for {days_since_last} days (threshold >= {inact_days}d).")
            elif days_since_last >= effective_high:
                risk_score += 40.0
                reasons.append(f"{days_since_last} days since last order (exceeds personal/rule window {effective_high}d).")
            elif days_since_last >= effective_med:
                risk_score += 22.0
                reasons.append(f"{days_since_last} days since last order (approaching reorder window {effective_med}d).")

        # Factor 2: Friction signals (complaints, low rating, late deliveries, refunds, cancellations)
        if open_complaints:
            risk_score += 22.0
            reasons.append(f"{len(open_complaints)} unresolved support complaint(s).")
            recommendations.append({
                "campaign_type": "support_followup",
                "title": "Resolve Open Support Issue Before Promo",
                "discount_pct": 0.0,
                "reason": "Avoid sending generic promos while a customer complaint remains open.",
            })
        if avg_rating is not None and avg_rating < 3.8:
            risk_score += 18.0
            reasons.append(f"Low recent satisfaction score ({avg_rating}/5).")
            recommendations.append({
                "campaign_type": "feedback_request",
                "title": "Personalized Quality Follow-Up",
                "discount_pct": 0.0,
                "reason": "Follow up after sub-4 rating before attempting win-back offers.",
            })
        if late_deliveries > 0:
            risk_score += min(15.0, late_deliveries * 8.0)
            reasons.append(f"{late_deliveries} late delivery occurrence(s) on record.")
        if len(cancelled_orders) + len(refunded_orders) >= 2:
            risk_score += 12.0
            reasons.append(f"{len(cancelled_orders)} cancellations and {len(refunded_orders)} refunds recorded.")
        if abandoned_cart_items > 0:
            risk_score += 8.0
            reasons.append(f"{abandoned_cart_items} unpurchased item(s) waiting in cart.")

        risk_score = min(100.0, round(risk_score, 1))
        if days_since_last is not None and days_since_last >= inact_days:
            risk_level = "Inactive / Potentially Lost"
        elif risk_score >= 60.0:
            risk_level = "High Risk"
        elif risk_score >= 32.0:
            risk_level = "Medium Risk"
        else:
            risk_level = "Low Risk"

        # Personalized retention actions (never spam when complaint is unresolved)
        if not open_complaints:
            fav = preferred_vegs[0] if preferred_vegs else "Fresh-Cut Leafy & Curry Veggies"
            if risk_level in {"High Risk", "Inactive / Potentially Lost"}:
                recommendations.append({
                    "campaign_type": "winback_coupon",
                    "title": f"Win-Back Offer on {fav}",
                    "discount_pct": float(cfg["winback_default_discount_pct"]),
                    "reason": f"Tailored {int(cfg['winback_default_discount_pct'])}% comeback coupon referencing favorite order items.",
                })
            elif risk_level == "Medium Risk":
                recommendations.append({
                    "campaign_type": "reorder_reminder",
                    "title": f"Weekly Fresh-Cut Reminder ({fav})",
                    "discount_pct": 0.0,
                    "reason": "Timely convenience reminder based on past vegetable preferences.",
                })
            elif len(valid_orders) >= 3:
                recommendations.append({
                    "campaign_type": "subscription_offer",
                    "title": "Weekly Fresh-Cut Saver Pass",
                    "discount_pct": 5.0,
                    "reason": "Loyal multi-order buyer suitable for recurring weekly prep schedule.",
                })

    if not reasons:
        reasons.append("Recent healthy order cadence with no service friction.")

    churn_row = db.scalar(select(ChurnRiskAssessment).where(ChurnRiskAssessment.user_id == user_id))
    if not churn_row:
        churn_row = ChurnRiskAssessment(user_id=user_id, risk_level=risk_level, risk_score=risk_score)
        db.add(churn_row)
    churn_row.risk_level = risk_level
    churn_row.risk_score = risk_score
    churn_row.evaluation_method = "rule_based_rfm_v1"
    churn_row.reasons_json = json.dumps(reasons)
    churn_row.recommended_actions_json = json.dumps(recommendations)
    churn_row.evaluated_at = now
    db.flush()

    pref = get_or_create_notification_pref(db, user_id)

    return {
        "user_id": user_id,
        "full_name": user.full_name,
        "mobile": user.mobile,
        "cohort_month": cohort_month,
        "last_order_at": last_order_at.isoformat() if last_order_at else None,
        "days_since_last_order": days_since_last,
        "total_orders": len(orders),
        "delivered_orders": len(delivered_orders),
        "cancelled_orders": len(cancelled_orders),
        "refunded_orders": len(refunded_orders),
        "late_deliveries": late_deliveries,
        "complaints_count": len(complaints),
        "open_complaints_count": len(open_complaints),
        "avg_rating": avg_rating,
        "abandoned_cart_items": abandoned_cart_items,
        "avg_order_value": aov,
        "total_spent": total_spent,
        "avg_days_between_orders": avg_cadence,
        "preferred_vegetables": preferred_vegs,
        "rfm": {
            "recency": r_score,
            "frequency": f_score,
            "monetary": m_score,
            "segment": rfm_segment,
        },
        "estimated_clv_inr": estimated_clv,
        "clv_assumptions": "Total contribution (22% of realized GMV) + 3-month projected repeat contribution capped at weekly/monthly historical cadence.",
        "churn_risk": {
            "risk_level": risk_level,
            "risk_score": risk_score,
            "evaluation_method": "rule_based_rfm_v1",
            "reasons": reasons,
            "recommended_actions": recommendations,
        },
        "notification_preferences": {
            "allow_retention_offers": pref.allow_retention_offers,
            "allow_reorder_reminders": pref.allow_reorder_reminders,
            "allow_sms_marketing": pref.allow_sms_marketing,
            "max_weekly_promo_messages": pref.max_weekly_promo_messages,
        },
    }


def compute_retention_overview(db: Session, period_days: int = 30) -> Dict[str, Any]:
    """Evaluate all customers, cohort retention, churn rate formula, campaign conversions, and ML roadmap."""
    customers = db.scalars(select(User).where(User.role == "customer").order_by(User.id.asc())).all()
    profiles = [compute_customer_rfm_and_churn(db, u.id) for u in customers]

    now = _utcnow()
    period_start = now - timedelta(days=period_days)

    # Cohort & Period Churn Rate:
    # Active at beginning of period = customers who had placed at least 1 valid order BEFORE period_start
    all_orders = db.scalars(select(Order)).all()
    orders_by_cust: Dict[int, List[Order]] = defaultdict(list)
    for o in all_orders:
        if o.status not in {"cancelled", "refunded", "payment_failed"}:
            orders_by_cust[o.customer_id].append(o)

    active_at_start = 0
    did_not_return = 0
    for c in customers:
        c_orders = orders_by_cust.get(c.id, [])
        had_before = any(_aware(o.created_at) and _aware(o.created_at) < period_start for o in c_orders)
        if had_before:
            active_at_start += 1
            returned_in_period = any(_aware(o.created_at) and _aware(o.created_at) >= period_start for o in c_orders)
            if not returned_in_period:
                did_not_return += 1

    churn_rate_pct = round((did_not_return / active_at_start) * 100.0, 1) if active_at_start > 0 else 0.0
    retention_rate_pct = round(100.0 - churn_rate_pct, 1) if active_at_start > 0 else 100.0

    with_orders = [p for p in profiles if p["total_orders"] > 0]
    repeat_buyers = [p for p in profiles if p["delivered_orders"] > 1 or p["total_orders"] > 1]
    repeat_purchase_rate_pct = round((len(repeat_buyers) / len(with_orders)) * 100.0, 1) if with_orders else 0.0

    cadences = [p["avg_days_between_orders"] for p in profiles if p["avg_days_between_orders"] is not None]
    avg_days_between_orders = round(sum(cadences) / len(cadences), 1) if cadences else None

    # Cohort retention breakdown by signup/first-order month
    cohorts_map: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for p in profiles:
        cohorts_map[p["cohort_month"]].append(p)
    cohorts = []
    for month, members in sorted(cohorts_map.items()):
        retained = sum(1 for m in members if m["days_since_last_order"] is not None and m["days_since_last_order"] <= period_days)
        cohorts.append({
            "cohort_month": month,
            "customers": len(members),
            "retained_in_period": retained,
            "retention_pct": round((retained / len(members)) * 100.0, 1) if members else 0.0,
            "avg_clv_inr": round(sum(m["estimated_clv_inr"] for m in members) / len(members), 2) if members else 0.0,
        })

    # Campaign performance
    campaigns = db.scalars(select(RetentionCampaign).order_by(RetentionCampaign.created_at.desc())).all()
    sent_campaigns = [c for c in campaigns if c.status in {"sent", "converted"}]
    converted_campaigns = [c for c in campaigns if c.status == "converted"]
    campaign_conversion_pct = (
        round((len(converted_campaigns) / len(sent_campaigns)) * 100.0, 1) if sent_campaigns else 0.0
    )

    risk_distribution = Counter(p["churn_risk"]["risk_level"] for p in profiles)

    return {
        "observation_period_days": period_days,
        "churn_formula": "Customers active before period start who did not reorder during period / Customers active at period start * 100",
        "metrics": {
            "total_customers": len(profiles),
            "active_at_period_start": active_at_start,
            "did_not_return_in_period": did_not_return,
            "churn_rate_pct": churn_rate_pct,
            "customer_retention_rate_pct": retention_rate_pct,
            "repeat_purchase_rate_pct": repeat_purchase_rate_pct,
            "avg_days_between_orders": avg_days_between_orders,
            "avg_clv_inr": round(sum(p["estimated_clv_inr"] for p in profiles) / len(profiles), 2) if profiles else 0.0,
            "campaigns_sent": len(sent_campaigns),
            "campaigns_converted": len(converted_campaigns),
            "winback_conversion_pct": campaign_conversion_pct,
        },
        "churn_thresholds": get_churn_config(db),
        "risk_distribution": dict(risk_distribution),
        "cohorts": cohorts,
        "customers": profiles,
        "recent_campaigns": [
            {
                "id": c.id,
                "customer_id": c.customer_id,
                "campaign_type": c.campaign_type,
                "coupon_code": c.coupon_code,
                "discount_pct": c.discount_pct,
                "message": c.message,
                "channel": c.channel,
                "status": c.status,
                "created_at": c.created_at.isoformat(),
                "sent_at": c.sent_at.isoformat() if c.sent_at else None,
                "converted_at": c.converted_at.isoformat() if c.converted_at else None,
            }
            for c in campaigns[:30]
        ],
        "ml_readiness": {
            "active_model": "rule_based_rfm_v1",
            "ml_model_trained": False,
            "note": "Currently using transparent admin-configurable rule-based RFM churn scoring. Historical feature records are persisted in customer_rfm_metrics for future supervised ML training.",
            "planned_algorithms": ["Logistic Regression", "Random Forest", "XGBoost"],
            "validation_design": "Time-based train/validation split (no random shuffle leakage), evaluated on Precision, Recall, F1-Score, ROC-AUC, and Brier/calibration curve.",
        },
    }


def dispatch_retention_campaign(
    db: Session,
    customer_id: int,
    campaign_type: str,
    message: str,
    discount_pct: float = 0.0,
    created_by_agent: str = "customer_retention",
) -> RetentionCampaign:
    """Create and dispatch a retention campaign while strictly enforcing consent and weekly frequency limits."""
    pref = get_or_create_notification_pref(db, customer_id)
    now = _utcnow()

    # Consent checks
    if campaign_type in {"winback_coupon", "subscription_offer", "personalized_bundle"} and not pref.allow_retention_offers:
        camp = RetentionCampaign(
            customer_id=customer_id,
            campaign_type=campaign_type,
            discount_pct=discount_pct,
            message=message,
            channel="in_app",
            status="suppressed_opt_out",
            created_by_agent=created_by_agent,
        )
        db.add(camp)
        db.flush()
        return camp

    if campaign_type == "reorder_reminder" and not pref.allow_reorder_reminders:
        camp = RetentionCampaign(
            customer_id=customer_id,
            campaign_type=campaign_type,
            discount_pct=0.0,
            message=message,
            channel="in_app",
            status="suppressed_opt_out",
            created_by_agent=created_by_agent,
        )
        db.add(camp)
        db.flush()
        return camp

    # Weekly frequency cap check
    week_ago = now - timedelta(days=7)
    recent_sent = db.scalars(
        select(RetentionCampaign).where(
            RetentionCampaign.customer_id == customer_id,
            RetentionCampaign.status.in_(["sent", "converted"]),
            RetentionCampaign.sent_at >= week_ago,
        )
    ).all()
    if len(recent_sent) >= max(1, pref.max_weekly_promo_messages):
        camp = RetentionCampaign(
            customer_id=customer_id,
            campaign_type=campaign_type,
            discount_pct=discount_pct,
            message=message,
            channel="in_app",
            status="suppressed_frequency_cap",
            created_by_agent=created_by_agent,
        )
        db.add(camp)
        db.flush()
        return camp

    coupon = f"VMWIN{secrets.randbelow(9000) + 1000}" if discount_pct > 0 else None
    camp = RetentionCampaign(
        customer_id=customer_id,
        campaign_type=campaign_type,
        coupon_code=coupon,
        discount_pct=discount_pct,
        message=message,
        channel="in_app",
        status="sent",
        created_by_agent=created_by_agent,
        sent_at=now,
    )
    db.add(camp)
    create_notification(
        db,
        customer_id,
        "Personalized VegMitra Fresh-Cut Offer" if coupon else "Fresh-Cut Kitchen Reminder",
        f"{message}" + (f" (Coupon: {coupon} for {int(discount_pct)}% off)" if coupon else ""),
        "retention_campaign",
        None,
    )
    db.flush()
    return camp
