from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    mobile: Mapped[str] = mapped_column(String(20), unique=True, index=True, nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(160), unique=True, index=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), index=True, nullable=False)  # customer, prep_partner, delivery_partner, admin
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    customer_profile: Mapped[Optional["CustomerProfile"]] = relationship(back_populates="user", uselist=False)
    prep_partner: Mapped[Optional["PreparationPartner"]] = relationship(back_populates="user", uselist=False)
    delivery_partner: Mapped[Optional["DeliveryPartner"]] = relationship(back_populates="user", uselist=False)


class CustomerProfile(Base):
    __tablename__ = "customer_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    preferred_locality: Mapped[str] = mapped_column(String(120), default="Kothrud, Pune", nullable=False)
    preferred_pincode: Mapped[str] = mapped_column(String(12), default="411038", nullable=False)
    dietary_notes: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    user: Mapped["User"] = relationship(back_populates="customer_profile")


class PreparationPartner(Base):
    __tablename__ = "preparation_partners"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    residential_address: Mapped[str] = mapped_column(Text, nullable=False)
    locality: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    pincode: Mapped[str] = mapped_column(String(12), index=True, nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    service_radius_km: Mapped[float] = mapped_column(Float, default=5.0, nullable=False)
    profile_photo_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    store_name: Mapped[str] = mapped_column(String(120), default="Neighborhood Clean Kitchen", nullable=False)
    fssai_reg_no: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    cold_storage_verified: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(24), default="pending", index=True, nullable=False)  # pending, approved, rejected
    identity_doc_ref: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    hygiene_training_status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)  # pending, completed
    payout_method: Mapped[str] = mapped_column(String(24), default="UPI", nullable=False)  # UPI, BANK
    payout_upi_or_bank_masked: Mapped[str] = mapped_column(String(120), nullable=False)
    payout_account_holder: Mapped[str] = mapped_column(String(120), nullable=False)
    is_online: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    preferred_working_hours: Mapped[str] = mapped_column(String(120), default="07:00 AM - 08:00 PM", nullable=False)
    can_handle_leafy: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    max_active_orders: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    active_orders_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rating_avg: Mapped[float] = mapped_column(Float, default=4.8, nullable=False)
    rating_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_completed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    admin_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    user: Mapped["User"] = relationship(back_populates="prep_partner")


class DeliveryPartner(Base):
    __tablename__ = "delivery_partners"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    residential_address: Mapped[str] = mapped_column(Text, nullable=False)
    service_area: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    pincode: Mapped[str] = mapped_column(String(12), index=True, nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    vehicle_type: Mapped[str] = mapped_column(String(40), default="Two-Wheeler", nullable=False)
    driving_licence_no: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    driving_licence_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    identity_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(24), default="pending", index=True, nullable=False)  # pending, approved, rejected
    is_online: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    active_deliveries_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rating_avg: Mapped[float] = mapped_column(Float, default=4.8, nullable=False)
    rating_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_deliveries: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    current_lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    current_lng: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    last_location_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    gps_permission_status: Mapped[str] = mapped_column(String(24), default="unknown", nullable=False)
    tracking_active_order_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    admin_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    user: Mapped["User"] = relationship(back_populates="delivery_partner")


class VegetableCategory(Base):
    __tablename__ = "vegetable_categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    is_leafy: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    vegetables: Mapped[list["Vegetable"]] = relationship(back_populates="category")


class Vegetable(Base):
    __tablename__ = "vegetables"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("vegetable_categories.id"), index=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    english_name: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    hindi_name: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    marathi_name: Mapped[Optional[str]] = mapped_column(String(120), index=True, nullable=True)
    keywords: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    image_url: Mapped[str] = mapped_column(String(500), nullable=False)
    available_cut_options_json: Mapped[str] = mapped_column(Text, nullable=False)
    available_quantities_json: Mapped[str] = mapped_column(Text, nullable=False)
    base_price_250g: Mapped[float] = mapped_column(Float, nullable=False)
    base_price_500g: Mapped[float] = mapped_column(Float, nullable=False)
    base_price_1kg: Mapped[float] = mapped_column(Float, nullable=False)
    price_per_kg_custom: Mapped[float] = mapped_column(Float, nullable=False)
    prep_fee_per_packet: Mapped[float] = mapped_column(Float, default=8.0, nullable=False)
    prep_time_minutes: Mapped[int] = mapped_column(Integer, default=12, nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    is_popular: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    category: Mapped["VegetableCategory"] = relationship(back_populates="vegetables")


class CartItem(Base):
    __tablename__ = "cart_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    vegetable_id: Mapped[int] = mapped_column(ForeignKey("vegetables.id", ondelete="CASCADE"), nullable=False)
    quantity_label: Mapped[str] = mapped_column(String(32), nullable=False)  # 250g, 500g, 1kg, custom
    quantity_grams: Mapped[int] = mapped_column(Integer, nullable=False)
    cut_preference: Mapped[str] = mapped_column(String(64), nullable=False)
    packets: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    special_instructions: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    vegetable: Mapped["Vegetable"] = relationship()


class Address(Base):
    __tablename__ = "addresses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    label: Mapped[str] = mapped_column(String(40), default="Home", nullable=False)
    recipient_name: Mapped[str] = mapped_column(String(120), nullable=False)
    mobile: Mapped[str] = mapped_column(String(20), nullable=False)
    street_address: Mapped[str] = mapped_column(Text, nullable=False)
    area_locality: Mapped[str] = mapped_column(String(120), nullable=False)
    landmark: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    pincode: Mapped[str] = mapped_column(String(12), nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        Index("ix_orders_status_created", "status", "created_at"),
        Index("ix_orders_customer_created", "customer_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    customer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    delivery_address_id: Mapped[Optional[int]] = mapped_column(ForeignKey("addresses.id"), nullable=True)

    customer_name_snapshot: Mapped[str] = mapped_column(String(120), nullable=False)
    customer_mobile_snapshot: Mapped[str] = mapped_column(String(20), nullable=False)
    delivery_address_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    area_locality: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    landmark: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    pincode: Mapped[str] = mapped_column(String(12), index=True, nullable=False)
    delivery_lat: Mapped[float] = mapped_column(Float, nullable=False)
    delivery_lng: Mapped[float] = mapped_column(Float, nullable=False)
    delivery_instructions: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    delivery_slot: Mapped[str] = mapped_column(String(80), default="Express (45-60 mins)", nullable=False)

    status: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    payment_method: Mapped[str] = mapped_column(String(24), nullable=False)  # UPI_DEMO, COD
    payment_status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)

    items_subtotal: Mapped[float] = mapped_column(Float, nullable=False)
    prep_fee_total: Mapped[float] = mapped_column(Float, nullable=False)
    delivery_charge: Mapped[float] = mapped_column(Float, nullable=False)
    coupon_code: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    discount_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_amount: Mapped[float] = mapped_column(Float, nullable=False)

    assigned_prep_partner_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("preparation_partners.id"), index=True, nullable=True
    )
    assigned_delivery_partner_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("delivery_partners.id"), index=True, nullable=True
    )

    estimated_prep_minutes: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    estimated_delivery_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    prep_substage: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)  # accepted, prep_started, washing, cutting_sorting, packaging_completed, ready_for_pickup
    hygiene_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    packaging_photo_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    ingredient_issue_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    batch_code: Mapped[Optional[str]] = mapped_column(String(48), nullable=True)
    prep_completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    shelf_life_hours: Mapped[int] = mapped_column(Integer, default=24, nullable=False)

    delivery_substage: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    cod_cash_collected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cancelled_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    refund_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    customer: Mapped["User"] = relationship(foreign_keys=[customer_id])
    prep_partner: Mapped[Optional["PreparationPartner"]] = relationship(foreign_keys=[assigned_prep_partner_id])
    delivery_partner: Mapped[Optional["DeliveryPartner"]] = relationship(foreign_keys=[assigned_delivery_partner_id])
    items: Mapped[list["OrderItem"]] = relationship(back_populates="order", cascade="all, delete-orphan")
    status_history: Mapped[list["OrderStatusHistory"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="OrderStatusHistory.created_at"
    )


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True, nullable=False)
    vegetable_id: Mapped[int] = mapped_column(ForeignKey("vegetables.id"), nullable=False)
    vegetable_name_snapshot: Mapped[str] = mapped_column(String(120), nullable=False)
    quantity_label: Mapped[str] = mapped_column(String(32), nullable=False)
    quantity_grams: Mapped[int] = mapped_column(Integer, nullable=False)
    packets: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    cut_preference: Mapped[str] = mapped_column(String(64), nullable=False)
    special_instructions: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    unit_price: Mapped[float] = mapped_column(Float, nullable=False)
    line_total: Mapped[float] = mapped_column(Float, nullable=False)
    prep_fee: Mapped[float] = mapped_column(Float, nullable=False)
    is_prepped_checked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    issue_reported: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    order: Mapped["Order"] = relationship(back_populates="items")
    vegetable: Mapped["Vegetable"] = relationship()


class PartnerAssignment(Base):
    __tablename__ = "partner_assignments"
    __table_args__ = (
        Index("ix_partner_assign_partner_status", "partner_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True, nullable=False)
    partner_id: Mapped[int] = mapped_column(ForeignKey("preparation_partners.id"), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="offered", index=True, nullable=False)  # offered, accepted, rejected, expired, reassigned, completed
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    prep_earnings: Mapped[float] = mapped_column(Float, nullable=False)
    offered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    responded_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    order: Mapped["Order"] = relationship()
    partner: Mapped["PreparationPartner"] = relationship()


class DeliveryAssignment(Base):
    __tablename__ = "delivery_assignments"
    __table_args__ = (
        Index("ix_deliv_assign_partner_status", "delivery_partner_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True, nullable=False)
    delivery_partner_id: Mapped[int] = mapped_column(ForeignKey("delivery_partners.id"), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="assigned", index=True, nullable=False)
    delivery_earnings: Mapped[float] = mapped_column(Float, nullable=False)
    pickup_address_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    pickup_locality: Mapped[str] = mapped_column(String(120), nullable=False)
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    arrived_pickup_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    handover_verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    picked_up_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    arrived_customer_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    estimated_distance_km: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    estimated_duration_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    route_polyline: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    order: Mapped["Order"] = relationship()
    delivery_partner: Mapped["DeliveryPartner"] = relationship()


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), unique=True, nullable=False)
    method: Mapped[str] = mapped_column(String(24), nullable=False)  # UPI_DEMO, COD
    gateway: Mapped[str] = mapped_column(String(64), default="simulated_razorpay_adapter", nullable=False)
    gateway_order_ref: Mapped[str] = mapped_column(String(120), nullable=False)
    gateway_payment_ref: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="INR", nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)  # initiated, simulated_success, cod_pending, cod_collected, failed, refund_pending, refunded
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    metadata_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    order: Mapped["Order"] = relationship()


class Earnings(Base):
    __tablename__ = "earnings"
    __table_args__ = (
        UniqueConstraint("user_id", "order_id", "role", name="uq_earning_user_order_role"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)  # prep_partner, delivery_partner
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True, nullable=False)
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="locked", index=True, nullable=False)  # locked, released, cancelled
    released_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Payout(Base):
    __tablename__ = "payouts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    payout_reference: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    destination_masked: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True, nullable=False)  # pending, completed, rejected
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    processed_by_admin_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)


class Review(Base):
    __tablename__ = "reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), unique=True, nullable=False)
    customer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    prep_partner_id: Mapped[Optional[int]] = mapped_column(ForeignKey("preparation_partners.id"), nullable=True)
    delivery_partner_id: Mapped[Optional[int]] = mapped_column(ForeignKey("delivery_partners.id"), nullable=True)
    prep_rating: Mapped[int] = mapped_column(Integer, nullable=False)
    delivery_rating: Mapped[int] = mapped_column(Integer, nullable=False)
    comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    order_id: Mapped[Optional[int]] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"), nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class OrderStatusHistory(Base):
    __tablename__ = "order_status_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True, nullable=False)
    from_status: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    to_status: Mapped[str] = mapped_column(String(40), nullable=False)
    changed_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    changed_by_role: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    order: Mapped["Order"] = relationship(back_populates="status_history")


class DeliveryOTPVerification(Base):
    __tablename__ = "delivery_otp_verifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), unique=True, nullable=False)
    otp_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    otp_demo_code: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    sms_status: Mapped[str] = mapped_column(String(32), default="dev_in_app_only", nullable=False)
    sms_provider: Mapped[str] = mapped_column(String(32), default="dev_fallback", nullable=False)
    regenerated_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    last_resent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# Alias for backward imports
OTPVerification = DeliveryOTPVerification


class HandoverOTPVerification(Base):
    __tablename__ = "handover_otp_verifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), unique=True, nullable=False)
    delivery_assignment_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("delivery_assignments.id", ondelete="SET NULL"), nullable=True
    )
    otp_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    otp_display_for_prep: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    regenerated_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    last_resent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_by_delivery_partner_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("delivery_partners.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class PreparationTask(Base):
    __tablename__ = "preparation_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), unique=True, nullable=False)
    prep_partner_id: Mapped[int] = mapped_column(ForeignKey("preparation_partners.id"), index=True, nullable=False)
    workflow_step: Mapped[str] = mapped_column(String(40), default="accepted", nullable=False)
    ingredient_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    potable_wash_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cutting_weighted_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    prep_deadline_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class QualityInspection(Base):
    __tablename__ = "quality_inspections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), unique=True, nullable=False)
    prep_partner_id: Mapped[int] = mapped_column(ForeignKey("preparation_partners.id"), nullable=False)
    correct_vegetable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    correct_quantity: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    correct_cutting_preference: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    clean_preparation: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    properly_sealed_packaging: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    no_visible_contamination: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    correct_order_label: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    inspector_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    inspected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class PackageRecord(Base):
    __tablename__ = "package_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), unique=True, nullable=False)
    prep_partner_id: Mapped[int] = mapped_column(ForeignKey("preparation_partners.id"), nullable=False)
    package_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    packet_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    label_summary: Mapped[str] = mapped_column(Text, nullable=False)
    storage_instructions: Mapped[str] = mapped_column(
        String(255), default="Keep refrigerated between 1°C - 5°C. Use within 24h.", nullable=False
    )
    packaging_photo_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    sealed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class StorageRecord(Base):
    __tablename__ = "storage_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), unique=True, nullable=False)
    prep_partner_id: Mapped[int] = mapped_column(ForeignKey("preparation_partners.id"), nullable=False)
    storage_unit_id: Mapped[str] = mapped_column(String(64), nullable=False)
    temperature_c: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    target_min_c: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    target_max_c: Mapped[float] = mapped_column(Float, default=5.0, nullable=False)
    max_storage_minutes: Mapped[int] = mapped_column(Integer, default=240, nullable=False)
    is_refrigerated_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    temperature_alert: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    alert_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    stored_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    released_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class DeliveryLocationHistory(Base):
    __tablename__ = "delivery_location_history"
    __table_args__ = (
        Index("ix_deliv_loc_order_time", "order_id", "recorded_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True, nullable=False)
    delivery_partner_id: Mapped[int] = mapped_column(ForeignKey("delivery_partners.id"), index=True, nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    accuracy_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    speed_mps: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    heading: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class CODCollection(Base):
    __tablename__ = "cod_collections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), unique=True, nullable=False)
    delivery_partner_id: Mapped[Optional[int]] = mapped_column(ForeignKey("delivery_partners.id"), nullable=True)
    amount_due: Mapped[float] = mapped_column(Float, nullable=False)
    amount_collected: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    collection_status: Mapped[str] = mapped_column(
        String(32), default="pending", index=True, nullable=False
    )  # pending, collected, partial, unpaid_exception
    exception_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    collected_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class PlatformSetting(Base):
    __tablename__ = "platform_settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)


class Complaint(Base):
    __tablename__ = "complaints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True, nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    subject: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="open", index=True, nullable=False)  # open, in_review, resolved
    resolution_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class OTPAuditLog(Base):
    __tablename__ = "otp_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    otp_stage: Mapped[str] = mapped_column(String(24), index=True, nullable=False)  # handover | delivery
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True, nullable=False)
    actor_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    event_type: Mapped[str] = mapped_column(
        String(40), index=True, nullable=False
    )  # generated, regenerated, verify_success, verify_failed, cooldown_blocked, expired_blocked, max_attempts_blocked
    detail: Mapped[str] = mapped_column(String(255), nullable=False)  # Never stores raw OTP
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)


class AIAgent(Base):
    __tablename__ = "ai_agents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    operational_state: Mapped[str] = mapped_column(String(32), default="idle", nullable=False)  # idle | active | disabled | error
    tasks_processed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    successful_actions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_actions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_executed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class AIAgentPermission(Base):
    __tablename__ = "ai_agent_permissions"
    __table_args__ = (
        Index("ix_agent_perm_agent_tool", "agent_slug", "tool_name", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agent_slug: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    tool_name: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    allowed_risk_level: Mapped[str] = mapped_column(
        String(40), default="low_risk", nullable=False
    )  # read_only | low_risk | sensitive_requires_approval
    is_allowed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    allowed_roles_json: Mapped[str] = mapped_column(Text, default='["admin","system"]', nullable=False)
    description: Mapped[str] = mapped_column(String(255), default="", nullable=False)


class AIApprovalRequest(Base):
    __tablename__ = "ai_approval_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agent_slug: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    action_type: Mapped[str] = mapped_column(
        String(48), index=True, nullable=False
    )  # refund | payout | major_discount | price_change | account_suspension | food_safety_policy | complaint_compensation
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    estimated_impact_inr: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True, nullable=False)  # pending | approved | rejected | executed
    requested_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_by_admin_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    review_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    related_order_id: Mapped[Optional[int]] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"), nullable=True)
    related_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class AIAgentExecutionLog(Base):
    __tablename__ = "ai_agent_execution_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trigger_event: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    agent_slug: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    operating_mode: Mapped[str] = mapped_column(String(40), nullable=False)
    action_requested: Mapped[str] = mapped_column(String(140), nullable=False)
    tool_name: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    tool_args_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    action_executed: Mapped[str] = mapped_column(String(140), nullable=False)
    execution_result: Mapped[str] = mapped_column(
        String(32), index=True, nullable=False
    )  # success | fallback_deterministic | queued_for_approval | blocked | error
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    reasoning: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    model_used: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    tokens_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    approval_status: Mapped[str] = mapped_column(
        String(32), default="not_required", nullable=False
    )  # not_required | pending | approved | rejected
    approval_request_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("ai_approval_requests.id", ondelete="SET NULL"), nullable=True
    )
    error_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    actor_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    related_order_id: Mapped[Optional[int]] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)


class CustomerRFMMetric(Base):
    __tablename__ = "customer_rfm_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    cohort_month: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    last_order_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    days_since_last_order: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    total_orders: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    delivered_orders: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cancelled_orders: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    refunded_orders: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    late_deliveries: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    complaints_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    avg_rating: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    abandoned_cart_items: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    avg_order_value: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_spent: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    avg_days_between_orders: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    discount_orders_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    preferred_vegetables_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    recency_score: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    frequency_score: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    monetary_score: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    rfm_segment: Mapped[str] = mapped_column(String(48), default="New / Insufficient History", nullable=False)
    estimated_clv_inr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class ChurnRiskAssessment(Base):
    __tablename__ = "churn_risk_assessments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    risk_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    evaluation_method: Mapped[str] = mapped_column(String(40), default="rule_based_rfm_v1", nullable=False)
    reasons_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    recommended_actions_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class RetentionCampaign(Base):
    __tablename__ = "retention_campaigns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    campaign_type: Mapped[str] = mapped_column(String(48), nullable=False)
    coupon_code: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    discount_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    channel: Mapped[str] = mapped_column(String(24), default="in_app", nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default="recommended", index=True, nullable=False
    )  # recommended | pending_approval | sent | converted | suppressed_opt_out | suppressed_frequency_cap
    converted_order_id: Mapped[Optional[int]] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"), nullable=True)
    created_by_agent: Mapped[str] = mapped_column(String(64), default="customer_retention", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    converted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    allow_order_updates: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    allow_retention_offers: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    allow_reorder_reminders: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    allow_sms_marketing: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    max_weekly_promo_messages: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class SupportTicket(Base):
    __tablename__ = "support_tickets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    order_id: Mapped[Optional[int]] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"), nullable=True)
    category: Mapped[str] = mapped_column(String(48), default="general", nullable=False)
    subject: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    ai_reply: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="open", index=True, nullable=False)  # open | awaiting_approval | in_review | resolved
    escalated_approval_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("ai_approval_requests.id", ondelete="SET NULL"), nullable=True
    )
    created_by_agent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


# --- Cart Abandonment & Autonomous Recovery Agent Models ---
class ShoppingCartSession(Base):
    __tablename__ = "shopping_cart_sessions"
    __table_args__ = (
        Index("ix_cart_sess_cust_status", "customer_id", "lifecycle_status"),
        Index("ix_cart_sess_guest_status", "session_id", "lifecycle_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cart_ref: Mapped[str] = mapped_column(String(48), unique=True, index=True, nullable=False)
    customer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    session_id: Mapped[Optional[str]] = mapped_column(String(96), index=True, nullable=True)
    lifecycle_status: Mapped[str] = mapped_column(
        String(32), default="ACTIVE", index=True, nullable=False
    )  # ACTIVE | CHECKOUT_STARTED | PAYMENT_PENDING | ABANDONMENT_CANDIDATE | ABANDONED | RECOVERY_IN_PROGRESS | RECOVERED | EXPIRED | DISMISSED
    cart_value: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="INR", nullable=False)
    items_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    items_snapshot_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    last_checkout_stage: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    delivery_fee_seen: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    selected_locality: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    selected_slot: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    selected_payment_method: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    holdout_group: Mapped[str] = mapped_column(String(20), default="treatment", nullable=False)  # treatment | holdout
    consent_granted: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    opted_out: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_order_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("orders.id", ondelete="SET NULL"), nullable=True
    )
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)
    cleared_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class CartEvent(Base):
    __tablename__ = "cart_events"
    __table_args__ = (
        Index("ix_cart_events_session_created", "cart_session_id", "created_at"),
        Index("ix_cart_events_type_created", "event_type", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    cart_session_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("shopping_cart_sessions.id", ondelete="CASCADE"), index=True, nullable=True
    )
    customer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    session_id: Mapped[Optional[str]] = mapped_column(String(96), index=True, nullable=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    product_ids_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    quantities_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    prices_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    checkout_stage: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    device_category: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    source_page: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    campaign_attribution: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    event_data_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)


class AbandonedCart(Base):
    __tablename__ = "abandoned_carts"
    __table_args__ = (
        Index("ix_abandoned_status_detected", "lifecycle_status", "detected_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cart_session_id: Mapped[int] = mapped_column(
        ForeignKey("shopping_cart_sessions.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    cart_ref: Mapped[str] = mapped_column(String(48), index=True, nullable=False)
    customer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    session_id: Mapped[Optional[str]] = mapped_column(String(96), index=True, nullable=True)
    cart_value: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="INR", nullable=False)
    items_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    product_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    last_checkout_stage: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    lifecycle_status: Mapped[str] = mapped_column(
        String(32), default="ABANDONED", index=True, nullable=False
    )  # ABANDONMENT_CANDIDATE | ABANDONED | RECOVERY_IN_PROGRESS | RECOVERED | EXPIRED | DISMISSED
    holdout_group: Mapped[str] = mapped_column(String(20), default="treatment", nullable=False)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)
    recovered_order_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("orders.id", ondelete="SET NULL"), nullable=True
    )
    recovered_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    recovered_revenue: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)


class CartInvestigation(Base):
    __tablename__ = "cart_investigations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    abandoned_cart_id: Mapped[int] = mapped_column(
        ForeignKey("abandoned_carts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    observed_signals_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    observed_facts_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    suspected_reason: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    confidence_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    supporting_evidence_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    alternative_explanations_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    recommended_strategy: Mapped[str] = mapped_column(String(64), default="reminder", nullable=False)
    requires_human_approval: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ai_hypothesis_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), default="deterministic_v1", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)


class RecoveryCampaign(Base):
    __tablename__ = "recovery_campaigns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    campaign_name: Mapped[str] = mapped_column(String(120), nullable=False)
    campaign_type: Mapped[str] = mapped_column(String(48), nullable=False)
    abandoned_cart_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("abandoned_carts.id", ondelete="SET NULL"), index=True, nullable=True
    )
    customer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    target_reason: Mapped[str] = mapped_column(String(64), default="GENERAL_BROWSING", nullable=False)
    coupon_code: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    discount_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    discount_amount_inr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    expected_margin_after_discount_inr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    eligibility_rules_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    incentive_rules_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    template_subject: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    template_body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default="draft_pending_approval", index=True, nullable=False
    )  # draft_pending_approval | approved | active | paused | rejected | completed
    budget_limit_inr: Mapped[float] = mapped_column(Float, default=500.0, nullable=False)
    spent_inr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    approval_request_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("ai_approval_requests.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class RecoveryAction(Base):
    __tablename__ = "recovery_actions"
    __table_args__ = (
        Index("ix_recovery_action_cart_step", "abandoned_cart_id", "reminder_step", "channel"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    abandoned_cart_id: Mapped[int] = mapped_column(
        ForeignKey("abandoned_carts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    campaign_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("recovery_campaigns.id", ondelete="SET NULL"), index=True, nullable=True
    )
    customer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    channel: Mapped[str] = mapped_column(String(24), default="in_app", nullable=False)  # in_app | email | sms | web_push
    reminder_step: Mapped[int] = mapped_column(Integer, default=1, nullable=False)  # 1 | 2
    subject: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    message_body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    coupon_code: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    discount_amount_inr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    suggested_alternative_veg_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("vegetables.id", ondelete="SET NULL"), nullable=True
    )
    approval_status: Mapped[str] = mapped_column(String(24), default="not_required", nullable=False)
    execution_status: Mapped[str] = mapped_column(
        String(36), default="scheduled", index=True, nullable=False
    )  # scheduled | delivered | viewed | clicked | cancelled_purchased | cancelled_cleared | cancelled_opted_out | suppressed_holdout | suppressed_frequency_cap | suppressed_quiet_hours | failed
    delivery_provider_status: Mapped[str] = mapped_column(String(64), default="in_app_queued", nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)
    executed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    viewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    clicked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class RecoveryFeedback(Base):
    __tablename__ = "recovery_feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cart_session_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("shopping_cart_sessions.id", ondelete="SET NULL"), index=True, nullable=True
    )
    abandoned_cart_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("abandoned_carts.id", ondelete="SET NULL"), index=True, nullable=True
    )
    customer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    session_id: Mapped[Optional[str]] = mapped_column(String(96), index=True, nullable=True)
    selected_reason: Mapped[str] = mapped_column(String(80), nullable=False)
    optional_comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)


class RecoveryAttribution(Base):
    __tablename__ = "recovery_attributions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cart_session_id: Mapped[int] = mapped_column(
        ForeignKey("shopping_cart_sessions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    abandoned_cart_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("abandoned_carts.id", ondelete="SET NULL"), index=True, nullable=True
    )
    campaign_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("recovery_campaigns.id", ondelete="SET NULL"), index=True, nullable=True
    )
    recovery_action_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("recovery_actions.id", ondelete="SET NULL"), index=True, nullable=True
    )
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    attribution_type: Mapped[str] = mapped_column(
        String(40), default="reminder_assisted", nullable=False
    )  # reminder_assisted | organic_recovery | coupon_assisted | holdout_control
    order_value_inr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    discount_cost_inr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    contribution_margin_inr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    attributed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)
