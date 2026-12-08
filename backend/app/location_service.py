from __future__ import annotations

import math
from typing import Dict, List, Tuple

from .config import get_settings


# Simulated hyperlocal service hubs (used when GOOGLE_MAPS_API_KEY is not configured)
LOCALITY_COORDS: Dict[str, Tuple[float, float, str]] = {
    "Kothrud, Pune": (18.5074, 73.8077, "411038"),
    "Karve Nagar, Pune": (18.4926, 73.8147, "411052"),
    "Bavdhan, Pune": (18.5135, 73.7782, "411021"),
    "Shivaji Nagar, Pune": (18.5308, 73.8475, "411005"),
    "Baner, Pune": (18.5590, 73.7868, "411045"),
    "Aundh, Pune": (18.5602, 73.8037, "411007"),
    "Viman Nagar, Pune": (18.5679, 73.9143, "411014"),
    "Koregaon Park, Pune": (18.5362, 73.8940, "411001"),
    "Wakad, Pune": (18.5987, 73.7604, "411057"),
    "Indiranagar, Bengaluru": (12.9784, 77.6408, "560038"),
    "Koramangala, Bengaluru": (12.9352, 77.6245, "560034"),
    "Andheri West, Mumbai": (19.1363, 72.8277, "400053"),
}

PINCODE_COORDS: Dict[str, Tuple[float, float, str]] = {
    pin: (lat, lng, loc) for loc, (lat, lng, pin) in LOCALITY_COORDS.items()
}


def list_supported_localities() -> List[Dict[str, object]]:
    settings = get_settings()
    return [
        {
            "locality": loc,
            "pincode": pin,
            "lat": lat,
            "lng": lng,
            "is_simulated_location": not settings.is_maps_configured,
        }
        for loc, (lat, lng, pin) in LOCALITY_COORDS.items()
    ]


def resolve_coordinates(locality: str, pincode: str) -> Tuple[float, float, bool]:
    """
    Returns (lat, lng, is_simulated).
    Google Maps Geocoding API adapter hook can be wired here when GOOGLE_MAPS_API_KEY is set.
    """
    settings = get_settings()
    is_simulated = not settings.is_maps_configured

    loc_clean = (locality or "").strip().lower()
    for name, (lat, lng, _) in LOCALITY_COORDS.items():
        if name.lower() == loc_clean or loc_clean in name.lower():
            return lat, lng, is_simulated

    pin_clean = (pincode or "").strip()
    if pin_clean in PINCODE_COORDS:
        lat, lng, _ = PINCODE_COORDS[pin_clean]
        return lat, lng, is_simulated

    # Deterministic fallback within Pune metro bounds based on pincode digits
    seed_val = sum(ord(ch) for ch in (pin_clean or "411038"))
    lat_offset = ((seed_val % 40) - 20) * 0.0012
    lng_offset = (((seed_val * 7) % 40) - 20) * 0.0012
    return round(18.5074 + lat_offset, 6), round(73.8077 + lng_offset, 6), is_simulated


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    earth_radius_km = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(dlng / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return round(earth_radius_km * c, 2)
