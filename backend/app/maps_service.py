from __future__ import annotations

from typing import Any, Dict, Optional

import httpx

from .config import get_settings
from .location_service import haversine_km


def compute_route(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
) -> Dict[str, Any]:
    """
    Computes route distance, ETA, and encoded polyline using Google Maps Routes API
    when GOOGLE_MAPS_API_KEY is configured, or falls back transparently to Haversine math.
    """
    settings = get_settings()
    if settings.is_maps_configured:
        url = "https://routes.googleapis.com/directions/v2:computeRoutes"
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": settings.GOOGLE_MAPS_API_KEY.strip(),
            "X-Goog-FieldMask": "routes.duration,routes.distanceMeters,routes.polyline.encodedPolyline",
        }
        body = {
            "origin": {"location": {"latLng": {"latitude": origin_lat, "longitude": origin_lng}}},
            "destination": {"location": {"latLng": {"latitude": dest_lat, "longitude": dest_lng}}},
            "travelMode": "TWO_WHEELER",
            "routingPreference": "TRAFFIC_AWARE",
        }
        try:
            with httpx.Client(timeout=6.0) as client:
                resp = client.post(url, headers=headers, json=body)
                if resp.status_code == 200:
                    data = resp.json()
                    routes = data.get("routes") or []
                    if routes:
                        r0 = routes[0]
                        dist_m = int(r0.get("distanceMeters", 0))
                        dur_str = str(r0.get("duration", "0s")).rstrip("s")
                        dur_sec = int(float(dur_str)) if dur_str else 0
                        return {
                            "mode": "google_routes_api",
                            "distance_km": round(dist_m / 1000.0, 2),
                            "duration_minutes": max(1, round(dur_sec / 60.0)),
                            "encoded_polyline": r0.get("polyline", {}).get("encodedPolyline"),
                        }
        except Exception:
            pass

    # Development fallback: honest straight-line / urban factor calculation
    straight_km = haversine_km(origin_lat, origin_lng, dest_lat, dest_lng)
    road_km = round(max(0.3, straight_km * 1.25), 2)
    eta_min = max(4, round((road_km / 22.0) * 60))
    return {
        "mode": "development_fallback",
        "distance_km": road_km,
        "duration_minutes": eta_min,
        "encoded_polyline": None,
    }


def get_maps_public_config() -> Dict[str, Any]:
    settings = get_settings()
    browser_key = (settings.VITE_GOOGLE_MAPS_API_KEY or settings.GOOGLE_MAPS_API_KEY or "").strip()
    return {
        "google_maps_enabled": bool(browser_key),
        "google_routes_enabled": settings.is_maps_configured,
        "browser_api_key": browser_key if browser_key else None,
        "mode": "google_maps_live" if browser_key else "development_fallback",
    }
