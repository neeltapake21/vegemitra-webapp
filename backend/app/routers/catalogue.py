from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from ..database import get_db
from ..helpers import serialize_vegetable
from ..location_service import haversine_km, list_supported_localities, resolve_coordinates
from ..models import DeliveryPartner, PreparationPartner, Vegetable, VegetableCategory

router = APIRouter(prefix="/api/catalogue", tags=["Catalogue"])


@router.get("/localities")
def get_localities():
    return {"localities": list_supported_localities()}


@router.get("/zone-status")
def get_zone_status(
    locality: str = Query(default="Kothrud, Pune", description="Customer locality/zone"),
    db: Session = Depends(get_db),
):
    lat, lng, _is_sim = resolve_coordinates(locality, "")
    sellers = db.scalars(
        select(PreparationPartner)
        .options(joinedload(PreparationPartner.user))
        .where(
            PreparationPartner.verification_status == "approved",
            PreparationPartner.is_online.is_(True),
        )
    ).all()
    riders = db.scalars(
        select(DeliveryPartner).where(
            DeliveryPartner.verification_status == "approved",
            DeliveryPartner.is_online.is_(True),
        )
    ).all()

    eligible_sellers = []
    for s in sellers:
        dist = haversine_km(lat, lng, s.lat, s.lng)
        if dist <= s.service_radius_km and s.active_orders_count < s.max_active_orders:
            eligible_sellers.append(
                {
                    "id": s.id,
                    "store_name": s.store_name,
                    "owner_name": s.user.full_name,
                    "locality": s.locality,
                    "distance_km": dist,
                    "rating_avg": s.rating_avg,
                    "fssai_verified": bool(s.fssai_reg_no),
                    "cold_storage_verified": s.cold_storage_verified,
                }
            )
    eligible_sellers.sort(key=lambda x: x["distance_km"])

    nearby_riders = sum(1 for r in riders if haversine_km(lat, lng, r.lat, r.lng) <= 7.0)
    is_serviceable = len(eligible_sellers) > 0

    return {
        "locality": locality,
        "resolved_zone": locality,
        "is_serviceable": is_serviceable,
        "online_sellers_count": len(eligible_sellers),
        "online_riders_count": nearby_riders,
        "active_sellers": eligible_sellers,
        "target_delivery_note": (
            "10-min express dispatch is a target for pre-packed hub stock — typical fresh-cut prep-to-door is 35-45 mins depending on zone load and rider availability."
            if is_serviceable
            else "No online verified women sellers currently available in this zone. Availability reflects live local hub capacity."
        ),
    }


@router.get("/categories")
def get_categories(db: Session = Depends(get_db)):
    cats = db.scalars(select(VegetableCategory).order_by(VegetableCategory.display_order)).all()
    return {
        "categories": [
            {
                "id": c.id,
                "name": c.name,
                "slug": c.slug,
                "description": c.description,
                "is_leafy": c.is_leafy,
            }
            for c in cats
        ]
    }


@router.get("/vegetables")
def search_vegetables(
    q: Optional[str] = Query(default=None, description="Search by English, Hindi, Marathi name or keywords"),
    category: Optional[str] = Query(default=None, description="Category slug or 'leafy' / 'regular'"),
    popular: Optional[bool] = Query(default=None),
    include_unavailable: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    stmt = select(Vegetable).options(joinedload(Vegetable.category))

    if not include_unavailable:
        stmt = stmt.where(Vegetable.is_available.is_(True))

    if popular is True:
        stmt = stmt.where(Vegetable.is_popular.is_(True))

    if category:
        cat_clean = category.strip().lower()
        if cat_clean == "leafy":
            stmt = stmt.join(VegetableCategory).where(VegetableCategory.is_leafy.is_(True))
        elif cat_clean == "regular":
            stmt = stmt.join(VegetableCategory).where(VegetableCategory.is_leafy.is_(False))
        else:
            stmt = stmt.join(VegetableCategory).where(VegetableCategory.slug == cat_clean)

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Vegetable.english_name.ilike(pattern),
                Vegetable.hindi_name.ilike(pattern),
                Vegetable.marathi_name.ilike(pattern),
                Vegetable.keywords.ilike(pattern),
                Vegetable.description.ilike(pattern),
            )
        )

    vegetables = db.scalars(stmt.order_by(Vegetable.is_popular.desc(), Vegetable.english_name.asc())).all()
    return {"vegetables": [serialize_vegetable(v) for v in vegetables], "count": len(vegetables)}


@router.get("/vegetables/{veg_id_or_slug}")
def get_vegetable_detail(veg_id_or_slug: str, db: Session = Depends(get_db)):
    stmt = select(Vegetable).options(joinedload(Vegetable.category))
    if veg_id_or_slug.isdigit():
        stmt = stmt.where(Vegetable.id == int(veg_id_or_slug))
    else:
        stmt = stmt.where(Vegetable.slug == veg_id_or_slug)
    veg = db.scalar(stmt)
    if not veg:
        raise HTTPException(status_code=404, detail="Vegetable not found.")
    return {"vegetable": serialize_vegetable(veg)}
