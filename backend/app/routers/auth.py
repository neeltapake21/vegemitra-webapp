from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..location_service import resolve_coordinates
from ..models import CustomerProfile, DeliveryPartner, PreparationPartner, User
from ..schemas import (
    AuthResponse,
    CustomerRegisterRequest,
    DeliveryPartnerRegisterRequest,
    LoginRequest,
    PrepPartnerRegisterRequest,
    UserSummary,
)
from ..security import (
    create_access_token,
    get_current_user,
    hash_secret,
    mask_payout_destination,
    verify_secret,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _user_summary(user: User) -> UserSummary:
    return UserSummary(
        id=user.id,
        full_name=user.full_name,
        mobile=user.mobile,
        email=user.email,
        role=user.role,
        is_active=user.is_active,
    )


def _partner_verification_status(user: User) -> str | None:
    if user.role == "prep_partner" and user.prep_partner:
        return user.prep_partner.verification_status
    if user.role == "delivery_partner" and user.delivery_partner:
        return user.delivery_partner.verification_status
    return None


def _normalize_identifier(raw: str) -> str:
    s = raw.strip()
    if "@" in s:
        return s.lower()
    digits = "".join(ch for ch in s if ch.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    return digits or s


@router.post("/register/customer", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register_customer(payload: CustomerRegisterRequest, db: Session = Depends(get_db)):
    clean_mobile = _normalize_identifier(payload.mobile)
    clean_email = payload.email.strip().lower() if payload.email and payload.email.strip() else None
    existing = db.scalar(
        select(User).where(
            or_(
                User.mobile == clean_mobile,
                User.email == clean_email if clean_email else False,
            )
        )
    )
    if existing:
        raise HTTPException(status_code=409, detail="Mobile number or email is already registered.")

    user = User(
        full_name=payload.full_name.strip(),
        mobile=clean_mobile,
        email=clean_email,
        password_hash=hash_secret(payload.password),
        role="customer",
    )
    db.add(user)
    db.flush()

    profile = CustomerProfile(
        user_id=user.id,
        preferred_locality=payload.preferred_locality,
        preferred_pincode=payload.preferred_pincode,
    )
    db.add(profile)
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id, user.role)
    return AuthResponse(access_token=token, user=_user_summary(user))


@router.post("/register/prep-partner", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register_prep_partner(payload: PrepPartnerRegisterRequest, db: Session = Depends(get_db)):
    clean_mobile = _normalize_identifier(payload.mobile)
    clean_email = payload.email.strip().lower() if payload.email and payload.email.strip() else None
    existing = db.scalar(
        select(User).where(
            or_(
                User.mobile == clean_mobile,
                User.email == clean_email if clean_email else False,
            )
        )
    )
    if existing:
        raise HTTPException(status_code=409, detail="Mobile number or email is already registered.")

    lat, lng, _ = resolve_coordinates(payload.locality, payload.pincode)
    user = User(
        full_name=payload.full_name.strip(),
        mobile=clean_mobile,
        email=clean_email,
        password_hash=hash_secret(payload.password),
        role="prep_partner",
    )
    db.add(user)
    db.flush()

    first_word = payload.full_name.strip().split()[0] if payload.full_name.strip() else "Partner"
    default_store = f"{first_word}'s Clean Kitchen"
    partner = PreparationPartner(
        user_id=user.id,
        residential_address=payload.residential_address.strip(),
        locality=payload.locality.strip(),
        pincode=payload.pincode.strip(),
        lat=lat,
        lng=lng,
        profile_photo_url=payload.profile_photo_url,
        store_name=(payload.store_name or "").strip() or default_store,
        fssai_reg_no=(payload.fssai_reg_no or "").strip() or "FSSAI-PENDING-VERIFICATION",
        cold_storage_verified=True,
        identity_doc_ref=payload.identity_doc_ref,
        verification_status="pending",
        hygiene_training_status="completed" if payload.hygiene_training_completed else "pending",
        payout_method=payload.payout_method.upper(),
        payout_upi_or_bank_masked=mask_payout_destination(payload.payout_upi_or_bank),
        payout_account_holder=payload.payout_account_holder.strip(),
        preferred_working_hours=payload.preferred_working_hours,
        can_handle_leafy=payload.can_handle_leafy,
        is_online=False,
    )
    db.add(partner)
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id, user.role)
    return AuthResponse(access_token=token, user=_user_summary(user), partner_status="pending")


@router.post("/register/delivery-partner", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register_delivery_partner(payload: DeliveryPartnerRegisterRequest, db: Session = Depends(get_db)):
    clean_mobile = _normalize_identifier(payload.mobile)
    clean_email = payload.email.strip().lower() if payload.email and payload.email.strip() else None
    existing = db.scalar(
        select(User).where(
            or_(
                User.mobile == clean_mobile,
                User.email == clean_email if clean_email else False,
            )
        )
    )
    if existing:
        raise HTTPException(status_code=409, detail="Mobile number or email is already registered.")

    lat, lng, _ = resolve_coordinates(payload.service_area, payload.pincode)
    user = User(
        full_name=payload.full_name.strip(),
        mobile=clean_mobile,
        email=clean_email,
        password_hash=hash_secret(payload.password),
        role="delivery_partner",
    )
    db.add(user)
    db.flush()

    dp = DeliveryPartner(
        user_id=user.id,
        residential_address=payload.residential_address.strip(),
        service_area=payload.service_area.strip(),
        pincode=payload.pincode.strip(),
        lat=lat,
        lng=lng,
        vehicle_type=payload.vehicle_type,
        driving_licence_no=payload.driving_licence_no,
        driving_licence_verified=False,
        identity_verified=False,
        verification_status="pending",
        is_online=False,
    )
    db.add(dp)
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id, user.role)
    return AuthResponse(access_token=token, user=_user_summary(user), partner_status="pending")


@router.post("/login", response_model=AuthResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    ident = _normalize_identifier(payload.identifier)
    user = db.scalar(
        select(User).where(or_(User.mobile == ident, User.email == ident.lower()))
    )
    if not user or not verify_secret(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid mobile/email or password.")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is deactivated.")

    token = create_access_token(user.id, user.role)
    return AuthResponse(
        access_token=token,
        user=_user_summary(user),
        partner_status=_partner_verification_status(user),
    )


@router.get("/me")
def get_me(user: User = Depends(get_current_user)):
    return {
        "user": _user_summary(user),
        "partner_status": _partner_verification_status(user),
        "customer_profile": {
            "preferred_locality": user.customer_profile.preferred_locality,
            "preferred_pincode": user.customer_profile.preferred_pincode,
        }
        if user.customer_profile
        else None,
    }
