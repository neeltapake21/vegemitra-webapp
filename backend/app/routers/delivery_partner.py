from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..assignment_engine import (
    claim_delivery_order,
    generate_delivery_otp,
    verify_delivery_otp_and_complete,
    verify_handover_otp_and_pickup,
)
from ..database import get_db
from ..location_service import haversine_km
from ..maps_service import get_maps_public_config
from ..models import (
    CODCollection,
    DeliveryAssignment,
    DeliveryLocationHistory,
    DeliveryOTPVerification,
    DeliveryPartner,
    Earnings,
    HandoverOTPVerification,
    Order,
    Payout,
    RetentionCampaign,
    User,
)
from ..schemas import (
    DeliveryCodExceptionRequest,
    DeliveryHandoverOtpRequest,
    DeliveryLocationUpdateRequest,
    DeliveryStepRequest,
    DeliveryVerifyOtpRequest,
)
from ..security import mask_mobile, require_roles
from ..services.ai.agent_orchestrator import dispatch_agent_event
from ..state_machine import OrderStatus, transition_order
from ..ws_manager import create_notification, ws_manager

router = APIRouter(prefix="/api/delivery-partner", tags=["Delivery Partner"])


def _get_dp(user: User, db: Session) -> DeliveryPartner:
    dp = db.scalar(select(DeliveryPartner).where(DeliveryPartner.user_id == user.id))
    if not dp:
        raise HTTPException(status_code=404, detail="Delivery partner profile not found.")
    return dp


def _serialize_assigned_delivery(order: Order, da: DeliveryAssignment | None, db: Session | None = None) -> dict:
    prep = order.prep_partner
    dp = order.delivery_partner
    handover_verified = False
    handover_otp_status = None
    delivery_otp_status = None
    cod_rec = None
    if db is not None:
        h = db.query(HandoverOTPVerification).filter(HandoverOTPVerification.order_id == order.id).first()
        handover_verified = bool(h and h.is_verified)
        if h:
            exp = h.expires_at.replace(tzinfo=timezone.utc) if h.expires_at.tzinfo is None else h.expires_at
            handover_otp_status = {
                "is_verified": h.is_verified,
                "attempts": h.attempts,
                "max_attempts": h.max_attempts,
                "expires_at": h.expires_at.isoformat(),
                "is_expired": (not h.is_verified) and (exp < datetime.now(timezone.utc)),
                "locked": (not h.is_verified) and (h.attempts >= h.max_attempts),
            }
        dotp = db.query(DeliveryOTPVerification).filter(DeliveryOTPVerification.order_id == order.id).first()
        if dotp:
            dexp = dotp.expires_at.replace(tzinfo=timezone.utc) if dotp.expires_at.tzinfo is None else dotp.expires_at
            delivery_otp_status = {
                "is_generated": True,
                "is_verified": dotp.is_verified,
                "attempts": dotp.attempts,
                "max_attempts": dotp.max_attempts,
                "sms_status": dotp.sms_status,
                "expires_at": dotp.expires_at.isoformat(),
                "is_expired": (not dotp.is_verified) and (dexp < datetime.now(timezone.utc)),
                "locked": (not dotp.is_verified) and (dotp.attempts >= dotp.max_attempts),
            }
        cod_rec = db.query(CODCollection).filter(CODCollection.order_id == order.id).first()

    return {
        "order_id": order.id,
        "order_code": order.order_code,
        "status": order.status,
        "delivery_substage": order.delivery_substage,
        "handover_otp_verified": handover_verified,
        "handover_otp_status": handover_otp_status,
        "delivery_otp_status": delivery_otp_status,
        "packets_count": sum(i.packets for i in order.items),
        "items_summary": [f"{i.vegetable_name_snapshot} ({i.quantity_label} x{i.packets})" for i in order.items],
        "pickup": {
            "partner_name": prep.user.full_name if prep else "VegMitra Local Hub",
            "store_name": prep.store_name if prep else "VegMitra Local Hub",
            "partner_contact_masked": mask_mobile(prep.user.mobile) if prep else "N/A",
            "partner_contact": prep.user.mobile if prep else None,
            "address": da.pickup_address_snapshot if da else (prep.residential_address if prep else ""),
            "locality": da.pickup_locality if da else (prep.locality if prep else order.area_locality),
            "lat": prep.lat if prep else order.delivery_lat,
            "lng": prep.lng if prep else order.delivery_lng,
        },
        "customer_delivery": {
            "customer_name": order.customer_name_snapshot,
            "customer_mobile": order.customer_mobile_snapshot,
            "address": order.delivery_address_snapshot,
            "area_locality": order.area_locality,
            "landmark": order.landmark,
            "pincode": order.pincode,
            "instructions": order.delivery_instructions,
            "lat": order.delivery_lat,
            "lng": order.delivery_lng,
        },
        "payment_method": order.payment_method,
        "payment_status": order.payment_status,
        "total_amount": order.total_amount,
        "collect_cash_amount": order.total_amount if order.payment_method == "COD" else 0.0,
        "cod_cash_collected": order.cod_cash_collected,
        "cod_collection": (
            {
                "amount_due": cod_rec.amount_due,
                "amount_collected": cod_rec.amount_collected,
                "collection_status": cod_rec.collection_status,
                "exception_note": cod_rec.exception_note,
            }
            if cod_rec
            else None
        ),
        "delivery_earnings": da.delivery_earnings if da else 0.0,
        "distance_km": (da.estimated_distance_km or da.distance_km) if da else 0.0,
        "estimated_duration_min": da.estimated_duration_min if da else None,
        "maps_config": get_maps_public_config(),
        "gps_permission_status": dp.gps_permission_status if dp else "unknown",
        "current_gps": (
            {"lat": dp.current_lat, "lng": dp.current_lng}
            if (dp and dp.current_lat is not None and dp.current_lng is not None)
            else None
        ),
        "batch_code": order.batch_code,
        "shelf_life_hours": order.shelf_life_hours,
        "created_at": order.created_at.isoformat(),
    }


@router.get("/dashboard")
def get_delivery_dashboard(
    user: User = Depends(require_roles("delivery_partner")),
    db: Session = Depends(get_db),
):
    dp = _get_dp(user, db)

    # Available pickups: ONLY orders in ready_for_pickup with no assigned delivery partner
    ready_orders = db.scalars(
        select(Order)
        .options(joinedload(Order.items), joinedload(Order.prep_partner))
        .where(
            Order.status == OrderStatus.READY_FOR_PICKUP.value,
            Order.assigned_delivery_partner_id.is_(None),
        )
        .order_by(Order.updated_at.asc())
    ).unique().all()

    available_pickups = []
    if dp.verification_status == "approved" and dp.is_online:
        for o in ready_orders:
            prep = o.prep_partner
            dist_to_pickup = (
                haversine_km(dp.lat, dp.lng, prep.lat, prep.lng) if prep else haversine_km(dp.lat, dp.lng, o.delivery_lat, o.delivery_lng)
            )
            trip_dist = (
                haversine_km(prep.lat, prep.lng, o.delivery_lat, o.delivery_lng) if prep else 1.5
            )
            est_earning = round(max(20.0, o.delivery_charge * 0.85) + trip_dist * 4.0, 2)
            # Only show locality & distance before claiming (no full customer address until claimed!)
            available_pickups.append(
                {
                    "order_id": o.id,
                    "order_code": o.order_code,
                    "pickup_locality": prep.locality if prep else o.area_locality,
                    "drop_locality": o.area_locality,
                    "drop_pincode": o.pincode,
                    "packets_count": sum(i.packets for i in o.items),
                    "distance_to_pickup_km": dist_to_pickup,
                    "trip_distance_km": trip_dist,
                    "estimated_earnings": est_earning,
                    "payment_method": o.payment_method,
                }
            )

    active_orders = db.scalars(
        select(Order)
        .options(joinedload(Order.items), joinedload(Order.prep_partner))
        .where(
            Order.assigned_delivery_partner_id == dp.id,
            Order.status.in_(
                [
                    OrderStatus.DELIVERY_ASSIGNED.value,
                    OrderStatus.GOING_TO_PICKUP.value,
                    OrderStatus.ARRIVED_AT_PICKUP.value,
                    OrderStatus.HANDOVER_OTP_VERIFIED.value,
                    OrderStatus.PICKED_UP.value,
                    OrderStatus.OUT_FOR_DELIVERY.value,
                    OrderStatus.ARRIVED_AT_CUSTOMER.value,
                    OrderStatus.CUSTOMER_OTP_VERIFIED.value,
                    OrderStatus.OTP_VERIFIED.value,
                ]
            ),
        )
        .order_by(Order.updated_at.desc())
    ).unique().all()

    history_orders = db.scalars(
        select(Order)
        .options(joinedload(Order.items), joinedload(Order.prep_partner))
        .where(
            Order.assigned_delivery_partner_id == dp.id,
            Order.status == OrderStatus.DELIVERED.value,
        )
        .order_by(Order.updated_at.desc())
        .limit(30)
    ).unique().all()

    assignments = {
        da.order_id: da
        for da in db.scalars(
            select(DeliveryAssignment).where(DeliveryAssignment.delivery_partner_id == dp.id)
        ).all()
    }

    earnings_rows = db.scalars(
        select(Earnings).where(Earnings.user_id == user.id, Earnings.role == "delivery_partner")
    ).all()
    payouts_rows = db.scalars(
        select(Payout).where(Payout.user_id == user.id, Payout.role == "delivery_partner").order_by(Payout.requested_at.desc())
    ).all()

    released_total = round(sum(e.amount for e in earnings_rows if e.status == "released"), 2)
    locked_total = round(sum(e.amount for e in earnings_rows if e.status == "locked"), 2)
    completed_payouts = round(sum(p.amount for p in payouts_rows if p.status == "completed"), 2)
    pending_payouts = round(sum(p.amount for p in payouts_rows if p.status == "pending"), 2)

    return {
        "profile": {
            "id": dp.id,
            "full_name": user.full_name,
            "mobile": user.mobile,
            "service_area": dp.service_area,
            "pincode": dp.pincode,
            "vehicle_type": dp.vehicle_type,
            "verification_status": dp.verification_status,
            "driving_licence_verified": dp.driving_licence_verified,
            "identity_verified": dp.identity_verified,
            "is_online": dp.is_online,
            "rating_avg": dp.rating_avg,
            "total_deliveries": dp.total_deliveries,
            "active_deliveries_count": dp.active_deliveries_count,
        },
        "available_pickups": available_pickups,
        "active_deliveries": [_serialize_assigned_delivery(o, assignments.get(o.id), db) for o in active_orders],
        "delivery_history": [_serialize_assigned_delivery(o, assignments.get(o.id), db) for o in history_orders],
        "earnings": {
            "total_released": released_total,
            "locked_in_progress": locked_total,
            "withdrawable_balance": round(max(0.0, released_total - completed_payouts - pending_payouts), 2),
            "pending_payouts": pending_payouts,
            "completed_payouts": completed_payouts,
        },
    }


@router.post("/availability")
def toggle_dp_availability(
    is_online: bool,
    user: User = Depends(require_roles("delivery_partner")),
    db: Session = Depends(get_db),
):
    dp = _get_dp(user, db)
    if is_online and dp.verification_status != "approved":
        raise HTTPException(status_code=403, detail="Account verification by Admin is required before going online.")
    dp.is_online = is_online
    db.commit()
    return {"is_online": dp.is_online}


@router.post("/pickups/{order_id}/claim")
def claim_pickup(
    order_id: int,
    user: User = Depends(require_roles("delivery_partner")),
    db: Session = Depends(get_db),
):
    dp = _get_dp(user, db)
    try:
        da = claim_delivery_order(db, order_id, dp)
        db.commit()
        order = db.get(Order, order_id)
        assert order is not None
        return {"message": "Delivery claimed!", "delivery": _serialize_assigned_delivery(order, da, db)}
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/deliveries/{order_id}/step")
def advance_delivery_step(
    order_id: int,
    payload: DeliveryStepRequest,
    user: User = Depends(require_roles("delivery_partner")),
    db: Session = Depends(get_db),
):
    dp = _get_dp(user, db)
    order = db.get(Order, order_id)
    if not order or order.assigned_delivery_partner_id != dp.id:
        raise HTTPException(status_code=404, detail="Assigned delivery not found.")

    da = db.scalar(
        select(DeliveryAssignment).where(
            DeliveryAssignment.order_id == order.id,
            DeliveryAssignment.delivery_partner_id == dp.id,
        )
    )
    step = payload.substage
    valid = {
        "going_to_pickup",
        "arrived_at_pickup",
        "arrived_pickup",
        "out_for_delivery",
        "arrived_at_customer",
        "arrived_customer",
    }
    if step not in valid:
        raise HTTPException(status_code=400, detail="Invalid delivery step.")

    now = datetime.now(timezone.utc)
    if step == "going_to_pickup":
        if order.status != OrderStatus.DELIVERY_ASSIGNED.value:
            raise HTTPException(status_code=400, detail="Order must be Delivery Assigned first.")
        transition_order(db, order, OrderStatus.GOING_TO_PICKUP, user.id, "delivery_partner", "Rider heading to pickup hub")
        order.delivery_substage = "going_to_pickup"
        if da:
            da.status = "going_to_pickup"
    elif step in {"arrived_at_pickup", "arrived_pickup"}:
        if order.status == OrderStatus.DELIVERY_ASSIGNED.value:
            transition_order(db, order, OrderStatus.GOING_TO_PICKUP, user.id, "delivery_partner", "Rider en route to pickup")
        if order.status != OrderStatus.GOING_TO_PICKUP.value:
            raise HTTPException(status_code=400, detail="Order must be in Delivery Assigned or Going to Pickup.")
        transition_order(db, order, OrderStatus.ARRIVED_AT_PICKUP, user.id, "delivery_partner", "Rider arrived at seller location")
        order.delivery_substage = "arrived_at_pickup"
        if da:
            da.status = "arrived_at_pickup"
            da.arrived_pickup_at = now
        if order.prep_partner:
            create_notification(
                db,
                order.prep_partner.user_id,
                "Delivery Partner Arrived!",
                f"{dp.user.full_name} has arrived to pick up {order.order_code}. Please share your 6-digit Handover OTP.",
                "rider_arrived_pickup",
                order.id,
            )
    elif step == "out_for_delivery":
        # Strictly enforce Handover OTP verification before starting delivery!
        if order.status == OrderStatus.HANDOVER_OTP_VERIFIED.value:
            transition_order(db, order, OrderStatus.PICKED_UP, user.id, "delivery_partner", "Package collected")
        if order.status != OrderStatus.PICKED_UP.value:
            raise HTTPException(
                status_code=400,
                detail="Handover OTP verification is required before starting delivery. Verify the seller's 6-digit Handover OTP first.",
            )
        transition_order(db, order, OrderStatus.OUT_FOR_DELIVERY, user.id, "delivery_partner", "Delivery partner is on the way to customer")
        order.delivery_substage = "out_for_delivery"
        if da:
            da.status = "out_for_delivery"
        create_notification(
            db,
            order.customer_id,
            "Out for Delivery — Live Tracking Active!",
            f"Order {order.order_code} is on the way to your doorstep.",
            "out_for_delivery",
            order.id,
        )
    elif step in {"arrived_at_customer", "arrived_customer"}:
        if order.status == OrderStatus.HANDOVER_OTP_VERIFIED.value:
            transition_order(db, order, OrderStatus.PICKED_UP, user.id, "delivery_partner", "Package collected")
        if order.status == OrderStatus.PICKED_UP.value:
            transition_order(db, order, OrderStatus.OUT_FOR_DELIVERY, user.id, "delivery_partner", "Rider on the way")
        if order.status != OrderStatus.OUT_FOR_DELIVERY.value:
            raise HTTPException(
                status_code=400,
                detail="Order must be Picked Up (Handover OTP verified) and Out for Delivery before arriving at customer.",
            )
        transition_order(db, order, OrderStatus.ARRIVED_AT_CUSTOMER, user.id, "delivery_partner", "Rider arrived at customer doorstep")
        order.delivery_substage = "arrived_at_customer"
        if da:
            da.status = "arrived_at_customer"
            da.arrived_customer_at = now
        otp_rec = generate_delivery_otp(db, order)
        create_notification(
            db,
            order.customer_id,
            "Rider Arrived — Delivery OTP Ready!",
            f"Your VegMitra rider has arrived with {order.order_code}. Your 6-digit Delivery OTP is ready on your Orders page.",
            "arrived_at_customer",
            order.id,
        )

    db.commit()
    db.refresh(order)
    return {"delivery": _serialize_assigned_delivery(order, da, db)}


@router.post("/deliveries/{order_id}/verify-handover-otp")
def verify_pickup_handover_otp(
    order_id: int,
    payload: DeliveryHandoverOtpRequest,
    user: User = Depends(require_roles("delivery_partner")),
    db: Session = Depends(get_db),
):
    dp = _get_dp(user, db)
    order = db.get(Order, order_id)
    if not order or order.assigned_delivery_partner_id != dp.id:
        raise HTTPException(status_code=404, detail="Assigned delivery not found.")

    try:
        verify_handover_otp_and_pickup(db, order, dp, payload.otp)
        db.commit()
        da = db.scalar(
            select(DeliveryAssignment).where(
                DeliveryAssignment.order_id == order.id,
                DeliveryAssignment.delivery_partner_id == dp.id,
            )
        )
        return {"message": "Handover OTP verified! Package picked up & GPS tracking enabled.", "delivery": _serialize_assigned_delivery(order, da, db)}
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        db.commit()  # persist failed OTP attempt counter
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/deliveries/{order_id}/request-handover-otp-refresh")
def request_handover_otp_refresh(
    order_id: int,
    user: User = Depends(require_roles("delivery_partner")),
    db: Session = Depends(get_db),
):
    dp = _get_dp(user, db)
    order = db.get(Order, order_id)
    if not order or order.assigned_delivery_partner_id != dp.id:
        raise HTTPException(status_code=404, detail="Assigned delivery not found.")
    if not order.prep_partner:
        raise HTTPException(status_code=400, detail="No preparation partner assigned to notify.")

    create_notification(
        db,
        order.prep_partner.user_id,
        "Handover OTP Refresh Requested",
        f"{dp.user.full_name} at pickup requested a fresh Handover OTP for {order.order_code}. Please tap Regenerate on your dashboard.",
        "handover_otp_refresh",
        order.id,
    )
    db.commit()
    return {
        "message": f"Notified {order.prep_partner.user.full_name} to regenerate the Handover OTP. Ask them to share the new 6-digit code."
    }


@router.post("/deliveries/{order_id}/location")
async def update_delivery_gps_location(
    order_id: int,
    payload: DeliveryLocationUpdateRequest,
    user: User = Depends(require_roles("delivery_partner")),
    db: Session = Depends(get_db),
):
    dp = _get_dp(user, db)
    order = db.get(Order, order_id)
    if not order or order.assigned_delivery_partner_id != dp.id:
        raise HTTPException(status_code=404, detail="Assigned delivery not found.")

    dp.gps_permission_status = payload.gps_permission_status

    if payload.gps_permission_status in {"denied", "unavailable"} or payload.lat is None or payload.lng is None:
        db.commit()
        return {"gps_permission_status": dp.gps_permission_status, "recorded": False}

    if order.status not in {
        OrderStatus.PICKED_UP.value,
        OrderStatus.OUT_FOR_DELIVERY.value,
        OrderStatus.ARRIVED_AT_CUSTOMER.value,
    }:
        raise HTTPException(
            status_code=400,
            detail="Live customer GPS tracking starts only after Handover OTP verification and Pickup.",
        )

    now = datetime.now(timezone.utc)
    dp.current_lat = payload.lat
    dp.current_lng = payload.lng
    dp.last_location_at = now
    dp.tracking_active_order_id = order.id

    hist = DeliveryLocationHistory(
        order_id=order.id,
        delivery_partner_id=dp.id,
        lat=payload.lat,
        lng=payload.lng,
        accuracy_m=payload.accuracy_m,
        speed_mps=payload.speed_mps,
        heading=payload.heading,
        is_simulated=payload.is_simulated,
        recorded_at=now,
    )
    db.add(hist)
    db.commit()

    # Push live GPS coordinate to customer over WebSocket
    await ws_manager.send_to_user(
        order.customer_id,
        {
            "type": "location_update",
            "order_id": order.id,
            "lat": payload.lat,
            "lng": payload.lng,
            "is_simulated": payload.is_simulated,
            "recorded_at": now.isoformat(),
        },
    )
    return {"gps_permission_status": dp.gps_permission_status, "recorded": True, "recorded_at": now.isoformat()}


@router.post("/deliveries/{order_id}/cod-exception")
def report_cod_exception(
    order_id: int,
    payload: DeliveryCodExceptionRequest,
    user: User = Depends(require_roles("delivery_partner")),
    db: Session = Depends(get_db),
):
    dp = _get_dp(user, db)
    order = db.get(Order, order_id)
    if not order or order.assigned_delivery_partner_id != dp.id:
        raise HTTPException(status_code=404, detail="Assigned delivery not found.")
    if order.payment_method != "COD":
        raise HTTPException(status_code=400, detail="Order is not a COD order.")

    cod = db.scalar(select(CODCollection).where(CODCollection.order_id == order.id))
    if not cod:
        cod = CODCollection(
            order_id=order.id,
            delivery_partner_id=dp.id,
            amount_due=order.total_amount,
        )
        db.add(cod)

    cod.amount_collected = payload.amount_collected
    cod.collection_status = payload.collection_status
    cod.exception_note = payload.exception_note
    if payload.collection_status == "collected" and payload.amount_collected >= order.total_amount:
        cod.collected_at = datetime.now(timezone.utc)
        order.cod_cash_collected = True
        order.payment_status = "cod_collected"
    else:
        if order.status in {OrderStatus.OUT_FOR_DELIVERY.value, OrderStatus.ARRIVED_AT_CUSTOMER.value}:
            transition_order(
                db,
                order,
                OrderStatus.DELIVERY_FAILED,
                user.id,
                "delivery_partner",
                f"COD exception ({payload.collection_status}): {payload.exception_note or 'Cash not collected'}",
            )
        dp.tracking_active_order_id = None

    db.commit()
    return {"message": f"COD collection status recorded as '{cod.collection_status}'.", "cod_status": cod.collection_status}


@router.post("/deliveries/{order_id}/verify-otp")
def complete_delivery_with_otp(
    order_id: int,
    payload: DeliveryVerifyOtpRequest,
    user: User = Depends(require_roles("delivery_partner")),
    db: Session = Depends(get_db),
):
    dp = _get_dp(user, db)
    order = db.get(Order, order_id)
    if not order or order.assigned_delivery_partner_id != dp.id:
        raise HTTPException(status_code=404, detail="Assigned delivery not found.")

    try:
        verify_delivery_otp_and_complete(
            db,
            order,
            dp,
            otp_input=payload.otp,
            cod_cash_collected=payload.cod_cash_collected,
            cod_amount_collected=payload.cod_amount_collected,
            cod_exception_note=payload.cod_exception_note,
        )
        # Convert any active retention campaign sent to this customer cleanly & update RFM metrics
        active_camps = db.scalars(
            select(RetentionCampaign).where(
                RetentionCampaign.customer_id == order.customer_id,
                RetentionCampaign.status == "sent",
            )
        ).all()
        now_utc = datetime.now(timezone.utc)
        for camp in active_camps:
            camp.status = "converted"
            camp.converted_order_id = order.id
            camp.converted_at = now_utc

        dispatch_agent_event(
            db,
            "order_delivered",
            {"order_id": order.id, "customer_id": order.customer_id},
            actor_user_id=user.id,
        )
        db.commit()
        da = db.scalar(
            select(DeliveryAssignment).where(
                DeliveryAssignment.order_id == order.id,
                DeliveryAssignment.delivery_partner_id == dp.id,
            )
        )
        return {"message": "Delivery verified & completed!", "delivery": _serialize_assigned_delivery(order, da, db)}
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        db.commit()  # persist incremented OTP attempt count
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/payouts/request")
def request_delivery_payout(
    user: User = Depends(require_roles("delivery_partner")),
    db: Session = Depends(get_db),
):
    _get_dp(user, db)
    released = sum(
        e.amount
        for e in db.scalars(
            select(Earnings).where(Earnings.user_id == user.id, Earnings.role == "delivery_partner", Earnings.status == "released")
        ).all()
    )
    existing_payouts = sum(
        p.amount
        for p in db.scalars(
            select(Payout).where(Payout.user_id == user.id, Payout.role == "delivery_partner", Payout.status.in_(["pending", "completed"]))
        ).all()
    )
    available = round(released - existing_payouts, 2)
    if available < 50:
        raise HTTPException(status_code=400, detail="Minimum ₹50 released balance required to request payout.")

    payout = Payout(
        user_id=user.id,
        role="delivery_partner",
        amount=available,
        payout_reference=f"PAY-DEL-{uuid.uuid4().hex[:8].upper()}",
        destination_masked="Registered Partner UPI",
        status="pending",
    )
    db.add(payout)
    db.commit()
    return {"message": f"Payout request for ₹{available:.2f} submitted.", "payout_reference": payout.payout_reference}
