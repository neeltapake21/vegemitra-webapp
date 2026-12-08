import React, { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  Camera,
  CheckCircle2,
  Clock,
  HeartHandshake,
  IndianRupee,
  Power,
  ShieldCheck,
  Star,
  XCircle,
} from 'lucide-react';
import { apiRequest, UserSummary } from '../lib/api';
import { useAuth } from '../context/AuthContext';

interface PrepPartnerDashboardProps {
  onOpenAuth: (mode?: 'login' | 'register') => void;
}

export const PrepPartnerDashboard: React.FC<PrepPartnerDashboardProps> = ({ onOpenAuth }) => {
  const { user, systemStatus, loginWithToken } = useAuth();
  const navigate = useNavigate();
  const [data, setData] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState<'tasks' | 'earnings' | 'history'>('tasks');
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const [qualityChecks, setQualityChecks] = useState<Record<number, Record<string, boolean>>>({});
  const [storageInputs, setStorageInputs] = useState<
    Record<number, { unit: string; temp: string; confirmed: boolean }>
  >({});
  const [orderFeedback, setOrderFeedback] = useState<
    Record<number, { type: 'ok' | 'err'; text: string }>
  >({});
  const [aiAssistNotes, setAiAssistNotes] = useState<Record<number, { note: string; disclaimer: string }>>({});
  const [issueForms, setIssueForms] = useState<
    Record<number, { open: boolean; itemId: string; note: string; submitting?: boolean }>
  >({});

  // Registration form state
  const [regForm, setRegForm] = useState({
    full_name: '',
    mobile: '',
    email: '',
    password: '',
    residential_address: '',
    locality: 'Kothrud, Pune',
    pincode: '411038',
    store_name: '',
    fssai_reg_no: '',
    identity_doc_ref: '',
    hygiene_training_completed: true,
    payout_method: 'UPI',
    payout_upi_or_bank: '',
    payout_account_holder: '',
    preferred_working_hours: '07:00 AM - 08:00 PM',
    can_handle_leafy: true,
  });

  const loadDashboard = useCallback(async () => {
    if (!user || user.role !== 'prep_partner') {
      setLoading(false);
      return;
    }
    try {
      const res = await apiRequest('/api/prep-partner/dashboard');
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
        '/api/auth/register/prep-partner',
        {
          method: 'POST',
          body: JSON.stringify(regForm),
        }
      );
      loginWithToken(res.access_token, res.user, res.partner_status);
      setMsg('Registration submitted! An Admin will verify your profile shortly.');
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleToggleOnline = async () => {
    if (!data) return;
    setErr('');
    try {
      await apiRequest(`/api/prep-partner/availability?is_online=${!data.profile.is_online}`, {
        method: 'POST',
      });
      await loadDashboard();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleAccept = async (assignmentId: number) => {
    setErr('');
    setMsg('');
    try {
      await apiRequest(`/api/prep-partner/assignments/${assignmentId}/accept`, { method: 'POST' });
      setMsg('Order accepted! Follow the washing & cutting checklist below.');
      await loadDashboard();
    } catch (e: any) {
      setErr(e.message);
      await loadDashboard();
    }
  };

  const handleReject = async (assignmentId: number) => {
    const reason = window.prompt('Reason for declining?', 'Currently busy');
    if (!reason) return;
    setErr('');
    try {
      await apiRequest(`/api/prep-partner/assignments/${assignmentId}/reject`, {
        method: 'POST',
        body: JSON.stringify({ reason }),
      });
      setMsg('Task declined and reassigned to another nearby partner.');
      await loadDashboard();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleToggleItem = async (orderId: number, itemId: number, checked: boolean) => {
    try {
      await apiRequest(`/api/prep-partner/orders/${orderId}/checklist`, {
        method: 'POST',
        body: JSON.stringify({ item_id: itemId, is_prepped_checked: checked }),
      });
      await loadDashboard();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const setFeedback = (orderId: number, type: 'ok' | 'err', text: string) => {
    setOrderFeedback((prev) => ({ ...prev, [orderId]: { type, text } }));
    if (type === 'ok') {
      setErr('');
      setMsg(text);
    } else {
      setMsg('');
      setErr(text);
    }
  };

  const handleSubstage = async (
    orderId: number,
    substage: string,
    hygieneConfirmed?: boolean
  ) => {
    setErr('');
    setMsg('');
    try {
      await apiRequest(`/api/prep-partner/orders/${orderId}/substage`, {
        method: 'POST',
        body: JSON.stringify({
          substage,
          hygiene_confirmed: hygieneConfirmed,
        }),
      });
      setFeedback(
        orderId,
        'ok',
        substage === 'ready_for_pickup'
          ? 'Order marked READY FOR PICKUP and 6-digit Handover OTP generated!'
          : `Updated order step: ${substage.replace(/_/g, ' ').toUpperCase()}`
      );
      await loadDashboard();
    } catch (e: any) {
      setFeedback(orderId, 'err', e.message || 'Could not update preparation step.');
    }
  };

  const handleReadyForPickupClick = async (order: any) => {
    const missing: string[] = [];
    if (!order.hygiene_confirmed) missing.push('confirm Hygiene & Sealed Packaging checkbox');
    if (!order.quality_inspection?.passed) missing.push('confirm 7-Point Quality Check');
    if (!order.storage_record?.is_refrigerated_confirmed || order.storage_record?.temperature_alert) {
      missing.push('log Cold Storage at 1°C–5°C');
    }
    if (missing.length > 0) {
      setFeedback(
        order.id,
        'err',
        `Complete before marking Ready for Pickup: ${missing.join(', ')}.`
      );
      return;
    }
    await handleSubstage(order.id, 'ready_for_pickup', true);
  };

  const handlePhotoUpload = async (orderId: number, file: File) => {
    setErr('');
    const form = new FormData();
    form.append('file', file);
    try {
      await apiRequest(`/api/prep-partner/orders/${orderId}/packaging-photo`, {
        method: 'POST',
        body: form,
      });
      setFeedback(orderId, 'ok', 'Packaging photo uploaded!');
      await loadDashboard();
    } catch (e: any) {
      setFeedback(orderId, 'err', e.message || 'Failed to upload packaging photo.');
    }
  };

  const handleAiQualityAssist = async (orderId: number) => {
    setErr('');
    try {
      const res = await apiRequest<{ advisory_note: string; disclaimer: string }>(
        `/api/prep-partner/orders/${orderId}/ai-quality-assist`,
        { method: 'POST' }
      );
      setAiAssistNotes((prev) => ({
        ...prev,
        [orderId]: { note: res.advisory_note, disclaimer: res.disclaimer },
      }));
    } catch (e: any) {
      setFeedback(orderId, 'err', e.message || 'Advisory AI check failed.');
    }
  };

  const toggleIssueForm = (orderId: number) => {
    setIssueForms((prev) => {
      const existing = prev[orderId];
      return {
        ...prev,
        [orderId]: {
          open: !existing?.open,
          itemId: existing?.itemId || '',
          note: existing?.note || '',
          submitting: false,
        },
      };
    });
  };

  const handleReportIssueSubmit = async (orderId: number) => {
    const form = issueForms[orderId];
    const trimmed = (form?.note || '').trim();
    if (!trimmed) {
      setFeedback(orderId, 'err', 'Please select a reason or describe the unavailable vegetable/issue.');
      return;
    }
    setIssueForms((prev) => ({
      ...prev,
      [orderId]: { ...(prev[orderId] || { open: true, itemId: '', note: trimmed }), submitting: true },
    }));
    try {
      await apiRequest(`/api/prep-partner/orders/${orderId}/report-issue`, {
        method: 'POST',
        body: JSON.stringify({
          item_id: form?.itemId ? Number(form.itemId) : null,
          issue_note: trimmed,
        }),
      });
      setIssueForms((prev) => ({
        ...prev,
        [orderId]: { open: false, itemId: '', note: '', submitting: false },
      }));
      setMsg('Issue reported to Customer & Ops Admin. Order moved to History.');
      setErr('');
      await loadDashboard();
    } catch (e: any) {
      setIssueForms((prev) => ({
        ...prev,
        [orderId]: { ...(prev[orderId] || { open: true, itemId: '', note: trimmed }), submitting: false },
      }));
      setFeedback(orderId, 'err', e.message || 'Failed to report issue.');
    }
  };

  const handleSwitchBackToRider = async () => {
    setErr('');
    try {
      const res = await apiRequest<{
        access_token: string;
        user: UserSummary;
        partner_status?: string | null;
      }>('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ identifier: '9820033001', password: 'VegMitra@123' }),
      });
      loginWithToken(res.access_token, res.user, res.partner_status);
      navigate('/delivery');
    } catch (e: any) {
      setErr(e.message || 'Could not switch to Rider account.');
    }
  };

  const handleRequestPayout = async () => {
    setErr('');
    setMsg('');
    try {
      const res = await apiRequest<{ message: string }>('/api/prep-partner/payouts/request', {
        method: 'POST',
      });
      setMsg(res.message);
      await loadDashboard();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const getQualityMap = (order: any): Record<string, boolean> => {
    if (qualityChecks[order.id]) return qualityChecks[order.id];
    const qi = order.quality_inspection;
    return {
      correct_vegetable: qi?.correct_vegetable ?? false,
      correct_quantity: qi?.correct_quantity ?? false,
      correct_cutting_preference: qi?.correct_cutting_preference ?? false,
      clean_preparation: qi?.clean_preparation ?? false,
      properly_sealed_packaging: qi?.properly_sealed_packaging ?? false,
      no_visible_contamination: qi?.no_visible_contamination ?? false,
      correct_order_label: qi?.correct_order_label ?? false,
    };
  };

  const handleQualitySubmit = async (order: any) => {
    setErr('');
    setMsg('');
    const checks = getQualityMap(order);
    try {
      await apiRequest(`/api/prep-partner/orders/${order.id}/quality-check`, {
        method: 'POST',
        body: JSON.stringify(checks),
      });
      setFeedback(order.id, 'ok', '7-point Quality Verification passed!');
      await loadDashboard();
    } catch (e: any) {
      setFeedback(order.id, 'err', e.message || 'Quality check could not be saved.');
    }
  };

  const handleStorageSubmit = async (order: any) => {
    setErr('');
    setMsg('');
    const s = storageInputs[order.id] || {
      unit: order.storage_record?.storage_unit_id || 'FRIDGE-HUB-01',
      temp: order.storage_record?.temperature_c != null ? String(order.storage_record.temperature_c) : '3.2',
      confirmed: true,
    };
    try {
      await apiRequest(`/api/prep-partner/orders/${order.id}/storage`, {
        method: 'POST',
        body: JSON.stringify({
          storage_unit_id: s.unit,
          temperature_c: s.temp === '' ? null : Number(s.temp),
          confirm_refrigerated: s.confirmed,
        }),
      });
      setFeedback(order.id, 'ok', `Package stored in ${s.unit} at ${s.temp}°C!`);
      await loadDashboard();
    } catch (e: any) {
      setFeedback(order.id, 'err', e.message || 'Cold storage record failed.');
    }
  };

  const handleRegenerateHandoverOtp = async (orderId: number) => {
    setErr('');
    setMsg('');
    try {
      await apiRequest(`/api/prep-partner/orders/${orderId}/handover-otp/regenerate`, { method: 'POST' });
      setMsg('New 6-digit Handover OTP generated!');
      await loadDashboard();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  // Registration & Login view for non-prep users
  if (!user || user.role !== 'prep_partner') {
    return (
      <div className="max-w-4xl mx-auto px-4 py-10 space-y-6">
        <div className="bg-[#133224] text-[#FAF6EA] rounded-3xl p-6 sm:p-8 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <span className="inline-flex items-center gap-1.5 text-xs font-bold text-[#9AE633]">
              <HeartHandshake className="w-4 h-4" /> VegMitra Seller App (Prep + Inventory)
            </span>
            <h1 className="text-2xl sm:text-3xl font-bold mt-1">Women as Business Owners — Clean Kitchen Hub</h1>
            <p className="text-xs sm:text-sm text-emerald-100/85 mt-1">
              Build your verified kitchen identity with FSSAI &amp; cold-chain SOPs, batch traceability, and transparent payouts.
            </p>
          </div>
          <button
            onClick={() => onOpenAuth('login')}
            className="px-5 py-3 rounded-full bg-[#9AE633] hover:bg-[#8cd629] text-[#133224] font-extrabold text-xs sm:text-sm shrink-0"
          >
            Already Registered? Sign In
          </button>
        </div>

        <form onSubmit={handleRegister} className="bg-white rounded-3xl p-6 sm:p-8 border border-[#133224]/10 space-y-4">
          <h2 className="text-xl font-bold text-[#133224]">New Women Seller Storefront Registration</h2>
          {err && <div className="p-3 rounded-xl bg-rose-50 text-rose-800 text-xs font-semibold">{err}</div>}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <input
              type="text"
              placeholder="Kitchen Storefront Name (e.g. Sunita's Clean Kitchen)"
              value={regForm.store_name}
              onChange={(e) => setRegForm({ ...regForm, store_name: e.target.value })}
              className="px-4 py-3 rounded-2xl border border-emerald-900/15 text-sm"
            />
            <input
              type="text"
              placeholder="FSSAI Reg. No. (optional / applied)"
              value={regForm.fssai_reg_no}
              onChange={(e) => setRegForm({ ...regForm, fssai_reg_no: e.target.value })}
              className="px-4 py-3 rounded-2xl border border-emerald-900/15 text-sm"
            />
            <input
              type="text"
              required
              placeholder="Full Name (e.g. Sunita Deshmukh)"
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
            placeholder="Residential Kitchen Address (used only for verified delivery pickup)"
            value={regForm.residential_address}
            onChange={(e) => setRegForm({ ...regForm, residential_address: e.target.value })}
            className="w-full px-4 py-3 rounded-2xl border border-emerald-900/15 text-sm"
          />
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
            <input
              type="text"
              required
              placeholder="Locality (e.g. Kothrud, Pune)"
              value={regForm.locality}
              onChange={(e) => setRegForm({ ...regForm, locality: e.target.value })}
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
            <input
              type="text"
              placeholder="Preferred Hours"
              value={regForm.preferred_working_hours}
              onChange={(e) => setRegForm({ ...regForm, preferred_working_hours: e.target.value })}
              className="px-4 py-3 rounded-2xl border border-emerald-900/15 text-sm"
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
            <select
              value={regForm.payout_method}
              onChange={(e) => setRegForm({ ...regForm, payout_method: e.target.value })}
              className="px-4 py-3 rounded-2xl border border-emerald-900/15 text-sm bg-white"
            >
              <option value="UPI">UPI Payout</option>
              <option value="BANK">Bank Account</option>
            </select>
            <input
              type="text"
              required
              placeholder="UPI ID or Bank Account No."
              value={regForm.payout_upi_or_bank}
              onChange={(e) => setRegForm({ ...regForm, payout_upi_or_bank: e.target.value })}
              className="px-4 py-3 rounded-2xl border border-emerald-900/15 text-sm"
            />
            <input
              type="text"
              required
              placeholder="Account Holder Name"
              value={regForm.payout_account_holder}
              onChange={(e) => setRegForm({ ...regForm, payout_account_holder: e.target.value })}
              className="px-4 py-3 rounded-2xl border border-emerald-900/15 text-sm"
            />
          </div>
          <label className="flex items-center gap-2 text-xs font-semibold text-emerald-950">
            <input
              type="checkbox"
              checked={regForm.hygiene_training_completed}
              onChange={(e) => setRegForm({ ...regForm, hygiene_training_completed: e.target.checked })}
              className="w-4 h-4 accent-emerald-700"
            />
            I agree to complete VegMitra FSSAI, RO-wash, cold-storage &amp; batch-label packaging guidelines.
          </label>
          <button
            type="submit"
            className="w-full sm:w-auto px-8 py-3.5 rounded-2xl bg-emerald-700 hover:bg-emerald-800 text-white font-bold text-sm"
          >
            Submit Partner Application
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

  const { profile, incoming_requests, active_orders, history_orders, earnings, reviews } = data;

  return (
    <div className="max-w-5xl mx-auto px-4 sm:px-6 py-6 space-y-6">
      {/* Header Welcome & Big Touch-Friendly Online Toggle */}
      <div className="bg-white rounded-3xl p-5 sm:p-6 border border-emerald-900/10 shadow-xs flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-extrabold text-[#133224]">
              {profile.store_name || `Namaste, ${profile.full_name}`}
            </h1>
            <span
              className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold uppercase ${
                profile.verification_status === 'approved'
                  ? 'bg-[#9AE633]/40 text-[#133224]'
                  : 'bg-amber-100 text-amber-900'
              }`}
            >
              {profile.verification_status}
            </span>
            {profile.cold_storage_verified && (
              <span className="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-sky-50 text-sky-900 border border-sky-200">
                Cold-Chain Ready
              </span>
            )}
          </div>
          <p className="text-xs text-emerald-800/80 mt-1">
            Owner: {profile.full_name} • {profile.locality} ({profile.pincode}) • FSSAI: {profile.fssai_reg_no || 'Verified SOP'} • ★ {profile.rating_avg} • {profile.total_completed} Packs Fulfilled
          </p>
        </div>

        <button
          onClick={handleToggleOnline}
          className={`px-6 py-3.5 rounded-2xl font-extrabold text-sm inline-flex items-center justify-center gap-2 shadow-sm transition-all min-w-[190px] ${
            profile.is_online
              ? 'bg-emerald-700 hover:bg-emerald-800 text-white'
              : 'bg-stone-200 hover:bg-stone-300 text-stone-800'
          }`}
        >
          <Power className="w-5 h-5" />
          {profile.is_online ? 'ONLINE (Accepting)' : 'OFFLINE (Tap to Start)'}
        </button>
      </div>

      {profile.verification_status !== 'approved' && (
        <div className="p-4 rounded-2xl bg-amber-50 border border-amber-300 text-amber-950 text-sm font-semibold flex items-center gap-2">
          <AlertTriangle className="w-5 h-5 text-amber-700 shrink-0" />
          Your account is awaiting Admin verification. Once approved, you can go Online and receive live orders.
        </div>
      )}

      {msg && <div className="p-3.5 rounded-2xl bg-emerald-50 border border-emerald-300 text-emerald-900 text-sm font-semibold">{msg}</div>}
      {err && <div className="p-3.5 rounded-2xl bg-rose-50 border border-rose-300 text-rose-800 text-sm font-semibold">{err}</div>}

      {/* Quick KPI Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="p-4 rounded-2xl bg-white border border-emerald-900/10">
          <div className="text-xs text-emerald-800/70 font-semibold">New Requests</div>
          <div className="text-2xl font-black text-amber-600 tabular-nums">{incoming_requests.length}</div>
        </div>
        <div className="p-4 rounded-2xl bg-white border border-emerald-900/10">
          <div className="text-xs text-emerald-800/70 font-semibold">Active Orders</div>
          <div className="text-2xl font-black text-emerald-800 tabular-nums">{active_orders.length}</div>
        </div>
        <div className="p-4 rounded-2xl bg-white border border-emerald-900/10">
          <div className="text-xs text-emerald-800/70 font-semibold">This Week</div>
          <div className="text-2xl font-black text-emerald-950 tabular-nums">₹{earnings.weekly}</div>
        </div>
        <div className="p-4 rounded-2xl bg-white border border-emerald-900/10">
          <div className="text-xs text-emerald-800/70 font-semibold">Total Released</div>
          <div className="text-2xl font-black text-emerald-700 tabular-nums">₹{earnings.total_released}</div>
        </div>
      </div>

      {/* Big Simple Tabs */}
      <div className="flex gap-2 bg-emerald-50 p-1.5 rounded-2xl">
        {[
          { id: 'tasks', label: `Tasks (${incoming_requests.length + active_orders.length})` },
          { id: 'earnings', label: 'Earnings & Payouts' },
          { id: 'history', label: `History & Reviews (${history_orders.length})` },
        ].map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id as any)}
            className={`flex-1 py-3 px-3 rounded-xl text-xs sm:text-sm font-bold transition-all ${
              tab === t.id ? 'bg-white text-emerald-950 shadow-xs' : 'text-emerald-900/70'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === 'tasks' && (
        <div className="space-y-6">
          {/* Incoming New Requests */}
          {incoming_requests.length > 0 && (
            <div className="space-y-3">
              <h2 className="text-base font-extrabold text-amber-900 flex items-center gap-2">
                <HeartHandshake className="w-5 h-5 text-amber-600" />
                New Preparation Requests (Tap Accept to Claim)
              </h2>
              {incoming_requests.map((req: any) => (
                <div
                  key={req.assignment_id}
                  className="bg-amber-50/70 border-2 border-amber-400 rounded-3xl p-5 space-y-4 shadow-sm"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="text-lg font-extrabold text-emerald-950">{req.order.order_code}</div>
                      <div className="text-xs font-semibold text-emerald-900/75">
                        {req.order.area_locality} ({req.distance_km} km away) • Est. {req.order.estimated_prep_minutes} mins
                      </div>
                    </div>
                    <div className="px-4 py-2 rounded-2xl bg-emerald-700 text-white text-sm font-extrabold tabular-nums">
                      Earn ₹{req.prep_earnings}
                    </div>
                  </div>

                  <div className="bg-white rounded-2xl p-3.5 border border-amber-200 space-y-2">
                    {req.order.items.map((item: any) => (
                      <div key={item.id} className="flex items-center justify-between text-sm">
                        <span className="font-bold text-emerald-950">{item.vegetable_name}</span>
                        <span className="px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-900 text-xs font-bold">
                          {item.quantity_label} × {item.packets} • {item.cut_preference}
                        </span>
                      </div>
                    ))}
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <button
                      onClick={() => handleAccept(req.assignment_id)}
                      className="py-4 rounded-2xl bg-emerald-700 hover:bg-emerald-800 text-white font-extrabold text-sm flex items-center justify-center gap-2 shadow-sm"
                    >
                      <CheckCircle2 className="w-5 h-5" /> ACCEPT TASK
                    </button>
                    <button
                      onClick={() => handleReject(req.assignment_id)}
                      className="py-4 rounded-2xl bg-white hover:bg-rose-50 text-rose-700 border border-rose-300 font-extrabold text-sm flex items-center justify-center gap-2"
                    >
                      <XCircle className="w-5 h-5" /> DECLINE
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Active Preparation Orders */}
          <div className="space-y-4">
            <h2 className="text-base font-extrabold text-emerald-950">Active Kitchen Preparation</h2>
            {active_orders.length === 0 ? (
              <div className="bg-white rounded-3xl p-8 text-center border border-emerald-900/10 text-sm text-emerald-900/70">
                No active orders right now. Keep your status <strong>Online</strong> to receive nearby preparation tasks.
              </div>
            ) : (
              active_orders.map((order: any) => (
                <div key={order.id} className="bg-white rounded-3xl p-5 sm:p-6 border border-emerald-900/10 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-emerald-900/10">
                    <div>
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="text-lg font-extrabold text-emerald-950">{order.order_code}</span>
                        <span className="px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-900 text-xs font-bold uppercase">
                          {(order.prep_substage || order.status).replace(/_/g, ' ')}
                        </span>
                        {order.prep_task?.prep_deadline_at && (
                          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-amber-50 border border-amber-300 text-amber-950 text-[11px] font-bold">
                            <Clock className="w-3 h-3" /> SLA Deadline:{' '}
                            {new Date(order.prep_task.prep_deadline_at).toLocaleTimeString([], {
                              hour: '2-digit',
                              minute: '2-digit',
                            })}
                          </span>
                        )}
                      </div>
                      <div className="text-xs text-emerald-800/75">
                        For {order.customer_first_name} in {order.area_locality} ({order.pincode})
                      </div>
                    </div>
                    {order.earning && (
                      <div className="text-right">
                        <div className="text-sm font-extrabold text-emerald-800 tabular-nums">
                          Task Earning: ₹{order.earning.amount}
                        </div>
                        <div className="text-[11px] text-emerald-800/65">
                          ({order.earning.status === 'released' ? 'Released' : 'Unlocks on delivery'})
                        </div>
                      </div>
                    )}
                  </div>

                  {/* Per-vegetable checklist */}
                  <div className="space-y-2">
                    <div className="text-xs font-bold uppercase tracking-wider text-emerald-900/70">
                      Vegetable Preparation Checklist (Tap each when washed & cut)
                    </div>
                    {order.items.map((item: any) => (
                      <label
                        key={item.id}
                        className={`flex items-center justify-between p-3.5 rounded-2xl border cursor-pointer transition-all ${
                          item.is_prepped_checked
                            ? 'bg-emerald-50 border-emerald-400'
                            : 'bg-[#FAFBF7] border-emerald-900/15'
                        }`}
                      >
                        <div className="flex items-center gap-3">
                          <input
                            type="checkbox"
                            checked={item.is_prepped_checked}
                            onChange={(e) => handleToggleItem(order.id, item.id, e.target.checked)}
                            className="w-5 h-5 accent-emerald-700"
                          />
                          <div>
                            <div className="text-sm font-bold text-emerald-950">{item.vegetable_name}</div>
                            <div className="text-xs text-emerald-800/80">
                              {item.quantity_label} × {item.packets} • <strong>{item.cut_preference}</strong>
                            </div>
                            {item.special_instructions && (
                              <div className="text-xs text-amber-800 font-medium">Note: {item.special_instructions}</div>
                            )}
                          </div>
                        </div>
                        <span className="text-xs font-bold text-emerald-700">
                          {item.is_prepped_checked ? 'Done ✓' : 'Pending'}
                        </span>
                      </label>
                    ))}
                  </div>

                  {/* Guided 8-Step Preparation, Quality, Packaging & Cold Storage Workflow */}
                  {!['ready_for_pickup', 'delivery_assigned', 'going_to_pickup', 'arrived_at_pickup', 'handover_otp_verified'].includes(order.status) && (
                    <div className="space-y-4 pt-2">
                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                        {[
                          { id: 'inspection', label: '1. Inspect Freshness' },
                          { id: 'washing', label: '2. Potable Wash' },
                          { id: 'cutting_sorting', label: '3. Cut & Weigh' },
                          { id: 'packaging_completed', label: '4. Seal & Label' },
                        ].map((btn) => {
                          const isActive = order.prep_substage === btn.id;
                          return (
                            <button
                              key={btn.id}
                              onClick={() =>
                                handleSubstage(
                                  order.id,
                                  btn.id,
                                  btn.id === 'packaging_completed' ? true : undefined
                                )
                              }
                              className={`py-2.5 px-3 rounded-2xl border font-bold text-xs transition-colors ${
                                isActive
                                  ? 'bg-[#133224] text-[#9AE633] border-[#133224]'
                                  : 'bg-emerald-50 hover:bg-emerald-100 border-emerald-300 text-emerald-950'
                              }`}
                            >
                              {isActive ? `✓ ${btn.label}` : btn.label}
                            </button>
                          );
                        })}
                      </div>

                      {/* Packaging & Hygiene + Photo */}
                      <div className="p-4 rounded-2xl bg-emerald-50/70 border border-emerald-200 space-y-3">
                        <label className="flex items-start gap-2.5 text-xs font-bold text-emerald-950 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={order.hygiene_confirmed}
                            onChange={(e) => handleSubstage(order.id, 'packaging_completed', e.target.checked)}
                            className="w-5 h-5 accent-emerald-700 mt-0.5"
                          />
                          <span>
                            I confirm food-grade sealed packaging, label accuracy, and potable water wash.
                          </span>
                        </label>

                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <label className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-white border border-emerald-300 text-xs font-bold text-emerald-900 cursor-pointer hover:bg-emerald-50">
                            <Camera className="w-4 h-4 text-emerald-700" />
                            Upload Packaging Photo
                            <input
                              type="file"
                              accept="image/*"
                              className="hidden"
                              onChange={(e) => {
                                const f = e.target.files?.[0];
                                if (f) handlePhotoUpload(order.id, f);
                              }}
                            />
                          </label>
                          {order.batch_code && (
                            <span className="px-3 py-1 rounded-full bg-white border border-emerald-300 text-[11px] font-bold text-[#133224]">
                              Label: {order.batch_code}
                            </span>
                          )}
                        </div>

                        {order.packaging_photo_url && (
                          <div className="space-y-2">
                            <div className="flex flex-wrap items-center gap-3">
                              <img
                                src={order.packaging_photo_url}
                                alt="Uploaded package"
                                className="h-24 rounded-xl border border-emerald-200 object-cover"
                              />
                              <button
                                type="button"
                                onClick={() => handleAiQualityAssist(order.id)}
                                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-white border border-emerald-300 text-xs font-bold text-emerald-900 hover:bg-emerald-50"
                              >
                                <ShieldCheck className="w-3.5 h-3.5 text-emerald-700" />
                                AI Visual Packaging Assist (Advisory)
                              </button>
                            </div>
                            {aiAssistNotes[order.id] && (
                              <div className="p-2.5 rounded-xl bg-white border border-emerald-200 text-[11px] text-emerald-950 space-y-0.5">
                                <div>{aiAssistNotes[order.id].note}</div>
                                <div className="text-[10px] text-amber-800 font-semibold">
                                  {aiAssistNotes[order.id].disclaimer}
                                </div>
                              </div>
                            )}
                          </div>
                        )}
                      </div>

                      {/* Step 6: Mandatory 7-Point Quality Verification */}
                      <div className="p-4 rounded-2xl bg-white border border-emerald-900/15 space-y-3">
                        <div className="flex items-center justify-between">
                          <div className="text-xs font-extrabold uppercase tracking-wider text-emerald-900">
                            5. Mandatory Quality Verification (7 Checks)
                          </div>
                          {order.quality_inspection?.passed ? (
                            <span className="px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-900 text-[11px] font-bold">
                              PASSED ✓
                            </span>
                          ) : (
                            <button
                              type="button"
                              onClick={() =>
                                setQualityChecks({
                                  ...qualityChecks,
                                  [order.id]: {
                                    correct_vegetable: true,
                                    correct_quantity: true,
                                    correct_cutting_preference: true,
                                    clean_preparation: true,
                                    properly_sealed_packaging: true,
                                    no_visible_contamination: true,
                                    correct_order_label: true,
                                  },
                                })
                              }
                              className="text-[11px] font-bold text-emerald-700 hover:underline"
                            >
                              Check All 7
                            </button>
                          )}
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 text-xs">
                          {[
                            ['correct_vegetable', 'Correct vegetable(s)'],
                            ['correct_quantity', 'Correct weighed quantity'],
                            ['correct_cutting_preference', 'Correct cutting style'],
                            ['clean_preparation', 'Clean potable-washed prep'],
                            ['properly_sealed_packaging', 'Properly sealed food-grade pack'],
                            ['no_visible_contamination', 'No visible contamination'],
                            ['correct_order_label', 'Correct order & batch label'],
                          ].map(([field, label]) => {
                            const checks = getQualityMap(order);
                            return (
                              <label key={field} className="flex items-center gap-2 cursor-pointer">
                                <input
                                  type="checkbox"
                                  checked={Boolean(checks[field])}
                                  onChange={(e) =>
                                    setQualityChecks({
                                      ...qualityChecks,
                                      [order.id]: { ...checks, [field]: e.target.checked },
                                    })
                                  }
                                  className="w-4 h-4 accent-emerald-700"
                                />
                                <span>{label}</span>
                              </label>
                            );
                          })}
                        </div>
                        <button
                          type="button"
                          onClick={() => handleQualitySubmit(order)}
                          className="px-4 py-2 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-bold"
                        >
                          {order.quality_inspection?.passed ? 'Quality Verified ✓' : 'Confirm 7-Point Quality Check'}
                        </button>
                      </div>

                      {/* Step 7: Refrigerated Storage Log */}
                      <div className="p-4 rounded-2xl bg-sky-50/70 border border-sky-200 space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="text-xs font-extrabold uppercase tracking-wider text-sky-950">
                            6. Refrigerated Cold Storage (1°C – 5°C Required)
                          </div>
                          {order.storage_record?.is_refrigerated_confirmed && !order.storage_record?.temperature_alert && (
                            <span className="px-2.5 py-0.5 rounded-full bg-sky-700 text-white text-[11px] font-bold">
                              STORED • {order.storage_record.storage_unit_id} @ {order.storage_record.temperature_c}°C
                            </span>
                          )}
                          {order.storage_record?.temperature_alert && (
                            <span className="px-2.5 py-0.5 rounded-full bg-rose-600 text-white text-[11px] font-bold">
                              TEMP ALERT: {order.storage_record.alert_reason}
                            </span>
                          )}
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
                          <input
                            type="text"
                            placeholder="Storage Unit ID (e.g. FRIDGE-01)"
                            value={
                              storageInputs[order.id]?.unit ??
                              order.storage_record?.storage_unit_id ??
                              'FRIDGE-HUB-01'
                            }
                            onChange={(e) =>
                              setStorageInputs({
                                ...storageInputs,
                                [order.id]: {
                                  unit: e.target.value,
                                  temp:
                                    storageInputs[order.id]?.temp ??
                                    (order.storage_record?.temperature_c != null
                                      ? String(order.storage_record.temperature_c)
                                      : '3.2'),
                                  confirmed: storageInputs[order.id]?.confirmed ?? true,
                                },
                              })
                            }
                            className="px-3 py-2 rounded-xl border border-sky-300 bg-white"
                          />
                          <input
                            type="number"
                            step="0.1"
                            placeholder="Temp °C (1.0 - 5.0)"
                            value={
                              storageInputs[order.id]?.temp ??
                              (order.storage_record?.temperature_c != null
                                ? String(order.storage_record.temperature_c)
                                : '3.2')
                            }
                            onChange={(e) =>
                              setStorageInputs({
                                ...storageInputs,
                                [order.id]: {
                                  unit:
                                    storageInputs[order.id]?.unit ??
                                    order.storage_record?.storage_unit_id ??
                                    'FRIDGE-HUB-01',
                                  temp: e.target.value,
                                  confirmed: storageInputs[order.id]?.confirmed ?? true,
                                },
                              })
                            }
                            className="px-3 py-2 rounded-xl border border-sky-300 bg-white"
                          />
                          <button
                            type="button"
                            onClick={() => handleStorageSubmit(order)}
                            className="px-4 py-2 rounded-xl bg-sky-700 hover:bg-sky-800 text-white font-bold"
                          >
                            Log Storage &amp; Mark STORED
                          </button>
                        </div>
                      </div>

                      {(() => {
                        const hygieneOk = Boolean(order.hygiene_confirmed);
                        const qcOk = Boolean(order.quality_inspection?.passed);
                        const storageOk = Boolean(
                          order.storage_record?.is_refrigerated_confirmed &&
                            !order.storage_record?.temperature_alert
                        );
                        const readyForPickupGate = hygieneOk && qcOk && storageOk;
                        const feedback = orderFeedback[order.id];
                        const issueForm = issueForms[order.id];

                        return (
                          <div className="pt-2 border-t border-emerald-900/10 space-y-3">
                            <div className="flex flex-wrap items-center gap-2 text-[11px] font-bold">
                              <span className="text-emerald-950/70 uppercase tracking-wider mr-1">
                                Step 7 Requirements:
                              </span>
                              <span
                                className={`px-2.5 py-1 rounded-full border ${
                                  hygieneOk
                                    ? 'bg-emerald-100 text-emerald-900 border-emerald-300'
                                    : 'bg-amber-50 text-amber-900 border-amber-300'
                                }`}
                              >
                                {hygieneOk ? '✓ Hygiene Sealed' : '○ Confirm Hygiene Seal'}
                              </span>
                              <span
                                className={`px-2.5 py-1 rounded-full border ${
                                  qcOk
                                    ? 'bg-emerald-100 text-emerald-900 border-emerald-300'
                                    : 'bg-amber-50 text-amber-900 border-amber-300'
                                }`}
                              >
                                {qcOk ? '✓ 7-Point QC Passed' : '○ Submit 7-Point QC'}
                              </span>
                              <span
                                className={`px-2.5 py-1 rounded-full border ${
                                  storageOk
                                    ? 'bg-sky-100 text-sky-900 border-sky-300'
                                    : 'bg-amber-50 text-amber-900 border-amber-300'
                                }`}
                              >
                                {storageOk ? '✓ Cold Storage (1°C–5°C)' : '○ Log Cold Storage'}
                              </span>
                            </div>

                            {feedback && (
                              <div
                                className={`px-3.5 py-2.5 rounded-xl text-xs font-semibold border ${
                                  feedback.type === 'err'
                                    ? 'bg-rose-50 border-rose-200 text-rose-800'
                                    : 'bg-emerald-50 border-emerald-200 text-emerald-900'
                                }`}
                              >
                                {feedback.text}
                              </div>
                            )}

                            {issueForm?.open && (
                              <div className="p-4 rounded-2xl bg-rose-50/80 border border-rose-200 space-y-3 text-xs">
                                <div className="flex items-center justify-between gap-2">
                                  <span className="font-extrabold uppercase tracking-wider text-rose-900">
                                    Report Unavailable Vegetable / Quality Issue
                                  </span>
                                  <button
                                    type="button"
                                    onClick={() => toggleIssueForm(order.id)}
                                    className="text-rose-700 hover:underline font-bold"
                                  >
                                    Cancel
                                  </button>
                                </div>

                                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                                  <div>
                                    <label className="block text-[11px] font-bold text-rose-900 mb-1">
                                      Affected Vegetable (optional)
                                    </label>
                                    <select
                                      value={issueForm.itemId}
                                      onChange={(e) =>
                                        setIssueForms((prev) => ({
                                          ...prev,
                                          [order.id]: { ...prev[order.id], itemId: e.target.value },
                                        }))
                                      }
                                      className="w-full px-3 py-2 rounded-xl border border-rose-300 bg-white text-emerald-950 font-semibold"
                                    >
                                      <option value="">General Order / Multiple Items</option>
                                      {order.items.map((item: any) => (
                                        <option key={item.id} value={String(item.id)}>
                                          {item.vegetable_name} ({item.quantity_label})
                                        </option>
                                      ))}
                                    </select>
                                  </div>

                                  <div>
                                    <label className="block text-[11px] font-bold text-rose-900 mb-1">
                                      Quick Reason
                                    </label>
                                    <div className="flex flex-wrap gap-1.5">
                                      {[
                                        'Out of stock',
                                        'Damaged / wilted produce',
                                        'Insufficient fresh quantity',
                                      ].map((preset) => (
                                        <button
                                          key={preset}
                                          type="button"
                                          onClick={() =>
                                            setIssueForms((prev) => ({
                                              ...prev,
                                              [order.id]: { ...prev[order.id], note: preset },
                                            }))
                                          }
                                          className="px-2.5 py-1 rounded-lg bg-white border border-rose-300 hover:bg-rose-100 text-[11px] font-semibold text-rose-900"
                                        >
                                          {preset}
                                        </button>
                                      ))}
                                    </div>
                                  </div>
                                </div>

                                <div>
                                  <label className="block text-[11px] font-bold text-rose-900 mb-1">
                                    Issue Details
                                  </label>
                                  <textarea
                                    rows={2}
                                    placeholder="Describe unavailable vegetable, shortage, or quality issue..."
                                    value={issueForm.note}
                                    onChange={(e) =>
                                      setIssueForms((prev) => ({
                                        ...prev,
                                        [order.id]: { ...prev[order.id], note: e.target.value },
                                      }))
                                    }
                                    className="w-full px-3 py-2 rounded-xl border border-rose-300 bg-white text-emerald-950"
                                  />
                                </div>

                                <div className="flex justify-end gap-2">
                                  <button
                                    type="button"
                                    disabled={issueForm.submitting}
                                    onClick={() => handleReportIssueSubmit(order.id)}
                                    className="px-4 py-2 rounded-xl bg-rose-700 hover:bg-rose-800 disabled:opacity-50 text-white font-bold"
                                  >
                                    {issueForm.submitting ? 'Submitting...' : 'Submit Issue Report'}
                                  </button>
                                </div>
                              </div>
                            )}

                            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                              <button
                                type="button"
                                onClick={() => toggleIssueForm(order.id)}
                                className="px-3.5 py-2.5 rounded-xl border border-rose-200 bg-rose-50 hover:bg-rose-100 text-xs font-bold text-rose-800 inline-flex items-center justify-center gap-1.5 w-full sm:w-auto shrink-0"
                              >
                                <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                                {issueForm?.open
                                  ? 'Close Issue Form'
                                  : 'Report Unavailable Vegetable / Issue'}
                              </button>

                              <button
                                type="button"
                                onClick={() => handleReadyForPickupClick(order)}
                                className={`px-5 py-3.5 rounded-2xl font-extrabold text-sm shadow-sm w-full sm:w-auto text-center transition-colors ${
                                  readyForPickupGate
                                    ? 'bg-[#133224] hover:bg-emerald-900 text-[#9AE633]'
                                    : 'bg-[#133224]/85 hover:bg-[#133224] text-[#9AE633]/90'
                                }`}
                              >
                                7. Mark Ready for Pickup &amp; Generate OTP →
                              </button>
                            </div>
                          </div>
                        );
                      })()}
                    </div>
                  )}

                  {['ready_for_pickup', 'delivery_assigned', 'going_to_pickup', 'arrived_at_pickup', 'handover_otp_verified'].includes(order.status) && (
                    <div className="p-4 rounded-2xl bg-sky-50 border border-sky-200 text-xs space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2 font-bold text-sky-950">
                        <div className="flex items-center gap-2">
                          <ShieldCheck className="w-4 h-4 text-sky-700 shrink-0" />
                          <span>
                            Stored &amp; Ready for Pickup {order.batch_code ? `(${order.batch_code})` : ''} •{' '}
                            {order.storage_record ? `${order.storage_record.storage_unit_id} @ ${order.storage_record.temperature_c}°C` : 'Cold Storage Verified'}
                          </span>
                        </div>
                        <div className="flex flex-wrap items-center gap-2">
                          {systemStatus?.demo_mode ? (
                            <button
                              type="button"
                              onClick={handleSwitchBackToRider}
                              className="px-3.5 py-1.5 rounded-full bg-sky-700 hover:bg-sky-800 text-white text-[11px] font-bold shrink-0"
                            >
                              Demo: Switch to Rider App (Rohan) →
                            </button>
                          ) : (
                            <Link
                              to="/delivery"
                              className="px-3.5 py-1.5 rounded-full bg-sky-700 hover:bg-sky-800 text-white text-[11px] font-bold shrink-0"
                            >
                              Go to Rider App →
                            </Link>
                          )}
                        </div>
                      </div>

                      {order.handover_otp && (
                        <div
                          className={`p-3.5 rounded-2xl border-2 flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${
                            order.handover_otp.is_expired ||
                            order.handover_otp.attempts >= order.handover_otp.max_attempts
                              ? 'bg-rose-50 border-rose-300'
                              : 'bg-amber-50 border-amber-300'
                          }`}
                        >
                          <div>
                            <div className="font-extrabold text-amber-950 text-sm flex flex-wrap items-center gap-2">
                              <span>6-Digit Handover OTP (Seller → Rider)</span>
                              {!order.handover_otp.is_verified && order.handover_otp.is_expired && (
                                <span className="px-2 py-0.5 rounded-full bg-rose-700 text-white text-[10px] font-extrabold uppercase">
                                  EXPIRED — TAP REGENERATE
                                </span>
                              )}
                              {!order.handover_otp.is_verified &&
                                order.handover_otp.attempts >= order.handover_otp.max_attempts && (
                                  <span className="px-2 py-0.5 rounded-full bg-rose-700 text-white text-[10px] font-extrabold uppercase">
                                    MAX ATTEMPTS — TAP REGENERATE
                                  </span>
                                )}
                            </div>
                            <p className="text-[11px] text-amber-900/80">
                              Share ONLY with the assigned delivery partner at pickup ({order.handover_otp.attempts}/{order.handover_otp.max_attempts} attempts).
                            </p>
                          </div>
                          <div className="flex items-center gap-2">
                            {order.handover_otp.is_verified ? (
                              <span className="px-4 py-2 rounded-xl bg-emerald-700 text-white font-bold">
                                HANDOVER VERIFIED ✓
                              </span>
                            ) : (
                              <>
                                <div className="px-4 py-2 rounded-xl bg-white border border-amber-300 text-xl font-black tracking-[0.2em] text-amber-950 tabular-nums">
                                  {order.handover_otp.code}
                                </div>
                                <button
                                  type="button"
                                  onClick={() => handleRegenerateHandoverOtp(order.id)}
                                  className={`px-3 py-2 rounded-xl text-[11px] font-bold border ${
                                    order.handover_otp.is_expired ||
                                    order.handover_otp.attempts >= order.handover_otp.max_attempts
                                      ? 'bg-rose-700 hover:bg-rose-800 text-white border-rose-700'
                                      : 'bg-white border-amber-300 text-amber-950 hover:bg-amber-100'
                                  }`}
                                >
                                  Regenerate
                                </button>
                              </>
                            )}
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {tab === 'earnings' && (
        <div className="bg-white rounded-3xl p-6 border border-emerald-900/10 space-y-5">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="p-4 rounded-2xl bg-emerald-50 border border-emerald-200">
              <div className="text-xs font-semibold text-emerald-800">Today</div>
              <div className="text-xl font-black text-emerald-950 tabular-nums">₹{earnings.daily}</div>
            </div>
            <div className="p-4 rounded-2xl bg-emerald-50 border border-emerald-200">
              <div className="text-xs font-semibold text-emerald-800">Weekly</div>
              <div className="text-xl font-black text-emerald-950 tabular-nums">₹{earnings.weekly}</div>
            </div>
            <div className="p-4 rounded-2xl bg-emerald-50 border border-emerald-200">
              <div className="text-xs font-semibold text-emerald-800">Monthly</div>
              <div className="text-xl font-black text-emerald-950 tabular-nums">₹{earnings.monthly}</div>
            </div>
            <div className="p-4 rounded-2xl bg-amber-50 border border-amber-200">
              <div className="text-xs font-semibold text-amber-900">Locked (In-Progress)</div>
              <div className="text-xl font-black text-amber-950 tabular-nums">₹{earnings.locked_in_progress}</div>
            </div>
          </div>

          <div className="p-5 rounded-2xl bg-[#FAFBF7] border border-emerald-900/10 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <div className="text-xs font-bold uppercase text-emerald-800/70">Withdrawable Balance</div>
              <div className="text-3xl font-black text-emerald-950 tabular-nums flex items-center gap-1">
                <IndianRupee className="w-6 h-6" />
                {earnings.withdrawable_balance}
              </div>
              <p className="text-xs text-emerald-800/70 mt-0.5">
                Payout destination: {profile.payout_method} ({profile.payout_destination_masked})
              </p>
            </div>
            <button
              onClick={handleRequestPayout}
              className="px-6 py-3.5 rounded-2xl bg-emerald-700 hover:bg-emerald-800 text-white font-bold text-sm"
            >
              Request Payout (Min ₹50)
            </button>
          </div>

          <div>
            <h3 className="text-sm font-bold text-emerald-950 mb-2">Payout History</h3>
            {earnings.payouts.length === 0 ? (
              <p className="text-xs text-emerald-800/70">No payout requests yet.</p>
            ) : (
              <div className="divide-y divide-emerald-900/10 border border-emerald-900/10 rounded-2xl px-4">
                {earnings.payouts.map((p: any) => (
                  <div key={p.id} className="py-3 flex items-center justify-between text-xs">
                    <div>
                      <span className="font-bold">{p.reference}</span> • {p.destination_masked}
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="font-bold tabular-nums">₹{p.amount}</span>
                      <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-900 font-bold uppercase">
                        {p.status}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {tab === 'history' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
            <h3 className="text-base font-bold text-emerald-950">Completed Preparation History</h3>
            {history_orders.length === 0 ? (
              <p className="text-xs text-emerald-800/70">No completed orders yet.</p>
            ) : (
              history_orders.map((o: any) => (
                <div key={o.id} className="p-3.5 rounded-2xl bg-[#FAFBF7] border border-emerald-900/10 flex items-center justify-between text-xs">
                  <div>
                    <div className="font-bold text-emerald-950">{o.order_code}</div>
                    <div className="text-emerald-800/70">{o.area_locality} • {o.items.length} item(s)</div>
                  </div>
                  <div className="text-right">
                    <div className="font-bold text-emerald-700 tabular-nums">₹{o.earning?.amount ?? 0}</div>
                    <div className="uppercase text-[10px] font-bold text-emerald-900/70">{o.status.replace(/_/g, ' ')}</div>
                  </div>
                </div>
              ))
            )}
          </div>

          <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
            <h3 className="text-base font-bold text-emerald-950">Customer Ratings & Feedback</h3>
            {reviews.length === 0 ? (
              <p className="text-xs text-emerald-800/70">No reviews yet.</p>
            ) : (
              reviews.map((r: any) => (
                <div key={r.id} className="p-3.5 rounded-2xl bg-emerald-50/60 border border-emerald-200 text-xs space-y-1">
                  <div className="flex items-center gap-1 text-amber-500 font-bold">
                    <Star className="w-3.5 h-3.5 fill-current" /> {r.rating} / 5
                  </div>
                  {r.comment && <p className="text-emerald-950">&ldquo;{r.comment}&rdquo;</p>}
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
};
