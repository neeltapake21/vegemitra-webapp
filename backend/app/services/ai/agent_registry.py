"""Registry of all 6 specialized VegMitra / FreshKart AI agents and their explicit backend tool permissions."""
from __future__ import annotations

import json
from typing import Dict, List

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import AIAgent, AIAgentPermission
from ...services.retention_service import ensure_default_churn_settings


AGENT_DEFINITIONS: List[Dict[str, str]] = [
    {
        "slug": "order_management",
        "name": "Intelligent Order Management Agent",
        "description": "Evaluates verified nearby women prep hubs, checks active load/leafy capability, recommends partner assignment, detects acceptance delays, and recommends reassignments.",
    },
    {
        "slug": "preparation_monitoring",
        "name": "Preparation & Quality Monitoring Agent",
        "description": "Tracks prep checklists, packaging/refrigeration compliance, overdue SLA prep timers, and assists visually with packaging photos (never replaces human food-safety certification).",
    },
    {
        "slug": "delivery_optimization",
        "name": "Smart Delivery Optimization Agent",
        "description": "Scores available verified riders by distance/route ETA/workload, recommends pickup assignment after Ready-for-Pickup, and detects delivery delays.",
    },
    {
        "slug": "customer_retention",
        "name": "Customer Retention & Churn Prediction Agent",
        "description": "Computes RFM segmentation, rule-based churn risk, cohort retention, CLV, and consent-aware win-back/reorder recommendations.",
    },
    {
        "slug": "business_intelligence",
        "name": "Business Intelligence & Operations Agent",
        "description": "Synthesizes verified DB GMV, procurement/prep/delivery/packaging costs, contribution margins, wastage, and SLA trends into executive operational insights.",
    },
    {
        "slug": "customer_support",
        "name": "Customer Support Agent",
        "description": "Handles authorized customer order inquiries, delivery tracking checks, cutting/damaged/missing item support tickets, and queues refund requests for Admin approval.",
    },
    {
        "slug": "cart_recovery",
        "name": "Cart Abandonment & Recovery Agent",
        "description": "Detects genuinely abandoned carts, investigates customer journey friction evidence vs AI hypotheses, recommends margin-checked recovery strategies, schedules consent-compliant reminders, and measures holdout lift.",
    },
]

DEFAULT_TOOL_PERMISSIONS = [
    # Agent 1: Order Management
    ("order_management", "find_available_partners", "read_only", '["admin","system"]', "Read nearby verified online prep partners and capacities."),
    ("order_management", "recommend_partner", "low_risk", '["admin","system"]', "Score and recommend best verified prep partner for an order."),
    ("order_management", "recommend_reassignment", "low_risk", '["admin","system"]', "Detect timed-out/unaccepted orders and notify Ops Admin."),
    ("order_management", "notify_admin", "low_risk", '["admin","system","prep_partner","delivery_partner"]', "Send real-time operational alert to Ops Admins."),
    # Agent 2: Preparation & Quality Monitoring
    ("preparation_monitoring", "check_preparation_delay", "read_only", '["admin","system","prep_partner"]', "Inspect active prep tasks vs SLA deadlines & cold-storage logs."),
    ("preparation_monitoring", "notify_admin", "low_risk", '["admin","system","prep_partner"]', "Alert Ops Admins of delayed prep or temperature alerts."),
    # Agent 3: Smart Delivery Optimization
    ("delivery_optimization", "find_available_riders", "read_only", '["admin","system"]', "List verified online delivery partners near pickup hub."),
    ("delivery_optimization", "get_route_eta", "read_only", '["admin","system","delivery_partner","customer"]', "Compute distance and ETA via Google Routes API / fallback."),
    ("delivery_optimization", "notify_admin", "low_risk", '["admin","system","delivery_partner"]', "Alert Ops Admins of pickup/delivery SLA delays."),
    # Agent 4: Customer Retention
    ("customer_retention", "get_customer_rfm", "read_only", '["admin","system"]', "Read/recompute verified customer RFM scores and churn risk."),
    ("customer_retention", "get_customer_order_history", "read_only", '["admin","system","customer"]', "Read authorized customer historical orders and preferences."),
    ("customer_retention", "create_coupon_recommendation", "low_risk", '["admin","system"]', "Create consent-checked win-back/reorder campaign (major discounts >12% require Admin approval)."),
    # Agent 5: Business Intelligence
    ("business_intelligence", "get_daily_revenue", "read_only", '["admin","system"]', "Fetch verified daily/weekly/monthly GMV and order counts."),
    ("business_intelligence", "get_contribution_margin", "read_only", '["admin","system"]', "Fetch verified unit economics and cost breakdowns."),
    # Agent 6: Customer Support
    ("customer_support", "get_customer_order_history", "read_only", '["admin","system","customer"]', "Read only the authenticated customer's authorized order records."),
    ("customer_support", "create_support_ticket", "low_risk", '["admin","system","customer"]', "Create structured customer support ticket in DB."),
    ("customer_support", "flag_refund_approval", "sensitive_requires_approval", '["admin","system","customer"]', "Queue a refund/compensation request for mandatory Admin approval."),
    # Agent 7: Cart Abandonment & Recovery
    ("cart_recovery", "get_cart_details", "read_only", '["admin","system"]', "Read cart session items, snapshot totals, and lifecycle status."),
    ("cart_recovery", "get_cart_event_history", "read_only", '["admin","system"]', "Read sanitized chronological behavioral journey events for a cart session."),
    ("cart_recovery", "get_checkout_progress", "read_only", '["admin","system"]', "Inspect checkout stage transitions, delivery fee display, and validation signals."),
    ("cart_recovery", "get_payment_status", "read_only", '["admin","system"]', "Check actual backend payment gateway state without sensitive credentials."),
    ("cart_recovery", "get_delivery_fee", "read_only", '["admin","system"]', "Inspect current delivery charge and free-delivery threshold for cart value."),
    ("cart_recovery", "get_product_availability", "read_only", '["admin","system"]', "Verify real-time vegetable availability and find available alternatives."),
    ("cart_recovery", "get_customer_purchase_history", "read_only", '["admin","system"]', "Inspect historical order count, AOV, and past abandonment frequency."),
    ("cart_recovery", "get_customer_feedback", "read_only", '["admin","system"]', "Read voluntary customer abandonment feedback responses."),
    ("cart_recovery", "classify_abandonment_reason", "low_risk", '["admin","system"]', "Record evidence-backed abandonment reason classification with confidence score."),
    ("cart_recovery", "calculate_recovery_eligibility", "read_only", '["admin","system"]', "Verify consent, opt-out, frequency cap, quiet hours, holdout cohort, and discount margin."),
    ("cart_recovery", "recommend_recovery_action", "low_risk", '["admin","system"]', "Recommend scenario-matched recovery action prioritizing non-discount options first."),
    ("cart_recovery", "create_recovery_campaign_draft", "sensitive_requires_approval", '["admin","system"]', "Create margin-calculated recovery discount campaign requiring Admin approval when above threshold."),
    ("cart_recovery", "send_authorized_reminder", "low_risk", '["admin","system"]', "Deliver a scheduled consent-checked recovery notification."),
    ("cart_recovery", "create_admin_alert", "low_risk", '["admin","system"]', "Alert Ops Admins of repeated abandonments or payment friction spikes."),
    ("cart_recovery", "record_recovery_outcome", "low_risk", '["admin","system"]', "Record order attribution and contribution margin for a recovered cart."),
]


def seed_ai_registry(db: Session) -> None:
    """Ensure all 6 agents, default tool permissions, and churn config rows exist."""
    ensure_default_churn_settings(db)
    for meta in AGENT_DEFINITIONS:
        agent = db.scalar(select(AIAgent).where(AIAgent.slug == meta["slug"]))
        if not agent:
            db.add(
                AIAgent(
                    slug=meta["slug"],
                    name=meta["name"],
                    description=meta["description"],
                    is_enabled=True,
                    operational_state="idle",
                )
            )
    for agent_slug, tool_name, risk_level, roles_json, desc in DEFAULT_TOOL_PERMISSIONS:
        perm = db.scalar(
            select(AIAgentPermission).where(
                AIAgentPermission.agent_slug == agent_slug,
                AIAgentPermission.tool_name == tool_name,
            )
        )
        if not perm:
            db.add(
                AIAgentPermission(
                    agent_slug=agent_slug,
                    tool_name=tool_name,
                    allowed_risk_level=risk_level,
                    is_allowed=True,
                    allowed_roles_json=roles_json,
                    description=desc,
                )
            )
    db.flush()


def list_registered_agents(db: Session) -> List[Dict]:
    seed_ai_registry(db)
    agents = db.scalars(select(AIAgent).order_by(AIAgent.id.asc())).all()
    perms = db.scalars(select(AIAgentPermission)).all()
    perms_by_agent: Dict[str, List[Dict]] = {}
    for p in perms:
        perms_by_agent.setdefault(p.agent_slug, []).append(
            {
                "tool_name": p.tool_name,
                "risk_level": p.allowed_risk_level,
                "is_allowed": p.is_allowed,
                "allowed_roles": json.loads(p.allowed_roles_json or "[]"),
                "description": p.description,
            }
        )
    return [
        {
            "id": a.id,
            "slug": a.slug,
            "name": a.name,
            "description": a.description,
            "is_enabled": a.is_enabled,
            "operational_state": a.operational_state if a.is_enabled else "disabled",
            "tasks_processed": a.tasks_processed,
            "successful_actions": a.successful_actions,
            "failed_actions": a.failed_actions,
            "last_executed_at": a.last_executed_at.isoformat() if a.last_executed_at else None,
            "last_error": a.last_error,
            "permissions": perms_by_agent.get(a.slug, []),
        }
        for a in agents
    ]
