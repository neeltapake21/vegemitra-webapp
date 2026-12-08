import React, { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  AlertCircle,
  Bell,
  Bot,
  CheckCircle2,
  Clock,
  KeyRound,
  Leaf,
  MessageSquarePlus,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Star,
  Truck,
  UserCheck,
  XCircle,
} from 'lucide-react';
import { apiRequest, UserSummary } from '../lib/api';
import { useAuth } from '../context/AuthContext';
import { useCart } from '../context/CartContext';
import { LiveTrackingMap } from '../components/LiveTrackingMap';

interface CustomerOrdersPageProps {
  onOpenAuth: (mode?: 'login' | 'register') => void;
}

export const CustomerOrdersPage: React.FC<CustomerOrdersPageProps> = ({ onOpenAuth }) => {
  const { orderId } = useParams();
  const navigate = useNavigate();
  const { user, systemStatus, loginWithToken } = useAuth();
  const { refreshCart } = useCart();
  const [orders, setOrders] = useState<any[]>([]);
  const [selectedOrder, setSelectedOrder] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [liveGpsByOrder, setLiveGpsByOrder] = useState<Record<number, any>>({});
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  // Retention Recommendations, Notification Preferences & AI Support Chat
  const [recommendations, setRecommendations] = useState<any[]>([]);
  const [notifPref, setNotifPref] = useState<any | null>(null);
  const [showNotifPrefs, setShowNotifPrefs] = useState(false);
  const [supportQuestion, setSupportQuestion] = useState('');
  const [supportCreateTicket, setSupportCreateTicket] = useState(false);
  const [supportRequestRefund, setSupportRequestRefund] = useState(false);
  const [supportReply, setSupportReply] = useState<string | null>(null);
  const [supportTickets, setSupportTickets] = useState<any[]>([]);

  // Review & Complaint state
  const [prepRating, setPrepRating] = useState(5);
  const [deliveryRating, setDeliveryRating] = useState(5);
  const [reviewComment, setReviewComment] = useState('');
  const [complaintSubject, setComplaintSubject] = useState('');
  const [complaintDesc, setComplaintDesc] = useState('');
  const [showComplaintForm, setShowComplaintForm] = useState(false);

  const loadOrders = useCallback(async () => {
    if (!user || user.role !== 'customer') {
      setLoading(false);
      return;
    }
    try {
      const data = await apiRequest<{ orders: any[] }>('/api/orders');
      setOrders(data.orders);
      if (orderId) {
        const match = data.orders.find((o) => String(o.id) === String(orderId));
        setSelectedOrder(match || data.orders[0] || null);
      } else if (data.orders.length > 0) {
        const preferred =
          data.orders.find(
            (o) =>
              Boolean(o.delivery_otp) ||
              ['arrived_at_customer', 'out_for_delivery', 'picked_up'].includes(o.status)
          ) || data.orders[0];
        setSelectedOrder((prev: any) =>
          prev ? data.orders.find((o) => o.id === prev.id) || preferred : preferred
        );
      }
      Promise.all([
        apiRequest<{ recommendations: any[] }>('/api/orders/recommendations/me').catch(() => ({ recommendations: [] })),
        apiRequest<{ preferences: any }>('/api/orders/preferences/notifications').catch(() => ({ preferences: null })),
        apiRequest<{ tickets: any[] }>('/api/support/tickets').catch(() => ({ tickets: [] })),
      ]).then(([recRes, prefRes, tktRes]) => {
        setRecommendations(recRes.recommendations || []);
        if (prefRes.preferences) setNotifPref(prefRes.preferences);
        setSupportTickets(tktRes.tickets || []);
      });
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }, [user, orderId]);

  useEffect(() => {
    loadOrders();
    const interval = setInterval(loadOrders, 6000);
    const handler = () => loadOrders();
    const gpsHandler = (e: any) => {
      const d = e?.detail;
      if (d?.order_id) {
        setLiveGpsByOrder((prev) => ({
          ...prev,
          [d.order_id]: { lat: d.lat, lng: d.lng, is_simulated: d.is_simulated, recorded_at: d.recorded_at },
        }));
      }
    };
    window.addEventListener('vegmitra:realtime-update', handler);
    window.addEventListener('vegmitra:location-update', gpsHandler);
    return () => {
      clearInterval(interval);
      window.removeEventListener('vegmitra:realtime-update', handler);
      window.removeEventListener('vegmitra:location-update', gpsHandler);
    };
  }, [loadOrders]);

  const handleReorder = async (id: number) => {
    setError('');
    setMessage('');
    try {
      const res = await apiRequest<{ message: string }>(`/api/orders/${id}/reorder`, { method: 'POST' });
      await refreshCart();
      setMessage(res.message);
      navigate('/cart');
    } catch (err: any) {
      setError(err.message || 'Could not reorder items.');
    }
  };

  const handleSaveNotifPref = async (patch: Record<string, any>) => {
    setError('');
    try {
      const res = await apiRequest<{ message: string; preferences: any }>('/api/orders/preferences/notifications', {
        method: 'PUT',
        body: JSON.stringify(patch),
      });
      setNotifPref(res.preferences);
      setMessage(res.message);
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleSupportChatSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!supportQuestion.trim()) return;
    setError('');
    try {
      const res = await apiRequest<{ reply: string; ticket?: any; approval_request_id?: number }>('/api/support/chat', {
        method: 'POST',
        body: JSON.stringify({
          order_id: selectedOrder?.id || null,
          message: supportQuestion.trim(),
          create_ticket: supportCreateTicket,
          request_refund: supportRequestRefund,
        }),
      });
      setSupportReply(res.reply);
      setSupportQuestion('');
      setSupportCreateTicket(false);
      setSupportRequestRefund(false);
      const tktRes = await apiRequest<{ tickets: any[] }>('/api/support/tickets').catch(() => ({ tickets: [] }));
      setSupportTickets(tktRes.tickets || []);
      if (res.approval_request_id) {
        setMessage(`Refund request queued for Ops Admin approval (#${res.approval_request_id}).`);
      }
    } catch (err: any) {
      setError(err.message || 'Support Assistant unavailable.');
    }
  };

  const handleDemoReturnToRider = async () => {
    setError('');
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
    } catch (err: any) {
      setError(err.message || 'Could not switch to Rider app.');
    }
  };

  const handleRegenerateDeliveryOtp = async (id: number) => {
    setError('');
    try {
      const res = await apiRequest<{ message: string }>(`/api/orders/${id}/delivery-otp/regenerate`, {
        method: 'POST',
      });
      setMessage(res.message);
      await loadOrders();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleRetryUpi = async (id: number) => {
    setError('');
    try {
      await apiRequest(`/api/orders/${id}/payment/simulate-upi`, {
        method: 'POST',
        body: JSON.stringify({ upi_vpa_demo: 'riya@okaxis', simulate_success: true }),
      });
      setMessage('Simulated UPI payment completed & partner matching started!');
      await loadOrders();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleCancelOrder = async (id: number) => {
    const reason = window.prompt('Reason for cancelling this order?', 'Plans changed');
    if (!reason) return;
    setError('');
    try {
      await apiRequest(`/api/orders/${id}/cancel`, {
        method: 'POST',
        body: JSON.stringify({ reason }),
      });
      setMessage('Order cancelled.');
      await loadOrders();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleReviewSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedOrder) return;
    setError('');
    try {
      await apiRequest(`/api/orders/${selectedOrder.id}/review`, {
        method: 'POST',
        body: JSON.stringify({
          prep_rating: prepRating,
          delivery_rating: deliveryRating,
          comment: reviewComment,
        }),
      });
      setMessage('Thank you! Your ratings have been recorded.');
      setReviewComment('');
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleComplaintSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedOrder) return;
    setError('');
    try {
      await apiRequest('/api/orders/complaints', {
        method: 'POST',
        body: JSON.stringify({
          order_id: selectedOrder.id,
          subject: complaintSubject,
          description: complaintDesc,
        }),
      });
      setMessage('Support ticket submitted. Ops Admin will review shortly.');
      setComplaintSubject('');
      setComplaintDesc('');
      setShowComplaintForm(false);
    } catch (err: any) {
      setError(err.message);
    }
  };

  if (!user || user.role !== 'customer') {
    return (
      <div className="max-w-3xl mx-auto px-4 py-14 text-center">
        <div className="bg-white rounded-3xl p-10 border border-emerald-900/10">
          <h1 className="text-2xl font-bold text-[#133224] mb-2">Track Your VegMitra Orders</h1>
          <p className="text-sm text-emerald-900/75 mb-5">
            Sign in with your customer account to view live preparation progress, delivery OTP, and order history.
          </p>
          <button
            onClick={() => onOpenAuth('login')}
            className="px-6 py-3 rounded-full bg-emerald-700 text-white text-sm font-bold"
          >
            Customer Login
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-3xl font-bold text-emerald-950">Live Order Tracking</h1>
          <p className="text-xs text-emerald-900/70">Real-time backend updates as your order moves from kitchen prep to doorstep</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowNotifPrefs((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-white border border-emerald-900/15 text-xs font-semibold hover:bg-emerald-50"
          >
            <Bell className="w-3.5 h-3.5" /> Preferences
          </button>
          <button
            onClick={loadOrders}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-white border border-emerald-900/15 text-xs font-semibold hover:bg-emerald-50"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Refresh
          </button>
        </div>
      </div>

      {showNotifPrefs && notifPref && (
        <div className="mb-5 p-4 rounded-2xl bg-white border border-emerald-900/15 text-xs space-y-2.5">
          <div className="font-extrabold text-emerald-950">Notification &amp; Retention Consent Preferences</div>
          <div className="flex flex-wrap gap-4">
            {[
              ['allow_order_updates', 'Order & Delivery Alerts'],
              ['allow_reorder_reminders', 'Weekly Reorder Reminders'],
              ['allow_retention_offers', 'Personalized Win-Back Coupons'],
              ['allow_sms_marketing', 'Promotional SMS Opt-In'],
            ].map(([field, label]) => (
              <label key={field} className="inline-flex items-center gap-1.5 cursor-pointer font-semibold">
                <input
                  type="checkbox"
                  checked={Boolean(notifPref[field])}
                  onChange={(e) => handleSaveNotifPref({ [field]: e.target.checked })}
                  className="accent-emerald-700"
                />
                {label}
              </label>
            ))}
          </div>
        </div>
      )}

      {message && (
        <div className="mb-4 p-3 rounded-2xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs font-semibold">
          {message}
        </div>
      )}
      {error && (
        <div className="mb-4 p-3 rounded-2xl bg-rose-50 border border-rose-200 text-rose-800 text-xs font-semibold">
          {error}
        </div>
      )}

      {loading ? (
        <div className="h-64 rounded-3xl bg-emerald-100/40 animate-pulse" />
      ) : orders.length === 0 ? (
        <div className="bg-white rounded-3xl p-12 text-center border border-emerald-900/10">
          <p className="text-base font-bold text-emerald-950">No orders placed yet.</p>
          <Link to="/" className="mt-3 inline-block px-5 py-2.5 rounded-full bg-emerald-700 text-white text-xs font-bold">
            Order Fresh-Cut Vegetables
          </Link>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* Left: Order List */}
          <div className="lg:col-span-4 space-y-3">
            {orders.map((o) => (
              <button
                key={o.id}
                onClick={() => setSelectedOrder(o)}
                className={`w-full text-left p-4 rounded-2xl border transition-all ${
                  selectedOrder?.id === o.id
                    ? 'bg-emerald-50 border-emerald-600 shadow-xs'
                    : 'bg-white border-emerald-900/10 hover:border-emerald-400'
                }`}
              >
                <div className="flex items-center justify-between mb-1">
                  <span className="text-sm font-extrabold text-emerald-950">{o.order_code}</span>
                  <span className="text-xs font-bold text-emerald-800 tabular-nums">₹{o.total_amount}</span>
                </div>
                <div className="flex items-center justify-between text-xs gap-2">
                  <span className="px-2 py-0.5 rounded-full bg-white border border-emerald-200 text-emerald-900 font-semibold capitalize">
                    {o.status.replace(/_/g, ' ')}
                  </span>
                  {o.delivery_otp ? (
                    <span className="px-2 py-0.5 rounded-full bg-amber-100 border border-amber-300 text-amber-950 font-extrabold text-[10px]">
                      OTP READY
                    </span>
                  ) : (
                    <span className="text-emerald-800/65">{o.items.length} item(s)</span>
                  )}
                </div>
              </button>
            ))}
          </div>

          {/* Right: Live Tracking Detail */}
          {selectedOrder && (
            <div className="lg:col-span-8 space-y-5">
              <div className="bg-white rounded-3xl p-6 border border-emerald-900/10 space-y-5">
                <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b border-emerald-900/10">
                  <div>
                    <div className="flex items-center gap-2">
                      <h2 className="text-xl font-extrabold text-emerald-950">{selectedOrder.order_code}</h2>
                      <span className="px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-900 text-xs font-bold uppercase">
                        {selectedOrder.status.replace(/_/g, ' ')}
                      </span>
                    </div>
                    <p className="text-xs text-emerald-800/70 mt-1">
                      Payment: <span className="font-semibold">{selectedOrder.payment_method}</span> • Status:{' '}
                      <span className="font-semibold">{selectedOrder.payment_status.replace(/_/g, ' ')}</span>
                      {selectedOrder.payment?.is_simulated && ' (Simulated Demo Mode)'}
                    </p>
                  </div>

                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => handleReorder(selectedOrder.id)}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-emerald-50 hover:bg-emerald-100 border border-emerald-300 text-emerald-950 text-xs font-bold"
                    >
                      <RotateCcw className="w-3.5 h-3.5" /> Reorder Items
                    </button>
                    {selectedOrder.payment_method === 'UPI_DEMO' &&
                      (selectedOrder.status === 'payment_pending' || selectedOrder.status === 'payment_failed') && (
                        <button
                          onClick={() => handleRetryUpi(selectedOrder.id)}
                          className="px-3.5 py-2 rounded-full bg-emerald-700 text-white text-xs font-bold"
                        >
                          Complete Simulated UPI
                        </button>
                      )}
                    {['created', 'payment_pending', 'payment_failed', 'finding_prep_partner', 'failed_assignment', 'partner_assigned', 'partner_accepted'].includes(
                      selectedOrder.status
                    ) && (
                      <button
                        onClick={() => handleCancelOrder(selectedOrder.id)}
                        className="inline-flex items-center gap-1 px-3.5 py-2 rounded-full bg-rose-50 text-rose-700 border border-rose-200 text-xs font-bold"
                      >
                        <XCircle className="w-3.5 h-3.5" /> Cancel Order
                      </button>
                    )}
                  </div>
                </div>

                {/* Delivery OTP Card (Shown whenever generated OR when rider is on the way / at doorstep) */}
                {(selectedOrder.delivery_otp ||
                  ['arrived_at_customer', 'out_for_delivery'].includes(selectedOrder.status)) && (
                  <div
                    className={`p-4 rounded-2xl border-2 flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${
                      selectedOrder.delivery_otp_is_expired
                        ? 'bg-rose-50 border-rose-300'
                        : 'bg-amber-50 border-amber-300'
                    }`}
                  >
                    <div className="flex items-start gap-3">
                      <KeyRound className="w-6 h-6 text-amber-700 shrink-0 mt-0.5" />
                      <div>
                        <div className="text-sm font-extrabold text-amber-950 flex flex-wrap items-center gap-2">
                          <span>Your 6-Digit Delivery Confirmation OTP</span>
                          {selectedOrder.delivery_otp_is_expired && (
                            <span className="px-2 py-0.5 rounded-full bg-rose-700 text-white text-[10px] font-extrabold uppercase">
                              EXPIRED — TAP REGENERATE
                            </span>
                          )}
                        </div>
                        <p className="text-xs text-amber-900/80">
                          {selectedOrder.delivery_otp
                            ? `Share this OTP with your delivery partner ONLY when your fresh-cut order arrives (${
                                selectedOrder.delivery_otp_sms_status === 'sent' ? 'Sent via SMS' : 'In-App Demo Fallback'
                              }).`
                            : selectedOrder.status === 'arrived_at_customer'
                            ? 'Rider is at your doorstep! Tap Generate Delivery OTP if your code is not visible yet.'
                            : 'Rider is out for delivery. OTP generates automatically on arrival, or tap Generate OTP now.'}
                        </p>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {selectedOrder.delivery_otp ? (
                        <div className="px-5 py-2.5 rounded-2xl bg-white border border-amber-300 text-2xl font-black tracking-[0.2em] text-amber-950 tabular-nums text-center">
                          {selectedOrder.delivery_otp}
                        </div>
                      ) : null}
                      <button
                        type="button"
                        onClick={() => handleRegenerateDeliveryOtp(selectedOrder.id)}
                        className={`px-3.5 py-2 rounded-xl text-xs font-bold border ${
                          !selectedOrder.delivery_otp || selectedOrder.delivery_otp_is_expired
                            ? 'bg-emerald-700 hover:bg-emerald-800 text-white border-emerald-700'
                            : 'bg-white border-amber-300 text-amber-950 hover:bg-amber-100'
                        }`}
                      >
                        {selectedOrder.delivery_otp ? 'Regenerate' : 'Generate 6-Digit OTP'}
                      </button>
                      {systemStatus?.demo_mode && selectedOrder.delivery_otp && (
                        <button
                          type="button"
                          onClick={handleDemoReturnToRider}
                          className="px-3.5 py-2 rounded-xl bg-sky-700 hover:bg-sky-800 text-white text-xs font-bold"
                        >
                          Demo: Back to Rider (Rohan) →
                        </button>
                      )}
                    </div>
                  </div>
                )}

                {/* Live Map & Cold-Storage / Quality Trust Strip */}
                {selectedOrder.storage_summary && (
                  <div className="p-3 rounded-2xl bg-sky-50 border border-sky-200 text-xs flex flex-wrap items-center justify-between gap-2">
                    <div className="font-bold text-sky-950">
                      Cold Chain: {selectedOrder.storage_summary.storage_unit_id} @{' '}
                      {selectedOrder.storage_summary.temperature_c}°C •{' '}
                      {selectedOrder.quality_passed ? '7-Point Quality Passed ✓' : 'Quality Checked'}
                    </div>
                    {selectedOrder.handover_otp_verified && (
                      <span className="px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-900 font-bold text-[11px]">
                        Handover OTP Verified ✓
                      </span>
                    )}
                  </div>
                )}

                {selectedOrder.tracking && (
                  <LiveTrackingMap
                    tracking={selectedOrder.tracking}
                    liveGpsOverride={liveGpsByOrder[selectedOrder.id] || null}
                  />
                )}

                {/* 9-Stage Progress Tracker */}
                {!['cancelled', 'refund_pending', 'refunded', 'payment_failed'].includes(selectedOrder.status) ? (
                  <div className="space-y-3">
                    <div className="text-xs font-bold uppercase tracking-wider text-emerald-900/70">
                      Order Progress
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                      {selectedOrder.stages.map((stage: any, idx: number) => {
                        const completed = idx <= selectedOrder.stage_index;
                        const current = idx === selectedOrder.stage_index;
                        return (
                          <div
                            key={stage.key}
                            className={`p-3 rounded-2xl border flex items-center gap-2.5 text-xs ${
                              current
                                ? 'bg-emerald-700 text-white border-emerald-700 font-bold shadow-xs'
                                : completed
                                ? 'bg-emerald-50 text-emerald-950 border-emerald-200 font-semibold'
                                : 'bg-stone-50 text-stone-400 border-stone-200'
                            }`}
                          >
                            <CheckCircle2 className={`w-4 h-4 shrink-0 ${current ? 'text-amber-300' : ''}`} />
                            <span>
                              {idx + 1}. {stage.label}
                            </span>
                          </div>
                        );
                      })}
                    </div>

                    {systemStatus?.demo_mode && selectedOrder.status !== 'delivered' && (
                      <div className="p-3.5 rounded-2xl bg-sky-50 border border-sky-200 text-xs text-sky-950 flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <span className="font-extrabold">Next Action in A-to-Z Loop: </span>
                          {['partner_assigned', 'partner_accepted', 'preparation_started', 'quality_check_completed', 'packaging_completed', 'ready_for_storage', 'stored'].includes(
                            selectedOrder.status
                          )
                            ? `Switch to Seller App (${selectedOrder.prep_partner?.name || selectedOrder.offered_prep_partner?.name || 'Sunita'}) to complete prep, 7-point quality check, cold storage & Ready for Pickup.`
                            : selectedOrder.status === 'ready_for_pickup'
                            ? 'Switch to Rohan (Rider) in the top bar and click "Accept & Claim Pickup" on /delivery.'
                            : ['delivery_assigned', 'going_to_pickup', 'arrived_at_pickup'].includes(selectedOrder.status)
                            ? 'Switch to Rider App: tap "2. Arrived at Pickup", enter the 6-digit Handover OTP shown on Seller App (/prep), and collect the package.'
                            : 'Switch to Rider App: tap "4. Arrived at Customer" and enter the 6-digit Delivery OTP above to complete delivery.'}
                        </div>
                        <Link
                          to={
                            ['ready_for_pickup', 'delivery_assigned', 'going_to_pickup', 'arrived_at_pickup', 'handover_otp_verified', 'picked_up', 'out_for_delivery', 'arrived_at_customer'].includes(
                              selectedOrder.status
                            )
                              ? '/delivery'
                              : '/prep'
                          }
                          className="px-3 py-1 rounded-full bg-sky-700 text-white font-bold text-[11px] shrink-0"
                        >
                          {['ready_for_pickup', 'delivery_assigned', 'going_to_pickup', 'arrived_at_pickup', 'handover_otp_verified', 'picked_up', 'out_for_delivery', 'arrived_at_customer'].includes(
                            selectedOrder.status
                          )
                            ? 'Open Rider App →'
                            : 'Open Seller App →'}
                        </Link>
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="p-4 rounded-2xl bg-rose-50 border border-rose-200 flex items-center gap-2 text-xs font-semibold text-rose-900">
                    <AlertCircle className="w-4 h-4 shrink-0" />
                    Order Status: {selectedOrder.status.replace(/_/g, ' ').toUpperCase()}
                    {selectedOrder.cancelled_reason ? ` — ${selectedOrder.cancelled_reason}` : ''}
                  </div>
                )}

                {/* Partners & ETA */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div className="p-4 rounded-2xl bg-[#FAF6EA] border border-[#133224]/10">
                    <div className="flex items-center gap-1.5 text-xs font-bold text-emerald-800 mb-1">
                      <UserCheck className="w-4 h-4" /> Women Seller Storefront
                    </div>
                    {selectedOrder.prep_partner ? (
                      <div className="text-xs text-[#133224] space-y-0.5">
                        <div className="font-bold text-sm">
                          {selectedOrder.prep_partner.store_name || selectedOrder.prep_partner.name}
                        </div>
                        <div>
                          Owner: {selectedOrder.prep_partner.name} • {selectedOrder.prep_partner.locality}
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5 text-emerald-800 font-semibold pt-0.5">
                          <ShieldCheck className="w-3.5 h-3.5" /> Hygiene &amp; Cold-Chain Verified • ★{' '}
                          {selectedOrder.prep_partner.rating}
                        </div>
                        {selectedOrder.batch_code && (
                          <div className="mt-1.5 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-white border border-emerald-300 text-[11px] font-bold text-[#133224]">
                            Batch: {selectedOrder.batch_code} • Best before {selectedOrder.shelf_life_hours || 24}h chilled
                          </div>
                        )}
                      </div>
                    ) : selectedOrder.offered_prep_partner ? (
                      <div className="text-xs text-[#133224] space-y-0.5">
                        <div className="font-bold text-sm">
                          {selectedOrder.offered_prep_partner.store_name}
                        </div>
                        <div>
                          Offer sent to {selectedOrder.offered_prep_partner.name} ({selectedOrder.offered_prep_partner.locality})
                        </div>
                        <div className="text-amber-700 font-semibold">
                          Awaiting seller acceptance in Seller App...
                        </div>
                      </div>
                    ) : (
                      <div className="text-xs text-emerald-800/70">Matching nearby verified women seller in zone...</div>
                    )}
                  </div>

                  <div className="p-4 rounded-2xl bg-[#FAFBF7] border border-emerald-900/10">
                    <div className="flex items-center gap-1.5 text-xs font-bold text-emerald-800 mb-1">
                      <Truck className="w-4 h-4" /> Delivery Partner
                    </div>
                    {selectedOrder.delivery_partner ? (
                      <div className="text-xs text-emerald-950 space-y-0.5">
                        <div className="font-bold text-sm">{selectedOrder.delivery_partner.name}</div>
                        <div>
                          {selectedOrder.delivery_partner.vehicle_type} • {selectedOrder.delivery_partner.mobile}
                        </div>
                        <div className="text-emerald-700 font-semibold">★ {selectedOrder.delivery_partner.rating}</div>
                      </div>
                    ) : (
                      <div className="text-xs text-emerald-800/70">
                        {selectedOrder.estimated_delivery_at
                          ? `ETA: ${new Date(selectedOrder.estimated_delivery_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`
                          : 'Assigned automatically once packed'}
                      </div>
                    )}
                  </div>
                </div>

                {/* Ordered Items */}
                <div>
                  <h3 className="text-xs font-bold uppercase tracking-wider text-emerald-900/70 mb-2">
                    Ordered Vegetables
                  </h3>
                  <div className="divide-y divide-emerald-900/10 border border-emerald-900/10 rounded-2xl px-4">
                    {selectedOrder.items.map((item: any) => (
                      <div key={item.id} className="py-2.5 flex items-center justify-between text-xs">
                        <div>
                          <span className="font-bold text-emerald-950">{item.vegetable_name}</span>
                          <span className="text-emerald-800/75 ml-2">
                            {item.quantity_label} × {item.packets} • {item.cut_preference}
                          </span>
                        </div>
                        <span className="font-bold tabular-nums">₹{item.line_total}</span>
                      </div>
                    ))}
                  </div>
                  <div className="mt-2 flex justify-between text-xs font-bold text-emerald-950 px-1">
                    <span>Total Paid / Payable (incl. prep & delivery)</span>
                    <span className="tabular-nums">₹{selectedOrder.total_amount}</span>
                  </div>
                </div>

                {/* Packaging Photo if uploaded */}
                {selectedOrder.packaging_photo_url && (
                  <div>
                    <div className="text-xs font-bold text-emerald-950 mb-1.5">Hygienic Packaging Photo</div>
                    <img
                      src={selectedOrder.packaging_photo_url}
                      alt="Packaged vegetables"
                      className="h-36 rounded-2xl border border-emerald-900/10 object-cover"
                    />
                  </div>
                )}

                {/* Status History Timeline */}
                <div>
                  <h3 className="text-xs font-bold uppercase tracking-wider text-emerald-900/70 mb-2">
                    Backend Status History
                  </h3>
                  <div className="space-y-2 max-h-52 overflow-y-auto pr-1">
                    {selectedOrder.status_history.map((h: any) => (
                      <div key={h.id} className="flex items-start gap-2.5 text-xs">
                        <Clock className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
                        <div>
                          <span className="font-bold text-emerald-950 capitalize">
                            {h.to_status.replace(/_/g, ' ')}
                          </span>
                          <span className="text-emerald-800/60 ml-2">
                            {new Date(h.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                          </span>
                          {h.note && <p className="text-emerald-900/75">{h.note}</p>}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Review after delivery */}
                {selectedOrder.status === 'delivered' && (
                  <form onSubmit={handleReviewSubmit} className="p-4 rounded-2xl bg-emerald-50/70 border border-emerald-200 space-y-3">
                    <div className="text-sm font-bold text-emerald-950 flex items-center gap-1.5">
                      <Star className="w-4 h-4 text-amber-500 fill-current" /> Rate Preparation & Delivery
                    </div>
                    <div className="grid grid-cols-2 gap-3 text-xs">
                      <div>
                        <label className="font-semibold block mb-1">Prep Quality (1-5)</label>
                        <input
                          type="number"
                          min={1}
                          max={5}
                          value={prepRating}
                          onChange={(e) => setPrepRating(Number(e.target.value))}
                          className="w-full px-3 py-1.5 rounded-xl border border-emerald-300 bg-white"
                        />
                      </div>
                      <div>
                        <label className="font-semibold block mb-1">Delivery (1-5)</label>
                        <input
                          type="number"
                          min={1}
                          max={5}
                          value={deliveryRating}
                          onChange={(e) => setDeliveryRating(Number(e.target.value))}
                          className="w-full px-3 py-1.5 rounded-xl border border-emerald-300 bg-white"
                        />
                      </div>
                    </div>
                    <input
                      type="text"
                      value={reviewComment}
                      onChange={(e) => setReviewComment(e.target.value)}
                      placeholder="Share feedback for your preparation & delivery partners..."
                      className="w-full px-3 py-2 rounded-xl border border-emerald-300 bg-white text-xs"
                    />
                    <button type="submit" className="px-4 py-2 rounded-xl bg-emerald-700 text-white text-xs font-bold">
                      Submit Review
                    </button>
                  </form>
                )}

                {/* AI Customer Support Assistant + Ticket History */}
                <div className="pt-3 border-t border-emerald-900/10 space-y-3">
                  <div className="p-4 rounded-2xl bg-emerald-50/70 border border-emerald-200 space-y-2.5 text-xs">
                    <div className="font-extrabold text-emerald-950 flex items-center gap-1.5">
                      <Bot className="w-4 h-4 text-emerald-700" /> VegMitra AI Support Assistant
                    </div>
                    <form onSubmit={handleSupportChatSubmit} className="space-y-2">
                      <div className="flex gap-2">
                        <input
                          type="text"
                          value={supportQuestion}
                          onChange={(e) => setSupportQuestion(e.target.value)}
                          placeholder="Ask about status, delay, cutting issue, or refund..."
                          className="flex-1 px-3 py-2 rounded-xl border border-emerald-300 bg-white text-xs"
                        />
                        <button type="submit" className="px-4 py-2 rounded-xl bg-[#133224] text-[#9AE633] font-bold">
                          Ask AI
                        </button>
                      </div>
                      <div className="flex flex-wrap gap-4 text-[11px] font-semibold text-emerald-900">
                        <label className="inline-flex items-center gap-1.5 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={supportCreateTicket}
                            onChange={(e) => setSupportCreateTicket(e.target.checked)}
                          />
                          Also log Support Ticket
                        </label>
                        <label className="inline-flex items-center gap-1.5 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={supportRequestRefund}
                            onChange={(e) => setSupportRequestRefund(e.target.checked)}
                          />
                          Request Refund (requires Admin Approval)
                        </label>
                      </div>
                    </form>
                    {supportReply && (
                      <div className="p-3 rounded-xl bg-white border border-emerald-200 text-emerald-950 whitespace-pre-line">
                        {supportReply}
                      </div>
                    )}
                    {supportTickets.length > 0 && (
                      <div className="text-[11px] text-emerald-900/80 pt-1">
                        Recent Support Tickets:{' '}
                        {supportTickets.slice(0, 3).map((t) => `${t.ticket_code} (${t.status})`).join(' • ')}
                      </div>
                    )}
                  </div>
                </div>

                {/* Support / Complaint toggle */}
                <div className="pt-2 border-t border-emerald-900/10">
                  <button
                    type="button"
                    onClick={() => setShowComplaintForm((v) => !v)}
                    className="inline-flex items-center gap-1.5 text-xs font-bold text-emerald-800 hover:underline"
                  >
                    <MessageSquarePlus className="w-3.5 h-3.5" /> Need help or report an issue with this order?
                  </button>
                  {showComplaintForm && (
                    <form onSubmit={handleComplaintSubmit} className="mt-3 space-y-2.5 p-4 rounded-2xl bg-stone-50 border border-stone-200">
                      <input
                        type="text"
                        required
                        value={complaintSubject}
                        onChange={(e) => setComplaintSubject(e.target.value)}
                        placeholder="Subject (e.g. Missing item or packaging concern)"
                        className="w-full px-3 py-2 rounded-xl border border-stone-300 bg-white text-xs"
                      />
                      <textarea
                        required
                        rows={2}
                        value={complaintDesc}
                        onChange={(e) => setComplaintDesc(e.target.value)}
                        placeholder="Describe your issue..."
                        className="w-full px-3 py-2 rounded-xl border border-stone-300 bg-white text-xs"
                      />
                      <button type="submit" className="px-4 py-2 rounded-xl bg-emerald-700 text-white text-xs font-bold">
                        Submit Support Ticket
                      </button>
                    </form>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Personalized Vegetable Recommendations */}
      {recommendations.length > 0 && (
        <div className="mt-8 bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-extrabold text-emerald-950 flex items-center gap-1.5">
              <Leaf className="w-4 h-4 text-emerald-700" /> Personalized Fresh-Cut Picks For You
            </h3>
            <Link to="/" className="text-xs font-bold text-emerald-700 hover:underline">
              Browse Full Catalogue →
            </Link>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-6 gap-3">
            {recommendations.map((rec: any) => (
              <Link
                key={rec.id}
                to={`/vegetable/${rec.slug}`}
                className="p-3 rounded-2xl bg-[#FAFBF7] border border-emerald-900/10 hover:border-emerald-400 transition-colors text-xs space-y-1.5"
              >
                {rec.image_url && (
                  <img
                    src={rec.image_url}
                    alt={rec.english_name}
                    className="w-full h-20 object-cover rounded-xl"
                  />
                )}
                <div className="font-bold text-emerald-950 truncate">{rec.english_name}</div>
                <div className="text-[10px] text-emerald-800/70">{rec.reason}</div>
                <div className="font-extrabold text-emerald-700 tabular-nums">From ₹{rec.base_price_250g}</div>
              </Link>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
