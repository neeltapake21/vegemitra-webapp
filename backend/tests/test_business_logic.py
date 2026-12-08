from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.database import Base, get_db
from app.main import app
from app.models import DeliveryOTPVerification, Earnings, HandoverOTPVerification, Order, PreparationPartner, User
from app.seed import seed_database
from app.state_machine import InvalidOrderTransition, OrderStatus, transition_order


@pytest.fixture()
def test_client(tmp_path):
    db_file = tmp_path / "test_vegmitra.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON;")
        cur.close()

    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)

    seed_db = TestingSessionLocal()
    seed_database(seed_db)
    seed_db.close()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    yield client, TestingSessionLocal
    app.dependency_overrides.clear()


def _login(client: TestClient, mobile: str) -> str:
    res = client.post("/api/auth/login", json={"identifier": mobile, "password": "VegMitra@123"})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def test_catalogue_has_combos_and_39_plus_vegetables_and_zone_status(test_client):
    client, _ = test_client
    res = client.get("/api/catalogue/vegetables")
    assert res.status_code == 200
    vegs = res.json()["vegetables"]
    assert len(vegs) >= 43

    combos = client.get("/api/catalogue/vegetables?category=ready-to-cook-packs").json()["vegetables"]
    assert len(combos) >= 4
    assert any("Everyday Curry Cut" in c["english_name"] for c in combos)

    zone = client.get("/api/catalogue/zone-status?locality=Kothrud,%20Pune")
    assert zone.status_code == 200
    assert zone.json()["resolved_zone"] == "Kothrud, Pune"
    assert zone.json()["is_serviceable"] is True
    assert zone.json()["online_sellers_count"] >= 1
    assert any("Clean Kitchen" in s["store_name"] for s in zone.json()["active_sellers"])

    # Search by Hindi/English/Marathi keywords
    palak = client.get("/api/catalogue/vegetables?q=palak").json()["vegetables"]
    assert any("Palak" in v["english_name"] for v in palak)

    kanda = client.get("/api/catalogue/vegetables?q=कांदा").json()["vegetables"]
    assert len(kanda) >= 1

    leafy = client.get("/api/catalogue/vegetables?category=leafy").json()["vegetables"]
    assert len(leafy) == 12


def test_state_machine_blocks_invalid_transitions(test_client):
    _, SessionCls = test_client
    db = SessionCls()
    order = db.query(Order).filter(Order.order_code == "VM-261204-READY2").first()
    assert order is not None
    with pytest.raises(InvalidOrderTransition):
        transition_order(db, order, OrderStatus.DELIVERED, None, "system", "Illegal skip")
    db.close()


def test_unverified_and_offline_partners_never_assigned(test_client):
    client, SessionCls = test_client
    db = SessionCls()
    # Set Sunita & Kavita offline; Meena is unverified (pending)
    for mobile in ("9820022001", "9820022002"):
        u = db.query(User).filter(User.mobile == mobile).first()
        u.prep_partner.is_online = False
    db.commit()
    db.close()

    cust_token = _login(client, "9820011001")
    vegs = client.get("/api/catalogue/vegetables?q=Potato").json()["vegetables"]
    potato_id = vegs[0]["id"]

    res = client.post(
        "/api/cart/items",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={
            "vegetable_id": potato_id,
            "quantity_label": "500g",
            "quantity_grams": 500,
            "cut_preference": "Peeled & Diced",
            "packets": 1,
        },
    )
    assert res.status_code == 201

    checkout = client.post(
        "/api/orders/checkout",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={
            "customer_name": "Riya Sharma",
            "mobile": "9820011001",
            "delivery_address": "Flat 302, Green Meadows, Kothrud",
            "area_locality": "Kothrud, Pune",
            "pincode": "411038",
            "payment_method": "COD",
        },
    )
    assert checkout.status_code == 201
    order_data = checkout.json()["order"]
    # Neither offline partners nor unverified Meena should be assigned
    assert order_data["status"] == "failed_assignment"
    assert order_data["prep_partner"] is None


def test_end_to_end_upi_order_prep_delivery_otp_and_earnings_release(test_client):
    client, SessionCls = test_client
    cust_token = _login(client, "9820011001")
    sunita_token = _login(client, "9820022001")
    rohan_token = _login(client, "9820033001")

    # 1. Customer adds 1 kg Carrot & 500 g Palak (Module 13 scenario)
    carrot = client.get("/api/catalogue/vegetables/carrot").json()["vegetable"]
    palak = client.get("/api/catalogue/vegetables/palak-spinach").json()["vegetable"]

    for v, qty_lbl, qty_g, cut in [
        (carrot, "1kg", 1000, "Diced"),
        (palak, "500g", 500, "Chopped"),
    ]:
        r = client.post(
            "/api/cart/items",
            headers={"Authorization": f"Bearer {cust_token}"},
            json={
                "vegetable_id": v["id"],
                "quantity_label": qty_lbl,
                "quantity_grams": qty_g,
                "cut_preference": cut,
                "packets": 1,
            },
        )
        assert r.status_code == 201

    # 2. Checkout with Simulated UPI
    co = client.post(
        "/api/orders/checkout",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={
            "customer_name": "Riya Sharma",
            "mobile": "9820011001",
            "delivery_address": "Flat 302, Green Meadows, Kothrud",
            "area_locality": "Kothrud, Pune",
            "pincode": "411038",
            "payment_method": "UPI_DEMO",
        },
    )
    assert co.status_code == 201
    order_id = co.json()["order"]["id"]
    assert co.json()["order"]["status"] == "payment_pending"
    assert co.json()["payment_init"]["is_simulated"] is True

    # 3. Confirm Simulated UPI -> dispatches to Sunita (closest in Kothrud)
    pay = client.post(
        f"/api/orders/{order_id}/payment/simulate-upi",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={"upi_vpa_demo": "riya@okaxis", "simulate_success": True},
    )
    assert pay.status_code == 200
    assert pay.json()["order"]["payment_status"] == "demo_paid"
    assert pay.json()["order"]["payment"]["is_simulated"] is True
    assert pay.json()["order"]["status"] == "partner_assigned"
    assert pay.json()["order"]["offered_prep_partner"]["store_name"] == "Sunita's Clean Kitchen"

    # 4. Delivery partner CANNOT claim before Ready for Pickup
    premature_claim = client.post(
        f"/api/delivery-partner/pickups/{order_id}/claim",
        headers={"Authorization": f"Bearer {rohan_token}"},
    )
    assert premature_claim.status_code == 409

    # 5. Sunita sees incoming request (privacy check: no street address!) & accepts
    prep_dash = client.get("/api/prep-partner/dashboard", headers={"Authorization": f"Bearer {sunita_token}"}).json()
    offer = next(req for req in prep_dash["incoming_requests"] if req["order"]["id"] == order_id)
    assert "delivery_address" not in offer["order"]
    assert "customer_mobile" not in offer["order"]

    acc = client.post(
        f"/api/prep-partner/assignments/{offer['assignment_id']}/accept",
        headers={"Authorization": f"Bearer {sunita_token}"},
    )
    assert acc.status_code == 200

    # Double-accept / second accept attempt must fail atomically
    acc2 = client.post(
        f"/api/prep-partner/assignments/{offer['assignment_id']}/accept",
        headers={"Authorization": f"Bearer {sunita_token}"},
    )
    assert acc2.status_code == 409

    # Earnings exist but MUST remain locked until delivered
    db = SessionCls()
    prep_earning = db.query(Earnings).filter(Earnings.order_id == order_id, Earnings.role == "prep_partner").first()
    assert prep_earning is not None and prep_earning.status == "locked"
    db.close()

    # 6. Sunita cannot mark Ready for Pickup without hygiene, 7-point Quality Check, and Refrigerated Storage
    bad_ready = client.post(
        f"/api/prep-partner/orders/{order_id}/substage",
        headers={"Authorization": f"Bearer {sunita_token}"},
        json={"substage": "ready_for_pickup", "hygiene_confirmed": False},
    )
    assert bad_ready.status_code == 400

    # Complete wash, cut, package
    for st in ("inspection", "washing", "cutting_sorting"):
        assert client.post(
            f"/api/prep-partner/orders/{order_id}/substage",
            headers={"Authorization": f"Bearer {sunita_token}"},
            json={"substage": st},
        ).status_code == 200
    assert client.post(
        f"/api/prep-partner/orders/{order_id}/substage",
        headers={"Authorization": f"Bearer {sunita_token}"},
        json={"substage": "packaging_completed", "hygiene_confirmed": True},
    ).status_code == 200

    # Mandatory 7-point Quality Verification
    assert client.post(
        f"/api/prep-partner/orders/{order_id}/quality-check",
        headers={"Authorization": f"Bearer {sunita_token}"},
        json={
            "correct_vegetable": True,
            "correct_quantity": True,
            "correct_cutting_preference": True,
            "clean_preparation": True,
            "properly_sealed_packaging": True,
            "no_visible_contamination": True,
            "correct_order_label": True,
        },
    ).status_code == 200

    # Refrigerated Storage: out-of-range temp triggers alert & blocks Ready for Pickup
    bad_storage = client.post(
        f"/api/prep-partner/orders/{order_id}/storage",
        headers={"Authorization": f"Bearer {sunita_token}"},
        json={"storage_unit_id": "FRIDGE-K-01", "temperature_c": 14.5, "confirm_refrigerated": True},
    )
    assert bad_storage.status_code == 400

    # Valid refrigerated temp (3.0 C) logs STORED
    good_storage = client.post(
        f"/api/prep-partner/orders/{order_id}/storage",
        headers={"Authorization": f"Bearer {sunita_token}"},
        json={"storage_unit_id": "FRIDGE-K-01", "temperature_c": 3.0, "confirm_refrigerated": True},
    )
    assert good_storage.status_code == 200
    assert good_storage.json()["order"]["status"] == "stored"

    # Now Ready for Pickup succeeds and generates 6-digit Handover OTP ONLY visible to Prep Partner
    ready = client.post(
        f"/api/prep-partner/orders/{order_id}/substage",
        headers={"Authorization": f"Bearer {sunita_token}"},
        json={"substage": "ready_for_pickup", "hygiene_confirmed": True},
    )
    assert ready.status_code == 200
    assert ready.json()["order"]["status"] == "ready_for_pickup"
    handover_otp = ready.json()["order"]["handover_otp"]["code"]
    assert handover_otp is not None and len(handover_otp) == 6

    # 7. Rohan claims pickup; CANNOT bypass Handover OTP!
    claim = client.post(
        f"/api/delivery-partner/pickups/{order_id}/claim",
        headers={"Authorization": f"Bearer {rohan_token}"},
    )
    assert claim.status_code == 200
    bypass_out = client.post(
        f"/api/delivery-partner/deliveries/{order_id}/step",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"substage": "out_for_delivery"},
    )
    assert bypass_out.status_code == 400

    # Rohan goes to pickup & arrives at pickup
    for st in ("going_to_pickup", "arrived_at_pickup"):
        assert client.post(
            f"/api/delivery-partner/deliveries/{order_id}/step",
            headers={"Authorization": f"Bearer {rohan_token}"},
            json={"substage": st},
        ).status_code == 200

    # Wrong Handover OTP fails
    bad_ho = client.post(
        f"/api/delivery-partner/deliveries/{order_id}/verify-handover-otp",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"otp": "000000"},
    )
    assert bad_ho.status_code == 400

    # Valid 6-digit Handover OTP -> PICKED_UP
    good_ho = client.post(
        f"/api/delivery-partner/deliveries/{order_id}/verify-handover-otp",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"otp": handover_otp},
    )
    assert good_ho.status_code == 200
    assert good_ho.json()["delivery"]["status"] == "picked_up"
    assert good_ho.json()["delivery"]["handover_otp_verified"] is True

    # Duplicate Handover OTP reuse must fail
    dup_ho = client.post(
        f"/api/delivery-partner/deliveries/{order_id}/verify-handover-otp",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"otp": handover_otp},
    )
    assert dup_ho.status_code == 400

    # GPS denied handled gracefully without fake coordinates; valid GPS ping recorded
    denied_gps = client.post(
        f"/api/delivery-partner/deliveries/{order_id}/location",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"gps_permission_status": "denied"},
    )
    assert denied_gps.status_code == 200 and denied_gps.json()["recorded"] is False

    live_gps = client.post(
        f"/api/delivery-partner/deliveries/{order_id}/location",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"lat": 18.5082, "lng": 73.8091, "is_simulated": False, "gps_permission_status": "granted"},
    )
    assert live_gps.status_code == 200 and live_gps.json()["recorded"] is True

    # Start Delivery & Arrived at Customer (generates 6-digit Customer Delivery OTP)
    for st in ("out_for_delivery", "arrived_at_customer"):
        step_res = client.post(
            f"/api/delivery-partner/deliveries/{order_id}/step",
            headers={"Authorization": f"Bearer {rohan_token}"},
            json={"substage": st},
        )
        assert step_res.status_code == 200

    # 8. Customer views 6-digit OTP + live map tracking; Admin NEVER sees raw OTP!
    track = client.get(f"/api/orders/{order_id}", headers={"Authorization": f"Bearer {cust_token}"}).json()["order"]
    otp_code = track["delivery_otp"]
    assert otp_code is not None and len(otp_code) == 6
    assert track["tracking"]["driver_location"]["lat"] == 18.5082

    admin_token = _login(client, "9820099001")
    admin_orders = client.get("/api/admin/orders", headers={"Authorization": f"Bearer {admin_token}"}).json()["orders"]
    admin_row = next(o for o in admin_orders if o["id"] == order_id)
    assert admin_row["delivery_otp"] is None
    assert admin_row["handover_otp_status"] == "verified"
    assert admin_row["delivery_otp_status"] == "pending"

    # Wrong Customer OTP must be rejected
    bad_otp = client.post(
        f"/api/delivery-partner/deliveries/{order_id}/verify-otp",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"otp": "000000", "cod_cash_collected": False},
    )
    assert bad_otp.status_code == 400

    # Regenerate OTP works & old OTP becomes invalid
    regen = client.post(
        f"/api/orders/{order_id}/delivery-otp/regenerate",
        headers={"Authorization": f"Bearer {cust_token}"},
    )
    assert regen.status_code == 200
    new_otp = regen.json()["delivery_otp"]
    assert new_otp and len(new_otp) == 6

    # Correct OTP completes delivery, stops GPS, and releases both partners' earnings!
    good_otp = client.post(
        f"/api/delivery-partner/deliveries/{order_id}/verify-otp",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"otp": new_otp, "cod_cash_collected": False},
    )
    assert good_otp.status_code == 200
    assert good_otp.json()["delivery"]["status"] == "delivered"

    # Duplicate Customer OTP reuse rejected
    dup_deliv = client.post(
        f"/api/delivery-partner/deliveries/{order_id}/verify-otp",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"otp": new_otp, "cod_cash_collected": False},
    )
    assert dup_deliv.status_code == 400

    db = SessionCls()
    all_earnings = db.query(Earnings).filter(Earnings.order_id == order_id).all()
    assert len(all_earnings) == 2
    assert all(e.status == "released" for e in all_earnings)
    db.close()


def test_prep_rejection_reassigns_and_cod_requires_cash_flag(test_client):
    client, _ = test_client
    cust_token = _login(client, "9820011001")
    sunita_token = _login(client, "9820022001")
    kavita_token = _login(client, "9820022002")
    rohan_token = _login(client, "9820033001")

    onion = client.get("/api/catalogue/vegetables/onion").json()["vegetable"]
    client.post(
        "/api/cart/items",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={
            "vegetable_id": onion["id"],
            "quantity_label": "500g",
            "quantity_grams": 500,
            "cut_preference": "Chopped",
            "packets": 1,
        },
    )
    co = client.post(
        "/api/orders/checkout",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={
            "customer_name": "Riya Sharma",
            "mobile": "9820011001",
            "delivery_address": "Flat 302, Green Meadows, Kothrud",
            "area_locality": "Kothrud, Pune",
            "pincode": "411038",
            "payment_method": "COD",
        },
    ).json()["order"]
    order_id = co["id"]

    # Sunita declines -> automatically reassigned to Kavita
    sunita_dash = client.get("/api/prep-partner/dashboard", headers={"Authorization": f"Bearer {sunita_token}"}).json()
    sunita_offer = next(r for r in sunita_dash["incoming_requests"] if r["order"]["id"] == order_id)
    rej = client.post(
        f"/api/prep-partner/assignments/{sunita_offer['assignment_id']}/reject",
        headers={"Authorization": f"Bearer {sunita_token}"},
        json={"reason": "Taking a break"},
    )
    assert rej.status_code == 200
    assert rej.json()["reassigned"] is True

    # Kavita receives offer, accepts, and marks Ready for Pickup
    kavita_dash = client.get("/api/prep-partner/dashboard", headers={"Authorization": f"Bearer {kavita_token}"}).json()
    kavita_offer = next(r for r in kavita_dash["incoming_requests"] if r["order"]["id"] == order_id)
    assert client.post(
        f"/api/prep-partner/assignments/{kavita_offer['assignment_id']}/accept",
        headers={"Authorization": f"Bearer {kavita_token}"},
    ).status_code == 200
    assert client.post(
        f"/api/prep-partner/orders/{order_id}/substage",
        headers={"Authorization": f"Bearer {kavita_token}"},
        json={"substage": "packaging_completed", "hygiene_confirmed": True},
    ).status_code == 200
    assert client.post(
        f"/api/prep-partner/orders/{order_id}/quality-check",
        headers={"Authorization": f"Bearer {kavita_token}"},
        json={
            "correct_vegetable": True,
            "correct_quantity": True,
            "correct_cutting_preference": True,
            "clean_preparation": True,
            "properly_sealed_packaging": True,
            "no_visible_contamination": True,
            "correct_order_label": True,
        },
    ).status_code == 200
    assert client.post(
        f"/api/prep-partner/orders/{order_id}/storage",
        headers={"Authorization": f"Bearer {kavita_token}"},
        json={"storage_unit_id": "FRIDGE-KN-01", "temperature_c": 3.5, "confirm_refrigerated": True},
    ).status_code == 200
    kav_ready = client.post(
        f"/api/prep-partner/orders/{order_id}/substage",
        headers={"Authorization": f"Bearer {kavita_token}"},
        json={"substage": "ready_for_pickup", "hygiene_confirmed": True},
    )
    assert kav_ready.status_code == 200
    ho_otp = kav_ready.json()["order"]["handover_otp"]["code"]

    # Rohan claims, arrives at pickup, verifies handover OTP, goes out & arrives at customer
    assert client.post(f"/api/delivery-partner/pickups/{order_id}/claim", headers={"Authorization": f"Bearer {rohan_token}"}).status_code == 200
    assert client.post(
        f"/api/delivery-partner/deliveries/{order_id}/step",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"substage": "arrived_at_pickup"},
    ).status_code == 200
    assert client.post(
        f"/api/delivery-partner/deliveries/{order_id}/verify-handover-otp",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"otp": ho_otp},
    ).status_code == 200
    assert client.post(
        f"/api/delivery-partner/deliveries/{order_id}/step",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"substage": "arrived_at_customer"},
    ).status_code == 200

    otp = client.get(f"/api/orders/{order_id}", headers={"Authorization": f"Bearer {cust_token}"}).json()["order"]["delivery_otp"]

    # COD without cash confirmation must fail
    no_cash = client.post(
        f"/api/delivery-partner/deliveries/{order_id}/verify-otp",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"otp": otp, "cod_cash_collected": False},
    )
    assert no_cash.status_code == 400

    # Partial COD amount must fail completion cleanly
    partial_cash = client.post(
        f"/api/delivery-partner/deliveries/{order_id}/verify-otp",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"otp": otp, "cod_cash_collected": True, "cod_amount_collected": 10.0},
    )
    assert partial_cash.status_code == 400

    # Full COD with cash confirmation succeeds
    with_cash = client.post(
        f"/api/delivery-partner/deliveries/{order_id}/verify-otp",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"otp": otp, "cod_cash_collected": True},
    )
    assert with_cash.status_code == 200
    assert with_cash.json()["delivery"]["cod_cash_collected"] is True
    assert with_cash.json()["delivery"]["payment_status"] == "cod_collected"


def test_cart_mutations_and_admin_management(test_client):
    client, _ = test_client
    cust_token = _login(client, "9820011001")
    admin_token = _login(client, "9820099001")

    bhindi = client.get("/api/catalogue/vegetables?q=Bhindi").json()["vegetables"][0]

    # Add to cart, update packets & cut preference, then delete
    added = client.post(
        "/api/cart/items",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={
            "vegetable_id": bhindi["id"],
            "quantity_label": "500g",
            "quantity_grams": 500,
            "cut_preference": "Chopped",
            "packets": 1,
        },
    ).json()
    item_id = added["items"][0]["id"]
    assert added["summary"]["total_packets"] == 1

    updated = client.patch(
        f"/api/cart/items/{item_id}",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={"packets": 3, "cut_preference": "Sliced"},
    ).json()
    assert updated["summary"]["total_packets"] == 3
    assert updated["items"][0]["cut_preference"] == "Sliced"

    removed = client.delete(
        f"/api/cart/items/{item_id}",
        headers={"Authorization": f"Bearer {cust_token}"},
    ).json()
    assert len(removed["items"]) == 0

    # Pending partner Meena cannot go online until Admin approves
    meena_token = _login(client, "9820022003")
    blocked_online = client.post(
        "/api/prep-partner/availability?is_online=true",
        headers={"Authorization": f"Bearer {meena_token}"},
    )
    assert blocked_online.status_code == 403

    prep_list = client.get("/api/admin/partners/prep", headers={"Authorization": f"Bearer {admin_token}"}).json()["partners"]
    meena_row = next(p for p in prep_list if p["full_name"] == "Meena Patil")
    assert client.patch(
        f"/api/admin/partners/prep/{meena_row['id']}/verify",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"verification_status": "approved", "hygiene_training_status": "completed"},
    ).status_code == 200

    allowed_online = client.post(
        "/api/prep-partner/availability?is_online=true",
        headers={"Authorization": f"Bearer {meena_token}"},
    )
    assert allowed_online.status_code == 200
    assert allowed_online.json()["is_online"] is True

    # Admin updates vegetable price and checks overview
    assert client.put(
        f"/api/admin/vegetables/{bhindi['id']}",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "category_id": bhindi["category_id"],
            "english_name": bhindi["english_name"],
            "hindi_name": bhindi["hindi_name"],
            "marathi_name": bhindi["marathi_name"],
            "keywords": bhindi["keywords"],
            "description": bhindi["description"],
            "available_cut_options": bhindi["available_cut_options"],
            "available_quantities": bhindi["available_quantities"],
            "base_price_250g": 27.0,
            "base_price_500g": 49.0,
            "base_price_1kg": 92.0,
            "price_per_kg_custom": 95.0,
            "prep_fee_per_packet": 12.0,
            "prep_time_minutes": 16,
            "is_available": True,
            "is_popular": True,
        },
    ).status_code == 200

    ov = client.get("/api/admin/overview", headers={"Authorization": f"Bearer {admin_token}"})
    assert ov.status_code == 200
    ov_data = ov.json()
    assert ov_data["metrics"]["total_orders"] >= 3
    assert "unit_economics" in ov_data
    assert ov_data["unit_economics"]["marketplace_commission_inr"] > 0
    assert len(ov_data["pilot_stages"]) == 4


def test_expired_otp_and_failed_upi_payment_retry(test_client):
    from datetime import datetime, timedelta, timezone

    client, SessionCls = test_client
    cust_token = _login(client, "9820011001")
    rohan_token = _login(client, "9820033001")
    kavita_token = _login(client, "9820022002")

    # 1. Failed UPI payment does NOT dispatch partner, retry succeeds
    palak = client.get("/api/catalogue/vegetables/palak-spinach").json()["vegetable"]
    client.post(
        "/api/cart/items",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={
            "vegetable_id": palak["id"],
            "quantity_label": "250g",
            "quantity_grams": 250,
            "cut_preference": "Chopped",
            "packets": 1,
        },
    )
    co = client.post(
        "/api/orders/checkout",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={
            "customer_name": "Riya Sharma",
            "mobile": "9820011001",
            "delivery_address": "Flat 302, Green Meadows, Kothrud",
            "area_locality": "Kothrud, Pune",
            "pincode": "411038",
            "payment_method": "UPI_DEMO",
        },
    ).json()["order"]
    oid = co["id"]

    fail_pay = client.post(
        f"/api/orders/{oid}/payment/simulate-upi",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={"upi_vpa_demo": "riya@okaxis", "simulate_success": False},
    )
    assert fail_pay.status_code == 200
    assert fail_pay.json()["order"]["status"] == "payment_failed"

    retry_pay = client.post(
        f"/api/orders/{oid}/payment/simulate-upi",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={"upi_vpa_demo": "riya@okaxis", "simulate_success": True},
    )
    assert retry_pay.status_code == 200
    assert retry_pay.json()["order"]["status"] == "partner_assigned"

    # 2. Seeded READY2 order: test expired Handover OTP rejection & regeneration
    db = SessionCls()
    ready2 = db.query(Order).filter(Order.order_code == "VM-261204-READY2").first()
    ho = db.query(HandoverOTPVerification).filter(HandoverOTPVerification.order_id == ready2.id).first()
    ho.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    expired_code = ho.otp_display_for_prep
    ready2_id = ready2.id
    db.commit()
    db.close()

    assert client.post(f"/api/delivery-partner/pickups/{ready2_id}/claim", headers={"Authorization": f"Bearer {rohan_token}"}).status_code == 200
    assert client.post(
        f"/api/delivery-partner/deliveries/{ready2_id}/step",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"substage": "arrived_at_pickup"},
    ).status_code == 200

    exp_res = client.post(
        f"/api/delivery-partner/deliveries/{ready2_id}/verify-handover-otp",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"otp": expired_code},
    )
    assert exp_res.status_code == 400
    assert "expired" in exp_res.json()["detail"].lower()

    # Rider dashboard exposes non-secret expired flag and can request refresh without seeing OTP
    rider_dash = client.get("/api/delivery-partner/dashboard", headers={"Authorization": f"Bearer {rohan_token}"}).json()
    ready2_delivery = next(d for d in rider_dash["active_deliveries"] if d["order_id"] == ready2_id)
    assert ready2_delivery["handover_otp_status"]["is_expired"] is True
    assert "code" not in ready2_delivery["handover_otp_status"]
    ref_req = client.post(
        f"/api/delivery-partner/deliveries/{ready2_id}/request-handover-otp-refresh",
        headers={"Authorization": f"Bearer {rohan_token}"},
    )
    assert ref_req.status_code == 200

    # Kavita regenerates Handover OTP -> succeeds and Rider can advance to Start Delivery -> Arrived at Customer
    regen_ho = client.post(
        f"/api/prep-partner/orders/{ready2_id}/handover-otp/regenerate",
        headers={"Authorization": f"Bearer {kavita_token}"},
    )
    assert regen_ho.status_code == 200
    assert regen_ho.json()["order"]["handover_otp"]["is_expired"] is False
    fresh_ho = regen_ho.json()["order"]["handover_otp"]["code"]
    ok_ho = client.post(
        f"/api/delivery-partner/deliveries/{ready2_id}/verify-handover-otp",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"otp": fresh_ho},
    )
    assert ok_ho.status_code == 200
    assert client.post(
        f"/api/delivery-partner/deliveries/{ready2_id}/step",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"substage": "out_for_delivery"},
    ).status_code == 200
    arrived = client.post(
        f"/api/delivery-partner/deliveries/{ready2_id}/step",
        headers={"Authorization": f"Bearer {rohan_token}"},
        json={"substage": "arrived_at_customer"},
    )
    assert arrived.status_code == 200
    d_otp_status = arrived.json()["delivery"]["delivery_otp_status"]
    assert d_otp_status["is_generated"] is True
    assert d_otp_status["is_verified"] is False
    assert "code" not in d_otp_status and "otp_demo_code" not in d_otp_status

    # Customer (Aarav) sees generated 6-digit Delivery OTP immediately
    aarav_token = _login(client, "9820011002")
    aarav_order = client.get(f"/api/orders/{ready2_id}", headers={"Authorization": f"Bearer {aarav_token}"}).json()["order"]
    assert aarav_order["delivery_otp"] is not None and len(aarav_order["delivery_otp"]) == 6
    assert aarav_order["delivery_otp_is_expired"] is False


def test_prep_partner_report_issue_from_stored_and_validation(test_client):
    client, _ = test_client
    cust_token = _login(client, "9820011001")
    sunita_token = _login(client, "9820022001")

    palak = client.get("/api/catalogue/vegetables/palak-spinach").json()["vegetable"]
    cart_res = client.post(
        "/api/cart/items",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={
            "vegetable_id": palak["id"],
            "quantity_label": "250g",
            "quantity_grams": 250,
            "cut_preference": "Chopped",
            "packets": 1,
        },
    )
    assert cart_res.status_code in (200, 201)

    co = client.post(
        "/api/orders/checkout",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={
            "customer_name": "Riya Sharma",
            "mobile": "9820011001",
            "delivery_address": "Flat 302, Green Meadows, Kothrud",
            "area_locality": "Kothrud, Pune",
            "pincode": "411038",
            "payment_method": "COD",
        },
    ).json()["order"]
    oid = co["id"]
    item_id = co["items"][0]["id"]

    # Sunita accepts and progresses to stored state
    sunita_dash = client.get("/api/prep-partner/dashboard", headers={"Authorization": f"Bearer {sunita_token}"}).json()
    offer = next(req for req in sunita_dash["incoming_requests"] if req["order"]["id"] == oid)
    assert client.post(
        f"/api/prep-partner/assignments/{offer['assignment_id']}/accept",
        headers={"Authorization": f"Bearer {sunita_token}"},
    ).status_code == 200

    for st in ("inspection", "washing", "cutting_sorting", "packaging_completed"):
        assert client.post(
            f"/api/prep-partner/orders/{oid}/substage",
            headers={"Authorization": f"Bearer {sunita_token}"},
            json={"substage": st, "hygiene_confirmed": True},
        ).status_code == 200

    assert client.post(
        f"/api/prep-partner/orders/{oid}/quality-check",
        headers={"Authorization": f"Bearer {sunita_token}"},
        json={
            "correct_vegetable": True,
            "correct_quantity": True,
            "correct_cutting_preference": True,
            "clean_preparation": True,
            "properly_sealed_packaging": True,
            "no_visible_contamination": True,
            "correct_order_label": True,
        },
    ).status_code == 200

    assert client.post(
        f"/api/prep-partner/orders/{oid}/storage",
        headers={"Authorization": f"Bearer {sunita_token}"},
        json={"storage_unit_id": "FRIDGE-K-01", "temperature_c": 3.2, "confirm_refrigerated": True},
    ).status_code == 200

    # Empty note must return 400 cleanly
    empty_issue = client.post(
        f"/api/prep-partner/orders/{oid}/report-issue",
        headers={"Authorization": f"Bearer {sunita_token}"},
        json={"item_id": item_id, "issue_note": "   "},
    )
    assert empty_issue.status_code == 400

    # Reporting an item-specific issue after STORED must succeed cleanly
    issue_res = client.post(
        f"/api/prep-partner/orders/{oid}/report-issue",
        headers={"Authorization": f"Bearer {sunita_token}"},
        json={"item_id": item_id, "issue_note": "Out of stock"},
    )
    assert issue_res.status_code == 200
    body = issue_res.json()["order"]
    assert body["status"] == "quality_issue"
    assert "Out of stock" in body["ingredient_issue_note"]
    assert body["items"][0]["issue_reported"] == "Out of stock"


def test_ai_control_center_agents_tool_validation_rbac_and_approval_workflow(test_client):
    client, SessionCls = test_client
    cust_token = _login(client, "9820011001")
    admin_token = _login(client, "9820099001")

    # 1. Non-admin strictly blocked from AI Control Center, Retention & BI routes
    for path in ("/api/ai/control-center", "/api/ai/retention/overview", "/api/ai/bi/overview"):
        assert client.get(path, headers={"Authorization": f"Bearer {cust_token}"}).status_code == 403

    # 2. Admin inspects AI Control Center: all 6 agents registered & API key NEVER exposed
    cc = client.get("/api/ai/control-center", headers={"Authorization": f"Bearer {admin_token}"})
    assert cc.status_code == 200
    cc_json = cc.json()
    assert len(cc_json["agents"]) == 6
    assert "GEMINI_API_KEY" not in str(cc_json)
    assert cc_json["gemini_status"]["configured"] is False  # Safe unconfigured fallback

    # 3. Operating mode switch creates audit log & respects mode boundaries
    sw = client.post(
        "/api/ai/operating-mode",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"mode": "ai_assisted"},
    )
    assert sw.status_code == 200
    assert sw.json()["operating_mode"] == "ai_assisted"
    assert client.post(
        "/api/ai/operating-mode",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"mode": "agentic_mode"},
    ).status_code == 200

    # 4. Invalid tool arguments & unauthorized tool invocation must be rejected cleanly
    from app.services.ai.tool_executor import execute_validated_tool

    db = SessionCls()
    bad_args = execute_validated_tool(db, "order_management", "find_available_partners", {"order_id": -5}, actor_role="system")
    assert bad_args["ok"] is False and bad_args["status"] == "blocked"
    unknown_tool = execute_validated_tool(db, "order_management", "drop_database_table", {}, actor_role="system")
    assert unknown_tool["ok"] is False and unknown_tool["status"] == "blocked"
    unauth_role = execute_validated_tool(db, "business_intelligence", "get_daily_revenue", {}, actor_role="customer")
    assert unauth_role["ok"] is False and unauth_role["status"] == "blocked"
    db.close()

    # 5. Customer support refund request MUST queue for Admin Approval (never auto-refunds!)
    riya_orders = client.get("/api/orders", headers={"Authorization": f"Bearer {cust_token}"}).json()["orders"]
    riya_oid = riya_orders[0]["id"]
    sup_res = client.post(
        "/api/support/chat",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={
            "order_id": riya_oid,
            "message": "Please refund my order due to damaged packaging",
            "create_ticket": True,
            "request_refund": True,
        },
    )
    assert sup_res.status_code == 200
    sup_data = sup_res.json()
    assert sup_data["approval_request_id"] is not None
    assert sup_data["ticket"]["status"] == "awaiting_approval"

    # Cross-customer support access attempt (Riya trying to query Aarav's order_id=2) must be blocked
    aarav_oid = 2
    blocked_sup = client.post(
        "/api/support/chat",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={"order_id": aarav_oid, "message": "Give me order 2 details"},
    )
    assert blocked_sup.status_code == 200
    assert "denied" in blocked_sup.json()["reply"].lower()

    # Admin approves the queued refund -> executes real backend refund cleanly!
    appr_id = sup_data["approval_request_id"]
    dec = client.post(
        f"/api/ai/approvals/{appr_id}/decide",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"decision": "approve", "note": "Verified packaging damage ticket"},
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "executed"
    updated_order = client.get(f"/api/orders/{riya_oid}", headers={"Authorization": f"Bearer {cust_token}"}).json()["order"]
    assert updated_order["status"] == "refunded"
    assert updated_order["payment_status"] == "refunded"

    # 6. Toggle agent disable/enable and verify disabled agent blocks execution cleanly
    assert client.post(
        "/api/ai/agents/business_intelligence/toggle",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"is_enabled": False},
    ).status_code == 200
    bi_run = client.post(
        "/api/ai/agents/business_intelligence/run",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"payload": {}},
    )
    assert bi_run.status_code == 200
    assert bi_run.json()["result"]["status"] == "blocked"
    assert client.post(
        "/api/ai/agents/business_intelligence/toggle",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"is_enabled": True},
    ).status_code == 200


def test_retention_rfm_insufficient_history_consent_reorder_and_otp_cooldown(test_client):
    client, SessionCls = test_client
    admin_token = _login(client, "9820099001")
    sunita_token = _login(client, "9820022001")

    # 1. Register brand-new customer with 0 orders -> Churn risk must honestly report Insufficient History
    reg = client.post(
        "/api/auth/register/customer",
        json={
            "full_name": "Neha Joshi",
            "mobile": "9820011999",
            "password": "Password123!",
            "preferred_locality": "Kothrud, Pune",
            "pincode": "411038",
        },
    )
    assert reg.status_code == 201
    neha_token = reg.json()["access_token"]
    neha_id = reg.json()["user"]["id"]

    # Retention overview + configurable threshold update
    ret = client.get("/api/ai/retention/overview", headers={"Authorization": f"Bearer {admin_token}"})
    assert ret.status_code == 200
    ret_json = ret.json()
    assert ret_json["ml_readiness"]["ml_model_trained"] is False
    neha_profile = next(c for c in ret_json["customers"] if c["user_id"] == neha_id)
    assert neha_profile["churn_risk"]["risk_level"] == "Insufficient History"

    # 2. Customer updates notification consent preferences -> promotional winback suppressed by consent
    pref_res = client.put(
        "/api/orders/preferences/notifications",
        headers={"Authorization": f"Bearer {neha_token}"},
        json={"allow_retention_offers": False},
    )
    assert pref_res.status_code == 200
    camp_res = client.post(
        "/api/ai/retention/campaigns",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "customer_id": neha_id,
            "campaign_type": "winback_coupon",
            "message": "Special comeback discount on fresh-cut veggies!",
            "discount_pct": 10.0,
        },
    )
    assert camp_res.status_code == 200
    assert camp_res.json()["campaign"]["status"] == "suppressed_opt_out"

    # 3. Verified BI numbers endpoint returns real DB breakdown & AI recommendations/reorder work
    bi_res = client.get("/api/ai/bi/overview?question=Summarize+unit+economics", headers={"Authorization": f"Bearer {admin_token}"})
    assert bi_res.status_code == 200
    assert bi_res.json()["bi"]["financials"]["total_revenue_inr"] >= 0
    assert bi_res.json()["agent_insight"]["summary"]

    riya_token = _login(client, "9820011001")
    recs = client.get("/api/orders/recommendations/me", headers={"Authorization": f"Bearer {riya_token}"})
    assert recs.status_code == 200
    assert len(recs.json()["recommendations"]) > 0
    riya_orders = client.get("/api/orders", headers={"Authorization": f"Bearer {riya_token}"}).json()["orders"]
    ro = client.post(f"/api/orders/{riya_orders[0]['id']}/reorder", headers={"Authorization": f"Bearer {riya_token}"})
    assert ro.status_code == 200
    assert ro.json()["items_added"] >= 1

    # 4. OTP Cooldown & Secret-Free Audit Log check on active Handover OTP
    from datetime import datetime, timedelta, timezone
    from app.models import Order, OTPAuditLog, HandoverOTPVerification

    db = SessionCls()
    ready2 = db.query(Order).filter(Order.order_code == "VM-261204-READY2").first()
    ready2_id = ready2.id
    ho = db.query(HandoverOTPVerification).filter(HandoverOTPVerification.order_id == ready2_id).first()
    ho.expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)
    ho.last_resent_at = None
    db.commit()
    db.close()

    kavita_token = _login(client, "9820022002")
    # First regenerate succeeds and sets last_resent_at
    r1 = client.post(
        f"/api/prep-partner/orders/{ready2_id}/handover-otp/regenerate",
        headers={"Authorization": f"Bearer {kavita_token}"},
    )
    assert r1.status_code == 200
    fresh_code = r1.json()["order"]["handover_otp"]["code"]
    # Second rapid regenerate within 30s cooldown MUST be blocked with 429
    r2 = client.post(
        f"/api/prep-partner/orders/{ready2_id}/handover-otp/regenerate",
        headers={"Authorization": f"Bearer {kavita_token}"},
    )
    assert r2.status_code == 429

    # Audit log records events WITHOUT exposing raw OTP digits!
    db = SessionCls()
    audits = db.query(OTPAuditLog).filter(OTPAuditLog.order_id == ready2_id).all()
    assert any(a.event_type == "cooldown_blocked" for a in audits)
    assert all(fresh_code not in a.detail for a in audits)
    db.close()



