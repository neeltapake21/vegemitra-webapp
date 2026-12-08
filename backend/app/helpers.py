from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from .maps_service import compute_route, get_maps_public_config
from .models import (
    CODCollection,
    DeliveryAssignment,
    DeliveryLocationHistory,
    DeliveryOTPVerification,
    DeliveryPartner,
    HandoverOTPVerification,
    Order,
    OrderItem,
    PackageRecord,
    PartnerAssignment,
    Payment,
    PlatformSetting,
    PreparationPartner,
    PreparationTask,
    QualityInspection,
    StorageRecord,
    User,
    Vegetable,
)
from .state_machine import CUSTOMER_TRACKING_STAGES, map_status_to_customer_stage_index


def compute_item_unit_price(veg: Vegetable, quantity_label: str, quantity_grams: int) -> float:
    label = quantity_label.lower().strip()
    if label == "250g":
        return round(veg.base_price_250g, 2)
    if label == "500g":
        return round(veg.base_price_500g, 2)
    if label == "1kg":
        return round(veg.base_price_1kg, 2)
    return round((quantity_grams / 1000.0) * veg.price_per_kg_custom, 2)


def get_delivery_fee_config(db: Session) -> tuple[float, float]:
    base_setting = db.get(PlatformSetting, "delivery_charge_inr")
    free_setting = db.get(PlatformSetting, "free_delivery_threshold_inr")
    base_fee = float(base_setting.value) if base_setting else 25.0
    free_above = float(free_setting.value) if free_setting else 299.0
    return base_fee, free_above


def serialize_vegetable(veg: Vegetable) -> Dict[str, Any]:
    return {
        "id": veg.id,
        "category_id": veg.category_id,
        "category_name": veg.category.name if veg.category else "",
        "category_slug": veg.category.slug if veg.category else "",
        "is_leafy": veg.category.is_leafy if veg.category else False,
        "slug": veg.slug,
        "english_name": veg.english_name,
        "hindi_name": veg.hindi_name,
        "marathi_name": veg.marathi_name,
        "keywords": veg.keywords,
        "description": veg.description,
        "image_url": veg.image_url,
        "available_cut_options": json.loads(veg.available_cut_options_json),
        "available_quantities": json.loads(veg.available_quantities_json),
        "base_price_250g": veg.base_price_250g,
        "base_price_500g": veg.base_price_500g,
        "base_price_1kg": veg.base_price_1kg,
        "price_per_kg_custom": veg.price_per_kg_custom,
        "prep_fee_per_packet": veg.prep_fee_per_packet,
        "prep_time_minutes": veg.prep_time_minutes,
        "is_available": veg.is_available,
        "is_popular": veg.is_popular,
    }


def serialize_order_for_customer(db: Session, order: Order, hide_raw_otp: bool = False) -> Dict[str, Any]:
    payment = db.query(Payment).filter(Payment.order_id == order.id).first()
    otp = db.query(DeliveryOTPVerification).filter(DeliveryOTPVerification.order_id == order.id).first()
    handover_otp = db.query(HandoverOTPVerification).filter(HandoverOTPVerification.order_id == order.id).first()
    storage = db.query(StorageRecord).filter(StorageRecord.order_id == order.id).first()
    quality = db.query(QualityInspection).filter(QualityInspection.order_id == order.id).first()
    pkg = db.query(PackageRecord).filter(PackageRecord.order_id == order.id).first()
    da = (
        db.query(DeliveryAssignment)
        .filter(DeliveryAssignment.order_id == order.id)
        .order_by(DeliveryAssignment.id.desc())
        .first()
    )
    cod = db.query(CODCollection).filter(CODCollection.order_id == order.id).first()

    prep_summary = None
    offered_prep_summary = None
    if order.prep_partner:
        prep_summary = {
            "id": order.prep_partner.id,
            "name": order.prep_partner.user.full_name,
            "store_name": order.prep_partner.store_name,
            "locality": order.prep_partner.locality,
            "rating": order.prep_partner.rating_avg,
            "hygiene_verified": order.prep_partner.hygiene_training_status == "completed",
            "fssai_reg_no": order.prep_partner.fssai_reg_no,
            "cold_storage_verified": order.prep_partner.cold_storage_verified,
        }
    else:
        offered = (
            db.query(PartnerAssignment)
            .filter(PartnerAssignment.order_id == order.id, PartnerAssignment.status == "offered")
            .order_by(PartnerAssignment.id.desc())
            .first()
        )
        if offered and offered.partner:
            offered_prep_summary = {
                "assignment_id": offered.id,
                "id": offered.partner.id,
                "name": offered.partner.user.full_name,
                "store_name": offered.partner.store_name,
                "locality": offered.partner.locality,
                "distance_km": offered.distance_km,
            }

    delivery_summary = None
    if order.delivery_partner:
        delivery_summary = {
            "id": order.delivery_partner.id,
            "name": order.delivery_partner.user.full_name,
            "vehicle_type": order.delivery_partner.vehicle_type,
            "rating": order.delivery_partner.rating_avg,
            "mobile": order.delivery_partner.user.mobile,
        }

    tracking_active = order.status in {"picked_up", "out_for_delivery", "arrived_at_customer"}
    latest_loc = None
    if tracking_active:
        latest_loc = (
            db.query(DeliveryLocationHistory)
            .filter(DeliveryLocationHistory.order_id == order.id)
            .order_by(DeliveryLocationHistory.recorded_at.desc())
            .first()
        )

    tracking_payload = None
    if order.prep_partner and order.delivery_partner:
        route_data = (
            {
                "distance_km": da.estimated_distance_km or da.distance_km,
                "duration_minutes": da.estimated_duration_min or max(5, round((da.distance_km / 22.0) * 60)),
                "encoded_polyline": da.route_polyline,
                "mode": "google_routes_api" if da.route_polyline else "development_fallback",
            }
            if da
            else compute_route(order.prep_partner.lat, order.prep_partner.lng, order.delivery_lat, order.delivery_lng)
        )
        tracking_payload = {
            "tracking_active": tracking_active,
            "maps_config": get_maps_public_config(),
            "pickup_origin": {
                "lat": order.prep_partner.lat,
                "lng": order.prep_partner.lng,
                "locality": order.prep_partner.locality,
                "store_name": order.prep_partner.store_name,
            },
            "destination": {
                "lat": order.delivery_lat,
                "lng": order.delivery_lng,
                "locality": order.area_locality,
            },
            "driver_location": (
                {
                    "lat": latest_loc.lat,
                    "lng": latest_loc.lng,
                    "accuracy_m": latest_loc.accuracy_m,
                    "is_simulated": latest_loc.is_simulated,
                    "recorded_at": latest_loc.recorded_at.isoformat(),
                }
                if (tracking_active and latest_loc)
                else None
            ),
            "gps_permission_status": order.delivery_partner.gps_permission_status,
            "route": route_data,
        }

    return {
        "id": order.id,
        "order_code": order.order_code,
        "status": order.status,
        "stage_index": map_status_to_customer_stage_index(order.status),
        "stages": CUSTOMER_TRACKING_STAGES,
        "prep_substage": order.prep_substage,
        "delivery_substage": order.delivery_substage,
        "payment_method": order.payment_method,
        "payment_status": order.payment_status,
        "payment": {
            "gateway": payment.gateway if payment else None,
            "gateway_order_ref": payment.gateway_order_ref if payment else None,
            "gateway_payment_ref": payment.gateway_payment_ref if payment else None,
            "is_simulated": payment.is_simulated if payment else False,
            "status": payment.status if payment else order.payment_status,
        },
        "cod_collection": (
            {
                "amount_due": cod.amount_due,
                "amount_collected": cod.amount_collected,
                "collection_status": cod.collection_status,
                "exception_note": cod.exception_note,
            }
            if cod
            else None
        ),
        "customer_name": order.customer_name_snapshot,
        "customer_mobile": order.customer_mobile_snapshot,
        "delivery_address": order.delivery_address_snapshot,
        "area_locality": order.area_locality,
        "landmark": order.landmark,
        "pincode": order.pincode,
        "delivery_instructions": order.delivery_instructions,
        "delivery_slot": order.delivery_slot,
        "items_subtotal": order.items_subtotal,
        "prep_fee_total": order.prep_fee_total,
        "delivery_charge": order.delivery_charge,
        "total_amount": order.total_amount,
        "estimated_prep_minutes": order.estimated_prep_minutes,
        "estimated_delivery_at": order.estimated_delivery_at.isoformat() if order.estimated_delivery_at else None,
        "hygiene_confirmed": order.hygiene_confirmed,
        "packaging_photo_url": order.packaging_photo_url,
        "ingredient_issue_note": order.ingredient_issue_note,
        "batch_code": order.batch_code,
        "prep_completed_at": order.prep_completed_at.isoformat() if order.prep_completed_at else None,
        "shelf_life_hours": order.shelf_life_hours,
        "cod_cash_collected": order.cod_cash_collected,
        "cancelled_reason": order.cancelled_reason,
        "refund_status": order.refund_status,
        "quality_passed": quality.passed if quality else False,
        "package_code": pkg.package_code if pkg else None,
        "storage_summary": (
            {
                "storage_unit_id": storage.storage_unit_id,
                "temperature_c": storage.temperature_c,
                "is_refrigerated_confirmed": storage.is_refrigerated_confirmed,
                "temperature_alert": storage.temperature_alert,
                "alert_reason": storage.alert_reason,
                "stored_at": storage.stored_at.isoformat() if storage.stored_at else None,
            }
            if storage
            else None
        ),
        "handover_otp_status": (
            "verified" if (handover_otp and handover_otp.is_verified) else ("generated" if handover_otp else "not_generated")
        ),
        "handover_otp_verified": handover_otp.is_verified if handover_otp else False,
        "delivery_otp": None if hide_raw_otp else (otp.otp_demo_code if (otp and not otp.is_verified) else None),
        "delivery_otp_status": (
            "verified" if (otp and otp.is_verified) else ("pending" if otp else "not_generated")
        ),
        "delivery_otp_sms_status": otp.sms_status if otp else None,
        "delivery_otp_attempts": otp.attempts if otp else 0,
        "delivery_otp_max_attempts": otp.max_attempts if otp else 5,
        "delivery_otp_expires_at": otp.expires_at.isoformat() if otp else None,
        "delivery_otp_is_expired": (
            bool(
                otp
                and not otp.is_verified
                and (
                    (otp.expires_at.replace(tzinfo=timezone.utc) if otp.expires_at.tzinfo is None else otp.expires_at)
                    < datetime.now(timezone.utc)
                )
            )
        ),
        "otp_verified": otp.is_verified if otp else False,
        "tracking": tracking_payload,
        "prep_partner": prep_summary,
        "offered_prep_partner": offered_prep_summary,
        "delivery_partner": delivery_summary,
        "items": [
            {
                "id": item.id,
                "vegetable_id": item.vegetable_id,
                "vegetable_name": item.vegetable_name_snapshot,
                "quantity_label": item.quantity_label,
                "quantity_grams": item.quantity_grams,
                "packets": item.packets,
                "cut_preference": item.cut_preference,
                "special_instructions": item.special_instructions,
                "unit_price": item.unit_price,
                "line_total": item.line_total,
                "prep_fee": item.prep_fee,
                "is_prepped_checked": item.is_prepped_checked,
                "issue_reported": item.issue_reported,
            }
            for item in order.items
        ],
        "status_history": [
            {
                "id": h.id,
                "from_status": h.from_status,
                "to_status": h.to_status,
                "changed_by_role": h.changed_by_role,
                "note": h.note,
                "created_at": h.created_at.isoformat(),
            }
            for h in order.status_history
        ],
        "created_at": order.created_at.isoformat(),
        "updated_at": order.updated_at.isoformat(),
    }


def serialize_order_for_prep_partner(order: Order, db: Optional[Session] = None) -> Dict[str, Any]:
    """Privacy-safe serializer: NEVER exposes exact customer street address or full mobile to prep partner."""
    first_name = order.customer_name_snapshot.split()[0] if order.customer_name_snapshot else "Customer"
    task = db.query(PreparationTask).filter(PreparationTask.order_id == order.id).first() if db else None
    quality = db.query(QualityInspection).filter(QualityInspection.order_id == order.id).first() if db else None
    pkg = db.query(PackageRecord).filter(PackageRecord.order_id == order.id).first() if db else None
    storage = db.query(StorageRecord).filter(StorageRecord.order_id == order.id).first() if db else None
    handover_otp = db.query(HandoverOTPVerification).filter(HandoverOTPVerification.order_id == order.id).first() if db else None

    dp_summary = None
    if order.delivery_partner:
        dp_summary = {
            "name": order.delivery_partner.user.full_name,
            "vehicle_type": order.delivery_partner.vehicle_type,
        }

    return {
        "id": order.id,
        "order_code": order.order_code,
        "status": order.status,
        "prep_substage": order.prep_substage,
        "customer_first_name": first_name,
        "area_locality": order.area_locality,
        "pincode": order.pincode,
        "estimated_prep_minutes": order.estimated_prep_minutes,
        "hygiene_confirmed": order.hygiene_confirmed,
        "packaging_photo_url": order.packaging_photo_url,
        "ingredient_issue_note": order.ingredient_issue_note,
        "batch_code": order.batch_code,
        "prep_completed_at": order.prep_completed_at.isoformat() if order.prep_completed_at else None,
        "shelf_life_hours": order.shelf_life_hours,
        "delivery_partner": dp_summary,
        "prep_task": (
            {
                "workflow_step": task.workflow_step,
                "ingredient_verified": task.ingredient_verified,
                "potable_wash_confirmed": task.potable_wash_confirmed,
                "cutting_weighted_confirmed": task.cutting_weighted_confirmed,
                "prep_deadline_at": task.prep_deadline_at.isoformat() if task.prep_deadline_at else None,
            }
            if task
            else None
        ),
        "quality_inspection": (
            {
                "correct_vegetable": quality.correct_vegetable,
                "correct_quantity": quality.correct_quantity,
                "correct_cutting_preference": quality.correct_cutting_preference,
                "clean_preparation": quality.clean_preparation,
                "properly_sealed_packaging": quality.properly_sealed_packaging,
                "no_visible_contamination": quality.no_visible_contamination,
                "correct_order_label": quality.correct_order_label,
                "passed": quality.passed,
                "inspector_notes": quality.inspector_notes,
            }
            if quality
            else None
        ),
        "package_record": (
            {
                "package_code": pkg.package_code,
                "packet_count": pkg.packet_count,
                "label_summary": pkg.label_summary,
                "storage_instructions": pkg.storage_instructions,
                "sealed_at": pkg.sealed_at.isoformat(),
            }
            if pkg
            else None
        ),
        "storage_record": (
            {
                "storage_unit_id": storage.storage_unit_id,
                "temperature_c": storage.temperature_c,
                "target_min_c": storage.target_min_c,
                "target_max_c": storage.target_max_c,
                "is_refrigerated_confirmed": storage.is_refrigerated_confirmed,
                "temperature_alert": storage.temperature_alert,
                "alert_reason": storage.alert_reason,
                "stored_at": storage.stored_at.isoformat() if storage.stored_at else None,
            }
            if storage
            else None
        ),
        "handover_otp": (
            {
                "code": handover_otp.otp_display_for_prep if not handover_otp.is_verified else None,
                "is_verified": handover_otp.is_verified,
                "verified_at": handover_otp.verified_at.isoformat() if handover_otp.verified_at else None,
                "expires_at": handover_otp.expires_at.isoformat(),
                "is_expired": (
                    (
                        handover_otp.expires_at.replace(tzinfo=timezone.utc)
                        if handover_otp.expires_at.tzinfo is None
                        else handover_otp.expires_at
                    )
                    < datetime.now(timezone.utc)
                ),
                "attempts": handover_otp.attempts,
                "max_attempts": handover_otp.max_attempts,
                "regenerated_count": handover_otp.regenerated_count,
            }
            if handover_otp
            else None
        ),
        "items": [
            {
                "id": item.id,
                "vegetable_name": item.vegetable_name_snapshot,
                "quantity_label": item.quantity_label,
                "quantity_grams": item.quantity_grams,
                "packets": item.packets,
                "cut_preference": item.cut_preference,
                "special_instructions": item.special_instructions,
                "is_prepped_checked": item.is_prepped_checked,
                "issue_reported": item.issue_reported,
            }
            for item in order.items
        ],
        "created_at": order.created_at.isoformat(),
    }
