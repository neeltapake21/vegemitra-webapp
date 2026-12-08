import React, { useEffect, useRef, useState } from 'react';
import { Clock, MapPin, Navigation, Radio } from 'lucide-react';

interface TrackingPayload {
  tracking_active: boolean;
  maps_config: {
    google_maps_enabled: boolean;
    google_routes_enabled: boolean;
    browser_api_key: string | null;
    mode: string;
  };
  pickup_origin: {
    lat: number;
    lng: number;
    locality: string;
    store_name: string;
  };
  destination: {
    lat: number;
    lng: number;
    locality: string;
  };
  driver_location: {
    lat: number;
    lng: number;
    accuracy_m?: number | null;
    is_simulated: boolean;
    recorded_at: string;
  } | null;
  gps_permission_status?: string;
  route: {
    distance_km: number;
    duration_minutes: number;
    encoded_polyline?: string | null;
    mode: string;
  };
}

interface LiveTrackingMapProps {
  tracking: TrackingPayload;
  liveGpsOverride?: { lat: number; lng: number; is_simulated: boolean; recorded_at: string } | null;
}

declare global {
  interface Window {
    google?: any;
  }
}

export const LiveTrackingMap: React.FC<LiveTrackingMapProps> = ({ tracking, liveGpsOverride }) => {
  const mapRef = useRef<HTMLDivElement | null>(null);
  const [mapsReady, setMapsReady] = useState(false);

  const driverLoc = liveGpsOverride || tracking.driver_location;
  const { pickup_origin: origin, destination: dest, route, maps_config } = tracking;

  useEffect(() => {
    if (!maps_config?.google_maps_enabled || !maps_config?.browser_api_key) return;
    if (window.google?.maps) {
      setMapsReady(true);
      return;
    }
    const existingScript = document.getElementById('google-maps-js-sdk');
    if (existingScript) {
      existingScript.addEventListener('load', () => setMapsReady(true));
      return;
    }
    const script = document.createElement('script');
    script.id = 'google-maps-js-sdk';
    script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(maps_config.browser_api_key)}`;
    script.async = true;
    script.defer = true;
    script.onload = () => setMapsReady(true);
    document.head.appendChild(script);
  }, [maps_config]);

  useEffect(() => {
    if (!mapsReady || !mapRef.current || !window.google?.maps) return;
    const g = window.google.maps;
    const center = driverLoc
      ? { lat: driverLoc.lat, lng: driverLoc.lng }
      : { lat: (origin.lat + dest.lat) / 2, lng: (origin.lng + dest.lng) / 2 };
    const map = new g.Map(mapRef.current, {
      center,
      zoom: 13,
      mapTypeControl: false,
      streetViewControl: false,
    });

    new g.Marker({ position: { lat: origin.lat, lng: origin.lng }, map, label: 'A', title: origin.store_name });
    new g.Marker({ position: { lat: dest.lat, lng: dest.lng }, map, label: 'B', title: dest.locality });
    if (driverLoc) {
      new g.Marker({
        position: { lat: driverLoc.lat, lng: driverLoc.lng },
        map,
        label: 'C',
        title: 'Delivery Partner Live GPS',
      });
    }

    const path = [
      { lat: origin.lat, lng: origin.lng },
      ...(driverLoc ? [{ lat: driverLoc.lat, lng: driverLoc.lng }] : []),
      { lat: dest.lat, lng: dest.lng },
    ];
    new g.Polyline({
      path,
      geodesic: true,
      strokeColor: '#133224',
      strokeOpacity: 0.9,
      strokeWeight: 4,
      map,
    });
  }, [mapsReady, origin, dest, driverLoc]);

  // Normalize A, B, C coordinates onto an honest 320x160 coordinate grid for dev fallback
  const lats = [origin.lat, dest.lat, ...(driverLoc ? [driverLoc.lat] : [])];
  const lngs = [origin.lng, dest.lng, ...(driverLoc ? [driverLoc.lng] : [])];
  const minLat = Math.min(...lats) - 0.005;
  const maxLat = Math.max(...lats) + 0.005;
  const minLng = Math.min(...lngs) - 0.005;
  const maxLng = Math.max(...lngs) + 0.005;

  const toPt = (lat: number, lng: number) => {
    const x = 36 + ((lng - minLng) / Math.max(0.0001, maxLng - minLng)) * 248;
    const y = 132 - ((lat - minLat) / Math.max(0.0001, maxLat - minLat)) * 104;
    return { x: Math.round(x), y: Math.round(y) };
  };
  const ptA = toPt(origin.lat, origin.lng);
  const ptB = toPt(dest.lat, dest.lng);
  const ptC = driverLoc ? toPt(driverLoc.lat, driverLoc.lng) : null;

  return (
    <div className="rounded-2xl border border-[#133224]/15 bg-[#FAF6EA] p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-extrabold text-[#133224]">
          <Navigation className="w-4 h-4 text-emerald-700" />
          Live Delivery Map &amp; Route (A → B)
        </div>
        <div className="flex flex-wrap items-center gap-2 text-[11px] font-bold">
          <span className="px-2.5 py-0.5 rounded-full bg-white border border-emerald-200 text-[#133224] inline-flex items-center gap-1">
            <Clock className="w-3 h-3 text-emerald-700" />
            ETA ~{route.duration_minutes} min ({route.distance_km} km)
          </span>
          <span
            className={`px-2.5 py-0.5 rounded-full inline-flex items-center gap-1 ${
              tracking.tracking_active
                ? 'bg-[#9AE633]/40 text-[#133224]'
                : 'bg-stone-200 text-stone-700'
            }`}
          >
            <Radio className="w-3 h-3" />
            {tracking.tracking_active ? 'GPS Tracking Active' : 'Tracking Inactive'}
          </span>
        </div>
      </div>

      {maps_config?.google_maps_enabled ? (
        <div ref={mapRef} className="w-full h-56 rounded-2xl border border-emerald-900/15 bg-white" />
      ) : (
        <div className="bg-white rounded-2xl border border-emerald-900/10 p-3 space-y-2">
          <div className="flex items-center justify-between text-[10px] font-bold text-amber-800 bg-amber-50 border border-amber-200 rounded-xl px-2.5 py-1">
            <span>DEVELOPMENT MAP FALLBACK (Set VITE_GOOGLE_MAPS_API_KEY for Google Maps JS)</span>
            <span>Routes: {route.mode}</span>
          </div>
          <svg viewBox="0 0 320 160" className="w-full h-44 rounded-xl bg-emerald-50/50 border border-emerald-900/10">
            <line
              x1={ptA.x}
              y1={ptA.y}
              x2={ptB.x}
              y2={ptB.y}
              stroke="#133224"
              strokeWidth="2.5"
              strokeDasharray="6 4"
            />
            {ptC && (
              <line x1={ptC.x} y1={ptC.y} x2={ptB.x} y2={ptB.y} stroke="#16a34a" strokeWidth="2.5" />
            )}
            {/* Point A: Prep Hub */}
            <circle cx={ptA.x} cy={ptA.y} r="9" fill="#133224" />
            <text x={ptA.x} y={ptA.y + 3.5} textAnchor="middle" fill="#9AE633" fontSize="9" fontWeight="800">
              A
            </text>
            {/* Point B: Customer */}
            <circle cx={ptB.x} cy={ptB.y} r="9" fill="#ea580c" />
            <text x={ptB.x} y={ptB.y + 3.5} textAnchor="middle" fill="#ffffff" fontSize="9" fontWeight="800">
              B
            </text>
            {/* Point C: Live Rider GPS (only if genuine or dev ping recorded) */}
            {ptC && (
              <g>
                <circle cx={ptC.x} cy={ptC.y} r="13" fill="#9AE633" opacity="0.4" />
                <circle cx={ptC.x} cy={ptC.y} r="8" fill="#15803d" stroke="#ffffff" strokeWidth="2" />
                <text x={ptC.x} y={ptC.y + 3} textAnchor="middle" fill="#ffffff" fontSize="8.5" fontWeight="800">
                  C
                </text>
              </g>
            )}
          </svg>
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-[11px]">
        <div className="p-2 rounded-xl bg-white border border-emerald-900/10">
          <div className="font-bold text-[#133224]">A • Seller Pickup</div>
          <div className="text-emerald-800/75 truncate">{origin.store_name} ({origin.locality})</div>
        </div>
        <div className="p-2 rounded-xl bg-white border border-emerald-900/10">
          <div className="font-bold text-orange-700">B • Customer Drop</div>
          <div className="text-emerald-800/75 truncate">{dest.locality}</div>
        </div>
        <div className="p-2 rounded-xl bg-white border border-emerald-900/10">
          <div className="font-bold text-emerald-700 flex items-center gap-1">
            <MapPin className="w-3 h-3" /> C • Rider GPS
          </div>
          {driverLoc ? (
            <div className="text-emerald-900/80 tabular-nums">
              {driverLoc.lat.toFixed(4)}, {driverLoc.lng.toFixed(4)}{' '}
              {driverLoc.is_simulated ? '(Dev Ping)' : '(Live Device)'}
            </div>
          ) : (
            <div className="text-amber-800">
              {tracking.gps_permission_status === 'denied'
                ? 'GPS permission denied by rider device'
                : 'Awaiting rider GPS location update'}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
