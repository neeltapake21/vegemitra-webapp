"""Phase 1: Abandoned Cart Detection Engine with configurable thresholds, exclusions, and idempotency."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ....config import get_settings
from ....models import (
    AbandonedCart,
    CartEvent,
    NotificationPreference,
    Order,
    Payment,
    PlatformSetting,
    ShoppingCartSession,
)

DEFAULT_CART_RECOVERY_SETTINGS: Dict[str, Any] = {
    "cart_recovery_agent_mode": "ai_assisted",  # disabled | ai_assisted | semi_autonomous
    "cart_abandonment_minutes": 30,
    "cart_first_reminder_minutes": 60,
    "cart_second_reminder_hours": 24,
    "cart_max_daily_notifications": 40,
    "cart_max_discount_pct": 15.0,
    "cart_auto_approve_discount_pct": 8.0,
    "cart_min_order_for_discount_inr": 199.0,
    "cart_holdout_pct": 20.0,
    "cart_quiet_hours_start": 22,  # 10 PM local
    "cart_quiet_hours_end": 7,     # 7 AM local
    "cart_retention_days": 30,
    "cart_attribution_window_hours": 48,
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def ensure_default_cart_recovery_settings(db: Session) -> None:
    env_cfg = get_settings()
    defaults = {
        "cart_recovery_agent_mode": (
            "ai_assisted" if env_cfg.CART_RECOVERY_AGENT_ENABLED else "disabled",
            "Cart Recovery Agent mode: disabled | ai_assisted | semi_autonomous",
        ),
        "cart_abandonment_minutes": (
            str(env_cfg.CART_ABANDONMENT_MINUTES),
            "Minutes of inactivity before classifying eligible active cart as abandoned",
        ),
        "cart_first_reminder_minutes": (
            str(env_cfg.CART_FIRST_REMINDER_MINUTES),
            "Minutes after abandonment before first eligible reminder",
        ),
        "cart_second_reminder_hours": (
            str(env_cfg.CART_SECOND_REMINDER_HOURS),
            "Hours after first reminder before optional second reminder",
        ),
        "cart_max_daily_notifications": ("40", "Global daily ceiling for automated cart recovery messages"),
        "cart_max_discount_pct": ("15.0", "Hard ceiling on maximum percentage discount for cart recovery"),
        "cart_auto_approve_discount_pct": ("8.0", "Max discount % eligible for semi-autonomous issuance within margin guardrails"),
        "cart_min_order_for_discount_inr": ("199.0", "Minimum cart value INR before coupon offers can be considered"),
        "cart_holdout_pct": ("20.0", "Percentage of abandoned carts placed in non-messaged holdout group for incremental lift"),
        "cart_quiet_hours_start": ("22", "Hour of day (0-23) when quiet hours begin"),
        "cart_quiet_hours_end": ("7", "Hour of day (0-23) when quiet hours end"),
        "cart_retention_days": ("30", "Days before stale abandoned carts expire automatically"),
        "cart_attribution_window_hours": ("48", "Hours after recovery action within which completed orders are attributed"),
    }
    for key, (val, desc) in defaults.items():
        if not db.get(PlatformSetting, key):
            db.add(PlatformSetting(key=key, value=val, description=desc))
    db.flush()


def get_cart_recovery_settings(db: Session) -> Dict[str, Any]:
    ensure_default_cart_recovery_settings(db)
    cfg = dict(DEFAULT_CART_RECOVERY_SETTINGS)
    for key, default_val in DEFAULT_CART_RECOVERY_SETTINGS.items():
        row = db.get(PlatformSetting, key)
        if row:
            try:
                if isinstance(default_val, str):
                    cfg[key] = row.value
                elif isinstance(default_val, float):
                    cfg[key] = float(row.value)
                else:
                    cfg[key] = int(float(row.value))
            except (TypeError, ValueError):
                pass
    return cfg


def _summarize_products(snapshot_json: str) -> str:
    try:
        items = json.loads(snapshot_json or "[]")
    except Exception:
        items = []
    if not items:
        return "Empty cart"
    parts = [f"{i.get('name', 'Item')} x{i.get('packets', 1)}" for i in items[:4]]
    if len(items) > 4:
        parts.append(f"+{len(items) - 4} more")
    return ", ".join(parts)


def detect_abandoned_carts(
    db: Session,
    *,
    now_override: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Scan eligible open ShoppingCartSessions using configurable inactivity thresholds and exclusions.
    Strictly idempotent per cart_session_id so the same cart never registers twice.
    """
    cfg = get_cart_recovery_settings(db)
    if cfg["cart_recovery_agent_mode"] == "disabled":
        return {"detected": [], "expired": 0, "skipped_reason": "agent_disabled"}

    now = now_override or _utcnow()
    abandon_cutoff = now - timedelta(minutes=int(cfg["cart_abandonment_minutes"]))
    retention_cutoff = now - timedelta(days=int(cfg["cart_retention_days"]))

    # Exclude purchased, cleared, opted_out, expired, dismissed, and still-pending payment carts
    candidate_sessions = db.scalars(
        select(ShoppingCartSession).where(
            ShoppingCartSession.lifecycle_status.in_(["ACTIVE", "CHECKOUT_STARTED", "ABANDONMENT_CANDIDATE"]),
            ShoppingCartSession.created_order_id.is_(None),
            ShoppingCartSession.cleared_at.is_(None),
            ShoppingCartSession.opted_out.is_(False),
            ShoppingCartSession.items_count > 0,
            ShoppingCartSession.cart_value > 0,
        )
    ).all()

    newly_detected: List[AbandonedCart] = []
    expired_count = 0

    for sess in candidate_sessions:
        last_act = _aware(sess.last_activity_at) or now

        # Check retention expiry first
        if last_act < retention_cutoff:
            sess.lifecycle_status = "EXPIRED"
            ab_existing = db.scalar(select(AbandonedCart).where(AbandonedCart.cart_session_id == sess.id))
            if ab_existing and ab_existing.lifecycle_status not in {"RECOVERED", "DISMISSED"}:
                ab_existing.lifecycle_status = "EXPIRED"
            expired_count += 1
            continue

        # Check if user opted out at NotificationPreference level
        if sess.customer_id:
            pref = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == sess.customer_id))
            if pref and not pref.allow_retention_offers and not pref.allow_reorder_reminders:
                sess.opted_out = True
                continue

            # Exclude carts with a recent active/completed order or processing payment
            recent_order = db.scalar(
                select(Order)
                .where(
                    Order.customer_id == sess.customer_id,
                    Order.created_at >= (_aware(sess.created_at) or now),
                    Order.status.notin_(["cancelled", "refunded"]),
                )
                .order_by(Order.created_at.desc())
            )
            if recent_order:
                if recent_order.status == "payment_pending":
                    # Payment transaction awaiting gateway confirmation — do NOT classify as ordinary abandonment
                    sess.lifecycle_status = "PAYMENT_PENDING"
                    continue
                if recent_order.status != "payment_failed":
                    # Customer actually purchased!
                    sess.created_order_id = recent_order.id
                    sess.lifecycle_status = "RECOVERED"
                    continue

        # Must have passed inactivity threshold unless explicit payment failure friction occurred
        has_payment_failure = bool(
            db.scalar(
                select(CartEvent).where(
                    CartEvent.cart_session_id == sess.id,
                    CartEvent.event_type == "PAYMENT_FAILED",
                )
            )
        )
        if last_act > abandon_cutoff and not has_payment_failure:
            continue

        # Idempotent check: never duplicate AbandonedCart for same cart_session_id
        existing_ab = db.scalar(select(AbandonedCart).where(AbandonedCart.cart_session_id == sess.id))
        if existing_ab:
            continue

        sess.lifecycle_status = "ABANDONED"
        ab = AbandonedCart(
            cart_session_id=sess.id,
            cart_ref=sess.cart_ref,
            customer_id=sess.customer_id,
            session_id=sess.session_id,
            cart_value=sess.cart_value,
            currency=sess.currency,
            items_count=sess.items_count,
            product_summary=_summarize_products(sess.items_snapshot_json),
            last_checkout_stage=sess.last_checkout_stage or ("payment_failed" if has_payment_failure else "cart_active"),
            lifecycle_status="ABANDONED",
            holdout_group=sess.holdout_group,
            last_activity_at=last_act,
            detected_at=now,
        )
        db.add(ab)
        db.flush()
        newly_detected.append(ab)

    db.flush()
    return {
        "detected": newly_detected,
        "detected_ids": [a.id for a in newly_detected],
        "expired": expired_count,
    }
