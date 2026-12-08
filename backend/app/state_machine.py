from __future__ import annotations

from enum import Enum
from typing import Dict, Optional, Set

from sqlalchemy.orm import Session

from .models import Order, OrderStatusHistory


class OrderStatus(str, Enum):
    CREATED = "created"
    ORDER_PLACED = "order_placed"
    PAYMENT_PENDING = "payment_pending"
    PAYMENT_CONFIRMED = "payment_confirmed"
    PAYMENT_FAILED = "payment_failed"
    FINDING_PREP_PARTNER = "finding_prep_partner"
    PARTNER_ASSIGNED = "partner_assigned"
    PARTNER_ACCEPTED = "partner_accepted"
    PREPARATION_STARTED = "preparation_started"
    QUALITY_CHECK_COMPLETED = "quality_check_completed"
    PACKAGING_COMPLETED = "packaging_completed"
    READY_FOR_STORAGE = "ready_for_storage"
    STORED = "stored"
    READY_FOR_PICKUP = "ready_for_pickup"
    DELIVERY_ASSIGNED = "delivery_assigned"
    GOING_TO_PICKUP = "going_to_pickup"
    ARRIVED_AT_PICKUP = "arrived_at_pickup"
    HANDOVER_OTP_VERIFIED = "handover_otp_verified"
    PICKED_UP = "picked_up"
    OUT_FOR_DELIVERY = "out_for_delivery"
    ARRIVED_AT_CUSTOMER = "arrived_at_customer"
    CUSTOMER_OTP_VERIFIED = "customer_otp_verified"
    OTP_VERIFIED = "otp_verified"
    DELIVERED = "delivered"

    # Explicit exception/terminal states
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    FAILED_ASSIGNMENT = "failed_assignment"
    QUALITY_ISSUE = "quality_issue"
    STORAGE_ISSUE = "storage_issue"
    DELIVERY_FAILED = "delivery_failed"
    REFUND_PENDING = "refund_pending"
    REFUNDED = "refunded"


VALID_TRANSITIONS: Dict[OrderStatus, Set[OrderStatus]] = {
    OrderStatus.CREATED: {
        OrderStatus.ORDER_PLACED,
        OrderStatus.PAYMENT_PENDING,
        OrderStatus.PAYMENT_CONFIRMED,
        OrderStatus.FINDING_PREP_PARTNER,
        OrderStatus.PAYMENT_FAILED,
        OrderStatus.CANCELLED,
    },
    OrderStatus.ORDER_PLACED: {
        OrderStatus.PAYMENT_PENDING,
        OrderStatus.PAYMENT_CONFIRMED,
        OrderStatus.FINDING_PREP_PARTNER,
        OrderStatus.CANCELLED,
    },
    OrderStatus.PAYMENT_PENDING: {
        OrderStatus.PAYMENT_CONFIRMED,
        OrderStatus.FINDING_PREP_PARTNER,
        OrderStatus.PAYMENT_FAILED,
        OrderStatus.CANCELLED,
    },
    OrderStatus.PAYMENT_CONFIRMED: {
        OrderStatus.FINDING_PREP_PARTNER,
        OrderStatus.CANCELLED,
        OrderStatus.REFUND_PENDING,
    },
    OrderStatus.PAYMENT_FAILED: {
        OrderStatus.PAYMENT_PENDING,
        OrderStatus.CANCELLED,
    },
    OrderStatus.FINDING_PREP_PARTNER: {
        OrderStatus.PARTNER_ASSIGNED,
        OrderStatus.PARTNER_ACCEPTED,
        OrderStatus.FAILED_ASSIGNMENT,
        OrderStatus.REJECTED,
        OrderStatus.CANCELLED,
        OrderStatus.REFUND_PENDING,
    },
    OrderStatus.FAILED_ASSIGNMENT: {
        OrderStatus.FINDING_PREP_PARTNER,
        OrderStatus.PARTNER_ASSIGNED,
        OrderStatus.CANCELLED,
        OrderStatus.REFUND_PENDING,
    },
    OrderStatus.REJECTED: {
        OrderStatus.FINDING_PREP_PARTNER,
        OrderStatus.PARTNER_ASSIGNED,
        OrderStatus.CANCELLED,
        OrderStatus.REFUND_PENDING,
    },
    OrderStatus.PARTNER_ASSIGNED: {
        OrderStatus.PARTNER_ACCEPTED,
        OrderStatus.FINDING_PREP_PARTNER,
        OrderStatus.REJECTED,
        OrderStatus.FAILED_ASSIGNMENT,
        OrderStatus.CANCELLED,
        OrderStatus.REFUND_PENDING,
    },
    OrderStatus.PARTNER_ACCEPTED: {
        OrderStatus.PREPARATION_STARTED,
        OrderStatus.QUALITY_ISSUE,
        OrderStatus.CANCELLED,
        OrderStatus.REFUND_PENDING,
    },
    OrderStatus.PREPARATION_STARTED: {
        OrderStatus.QUALITY_CHECK_COMPLETED,
        OrderStatus.PACKAGING_COMPLETED,
        OrderStatus.READY_FOR_STORAGE,
        OrderStatus.QUALITY_ISSUE,
        OrderStatus.CANCELLED,
        OrderStatus.REFUND_PENDING,
    },
    OrderStatus.QUALITY_CHECK_COMPLETED: {
        OrderStatus.PACKAGING_COMPLETED,
        OrderStatus.READY_FOR_STORAGE,
        OrderStatus.QUALITY_ISSUE,
    },
    OrderStatus.PACKAGING_COMPLETED: {
        OrderStatus.QUALITY_CHECK_COMPLETED,
        OrderStatus.READY_FOR_STORAGE,
        OrderStatus.STORED,
        OrderStatus.QUALITY_ISSUE,
        OrderStatus.STORAGE_ISSUE,
    },
    OrderStatus.READY_FOR_STORAGE: {
        OrderStatus.STORED,
        OrderStatus.STORAGE_ISSUE,
        OrderStatus.QUALITY_ISSUE,
    },
    OrderStatus.STORED: {
        OrderStatus.READY_FOR_PICKUP,
        OrderStatus.STORAGE_ISSUE,
        OrderStatus.QUALITY_ISSUE,
    },
    OrderStatus.READY_FOR_PICKUP: {
        OrderStatus.DELIVERY_ASSIGNED,
        OrderStatus.QUALITY_ISSUE,
        OrderStatus.STORAGE_ISSUE,
        OrderStatus.CANCELLED,
        OrderStatus.REFUND_PENDING,
    },
    OrderStatus.DELIVERY_ASSIGNED: {
        OrderStatus.GOING_TO_PICKUP,
        OrderStatus.ARRIVED_AT_PICKUP,
        OrderStatus.READY_FOR_PICKUP,
        OrderStatus.CANCELLED,
        OrderStatus.REFUND_PENDING,
    },
    OrderStatus.GOING_TO_PICKUP: {
        OrderStatus.ARRIVED_AT_PICKUP,
        OrderStatus.READY_FOR_PICKUP,
        OrderStatus.DELIVERY_FAILED,
        OrderStatus.CANCELLED,
    },
    OrderStatus.ARRIVED_AT_PICKUP: {
        OrderStatus.HANDOVER_OTP_VERIFIED,
        OrderStatus.READY_FOR_PICKUP,
        OrderStatus.DELIVERY_FAILED,
        OrderStatus.QUALITY_ISSUE,
    },
    OrderStatus.HANDOVER_OTP_VERIFIED: {
        OrderStatus.PICKED_UP,
        OrderStatus.DELIVERY_FAILED,
    },
    OrderStatus.PICKED_UP: {
        OrderStatus.OUT_FOR_DELIVERY,
        OrderStatus.DELIVERY_FAILED,
    },
    OrderStatus.OUT_FOR_DELIVERY: {
        OrderStatus.ARRIVED_AT_CUSTOMER,
        OrderStatus.CUSTOMER_OTP_VERIFIED,
        OrderStatus.OTP_VERIFIED,
        OrderStatus.DELIVERY_FAILED,
        OrderStatus.QUALITY_ISSUE,
    },
    OrderStatus.ARRIVED_AT_CUSTOMER: {
        OrderStatus.CUSTOMER_OTP_VERIFIED,
        OrderStatus.OTP_VERIFIED,
        OrderStatus.DELIVERY_FAILED,
        OrderStatus.QUALITY_ISSUE,
    },
    OrderStatus.CUSTOMER_OTP_VERIFIED: {
        OrderStatus.DELIVERED,
        OrderStatus.DELIVERY_FAILED,
    },
    OrderStatus.OTP_VERIFIED: {
        OrderStatus.DELIVERED,
    },
    OrderStatus.QUALITY_ISSUE: {
        OrderStatus.FINDING_PREP_PARTNER,
        OrderStatus.PREPARATION_STARTED,
        OrderStatus.CANCELLED,
        OrderStatus.REFUND_PENDING,
    },
    OrderStatus.STORAGE_ISSUE: {
        OrderStatus.READY_FOR_STORAGE,
        OrderStatus.PREPARATION_STARTED,
        OrderStatus.QUALITY_ISSUE,
        OrderStatus.CANCELLED,
        OrderStatus.REFUND_PENDING,
    },
    OrderStatus.DELIVERY_FAILED: {
        OrderStatus.READY_FOR_PICKUP,
        OrderStatus.OUT_FOR_DELIVERY,
        OrderStatus.CANCELLED,
        OrderStatus.REFUND_PENDING,
    },
    OrderStatus.CANCELLED: {
        OrderStatus.REFUND_PENDING,
        OrderStatus.REFUNDED,
    },
    OrderStatus.REFUND_PENDING: {
        OrderStatus.REFUNDED,
    },
    OrderStatus.DELIVERED: set(),
    OrderStatus.REFUNDED: set(),
}


CUSTOMER_TRACKING_STAGES = [
    {"key": "order_placed", "label": "Order Placed"},
    {"key": "finding_prep_partner", "label": "Finding Seller Hub"},
    {"key": "partner_assigned", "label": "Seller Assigned"},
    {"key": "being_prepared", "label": "Prep & Quality Check"},
    {"key": "stored", "label": "Packed & Refrigerated"},
    {"key": "ready_for_pickup", "label": "Ready for Pickup"},
    {"key": "delivery_assigned", "label": "Rider Assigned"},
    {"key": "picked_up", "label": "Handover Verified & Picked Up"},
    {"key": "out_for_delivery", "label": "Out for Delivery (Live GPS)"},
    {"key": "delivered", "label": "Delivered"},
]


def map_status_to_customer_stage_index(status_value: str) -> int:
    mapping = {
        OrderStatus.CREATED.value: 0,
        OrderStatus.ORDER_PLACED.value: 0,
        OrderStatus.PAYMENT_PENDING.value: 0,
        OrderStatus.PAYMENT_CONFIRMED.value: 0,
        OrderStatus.FINDING_PREP_PARTNER.value: 1,
        OrderStatus.FAILED_ASSIGNMENT.value: 1,
        OrderStatus.REJECTED.value: 1,
        OrderStatus.PARTNER_ASSIGNED.value: 2,
        OrderStatus.PARTNER_ACCEPTED.value: 2,
        OrderStatus.PREPARATION_STARTED.value: 3,
        OrderStatus.QUALITY_CHECK_COMPLETED.value: 3,
        OrderStatus.PACKAGING_COMPLETED.value: 4,
        OrderStatus.READY_FOR_STORAGE.value: 4,
        OrderStatus.STORED.value: 4,
        OrderStatus.READY_FOR_PICKUP.value: 5,
        OrderStatus.DELIVERY_ASSIGNED.value: 6,
        OrderStatus.GOING_TO_PICKUP.value: 6,
        OrderStatus.ARRIVED_AT_PICKUP.value: 6,
        OrderStatus.HANDOVER_OTP_VERIFIED.value: 7,
        OrderStatus.PICKED_UP.value: 7,
        OrderStatus.OUT_FOR_DELIVERY.value: 8,
        OrderStatus.ARRIVED_AT_CUSTOMER.value: 8,
        OrderStatus.CUSTOMER_OTP_VERIFIED.value: 9,
        OrderStatus.OTP_VERIFIED.value: 9,
        OrderStatus.DELIVERED.value: 9,
    }
    return mapping.get(status_value, 0)


class InvalidOrderTransition(ValueError):
    pass


def transition_order(
    db: Session,
    order: Order,
    to_status: OrderStatus,
    actor_user_id: Optional[int],
    actor_role: str,
    note: Optional[str] = None,
) -> Order:
    current = OrderStatus(order.status)
    if to_status == current:
        return order

    allowed = VALID_TRANSITIONS.get(current, set())
    if to_status not in allowed:
        raise InvalidOrderTransition(
            f"Cannot transition order {order.order_code} from '{current.value}' to '{to_status.value}'."
        )

    order.status = to_status.value
    history = OrderStatusHistory(
        order_id=order.id,
        from_status=current.value,
        to_status=to_status.value,
        changed_by_user_id=actor_user_id,
        changed_by_role=actor_role,
        note=note,
    )
    db.add(history)
    db.flush()
    return order
