from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class UserSummary(BaseModel):
    id: int
    full_name: str
    mobile: str
    email: Optional[str] = None
    role: str
    is_active: bool


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserSummary
    partner_status: Optional[str] = None


class CustomerRegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    mobile: str = Field(..., min_length=8, max_length=16)
    email: Optional[str] = None
    password: str = Field(..., min_length=6)
    preferred_locality: str = "Kothrud, Pune"
    preferred_pincode: str = "411038"


class PrepPartnerRegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    mobile: str = Field(..., min_length=8, max_length=16)
    email: Optional[str] = None
    password: str = Field(..., min_length=6)
    residential_address: str = Field(..., min_length=5)
    locality: str
    pincode: str
    profile_photo_url: Optional[str] = None
    store_name: Optional[str] = None
    fssai_reg_no: Optional[str] = None
    identity_doc_ref: Optional[str] = None
    hygiene_training_completed: bool = True
    payout_method: str = "UPI"
    payout_upi_or_bank: str = Field(..., min_length=4)
    payout_account_holder: str = Field(..., min_length=2)
    preferred_working_hours: str = "07:00 AM - 08:00 PM"
    can_handle_leafy: bool = True


class DeliveryPartnerRegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    mobile: str = Field(..., min_length=8, max_length=16)
    email: Optional[str] = None
    password: str = Field(..., min_length=6)
    residential_address: str = Field(..., min_length=5)
    service_area: str
    pincode: str
    vehicle_type: str = "Two-Wheeler"
    driving_licence_no: Optional[str] = None
    identity_doc_ref: Optional[str] = None


class LoginRequest(BaseModel):
    identifier: str  # mobile or email
    password: str


class CartItemAddRequest(BaseModel):
    vegetable_id: int
    quantity_label: str = "500g"  # 250g, 500g, 1kg, custom
    quantity_grams: int = Field(default=500, ge=100, le=10000)
    cut_preference: str
    packets: int = Field(default=1, ge=1, le=20)
    special_instructions: Optional[str] = None


class CartItemUpdateRequest(BaseModel):
    quantity_label: Optional[str] = None
    quantity_grams: Optional[int] = Field(default=None, ge=100, le=10000)
    cut_preference: Optional[str] = None
    packets: Optional[int] = Field(default=None, ge=1, le=20)
    special_instructions: Optional[str] = None


class CheckoutRequest(BaseModel):
    customer_name: str = Field(..., min_length=2)
    mobile: str = Field(..., min_length=8)
    delivery_address: str = Field(..., min_length=5)
    area_locality: str
    landmark: Optional[str] = None
    pincode: str = Field(..., min_length=5, max_length=12)
    delivery_instructions: Optional[str] = None
    delivery_slot: str = "Express (45-60 mins)"
    payment_method: str = Field(..., pattern="^(UPI_DEMO|COD)$")
    coupon_code: Optional[str] = Field(default=None, max_length=32)


class SimulateUpiPaymentRequest(BaseModel):
    upi_vpa_demo: str = "riya@okaxis"
    simulate_success: bool = True


class CancelOrderRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=300)


class ReviewCreateRequest(BaseModel):
    prep_rating: int = Field(..., ge=1, le=5)
    delivery_rating: int = Field(..., ge=1, le=5)
    comment: Optional[str] = None


class ComplaintCreateRequest(BaseModel):
    order_id: int
    subject: str = Field(..., min_length=3, max_length=160)
    description: str = Field(..., min_length=5, max_length=1000)


class PrepSubstageUpdateRequest(BaseModel):
    substage: str  # prep_started, inspection, washing, cutting_sorting, packaging_completed, ready_for_storage, stored, ready_for_pickup
    hygiene_confirmed: Optional[bool] = None
    packaging_photo_url: Optional[str] = None
    ingredient_verified: Optional[bool] = None
    potable_wash_confirmed: Optional[bool] = None
    cutting_weighted_confirmed: Optional[bool] = None


class QualityInspectionRequest(BaseModel):
    correct_vegetable: bool
    correct_quantity: bool
    correct_cutting_preference: bool
    clean_preparation: bool
    properly_sealed_packaging: bool
    no_visible_contamination: bool
    correct_order_label: bool
    inspector_notes: Optional[str] = None


class StorageRecordRequest(BaseModel):
    storage_unit_id: str = Field(..., min_length=2, max_length=64)
    temperature_c: Optional[float] = Field(default=None, ge=-20.0, le=35.0)
    confirm_refrigerated: bool = True


class PrepChecklistUpdateRequest(BaseModel):
    item_id: int
    is_prepped_checked: bool


class PrepIssueReportRequest(BaseModel):
    item_id: Optional[int] = None
    issue_note: str = Field(..., min_length=3, max_length=400)


class RejectAssignmentRequest(BaseModel):
    reason: str = "Unavailable for this slot"


class DeliveryStepRequest(BaseModel):
    substage: str  # going_to_pickup, arrived_at_pickup, out_for_delivery, arrived_at_customer


class DeliveryHandoverOtpRequest(BaseModel):
    otp: str = Field(..., min_length=4, max_length=8)


class DeliveryLocationUpdateRequest(BaseModel):
    lat: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    lng: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    accuracy_m: Optional[float] = None
    speed_mps: Optional[float] = None
    heading: Optional[float] = None
    is_simulated: bool = False
    gps_permission_status: str = "granted"  # granted, denied, unavailable


class DeliveryCodExceptionRequest(BaseModel):
    amount_collected: float = Field(default=0.0, ge=0.0)
    collection_status: str = Field(..., pattern="^(collected|partial|unpaid_exception)$")
    exception_note: Optional[str] = None


class DeliveryVerifyOtpRequest(BaseModel):
    otp: str = Field(..., min_length=4, max_length=8)
    cod_cash_collected: bool = False
    cod_amount_collected: Optional[float] = None
    cod_exception_note: Optional[str] = None


class AdminPartnerVerifyRequest(BaseModel):
    verification_status: str = Field(..., pattern="^(approved|rejected|pending)$")
    hygiene_training_status: Optional[str] = None
    driving_licence_verified: Optional[bool] = None
    identity_verified: Optional[bool] = None
    admin_notes: Optional[str] = None


class AdminVegetableUpsertRequest(BaseModel):
    category_id: int
    english_name: str
    hindi_name: str
    marathi_name: Optional[str] = None
    keywords: str = ""
    description: str
    image_url: Optional[str] = None
    available_cut_options: List[str]
    available_quantities: List[str] = ["250g", "500g", "1kg", "custom"]
    base_price_250g: float = Field(..., gt=0)
    base_price_500g: float = Field(..., gt=0)
    base_price_1kg: float = Field(..., gt=0)
    price_per_kg_custom: float = Field(..., gt=0)
    prep_fee_per_packet: float = Field(default=8.0, ge=0)
    prep_time_minutes: int = Field(default=12, ge=3, le=120)
    is_available: bool = True
    is_popular: bool = False


class AdminReassignRequest(BaseModel):
    prep_partner_id: int
    note: str = "Reassigned by VegMitra Cloud Operations"


class AdminAssignDeliveryRequest(BaseModel):
    delivery_partner_id: int


class AdminComplaintResolveRequest(BaseModel):
    status: str = Field(..., pattern="^(in_review|resolved)$")
    resolution_note: str


class AdminRefundRequest(BaseModel):
    action: str = Field(..., pattern="^(mark_refund_pending|mark_refunded)$")
    note: Optional[str] = None


class AdminSettingUpdateRequest(BaseModel):
    value: str


class AIOperatingModeRequest(BaseModel):
    mode: str = Field(..., pattern="^(ai_disabled|ai_assisted|agentic_mode|admin_approval_required)$")


class AIAgentToggleRequest(BaseModel):
    is_enabled: bool


class AIAgentRunRequest(BaseModel):
    event: Optional[str] = None
    payload: Dict[str, Any] = {}


class AIApprovalDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(approve|reject)$")
    note: str = ""


class RetentionConfigUpdateRequest(BaseModel):
    churn_medium_days: Optional[int] = Field(default=None, ge=1, le=90)
    churn_high_days: Optional[int] = Field(default=None, ge=2, le=120)
    churn_inactive_days: Optional[int] = Field(default=None, ge=3, le=180)
    winback_default_discount_pct: Optional[float] = Field(default=None, ge=0.0, le=50.0)


class RetentionCampaignCreateRequest(BaseModel):
    customer_id: int = Field(..., gt=0)
    campaign_type: str = Field(
        ...,
        pattern="^(reorder_reminder|personalized_bundle|subscription_offer|winback_coupon|feedback_request|support_followup)$",
    )
    message: str = Field(..., min_length=5, max_length=400)
    discount_pct: float = Field(default=0.0, ge=0.0, le=50.0)


class SupportChatRequest(BaseModel):
    order_id: Optional[int] = Field(default=None, gt=0)
    message: str = Field(..., min_length=2, max_length=1000)
    create_ticket: bool = False
    request_refund: bool = False
    subject: Optional[str] = None


class NotificationPreferenceUpdateRequest(BaseModel):
    allow_order_updates: Optional[bool] = None
    allow_retention_offers: Optional[bool] = None
    allow_reorder_reminders: Optional[bool] = None
    allow_sms_marketing: Optional[bool] = None
    max_weekly_promo_messages: Optional[int] = Field(default=None, ge=1, le=14)
