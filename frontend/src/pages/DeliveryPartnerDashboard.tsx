import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  KeyRound,
  Lock,
  MapPin,
  Navigation,
  PackageCheck,
  Phone,
  Power,
  RefreshCw,
  Truck,
  Wallet,
} from 'lucide-react';
import { apiRequest, UserSummary } from '../lib/api';
import { useAuth } from '../context/AuthContext';

interface DeliveryPartnerDashboardProps {
  onOpenAuth: (mode?: 'login' | 'register') => void;
}

export const DeliveryPartnerDashboard: React.FC<DeliveryPartnerDashboardProps> = ({ onOpenAuth }) => {
  const { user, systemStatus, loginWithToken } = useAuth();
  const navigate = useNavigate();
  const [data, setData] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [otpInputs, setOtpInputs] = useState<Record<number, string>>({});
  const [handoverOtpInputs, setHandoverOtpInputs] = useState<Record<number, string>>({});
  const [codChecked, setCodChecked] = useState<Record<number, boolean>>({});
  const [codAmounts, setCodAmounts] = useState<Record<number, string>>({});
  const [gpsStatusText, setGpsStatusText] = useState<string>('');
  const [deliveryFeedback, setDeliveryFeedback] = useState<
    Record<number, { type: 'ok' | 'err'; text: string }>
  >({});
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');

  const [regForm, setRegForm] = useState({
    full_name: '',
    mobile: '',
    email: '',
    password: '',
    residential_address: '',
    service_area: 'Kothrud, Pune',
    pincode: '411038',
    vehicle_type: 'Two-Wheeler',
    driving_licence_no: '',
  });

  const loadDashboard = useCallback(async () => {
    if (!user || user.role !== 'delivery_partner') {
      setLoading(false);
      return;
    }
    try {
      const res = await apiRequest('/api/delivery-partner/dashboard');
      setData(res);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setLoading(false);
    }
  }, [user]);

  useEffect(() => {
    loadDashboard();
    const interval = setInterval(loadDashboard, 6000);
    const handler = () => loadDashboard();
    window.addEventListener('vegmitra:realtime-update', handler);
    return () => {
      clearInterval(interval);
      window.removeEventListener('vegmitra:realtime-update', handler);
    };
  }, [loadDashboard]);

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr('');
    try {
      const res = await apiRequest<{ access_token: string; user: UserSummary; partner_status: string }>(
        '/api/auth/register/delivery-partner',
        {
          method: 'POST',
          body: JSON.stringify(regForm),
        }
      );
      loginWithToken(res.access_token, res.user, res.partner_status);
      setMsg('Delivery partner application submitted for Admin verification!');
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleToggleOnline = async () => {
    if (!data) return;
    setErr('');
    try {
      await apiRequest(`/api/delivery-partner/availability?is_online=${!data.profile.is_online}`, {
        method: 'POST',
      });
      await loadDashboard();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleClaim = async (orderId: number) => {
    setErr('');
    setMsg('');
    try {
      await apiRequest(`/api/delivery-partner/pickups/${orderId}/claim`, { method: 'POST' });
      setMsg('Delivery claimed! Proceed to the preparation partner location.');
      await loadDashboard();
    } catch (e: any) {
      setErr(e.message);
      await loadDashboard();
    }
  };

  const setDeliveryMsg = (orderId: number, type: 'ok' | 'err', text: string) => {
    setDeliveryFeedback((prev) => ({ ...prev, [orderId]: { type, text } }));
    if (type === 'ok') {
      setErr('');
      setMsg(text);
    } else {
      setMsg('');
      setErr(text);
    }
  };

  const handleStep = async (orderId: number, substage: string) => {
    setErr('');
    setMsg('');
    try {
      await apiRequest(`/api/delivery-partner/deliveries/${orderId}/step`, {
        method: 'POST',
        body: JSON.stringify({ substage }),
      });
      setDeliveryMsg(orderId, 'ok', `Updated status: ${substage.replace(/_/g, ' ').toUpperCase()}`);
      await loadDashboard();
    } catch (e: any) {
      setDeliveryMsg(orderId, 'err', e.message || 'Could not update delivery step.');
    }
  };

  const handleVerifyOtp = async (orderId: number, isCod: boolean, dueAmount: number) => {
    setErr('');
    setMsg('');
    const otp = (otpInputs[orderId] || '').trim();
    if (!otp) {
      setDeliveryMsg(orderId, 'err', 'Enter the 6-digit OTP shared by the customer.');
      return;
    }
    const amtStr = codAmounts[orderId];
    const amt = amtStr !== undefined && amtStr !== '' ? Number(amtStr) : dueAmount;
    try {
      await apiRequest(`/api/delivery-partner/deliveries/${orderId}/verify-otp`, {
        method: 'POST',
        body: JSON.stringify({
          otp,
          cod_cash_collected: isCod ? Boolean(codChecked[orderId]) : false,
          cod_amount_collected: isCod ? amt : null,
        }),
      });
      setDeliveryMsg(
        orderId,
        'ok',
        'Customer OTP verified! Order delivered, GPS tracking stopped, and earnings released.'
      );
      await loadDashboard();
    } catch (e: any) {
      setDeliveryMsg(orderId, 'err', e.message || 'Customer OTP verification failed.');
    }
  };

  const handleVerifyHandoverOtp = async (orderId: number) => {
    setErr('');
    setMsg('');
    const otp = (handoverOtpInputs[orderId] || '').trim();
    if (!otp) {
      setDeliveryMsg(orderId, 'err', 'Enter the 6-digit Handover OTP from the Preparation Partner.');
      return;
    }
    try {
      const res = await apiRequest<{ message: string }>(
        `/api/delivery-partner/deliveries/${orderId}/verify-handover-otp`,
        {
          method: 'POST',
          body: JSON.stringify({ otp }),
        }
      );
      setDeliveryMsg(orderId, 'ok', res.message);
      await loadDashboard();
    } catch (e: any) {
      setDeliveryMsg(orderId, 'err', e.message || 'Handover OTP verification failed.');
      await loadDashboard();
    }
  };

  const handleRequestOtpRefresh = async (orderId: number) => {
    setErr('');
    setMsg('');
    try {
      const res = await apiRequest<{ message: string }>(
        `/api/delivery-partner/deliveries/${orderId}/request-handover-otp-refresh`,
        { method: 'POST' }
      );
      setDeliveryMsg(orderId, 'ok', res.message);
    } catch (e: any) {
      setDeliveryMsg(orderId, 'err', e.message || 'Could not send OTP refresh request.');
    }
  };

  const handleRegenerateCustomerOtp = async (orderId: number) => {
    setErr('');
    setMsg('');
    try {
      const res = await apiRequest<{ message: string }>(
        `/api/orders/${orderId}/delivery-otp/regenerate`,
        { method: 'POST' }
      );
      setDeliveryMsg(orderId, 'ok', res.message);
      await loadDashboard();
    } catch (e: any) {
      setDeliveryMsg(orderId, 'err', e.message || 'Could not generate customer delivery OTP.');
    }
  };

  const handleCodException = async (orderId: number) => {
    const note = window.prompt('Describe COD cash issue (e.g. Customer paid partial or refused cash):', 'Customer requested UPI/partial');
    if (!note) return;
    const collectedStr = window.prompt('Enter actual cash collected (INR, 0 if none):', '0');
    const amt = Number(collectedStr || '0');
    setErr('');
    try {
      const res = await apiRequest<{ message: string }>(`/api/delivery-partner/deliveries/${orderId}/cod-exception`, {
        method: 'POST',
        body: JSON.stringify({
          amount_collected: amt,
          collection_status: amt > 0 ? 'partial' : 'unpaid_exception',
          exception_note: note,
        }),
      });
      setDeliveryMsg(orderId, 'ok', res.message);
      await loadDashboard();
    } catch (e: any) {
      setDeliveryMsg(orderId, 'err', e.message || 'Could not record COD exception.');
    }
  };

  const handleDemoSwitchForOtp = async (mobile: string | null | undefined, route: string, label: string) => {
    if (!mobile) {
      setErr(`Open ${route} in an Incognito window logged in as ${label} to copy the OTP.`);
      return;
    }
    setErr('');
    try {
      const res = await apiRequest<{
        access_token: string;
        user: UserSummary;
        partner_status?: string | null;
      }>('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ identifier: mobile, password: 'VegMitra@123' }),
      });
      loginWithToken(res.access_token, res.user, res.partner_status);
      navigate(route);
    } catch {
      setErr(
        `${label} (${mobile}) uses a custom password. Keep ${label} logged into ${route} in an Incognito/private window to read their OTP.`
      );
    }
  };

  const handleSendDevGpsPing = async (d: any) => {
    setErr('');
    const baseLat = d.pickup?.lat && d.customer_delivery?.lat ? (d.pickup.lat + d.customer_delivery.lat) / 2 : 18.5074;
    const baseLng = d.pickup?.lng && d.customer_delivery?.lng ? (d.pickup.lng + d.customer_delivery.lng) / 2 : 73.8077;
    try {
      await apiRequest(`/api/delivery-partner/deliveries/${d.order_id}/location`, {
        method: 'POST',
        body: JSON.stringify({
          lat: Number(baseLat.toFixed(6)),
          lng: Number(baseLng.toFixed(6)),
          is_simulated: true,
          gps_permission_status: 'granted',
        }),
      });
      setDeliveryMsg(d.order_id, 'ok', 'Sent labelled Dev Test GPS Ping to customer map.');
      await loadDashboard();
    } catch (e: any) {
      setDeliveryMsg(d.order_id, 'err', e.message || 'Could not send test GPS ping.');
    }
  };

  // Real browser geolocation watch ONLY while an active trip has completed handover pickup
  const activeGpsOrderId = data?.active_deliveries?.find((d: any) =>
    ['picked_up', 'out_for_delivery', 'arrived_at_customer'].includes(d.status)
  )?.order_id;

  useEffect(() => {
    if (!activeGpsOrderId || !('geolocation' in navigator)) return;
    let lastSent = 0;
    const watchId = navigator.geolocation.watchPosition(
      (pos) => {
        const nowMs = Date.now();
        if (nowMs - lastSent < 10000) return;
        lastSent = nowMs;
        setGpsStatusText(`Live device GPS active (±${Math.round(pos.coords.accuracy)}m)`);
        apiRequest(`/api/delivery-partner/deliveries/${activeGpsOrderId}/location`, {
          method: 'POST',
          body: JSON.stringify({
            lat: pos.coords.latitude,
            lng: pos.coords.longitude,
            accuracy_m: pos.coords.accuracy,
            speed_mps: pos.coords.speed,
            heading: pos.coords.heading,
            is_simulated: false,
            gps_permission_status: 'granted',
          }),
        }).catch(() => {});
      },
      (geoErr) => {
        const denied = geoErr.code === geoErr.PERMISSION_DENIED;
        setGpsStatusText(denied ? 'GPS permission denied by browser' : 'GPS location temporarily unavailable');
        apiRequest(`/api/delivery-partner/deliveries/${activeGpsOrderId}/location`, {
          method: 'POST',
          body: JSON.stringify({
            gps_permission_status: denied ? 'denied' : 'unavailable',
          }),
        }).catch(() => {});
      },
      { enableHighAccuracy: true, maximumAge: 10000, timeout: 15000 }
    );
    return () => {
      navigator.geolocation.clearWatch(watchId);
      setGpsStatusText('');
    };
  }, [activeGpsOrderId]);

  const handleRequestPayout = async () => {
    setErr('');
    setMsg('');
    try {
      const res = await apiRequest<{ message: string }>('/api/delivery-partner/payouts/request', {
        method: 'POST',
      });
      setMsg(res.message);
      await loadDashboard();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  if (!user || user.role !== 'delivery_partner') {
    return (
      <div className="max-w-4xl mx-auto px-4 py-10 space-y-6">
        <div className="bg-[#133224] text-[#FAF6EA] rounded-3xl p-6 sm:p-8 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <span className="inline-flex items-center gap-1.5 text-xs font-bold text-[#9AE633]">
              <Truck className="w-4 h-4" /> VegMitra Rider App (Pickup + Delivery)
            </span>
            <h1 className="text-2xl sm:text-3xl font-bold mt-1">Short Local Trips. Instant OTP Confirmation.</h1>
            <p className="text-xs sm:text-sm text-emerald-100/85 mt-1">
              Collect sealed batch-coded vegetable packs from local women kitchens and deliver within your zone.
            </p>
          </div>
          <button
            onClick={() => onOpenAuth('login')}
            className="px-5 py-3 rounded-full bg-[#9AE633] hover:bg-[#8cd629] text-[#133224] font-extrabold text-xs sm:text-sm shrink-0"
          >
            Rider Partner Login
          </button>
        </div>

        <form onSubmit={handleRegister} className="bg-white rounded-3xl p-6 sm:p-8 border border-emerald-900/10 space-y-4">
          <h2 className="text-xl font-bold text-emerald-950">Delivery Partner Registration</h2>
          {err && <div className="p-3 rounded-xl bg-rose-50 text-rose-800 text-xs font-semibold">{err}</div>}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <input
              type="text"
              required
              placeholder="Full Name"
              value={regForm.full_name}
              onChange={(e) => setRegForm({ ...regForm, full_name: e.target.value })}
              className="px-4 py-3 rounded-2xl border border-emerald-900/15 text-sm"
            />
            <input
              type="tel"
              required
              placeholder="Mobile Number"
              value={regForm.mobile}
              onChange={(e) => setRegForm({ ...regForm, mobile: e.target.value })}
              className="px-4 py-3 rounded-2xl border border-emerald-900/15 text-sm"
            />
            <input
              type="email"
              placeholder="Email (optional)"
              value={regForm.email}
              onChange={(e) => setRegForm({ ...regForm, email: e.target.value })}
              className="px-4 py-3 rounded-2xl border border-emerald-900/15 text-sm"
            />
            <input
              type="password"
              required
              minLength={6}
              placeholder="Create Password"
              value={regForm.password}
              onChange={(e) => setRegForm({ ...regForm, password: e.target.value })}
              className="px-4 py-3 rounded-2xl border border-emerald-900/15 text-sm"
            />
          </div>
          <textarea
            required
            rows={2}
            placeholder="Residential Address"
            value={regForm.residential_address}
            onChange={(e) => setRegForm({ ...regForm, residential_address: e.target.value })}
            className="w-full px-4 py-3 rounded-2xl border border-emerald-900/15 text-sm"
          />
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-3.5">
            <input
              type="text"
              required
              placeholder="Service Area (e.g. Kothrud, Pune)"
              value={regForm.service_area}
              onChange={(e) => setRegForm({ ...regForm, service_area: e.target.value })}
              className="px-4 py-3 rounded-2xl border border-emerald-900/15 text-sm"
            />
            <input
              type="text"
              required
              placeholder="PIN Code"
              value={regForm.pincode}
              onChange={(e) => setRegForm({ ...regForm, pincode: e.target.value })}
              className="px-4 py-3 rounded-2xl border border-emerald-900/15 text-sm"
            />
            <select
              value={regForm.vehicle_type}
              onChange={(e) => setRegForm({ ...regForm, vehicle_type: e.target.value })}
              className="px-4 py-3 rounded-2xl border border-emerald-900/15 text-sm bg-white"
            >
              <option>Two-Wheeler</option>
              <option>Electric Scooter</option>
              <option>Bicycle / EV Cycle</option>
            </select>
            <input
              type="text"
              placeholder="Driving Licence No."
              value={regForm.driving_licence_no}
              onChange={(e) => setRegForm({ ...regForm, driving_licence_no: e.target.value })}
              className="px-4 py-3 rounded-2xl border border-emerald-900/15 text-sm"
            />
          </div>
          <button
            type="submit"
            className="px-8 py-3.5 rounded-2xl bg-emerald-700 hover:bg-emerald-800 text-white font-bold text-sm"
          >
            Register Delivery Partner
          </button>
        </form>
      </div>
    );
  }

  if (loading || !data) {
    return (
      <div className="max-w-5xl mx-auto px-4 py-10">
        <div className="h-48 rounded-3xl bg-emerald-100/50 animate-pulse" />
      </div>
    );
  }

  const { profile, available_pickups, active_deliveries, delivery_history, earnings } = data;

  return (
    <div className="max-w-5xl mx-auto px-4 sm:px-6 py-6 space-y-6">
      {/* Header */}
      <div className="bg-white rounded-3xl p-5 sm:p-6 border border-emerald-900/10 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-extrabold text-emerald-950">{profile.full_name}</h1>
            <span
              className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold uppercase ${
                profile.verification_status === 'approved'
                  ? 'bg-emerald-100 text-emerald-800'
                  : 'bg-amber-100 text-amber-900'
              }`}
            >
              {profile.verification_status}
            </span>
          </div>
          <p className="text-xs text-emerald-800/75 mt-1">
            {profile.service_area} • {profile.vehicle_type} • ★ {profile.rating_avg} • {profile.total_deliveries} Deliveries
          </p>
        </div>

        <button
          onClick={handleToggleOnline}
          className={`px-6 py-3.5 rounded-2xl font-extrabold text-sm inline-flex items-center justify-center gap-2 min-w-[180px] ${
            profile.is_online ? 'bg-emerald-700 text-white' : 'bg-stone-200 text-stone-800'
          }`}
        >
          <Power className="w-5 h-5" />
          {profile.is_online ? 'ONLINE' : 'OFFLINE'}
        </button>
      </div>

      {profile.verification_status !== 'approved' && (
        <div className="p-4 rounded-2xl bg-amber-50 border border-amber-300 text-amber-950 text-sm font-semibold flex items-center gap-2">
          <AlertTriangle className="w-5 h-5 text-amber-700 shrink-0" />
          Account pending Admin verification. Once approved, you can go Online and claim pickups.
        </div>
      )}

      {msg && <div className="p-3.5 rounded-2xl bg-emerald-50 border border-emerald-300 text-emerald-900 text-sm font-semibold">{msg}</div>}
      {err && <div className="p-3.5 rounded-2xl bg-rose-50 border border-rose-300 text-rose-800 text-sm font-semibold">{err}</div>}

      {/* Earnings Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="p-4 rounded-2xl bg-white border border-emerald-900/10">
          <div className="text-xs text-emerald-800/70 font-semibold">Available Pickups</div>
          <div className="text-2xl font-black text-amber-600 tabular-nums">{available_pickups.length}</div>
        </div>
        <div className="p-4 rounded-2xl bg-white border border-emerald-900/10">
          <div className="text-xs text-emerald-800/70 font-semibold">Active Trip</div>
          <div className="text-2xl font-black text-emerald-800 tabular-nums">{active_deliveries.length}</div>
        </div>
        <div className="p-4 rounded-2xl bg-white border border-emerald-900/10">
          <div className="text-xs text-emerald-800/70 font-semibold">Released Earnings</div>
          <div className="text-2xl font-black text-emerald-950 tabular-nums">₹{earnings.total_released}</div>
        </div>
        <div className="p-4 rounded-2xl bg-white border border-emerald-900/10 flex flex-col justify-between">
          <div>
            <div className="text-xs text-emerald-800/70 font-semibold">Withdrawable</div>
            <div className="text-xl font-black text-emerald-700 tabular-nums">₹{earnings.withdrawable_balance}</div>
          </div>
          <button onClick={handleRequestPayout} className="text-[11px] font-bold text-emerald-700 hover:underline text-left mt-1">
            Request Payout →
          </button>
        </div>
      </div>

      {/* Available Pickups (Always prominent when pickups exist!) */}
      <div className="space-y-3">
        <h2 className="text-base font-extrabold text-emerald-950 flex items-center gap-2">
          <Navigation className="w-4 h-4 text-emerald-700" /> Ready for Pickup Near You ({available_pickups.length})
        </h2>
        {available_pickups.length === 0 ? (
          <div className="bg-white rounded-3xl p-6 text-center border border-emerald-900/10 text-sm text-emerald-900/70">
            No ready pickups right now. Stay <strong>Online</strong> to claim packed orders as soon as Women Sellers mark Ready for Pickup.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {available_pickups.map((p: any) => (
              <div key={p.order_id} className="bg-amber-50/70 rounded-3xl p-5 border-2 border-amber-400 space-y-3 shadow-xs">
                <div className="flex items-center justify-between">
                  <span className="text-base font-extrabold text-emerald-950">{p.order_code}</span>
                  <span className="px-3 py-1 rounded-full bg-emerald-700 text-white text-xs font-extrabold tabular-nums">
                    Earn ₹{p.estimated_earnings}
                  </span>
                </div>
                <div className="text-xs text-emerald-900/80 space-y-1">
                  <div>
                    <strong>Pickup:</strong> {p.pickup_locality} ({p.distance_to_pickup_km} km away)
                  </div>
                  <div>
                    <strong>Drop:</strong> {p.drop_locality} - {p.drop_pincode} ({p.trip_distance_km} km trip)
                  </div>
                  <div>
                    <strong>Packages:</strong> {p.packets_count} • <strong>Payment:</strong> {p.payment_method}
                  </div>
                </div>
                <button
                  onClick={() => handleClaim(p.order_id)}
                  className="w-full py-3.5 rounded-2xl bg-emerald-700 hover:bg-emerald-800 text-white font-extrabold text-sm shadow-sm"
                >
                  Accept &amp; Claim Pickup →
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Active Deliveries */}
      {active_deliveries.length > 0 && (
        <div className="space-y-4">
          <h2 className="text-base font-extrabold text-emerald-950">Active Delivery</h2>
          {active_deliveries.map((d: any) => (
            <div key={d.order_id} className="bg-white rounded-3xl p-5 sm:p-6 border-2 border-emerald-600 space-y-5 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-emerald-900/10">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-lg font-extrabold text-emerald-950">{d.order_code}</span>
                    <span className="px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-900 text-xs font-bold uppercase">
                      {(d.delivery_substage || d.status).replace(/_/g, ' ')}
                    </span>
                  </div>
                  <div className="text-xs text-emerald-800/75">
                    {d.packets_count} packet(s) • {d.distance_km} km • Earning: <strong className="text-emerald-800">₹{d.delivery_earnings}</strong>
                  </div>
                </div>

                {d.payment_method === 'COD' ? (
                  <div className="px-4 py-2 rounded-2xl bg-amber-100 border border-amber-300 text-amber-950 text-xs font-extrabold flex items-center gap-1.5">
                    <Wallet className="w-4 h-4" /> COLLECT CASH: ₹{d.collect_cash_amount}
                  </div>
                ) : (
                  <div className="px-4 py-2 rounded-2xl bg-emerald-100 text-emerald-900 text-xs font-extrabold">
                    PREPAID (DO NOT COLLECT CASH)
                  </div>
                )}
              </div>

              {/* Pickup & Drop Addresses */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="p-4 rounded-2xl bg-emerald-50/70 border border-emerald-200 space-y-1 text-xs">
                  <div className="font-bold text-emerald-800 flex items-center gap-1">
                    <PackageCheck className="w-4 h-4" /> PICKUP FROM WOMEN SELLER
                  </div>
                  <div className="font-bold text-sm text-emerald-950">{d.pickup.store_name || d.pickup.partner_name}</div>
                  <div>{d.pickup.address}</div>
                  <div className="text-emerald-800 font-semibold flex items-center gap-1 pt-1">
                    <Phone className="w-3.5 h-3.5" /> {d.pickup.partner_contact}
                  </div>
                </div>

                <div className="p-4 rounded-2xl bg-sky-50/70 border border-sky-200 space-y-1 text-xs">
                  <div className="font-bold text-sky-900 flex items-center gap-1">
                    <MapPin className="w-4 h-4" /> DELIVER TO CUSTOMER
                  </div>
                  <div className="font-bold text-sm text-emerald-950">{d.customer_delivery.customer_name}</div>
                  <div>
                    {d.customer_delivery.address}, {d.customer_delivery.area_locality} - {d.customer_delivery.pincode}
                  </div>
                  {d.customer_delivery.landmark && <div>Landmark: {d.customer_delivery.landmark}</div>}
                  {d.customer_delivery.instructions && (
                    <div className="italic text-sky-900">Note: {d.customer_delivery.instructions}</div>
                  )}
                  <div className="text-sky-900 font-semibold flex items-center gap-1 pt-1">
                    <Phone className="w-3.5 h-3.5" /> {d.customer_delivery.customer_mobile}
                  </div>
                </div>
              </div>

              {/* Navigation Links + Step Buttons */}
              <div className="flex flex-wrap gap-2">
                <a
                  href={`https://www.google.com/maps/dir/?api=1&destination=${d.pickup.lat},${d.pickup.lng}`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-100 hover:bg-emerald-200 text-emerald-950 text-xs font-bold"
                >
                  <Navigation className="w-3.5 h-3.5" /> Open Google Maps to Pickup (A)
                </a>
                {d.handover_otp_verified && (
                  <a
                    href={`https://www.google.com/maps/dir/?api=1&destination=${d.customer_delivery.lat},${d.customer_delivery.lng}`}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-sky-100 hover:bg-sky-200 text-sky-950 text-xs font-bold"
                  >
                    <Navigation className="w-3.5 h-3.5" /> Open Google Maps to Customer (B)
                  </a>
                )}
              </div>

              {deliveryFeedback[d.order_id] && (
                <div
                  className={`p-3.5 rounded-2xl border text-xs font-semibold ${
                    deliveryFeedback[d.order_id].type === 'err'
                      ? 'bg-rose-50 border-rose-300 text-rose-800'
                      : 'bg-emerald-50 border-emerald-300 text-emerald-900'
                  }`}
                >
                  {deliveryFeedback[d.order_id].text}
                </div>
              )}

              {/* Pickup Phase (Steps 1 & 2) */}
              <div className="space-y-2">
                <div className="text-[11px] font-extrabold uppercase tracking-wider text-emerald-900/70">
                  Phase 1: Pickup at Preparation Partner
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {[
                    { id: 'going_to_pickup', label: '1. Going to Pickup' },
                    { id: 'arrived_at_pickup', label: '2. Arrived at Pickup' },
                  ].map((st) => (
                    <button
                      key={st.id}
                      type="button"
                      onClick={() => handleStep(d.order_id, st.id)}
                      className={`py-2.5 px-3 rounded-xl text-xs font-bold border transition-colors ${
                        d.delivery_substage === st.id
                          ? 'bg-[#133224] text-[#9AE633] border-[#133224]'
                          : 'bg-[#FAF6EA] hover:bg-emerald-50 text-[#133224] border-emerald-900/15'
                      }`}
                    >
                      {d.delivery_substage === st.id ? `✓ ${st.label}` : st.label}
                    </button>
                  ))}
                </div>
              </div>

              {/* STEP 3: FIRST OTP (Seller -> Rider Handover OTP — Mandatory before Start Delivery!) */}
              {!d.handover_otp_verified ? (
                <div className="p-4 rounded-2xl bg-sky-50 border-2 border-sky-300 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 text-sm font-extrabold text-sky-950">
                      <KeyRound className="w-4 h-4 text-sky-700" />
                      Step 3: Handover OTP Verification (Seller → Rider)
                    </div>
                    {systemStatus?.demo_mode ? (
                      <button
                        type="button"
                        onClick={() =>
                          handleDemoSwitchForOtp(
                            d.pickup?.partner_contact,
                            '/prep',
                            d.pickup?.partner_name || 'Seller'
                          )
                        }
                        className="px-3 py-1 rounded-full bg-white border border-sky-300 text-[11px] font-bold text-sky-900 hover:bg-sky-100"
                      >
                        Local Demo: Read / Refresh OTP in Seller App ({d.pickup?.partner_name}) →
                      </button>
                    ) : (
                      <span className="text-[11px] font-semibold text-sky-900">
                        Required before Start Delivery unlocks
                      </span>
                    )}
                  </div>

                  {d.handover_otp_status && (d.handover_otp_status.is_expired || d.handover_otp_status.locked) && (
                    <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs text-rose-900">
                      <div>
                        <strong>
                          {d.handover_otp_status.locked
                            ? 'Handover OTP locked after max failed attempts.'
                            : 'Handover OTP has expired.'}
                        </strong>{' '}
                        Ask {d.pickup?.partner_name || 'the Seller'} to tap <strong>Regenerate</strong> on their dashboard.
                      </div>
                      <button
                        type="button"
                        onClick={() => handleRequestOtpRefresh(d.order_id)}
                        className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-700 hover:bg-rose-800 text-white font-bold shrink-0"
                      >
                        <RefreshCw className="w-3.5 h-3.5" /> Notify Seller to Refresh
                      </button>
                    </div>
                  )}

                  {d.status !== 'arrived_at_pickup' ? (
                    <p className="text-xs text-sky-900">
                      First tap <strong>2. Arrived at Pickup</strong> once you reach {d.pickup.store_name}, then enter the 6-digit Handover OTP shared by the seller.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {d.handover_otp_status && (
                        <div className="text-[11px] font-semibold text-sky-900/80">
                          Attempts used: {d.handover_otp_status.attempts}/{d.handover_otp_status.max_attempts}
                          {d.handover_otp_status.is_expired ? ' • Status: EXPIRED (regenerate required)' : ''}
                        </div>
                      )}
                      <div className="flex flex-col sm:flex-row gap-2.5">
                        <input
                          type="text"
                          maxLength={6}
                          placeholder="Enter 6-digit Seller Handover OTP"
                          value={handoverOtpInputs[d.order_id] || ''}
                          onChange={(e) => setHandoverOtpInputs({ ...handoverOtpInputs, [d.order_id]: e.target.value })}
                          className="flex-1 px-4 py-3 rounded-xl border border-sky-300 bg-white text-sm font-bold tracking-widest"
                        />
                        <button
                          type="button"
                          onClick={() => handleVerifyHandoverOtp(d.order_id)}
                          className="px-6 py-3 rounded-xl bg-sky-700 hover:bg-sky-800 text-white font-extrabold text-sm"
                        >
                          Verify Handover &amp; Collect Package
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              ) : (
                <div className="px-4 py-2.5 rounded-2xl bg-emerald-50 border border-emerald-200 text-xs font-bold text-emerald-900 flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 text-emerald-700 shrink-0" />
                  Step 3 Complete: Seller Handover OTP Verified &amp; Package Collected — proceed to Step 4 &amp; Step 5 below.
                </div>
              )}

              {/* Delivery Phase (Steps 4 & 5 — Unlocked strictly after Step 3 Handover OTP) */}
              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-extrabold uppercase tracking-wider text-emerald-900/70">
                  <span>Phase 2: Customer Delivery</span>
                  {!d.handover_otp_verified && (
                    <span className="inline-flex items-center gap-1 text-amber-800 normal-case font-semibold">
                      <Lock className="w-3 h-3" /> Unlocks after Step 3 Handover OTP verification
                    </span>
                  )}
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {[
                    { id: 'out_for_delivery', label: '4. Start Delivery' },
                    { id: 'arrived_at_customer', label: '5. Arrived at Customer' },
                  ].map((st) => {
                    const unlocked = Boolean(d.handover_otp_verified);
                    const isCurrent = d.delivery_substage === st.id;
                    return (
                      <button
                        key={st.id}
                        type="button"
                        onClick={() => {
                          if (!unlocked) {
                            setDeliveryMsg(
                              d.order_id,
                              'err',
                              'Step 3 required first: verify the seller 6-digit Handover OTP above before starting delivery.'
                            );
                            return;
                          }
                          handleStep(d.order_id, st.id);
                        }}
                        className={`py-2.5 px-3 rounded-xl text-xs font-bold border transition-colors inline-flex items-center justify-center gap-1.5 ${
                          isCurrent
                            ? 'bg-[#133224] text-[#9AE633] border-[#133224]'
                            : unlocked
                            ? 'bg-emerald-50 hover:bg-emerald-100 text-[#133224] border-emerald-400'
                            : 'bg-stone-100 text-stone-500 border-stone-200 cursor-not-allowed'
                        }`}
                      >
                        {!unlocked && <Lock className="w-3.5 h-3.5 shrink-0" />}
                        {isCurrent ? `✓ ${st.label}` : st.label}
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Live GPS Tracking Status Bar (Active only after Handover OTP verified) */}
              {d.handover_otp_verified && (
                <div className="p-3 rounded-2xl bg-emerald-50 border border-emerald-200 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div>
                    <span className="font-bold text-emerald-950">GPS Tracking: </span>
                    <span className="text-emerald-800">
                      {gpsStatusText || `Status: ${d.gps_permission_status}. Browser GPS pauses if tab runs in background.`}
                    </span>
                  </div>
                  {systemStatus?.demo_mode && (
                    <button
                      type="button"
                      onClick={() => handleSendDevGpsPing(d)}
                      className="px-3 py-1 rounded-full bg-white border border-emerald-300 text-[11px] font-bold text-emerald-900 hover:bg-emerald-100"
                    >
                      Send Dev Test GPS Ping
                    </button>
                  )}
                </div>
              )}

              {/* STEP 6: SECOND OTP: Delivery Partner -> Customer OTP (Unlocked at Arrived at Customer) */}
              {d.status === 'arrived_at_customer' && (
                <div className="p-4 rounded-2xl bg-amber-50 border-2 border-amber-300 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 text-sm font-extrabold text-amber-950">
                      <KeyRound className="w-4 h-4 text-amber-700" />
                      Step 6: Customer Delivery OTP Verification (6-Digit)
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={() => handleRegenerateCustomerOtp(d.order_id)}
                        className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-white border border-amber-300 text-[11px] font-bold text-amber-950 hover:bg-amber-100"
                      >
                        <RefreshCw className="w-3 h-3" />
                        {d.delivery_otp_status?.is_generated ? 'Resend / Regenerate Customer OTP' : 'Generate Customer OTP'}
                      </button>
                      {systemStatus?.demo_mode && (
                        <button
                          type="button"
                          onClick={() =>
                            handleDemoSwitchForOtp(
                              d.customer_delivery?.customer_mobile,
                              `/orders/${d.order_id}`,
                              d.customer_delivery?.customer_name || 'Customer'
                            )
                          }
                          className="px-3 py-1 rounded-full bg-amber-950 text-amber-50 text-[11px] font-bold hover:bg-amber-900"
                        >
                          Local Demo: Read OTP as {d.customer_delivery?.customer_name} →
                        </button>
                      )}
                    </div>
                  </div>

                  <div className="text-[11px] font-semibold text-amber-900/85">
                    Customer: <strong>{d.customer_delivery?.customer_name}</strong> ({d.customer_delivery?.customer_mobile}) •{' '}
                    {d.delivery_otp_status?.is_generated
                      ? `OTP Sent (${d.delivery_otp_status.sms_status}) • Attempts: ${d.delivery_otp_status.attempts}/${d.delivery_otp_status.max_attempts}${
                          d.delivery_otp_status.is_expired ? ' • EXPIRED (tap Resend above)' : ''
                        }`
                      : 'OTP not generated yet — tap Generate Customer OTP above.'}
                  </div>

                  {d.payment_method === 'COD' && (
                    <div className="p-3 rounded-xl bg-white border border-amber-200 space-y-2">
                      <label className="flex items-center gap-2 text-xs font-bold text-amber-950 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={Boolean(codChecked[d.order_id])}
                          onChange={(e) => setCodChecked({ ...codChecked, [d.order_id]: e.target.checked })}
                          className="w-4 h-4 accent-emerald-700"
                        />
                        I confirm I collected full COD cash (₹{d.collect_cash_amount}) from the customer.
                      </label>
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        <input
                          type="number"
                          placeholder={`Collected INR (${d.collect_cash_amount})`}
                          value={codAmounts[d.order_id] ?? String(d.collect_cash_amount)}
                          onChange={(e) => setCodAmounts({ ...codAmounts, [d.order_id]: e.target.value })}
                          className="w-44 px-3 py-1.5 rounded-lg border border-amber-300 text-xs font-bold"
                        />
                        <button
                          type="button"
                          onClick={() => handleCodException(d.order_id)}
                          className="px-3 py-1.5 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-[11px] font-bold hover:bg-rose-100"
                        >
                          Report Unpaid / Partial COD Exception
                        </button>
                      </div>
                    </div>
                  )}

                  <div className="flex flex-col sm:flex-row gap-2.5">
                    <input
                      type="text"
                      maxLength={6}
                      placeholder="Enter 6-digit customer OTP"
                      value={otpInputs[d.order_id] || ''}
                      onChange={(e) => setOtpInputs({ ...otpInputs, [d.order_id]: e.target.value })}
                      className="flex-1 px-4 py-3 rounded-xl border border-amber-300 bg-white text-sm font-bold tracking-widest"
                    />
                    <button
                      onClick={() => handleVerifyOtp(d.order_id, d.payment_method === 'COD', d.collect_cash_amount)}
                      className="px-6 py-3 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white font-extrabold text-sm flex items-center justify-center gap-2"
                    >
                      <CheckCircle2 className="w-4 h-4" /> Verify OTP &amp; Complete Delivery
                    </button>
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {/* History */}
      <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
        <h3 className="text-base font-bold text-emerald-950">Completed Delivery History</h3>
        {delivery_history.length === 0 ? (
          <p className="text-xs text-emerald-800/70">No completed deliveries yet.</p>
        ) : (
          <div className="divide-y divide-emerald-900/10">
            {delivery_history.map((h: any) => (
              <div key={h.order_id} className="py-2.5 flex items-center justify-between text-xs">
                <div>
                  <span className="font-bold text-emerald-950">{h.order_code}</span> • {h.customer_delivery.area_locality}
                </div>
                <span className="font-bold text-emerald-700 tabular-nums">₹{h.delivery_earnings}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
