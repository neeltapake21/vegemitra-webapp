from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.database import Base, get_db, run_schema_migrations  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    AbandonedCart,
    AIAgentExecutionLog,
    CartEvent,
    CartInvestigation,
    Notification,
    Order,
    PlatformSetting,
    RecoveryAction,
    RecoveryAttribution,
    RecoveryCampaign,
    ShoppingCartSession,
    User,
    Vegetable,
)
from app.seed import seed_database  # noqa: E402
from app.services.agents.cartRecovery.abandonment_detector import (  # noqa: E402
    detect_abandoned_carts,
    get_cart_recovery_settings,
)
from app.services.agents.cartRecovery.cart_recovery_agent import run_cart_recovery_cycle  # noqa: E402
from app.services.agents.cartRecovery.recovery_executor import (  # noqa: E402
    execute_due_recovery_actions,
    schedule_recovery_actions,
)
from app.services.agents.cartRecovery.recovery_planner import (  # noqa: E402
    build_personalized_recovery_plan,
    calculate_discount_margin_impact,
)


@pytest.fixture()
def env(tmp_path: Path) -> Generator[Dict[str, object], None, None]:
    db_file = tmp_path / "cart_recovery_test.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    run_schema_migrations(engine)

    with TestingSessionLocal() as db:
        seed_database(db)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield {"client": client, "SessionLocal": TestingSessionLocal}
    app.dependency_overrides.clear()


def _login_headers(client: TestClient, email: str, password: str) -> Dict[str, str]:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _age_cart_session(SessionLocal, customer_id: int, minutes_ago: int = 45) -> int:
    with SessionLocal() as db:
        sess = db.scalar(
            select(ShoppingCartSession)
            .where(ShoppingCartSession.customer_id == customer_id)
            .order_by(ShoppingCartSession.id.desc())
        )
        assert sess is not None
        sess.holdout_group = "treatment"
        sess.last_activity_at = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
        sess.created_at = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago + 10)
        db.commit()
        return sess.id


def test_scenario_a_full_abandonment_to_recovery_attribution(env):
    """
    Scenario A:
    Customer views & adds items -> leaves inactive -> Sweep detects & investigates ->
    Reminder delivered (+ notification) -> Customer views/clicks prompt ->
    Customer completes checkout -> Cart RECOVERED + single RecoveryAttribution + Overview KPIs.
    """
    client: TestClient = env["client"]  # type: ignore[assignment]
    SessionLocal = env["SessionLocal"]

    cust_hdr = _login_headers(client, "riya@demo.in", "Demo@123")
    admin_hdr = _login_headers(client, "admin@vegmitra.in", "Admin@123")

    # Fetch first two vegetables
    cat_res = client.get("/api/catalogue/vegetables")
    assert cat_res.status_code == 200
    vegs = cat_res.json()["vegetables"]
    veg1 = vegs[0]

    # Log journey events
    ev1 = client.post(
        "/api/cart-recovery/events",
        headers=cust_hdr,
        json={
            "event_type": "PRODUCT_VIEWED",
            "product_ids": [veg1["id"]],
            "prices": [veg1["base_price_500g"]],
        },
    )
    assert ev1.status_code == 201

    # Add vegetable to persisted cart
    add_res = client.post(
        "/api/cart/items",
        headers=cust_hdr,
        json={
            "vegetable_id": veg1["id"],
            "quantity_label": "500g",
            "quantity_grams": 500,
            "cut_preference": veg1["available_cut_options"][0],
            "packets": 2,
        },
    )
    assert add_res.status_code == 200

    # Simulate delivery fee shock view
    client.post(
        "/api/cart-recovery/events",
        headers=cust_hdr,
        json={"event_type": "DELIVERY_FEE_DISPLAYED", "checkout_stage": "checkout_summary"},
    )

    # Age cart past default 30m inactivity threshold and force treatment group
    sess_id = _age_cart_session(SessionLocal, add_res.json()["items"][0]["id"] if False else 2, minutes_ago=45)
    # Wait: ensure exact customer_id lookup
    me = client.get("/api/auth/me", headers=cust_hdr).json()
    _age_cart_session(SessionLocal, me["id"], minutes_ago=45)

    # Admin triggers recovery sweep with immediate step 1 delivery (deterministic mode for predictable CI)
    sweep_res = client.post(
        "/api/admin/cart-recovery/sweep",
        headers=admin_hdr,
        json={"schedule_immediate_step1": True, "use_gemini": False},
    )
    assert sweep_res.status_code == 200, sweep_res.text
    sdata = sweep_res.json()
    assert sdata["detected_new_abandoned"] >= 1
    assert sdata["actions_delivered"] >= 1

    # Verify AbandonedCart + CartInvestigation + Notification created
    with SessionLocal() as db:
        ab = db.scalar(select(AbandonedCart).where(AbandonedCart.customer_id == me["id"]))
        assert ab is not None
        inv = db.scalar(select(CartInvestigation).where(CartInvestigation.abandoned_cart_id == ab.id))
        assert inv is not None
        assert inv.suspected_reason == "DELIVERY_COST_CONCERN"
        assert len(json.loads(inv.observed_facts_json)) >= 2
        notif = db.scalar(
            select(Notification).where(
                Notification.user_id == me["id"],
                Notification.event_type.like("cart_recovery_%"),
            )
        )
        assert notif is not None

    # Customer fetches active recovery prompt & clicks it
    prompt_res = client.get("/api/cart-recovery/active-prompt", headers=cust_hdr)
    assert prompt_res.status_code == 200
    prompt = prompt_res.json()["prompt"]
    assert prompt is not None
    assert prompt["recovery_action_id"] is not None

    act_click = client.post(
        "/api/cart-recovery/action-event",
        headers=cust_hdr,
        json={"recovery_action_id": prompt["recovery_action_id"], "interaction": "clicked"},
    )
    assert act_click.status_code == 200

    # Customer completes checkout (COD for clean synchronous settlement)
    chk = client.post(
        "/api/orders/checkout",
        headers=cust_hdr,
        json={
            "customer_name": "Riya Customer",
            "mobile": "9876543210",
            "delivery_address": "Flat 302, Green Meadows",
            "area_locality": "Kothrud, Pune",
            "pincode": "411038",
            "delivery_slot": "Express (45-60 mins)",
            "payment_method": "COD",
        },
    )
    assert chk.status_code == 200, chk.text
    order_id = chk.json()["order"]["id"]

    # Verify AbandonedCart transitioned to RECOVERED + single RecoveryAttribution exists
    with SessionLocal() as db:
        ab_after = db.scalar(select(AbandonedCart).where(AbandonedCart.customer_id == me["id"]))
        assert ab_after.lifecycle_status == "RECOVERED"
        assert ab_after.recovered_order_id == order_id
        attrs = db.scalars(select(RecoveryAttribution).where(RecoveryAttribution.order_id == order_id)).all()
        assert len(attrs) == 1
        assert attrs[0].recovered_revenue_inr > 0

    # Admin analytics overview reflects real DB counts
    ov = client.get("/api/admin/cart-recovery/overview?date_range=30d", headers=admin_hdr)
    assert ov.status_code == 200
    metrics = ov.json()["overview_metrics"]
    assert metrics["abandoned_carts"] >= 1
    assert metrics["recovered_carts"] >= 1
    assert metrics["recovered_order_value_inr"] > 0


def test_scenario_b_payment_failure_investigation_and_retry(env):
    """
    Scenario B:
    Customer gets simulated UPI payment failure -> PAYMENT_FAILED logged ->
    Detector catches immediately -> Investigated strictly as PAYMENT_FAILURE ->
    Retry UPI succeeds without creating duplicate Order or duplicate RecoveryAttribution.
    """
    client: TestClient = env["client"]  # type: ignore[assignment]
    SessionLocal = env["SessionLocal"]

    cust_hdr = _login_headers(client, "riya@demo.in", "Demo@123")
    admin_hdr = _login_headers(client, "admin@vegmitra.in", "Admin@123")
    me = client.get("/api/auth/me", headers=cust_hdr).json()

    vegs = client.get("/api/catalogue/vegetables").json()["vegetables"]
    client.post(
        "/api/cart/items",
        headers=cust_hdr,
        json={
            "vegetable_id": vegs[1]["id"],
            "quantity_label": "500g",
            "quantity_grams": 500,
            "cut_preference": vegs[1]["available_cut_options"][0],
            "packets": 2,
        },
    )

    chk = client.post(
        "/api/orders/checkout",
        headers=cust_hdr,
        json={
            "customer_name": "Riya Customer",
            "mobile": "9876543210",
            "delivery_address": "Flat 302, Green Meadows",
            "area_locality": "Kothrud, Pune",
            "pincode": "411038",
            "delivery_slot": "Express (45-60 mins)",
            "payment_method": "UPI_DEMO",
        },
    )
    assert chk.status_code == 200
    order_id = chk.json()["order"]["id"]

    # Simulate payment failure
    fail_res = client.post(
        f"/api/orders/{order_id}/payment/simulate-upi",
        headers=cust_hdr,
        json={"upi_vpa_demo": "riya@okaxis", "simulate_success": False},
    )
    assert fail_res.status_code == 200
    assert fail_res.json()["status"] == "payment_failed"

    with SessionLocal() as db:
        sess = db.scalar(
            select(ShoppingCartSession)
            .where(ShoppingCartSession.customer_id == me["id"])
            .order_by(ShoppingCartSession.id.desc())
        )
        sess.holdout_group = "treatment"
        db.commit()

    # Payment failure friction should detect immediately even before 30m elapsed
    sweep = client.post(
        "/api/admin/cart-recovery/sweep",
        headers=admin_hdr,
        json={"schedule_immediate_step1": True, "use_gemini": False},
    ).json()
    assert sweep["detected_new_abandoned"] >= 1

    with SessionLocal() as db:
        ab = db.scalar(select(AbandonedCart).where(AbandonedCart.customer_id == me["id"]))
        inv = db.scalar(select(CartInvestigation).where(CartInvestigation.abandoned_cart_id == ab.id))
        assert inv.suspected_reason == "PAYMENT_FAILURE"
        assert inv.recommended_strategy == "payment_assistance"

    # Now retry payment on same order
    retry_res = client.post(
        f"/api/orders/{order_id}/payment/simulate-upi",
        headers=cust_hdr,
        json={"upi_vpa_demo": "riya@okaxis", "simulate_success": True},
    )
    assert retry_res.status_code == 200
    assert retry_res.json()["status"] == "confirmed"

    with SessionLocal() as db:
        attrs = db.scalars(select(RecoveryAttribution).where(RecoveryAttribution.order_id == order_id)).all()
        assert len(attrs) == 1
        ab_after = db.scalar(select(AbandonedCart).where(AbandonedCart.customer_id == me["id"]))
        assert ab_after.lifecycle_status == "RECOVERED"


def test_scenario_c_unavailable_product_suggests_substitute_without_silent_mutation(env):
    """
    Scenario C:
    Vegetable marked unavailable after being added to cart -> Investigated as PRODUCT_UNAVAILABLE ->
    Active prompt offers genuine alternative -> Cart is NOT silently modified!
    """
    client: TestClient = env["client"]  # type: ignore[assignment]
    SessionLocal = env["SessionLocal"]

    cust_hdr = _login_headers(client, "riya@demo.in", "Demo@123")
    admin_hdr = _login_headers(client, "admin@vegmitra.in", "Admin@123")
    me = client.get("/api/auth/me", headers=cust_hdr).json()

    vegs = client.get("/api/catalogue/vegetables").json()["vegetables"]
    target_veg = vegs[0]

    client.post(
        "/api/cart/items",
        headers=cust_hdr,
        json={
            "vegetable_id": target_veg["id"],
            "quantity_label": "500g",
            "quantity_grams": 500,
            "cut_preference": target_veg["available_cut_options"][0],
            "packets": 1,
        },
    )

    # Mark target vegetable unavailable & age session
    with SessionLocal() as db:
        v = db.get(Vegetable, target_veg["id"])
        v.is_available = False
        sess = db.scalar(
            select(ShoppingCartSession)
            .where(ShoppingCartSession.customer_id == me["id"])
            .order_by(ShoppingCartSession.id.desc())
        )
        sess.holdout_group = "treatment"
        sess.last_activity_at = datetime.now(timezone.utc) - timedelta(minutes=45)
        db.commit()

    client.post(
        "/api/admin/cart-recovery/sweep",
        headers=admin_hdr,
        json={"schedule_immediate_step1": True, "use_gemini": False},
    )

    prompt = client.get("/api/cart-recovery/active-prompt", headers=cust_hdr).json()["prompt"]
    assert prompt is not None
    assert prompt["suspected_reason"] == "PRODUCT_UNAVAILABLE"
    assert prompt["alternative_vegetable"] is not None
    assert prompt["alternative_vegetable"]["id"] != target_veg["id"]

    # Crucial check: original cart items remain untouched until customer explicitly clicks Add Substitute
    cart_now = client.get("/api/cart", headers=cust_hdr).json()["items"]
    assert len(cart_now) == 1
    assert cart_now[0]["vegetable"]["id"] == target_veg["id"]


def test_scenario_d_purchase_before_reminder_cancels_scheduled_actions(env):
    """
    Scenario D:
    Cart is abandoned and scheduled for +1h reminder -> Customer buys before reminder executes ->
    Executing due reminders cancels action as `cancelled_purchased` with zero spam notification.
    """
    client: TestClient = env["client"]  # type: ignore[assignment]
    SessionLocal = env["SessionLocal"]

    cust_hdr = _login_headers(client, "riya@demo.in", "Demo@123")
    admin_hdr = _login_headers(client, "admin@vegmitra.in", "Admin@123")
    me = client.get("/api/auth/me", headers=cust_hdr).json()

    vegs = client.get("/api/catalogue/vegetables").json()["vegetables"]
    client.post(
        "/api/cart/items",
        headers=cust_hdr,
        json={
            "vegetable_id": vegs[2]["id"],
            "quantity_label": "500g",
            "quantity_grams": 500,
            "cut_preference": vegs[2]["available_cut_options"][0],
            "packets": 2,
        },
    )
    _age_cart_session(SessionLocal, me["id"], minutes_ago=40)

    # Schedule (+60m future, not immediate)
    client.post(
        "/api/admin/cart-recovery/sweep",
        headers=admin_hdr,
        json={"schedule_immediate_step1": False, "use_gemini": False},
    )

    with SessionLocal() as db:
        scheduled = db.scalars(
            select(RecoveryAction).where(
                RecoveryAction.customer_id == me["id"],
                RecoveryAction.execution_status == "scheduled",
            )
        ).all()
        assert len(scheduled) >= 1

    # Customer completes checkout before scheduled reminder fires
    chk = client.post(
        "/api/orders/checkout",
        headers=cust_hdr,
        json={
            "customer_name": "Riya Customer",
            "mobile": "9876543210",
            "delivery_address": "Flat 302",
            "area_locality": "Kothrud, Pune",
            "pincode": "411038",
            "delivery_slot": "Express (45-60 mins)",
            "payment_method": "COD",
        },
    )
    assert chk.status_code == 200

    with SessionLocal() as db:
        acts = db.scalars(select(RecoveryAction).where(RecoveryAction.customer_id == me["id"])).all()
        assert all(a.execution_status == "cancelled_purchased" for a in acts)
        # Even executing due loop later must send 0 messages
        res = execute_due_recovery_actions(
            db,
            now_override=datetime.now(timezone.utc) + timedelta(hours=25),
            bypass_quiet_hours=True,
        )
        assert res["delivered"] == 0


def test_scenario_e_discount_margin_approval_and_coupon_checkout(env):
    """
    Scenario E:
    Margin calculator enforces MOV and margin floor; above-auto discount requires Admin approval ->
    Admin approves campaign -> Customer validates coupon & discount is applied at checkout.
    """
    client: TestClient = env["client"]  # type: ignore[assignment]
    SessionLocal = env["SessionLocal"]

    cust_hdr = _login_headers(client, "riya@demo.in", "Demo@123")
    admin_hdr = _login_headers(client, "admin@vegmitra.in", "Admin@123")
    me = client.get("/api/auth/me", headers=cust_hdr).json()

    vegs = client.get("/api/catalogue/vegetables").json()["vegetables"]
    # Add high-value pack (₹225+ -> >= MOV ₹199)
    client.post(
        "/api/cart/items",
        headers=cust_hdr,
        json={
            "vegetable_id": vegs[0]["id"],
            "quantity_label": "1kg",
            "quantity_grams": 1000,
            "cut_preference": vegs[0]["available_cut_options"][0],
            "packets": 2,
        },
    )
    _age_cart_session(SessionLocal, me["id"], minutes_ago=50)

    # Configure semi_autonomous with auto-approve <= 5% and high cart discount -> creates pending approval if above 5%
    client.post(
        "/api/admin/cart-recovery/settings",
        headers=admin_hdr,
        json={
            "cart_recovery_agent_mode": "ai_assisted",
            "cart_auto_approve_discount_pct": 5.0,
            "cart_min_order_for_discount_inr": 199.0,
        },
    )

    with SessionLocal() as db:
        econ_low = calculate_discount_margin_impact(db, 100.0, 10.0)
        assert econ_low["eligible_min_order"] is False
        econ_ok = calculate_discount_margin_impact(db, 400.0, 10.0)
        assert econ_ok["eligible_min_order"] is True
        assert econ_ok["margin_positive"] is True
        assert econ_ok["requires_admin_approval"] is True

        # Detect and force PRICE_CONCERN investigation to create a discount campaign draft
        detect_abandoned_carts(db, now_override=datetime.now(timezone.utc) + timedelta(minutes=5))
        ab = db.scalar(select(AbandonedCart).where(AbandonedCart.customer_id == me["id"]))
        inv = CartInvestigation(
            abandoned_cart_id=ab.id,
            observed_facts_json=json.dumps(["High cart value ₹390 left at payment review"]),
            observed_signals_json=json.dumps({"cart_value": 390.0}),
            suspected_reason="PRICE_CONCERN",
            confidence_score=0.78,
            supporting_evidence_json=json.dumps(["Repeated price checks"]),
            alternative_explanations_json=json.dumps(["Delivery fee evaluation"]),
            recommended_strategy="capped_discount",
            requires_human_approval=True,
            ai_hypothesis_summary="Hypothesis: customer paused due to overall basket spend.",
            model_version="deterministic_test",
        )
        db.add(inv)
        db.flush()
        plan = build_personalized_recovery_plan(db, ab, inv)
        schedule_recovery_actions(db, ab, plan, schedule_immediate_step1=True)
        camp = plan["campaign"]
        assert camp.status == "draft_pending_approval"
        assert camp.coupon_code is not None
        camp_id = camp.id
        coupon_code = camp.coupon_code
        db.commit()

    # Before approval, validating coupon must fail cleanly
    pre_val = client.post(
        "/api/cart-recovery/validate-coupon",
        headers=cust_hdr,
        json={"coupon_code": coupon_code, "cart_value": 390.0},
    )
    assert pre_val.status_code == 404

    # Admin approves campaign -> coupon activates & action delivers
    dec = client.post(
        f"/api/admin/cart-recovery/campaigns/{camp_id}/decision",
        headers=admin_hdr,
        json={"decision": "approve", "note": "Approved for loyalty recovery"},
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "approved"

    # Now validate coupon succeeds
    val_ok = client.post(
        "/api/cart-recovery/validate-coupon",
        headers=cust_hdr,
        json={"coupon_code": coupon_code, "cart_value": 390.0},
    )
    assert val_ok.status_code == 200
    discount_amt = val_ok.json()["discount_amount_inr"]
    assert discount_amt > 0

    # Apply at checkout -> Order records coupon_code and reduced total_amount
    chk = client.post(
        "/api/orders/checkout",
        headers=cust_hdr,
        json={
            "customer_name": "Riya Customer",
            "mobile": "9876543210",
            "delivery_address": "Flat 302",
            "area_locality": "Kothrud, Pune",
            "pincode": "411038",
            "delivery_slot": "Express (45-60 mins)",
            "payment_method": "COD",
            "coupon_code": coupon_code,
        },
    )
    assert chk.status_code == 200, chk.text
    order_data = chk.json()["order"]
    assert order_data["coupon_code"] == coupon_code
    assert order_data["discount_amount"] == discount_amt


def test_scenario_f_gemini_failure_falls_back_cleanly(env, monkeypatch):
    """
    Scenario F:
    Even when Gemini raises an error/timeout, CartInvestigation completes cleanly using deterministic
    rule fallback without falsely inventing PAYMENT_FAILURE and without breaking checkout.
    """
    client: TestClient = env["client"]  # type: ignore[assignment]
    SessionLocal = env["SessionLocal"]

    cust_hdr = _login_headers(client, "riya@demo.in", "Demo@123")
    admin_hdr = _login_headers(client, "admin@vegmitra.in", "Admin@123")
    me = client.get("/api/auth/me", headers=cust_hdr).json()

    vegs = client.get("/api/catalogue/vegetables").json()["vegetables"]
    client.post(
        "/api/cart/items",
        headers=cust_hdr,
        json={
            "vegetable_id": vegs[0]["id"],
            "quantity_label": "250g",
            "quantity_grams": 250,
            "cut_preference": vegs[0]["available_cut_options"][0],
            "packets": 1,
        },
    )
    _age_cart_session(SessionLocal, me["id"], minutes_ago=50)

    from app.services.ai import gemini_client as gc_module

    def _raise_gemini(*args, **kwargs):
        raise RuntimeError("Simulated Gemini timeout")

    monkeypatch.setattr(gc_module.gemini_client, "is_configured", True)
    monkeypatch.setattr(gc_module.gemini_client, "generate_with_tools", _raise_gemini)

    sweep = client.post(
        "/api/admin/cart-recovery/sweep",
        headers=admin_hdr,
        json={"schedule_immediate_step1": True, "use_gemini": True},
    )
    assert sweep.status_code == 200
    assert sweep.json()["investigated"] >= 1

    with SessionLocal() as db:
        inv = db.scalar(select(CartInvestigation).order_by(CartInvestigation.id.desc()))
        assert inv is not None
        assert inv.model_version == "deterministic_fallback"
        # Anti-hallucination guarantee: never fabricate PAYMENT_FAILURE without failed payments
        assert inv.suspected_reason != "PAYMENT_FAILURE"


def test_edge_cases_security_dedup_opt_out_holdout_quiet_hours_rbac(env):
    """
    Edge cases:
    - Duplicate event_id ignored idempotently
    - Sensitive credentials/OTP/PIN stripped from event_data_json
    - Cleared cart excluded from detection
    - Guest browsing -> login /merge-guest associates session
    - Holdout group suppresses customer reminders
    - Quiet hours defers scheduled reminder when bypass_quiet_hours=False
    - Unsubscribe cancels pending actions & blocks future messages
    - Non-admin blocked (403) from /api/admin/cart-recovery/*
    """
    client: TestClient = env["client"]  # type: ignore[assignment]
    SessionLocal = env["SessionLocal"]

    cust_hdr = _login_headers(client, "riya@demo.in", "Demo@123")
    admin_hdr = _login_headers(client, "admin@vegmitra.in", "Admin@123")
    me = client.get("/api/auth/me", headers=cust_hdr).json()

    # 1. RBAC guard
    forbidden = client.get("/api/admin/cart-recovery/overview", headers=cust_hdr)
    assert forbidden.status_code == 403

    # 2. Sensitive sanitization & event_id deduplication + Guest merge
    guest_sid = "guest_edge_session_01"
    ev_payload = {
        "event_id": "unique_ev_12345",
        "event_type": "PRODUCT_VIEWED",
        "session_id": guest_sid,
        "product_ids": [1],
        "event_data": {
            "password": "secret",
            "otp": "999999",
            "upi_pin": "1234",
            "safe_note": "fresh onion",
        },
    }
    r1 = client.post("/api/cart-recovery/events", json=ev_payload)
    r2 = client.post("/api/cart-recovery/events", json=ev_payload)
    assert r1.status_code == 201 and r1.json()["status"] == "recorded"
    assert r2.status_code == 201 and r2.json()["status"] == "duplicate_ignored"

    merge_res = client.post(
        "/api/cart-recovery/merge-guest",
        headers=cust_hdr,
        json={"guest_session_id": guest_sid, "consent_confirmed": True},
    )
    assert merge_res.status_code == 200
    assert merge_res.json()["merged_events"] >= 1

    with SessionLocal() as db:
        ev = db.scalar(select(CartEvent).where(CartEvent.event_id == "unique_ev_12345"))
        raw = json.loads(ev.event_data_json)
        assert "password" not in raw and "otp" not in raw and "upi_pin" not in raw
        assert raw["safe_note"] == "fresh onion"

    # 3. Cleared cart is excluded from abandonment detection
    vegs = client.get("/api/catalogue/vegetables").json()["vegetables"]
    client.post(
        "/api/cart/items",
        headers=cust_hdr,
        json={
            "vegetable_id": vegs[0]["id"],
            "quantity_label": "250g",
            "quantity_grams": 250,
            "cut_preference": vegs[0]["available_cut_options"][0],
            "packets": 1,
        },
    )
    client.delete("/api/cart", headers=cust_hdr)
    _age_cart_session(SessionLocal, me["id"], minutes_ago=60)
    with SessionLocal() as db:
        det = detect_abandoned_carts(db, now_override=datetime.now(timezone.utc) + timedelta(minutes=10))
        assert len(det["detected"]) == 0

    # 4. Holdout group & Quiet hours & Unsubscribe checks
    client.post(
        "/api/cart/items",
        headers=cust_hdr,
        json={
            "vegetable_id": vegs[0]["id"],
            "quantity_label": "500g",
            "quantity_grams": 500,
            "cut_preference": vegs[0]["available_cut_options"][0],
            "packets": 2,
        },
    )
    with SessionLocal() as db:
        sess = db.scalar(
            select(ShoppingCartSession)
            .where(ShoppingCartSession.customer_id == me["id"])
            .order_by(ShoppingCartSession.id.desc())
        )
        sess.holdout_group = "holdout"
        sess.last_activity_at = datetime.now(timezone.utc) - timedelta(minutes=60)
        db.commit()

    sweep_holdout = client.post(
        "/api/admin/cart-recovery/sweep",
        headers=admin_hdr,
        json={"schedule_immediate_step1": True, "use_gemini": False},
    ).json()
    assert sweep_holdout["detected_new_abandoned"] == 1
    assert sweep_holdout["actions_delivered"] == 0

    # Active prompt must be None for holdout user
    assert client.get("/api/cart-recovery/active-prompt", headers=cust_hdr).json()["prompt"] is None

    # Quiet hours check (23:30 UTC falls in 22-7 quiet window)
    with SessionLocal() as db:
        ab = db.scalar(select(AbandonedCart).where(AbandonedCart.customer_id == me["id"]))
        ab.holdout_group = "treatment"
        sess = db.get(ShoppingCartSession, ab.cart_session_id)
        sess.holdout_group = "treatment"
        db.query(RecoveryAction).delete()
        act = RecoveryAction(
            abandoned_cart_id=ab.id,
            customer_id=me["id"],
            reminder_step=1,
            action_type="cart_reminder",
            channel="in_app",
            subject="Test quiet",
            message_body="Body",
            approval_status="auto_approved",
            execution_status="scheduled",
            scheduled_at=datetime(2026, 12, 8, 20, 0, tzinfo=timezone.utc),
        )
        db.add(act)
        db.commit()

        quiet_res = execute_due_recovery_actions(
            db,
            now_override=datetime(2026, 12, 8, 23, 30, tzinfo=timezone.utc),
            bypass_quiet_hours=False,
        )
        assert quiet_res["deferred"] >= 1
        assert quiet_res["delivered"] == 0

    # Unsubscribe cancels scheduled action & records feedback
    fb_res = client.post(
        "/api/cart-recovery/feedback",
        headers=cust_hdr,
        json={"selected_reason": "Delivery charge was too high", "optional_comment": "Too costly for 1 item"},
    )
    assert fb_res.status_code == 201

    unsub = client.post("/api/cart-recovery/unsubscribe", headers=cust_hdr, json={"reason": "no_more"})
    assert unsub.status_code == 200
    with SessionLocal() as db:
        act_after = db.scalar(select(RecoveryAction).where(RecoveryAction.customer_id == me["id"]))
        assert act_after.execution_status == "cancelled_opted_out"
