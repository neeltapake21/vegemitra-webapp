import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  CreditCard,
  Gift,
  MapPin,
  MessageSquare,
  Minus,
  Plus,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Trash2,
  Wallet,
  X,
} from 'lucide-react';
import { apiRequest, Vegetable } from '../lib/api';
import {
  getOrCreateGuestSessionId,
  isRecoveryOptedOut,
  markLocalRecoveryOptOut,
  trackCartEvent,
} from '../lib/cartTracker';
import { useAuth } from '../context/AuthContext';
import { useCart } from '../context/CartContext';

interface ActiveRecoveryPrompt {
  abandoned_cart_id: number;
  cart_session_id: number;
  cart_ref: string;
  cart_value: number;
  suspected_reason: string;
  recovery_action_id?: number | null;
  action_type: string;
  title: string;
  message: string;
  coupon_code?: string | null;
  discount_amount_inr: number;
  alternative_vegetable?: {
    id: number;
    slug: string;
    english_name: string;
    base_price_250g: number;
    available_cut_options: string[];
  } | null;
}

const FEEDBACK_REASONS = [
  'Delivery charge was too high',
  'Product I wanted was unavailable',
  'Delivery took too long',
  'Payment failed',
  'Changed my mind',
  'Price was too high',
  'Just browsing',
  'Other',
];

interface CartCheckoutPageProps {
  onOpenAuth: (mode?: 'login' | 'register') => void;
}

export const CartCheckoutPage: React.FC<CartCheckoutPageProps> = ({ onOpenAuth }) => {
  const { user, selectedLocality, systemStatus } = useAuth();
  const { items, summary, guestDrafts, addToCart, updateCartItem, removeCartItem, removeGuestDraft, refreshCart } = useCart();
  const navigate = useNavigate();

  const [customerName, setCustomerName] = useState(user?.full_name || '');
  const [mobile, setMobile] = useState(user?.mobile || '');
  const [deliveryAddress, setDeliveryAddress] = useState('Flat 302, Green Meadows, Ideal Colony');
  const [areaLocality, setAreaLocality] = useState(selectedLocality);
  const [landmark, setLandmark] = useState('Near Metro Station');
  const [pincode, setPincode] = useState('411038');
  const [deliveryInstructions, setDeliveryInstructions] = useState('');
  const [deliverySlot, setDeliverySlot] = useState('Express (45-60 mins)');
  const [paymentMethod, setPaymentMethod] = useState<'UPI_DEMO' | 'COD'>('UPI_DEMO');

  const [placing, setPlacing] = useState(false);
  const [error, setError] = useState('');

  // Simulated UPI modal state
  const [pendingUpiOrder, setPendingUpiOrder] = useState<{
    orderId: number;
    orderCode: string;
    amount: number;
    gatewayRef: string;
  } | null>(null);
  const [upiVpa, setUpiVpa] = useState('riya@okaxis');
  const [simulatingPay, setSimulatingPay] = useState(false);

  // Cart Recovery Prompt, Coupon & Voluntary Feedback states
  const [recoveryPrompt, setRecoveryPrompt] = useState<ActiveRecoveryPrompt | null>(null);
  const [promptDismissed, setPromptDismissed] = useState(false);
  const [optedOut, setOptedOut] = useState(() => isRecoveryOptedOut());
  const [couponInput, setCouponInput] = useState('');
  const [appliedCoupon, setAppliedCoupon] = useState<{ code: string; discount: number } | null>(null);
  const [couponMsg, setCouponMsg] = useState<string | null>(null);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const [feedbackSubmitted, setFeedbackSubmitted] = useState(false);
  const [feedbackReason, setFeedbackReason] = useState(FEEDBACK_REASONS[0]);
  const [feedbackComment, setFeedbackComment] = useState('');
  const [submittingFeedback, setSubmittingFeedback] = useState(false);

  useEffect(() => {
    if (items.length > 0 || guestDrafts.length > 0) {
      const value =
        items.length > 0
          ? summary.final_total
          : guestDrafts.reduce((s, g) => s + g.vegetable.base_price_250g * g.packets, 0);
      trackCartEvent({
        event_type: 'CART_VIEWED',
        checkout_stage: 'cart',
        cart_value: value,
      });
      if (items.length > 0) {
        trackCartEvent({
          event_type: 'DELIVERY_FEE_DISPLAYED',
          checkout_stage: 'checkout_summary',
          event_data: {
            delivery_charge: summary.delivery_charge,
            free_delivery_threshold: summary.free_delivery_threshold,
            items_subtotal: summary.items_subtotal,
          },
          cart_value: summary.final_total,
        });
      }
    }
  }, [items.length, guestDrafts.length, summary.delivery_charge]);

  useEffect(() => {
    const sid = getOrCreateGuestSessionId();
    apiRequest<{ prompt: ActiveRecoveryPrompt | null; feedback_submitted: boolean }>(
      `/api/cart-recovery/active-prompt?session_id=${encodeURIComponent(sid)}`
    )
      .then((res) => {
        setRecoveryPrompt(res.prompt);
        setFeedbackSubmitted(res.feedback_submitted);
        if (res.prompt?.recovery_action_id) {
          apiRequest('/api/cart-recovery/action-event', {
            method: 'POST',
            body: JSON.stringify({
              recovery_action_id: res.prompt.recovery_action_id,
              interaction: res.prompt.coupon_code ? 'offer_viewed' : 'viewed',
            }),
          }).catch(() => {});
        }
      })
      .catch(() => {});
  }, [user]);

  useEffect(() => {
    if (user) {
      setCustomerName((prev) => prev || user.full_name);
      setMobile((prev) => prev || user.mobile);
    }
  }, [user]);

  useEffect(() => {
    setAreaLocality(selectedLocality);
    const pinMap: Record<string, string> = {
      'Kothrud, Pune': '411038',
      'Karve Nagar, Pune': '411052',
      'Bavdhan, Pune': '411021',
      'Baner, Pune': '411045',
      'Aundh, Pune': '411007',
      'Viman Nagar, Pune': '411014',
    };
    if (pinMap[selectedLocality]) setPincode(pinMap[selectedLocality]);
  }, [selectedLocality]);

  const handleCheckout = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!user || user.role !== 'customer') {
      onOpenAuth('login');
      return;
    }
    setError('');
    setPlacing(true);
    trackCartEvent({
      event_type: 'CHECKOUT_STARTED',
      checkout_stage: 'submit',
      cart_value: summary.final_total,
    });
    try {
      const res = await apiRequest<{
        order: { id: number; order_code: string; total_amount: number };
        payment_init: { gateway_order_ref: string; is_simulated: boolean };
      }>('/api/orders/checkout', {
        method: 'POST',
        body: JSON.stringify({
          customer_name: customerName,
          mobile,
          delivery_address: deliveryAddress,
          area_locality: areaLocality,
          landmark,
          pincode,
          delivery_instructions: deliveryInstructions,
          delivery_slot: deliverySlot,
          payment_method: paymentMethod,
          coupon_code: appliedCoupon?.code || null,
        }),
      });
      await refreshCart();

      if (paymentMethod === 'UPI_DEMO') {
        setPendingUpiOrder({
          orderId: res.order.id,
          orderCode: res.order.order_code,
          amount: res.order.total_amount,
          gatewayRef: res.payment_init.gateway_order_ref,
        });
      } else {
        navigate(`/orders/${res.order.id}`);
      }
    } catch (err: any) {
      setError(err.message || 'Checkout failed');
    } finally {
      setPlacing(false);
    }
  };

  const handleSimulateUpi = async (success: boolean) => {
    if (!pendingUpiOrder) return;
    setSimulatingPay(true);
    try {
      await apiRequest(`/api/orders/${pendingUpiOrder.orderId}/payment/simulate-upi`, {
        method: 'POST',
        body: JSON.stringify({
          upi_vpa_demo: upiVpa,
          simulate_success: success,
        }),
      });
      const id = pendingUpiOrder.orderId;
      setPendingUpiOrder(null);
      if (!success) {
        setError('Simulated UPI payment failed. Please retry or switch to Cash on Delivery.');
      }
      navigate(`/orders/${id}`);
    } catch (err: any) {
      setError(err.message || 'Payment simulation error');
    } finally {
      setSimulatingPay(false);
    }
  };

  const handleApplyCoupon = async (codeOverride?: string) => {
    const code = (codeOverride ?? couponInput).trim().toUpperCase();
    if (!code) return;
    setCouponMsg(null);
    try {
      const res = await apiRequest<{
        valid: boolean;
        coupon_code: string;
        discount_pct: number;
        discount_amount_inr: number;
      }>('/api/cart-recovery/validate-coupon', {
        method: 'POST',
        body: JSON.stringify({
          coupon_code: code,
          cart_value: summary.items_subtotal + summary.prep_fee_total,
        }),
      });
      setAppliedCoupon({ code: res.coupon_code, discount: res.discount_amount_inr });
      setCouponInput(res.coupon_code);
      setCouponMsg(`Applied ${res.coupon_code}: saving ₹${res.discount_amount_inr.toFixed(2)}!`);
      if (recoveryPrompt?.recovery_action_id) {
        apiRequest('/api/cart-recovery/action-event', {
          method: 'POST',
          body: JSON.stringify({
            recovery_action_id: recoveryPrompt.recovery_action_id,
            interaction: 'offer_applied',
          }),
        }).catch(() => {});
      }
    } catch (err: any) {
      setAppliedCoupon(null);
      setCouponMsg(err.message || 'Invalid coupon code');
    }
  };

  const handleAddSubstitute = async () => {
    if (!recoveryPrompt?.alternative_vegetable) return;
    const alt = recoveryPrompt.alternative_vegetable;
    const altVegStub: Vegetable = {
      id: alt.id,
      slug: alt.slug,
      english_name: alt.english_name,
      hindi_name: '',
      marathi_name: '',
      category_id: 1,
      category_slug: '',
      category_name: 'Fresh Cut',
      image_url: '/vegetables/onion-red.jpg',
      description: 'Suggested fresh-cut substitute',
      base_price_250g: alt.base_price_250g,
      base_price_500g: alt.base_price_250g * 2,
      base_price_1kg: alt.base_price_250g * 4,
      price_per_kg_custom: alt.base_price_250g * 4,
      prep_fee_per_packet: 12,
      prep_time_minutes: 10,
      is_leafy: false,
      is_available: true,
      is_popular: false,
      available_cut_options: alt.available_cut_options.length ? alt.available_cut_options : ['Chopped'],
      available_quantities: ['250g', '500g', '1kg'],
      keywords: '',
    };
    await addToCart({
      vegetable: altVegStub,
      quantity_label: '250g',
      quantity_grams: 250,
      cut_preference: alt.available_cut_options[0] || 'Chopped',
      packets: 1,
    });
    if (recoveryPrompt.recovery_action_id) {
      apiRequest('/api/cart-recovery/action-event', {
        method: 'POST',
        body: JSON.stringify({
          recovery_action_id: recoveryPrompt.recovery_action_id,
          interaction: 'clicked',
        }),
      }).catch(() => {});
    }
  };

  const handleOptOut = async () => {
    const sid = getOrCreateGuestSessionId();
    await apiRequest('/api/cart-recovery/unsubscribe', {
      method: 'POST',
      body: JSON.stringify({ session_id: sid, reason: 'user_clicked_opt_out' }),
    }).catch(() => {});
    markLocalRecoveryOptOut();
    setOptedOut(true);
    setPromptDismissed(true);
  };

  const handleSubmitFeedback = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmittingFeedback(true);
    try {
      await apiRequest('/api/cart-recovery/feedback', {
        method: 'POST',
        body: JSON.stringify({
          cart_session_id: recoveryPrompt?.cart_session_id || null,
          abandoned_cart_id: recoveryPrompt?.abandoned_cart_id || null,
          session_id: getOrCreateGuestSessionId(),
          selected_reason: feedbackReason,
          optional_comment: feedbackComment.trim() || null,
        }),
      });
      setFeedbackSubmitted(true);
      setFeedbackOpen(false);
    } finally {
      setSubmittingFeedback(false);
    }
  };

  const payableTotal = Math.max(0, summary.final_total - (appliedCoupon?.discount || 0));

  const isGuest = !user || user.role !== 'customer';

  if (isGuest) {
    return (
      <div className="max-w-4xl mx-auto px-4 py-12">
        <h1 className="text-3xl font-bold text-emerald-950 mb-4">Your Fresh-Cut Cart</h1>
        {guestDrafts.length === 0 ? (
          <div className="bg-white rounded-3xl p-10 text-center border border-emerald-900/10">
            <ShoppingBag className="w-10 h-10 text-emerald-700 mx-auto mb-3" />
            <p className="text-base font-bold text-emerald-950">Your cart is empty</p>
            <p className="text-xs text-emerald-900/70 mt-1 mb-4">Add washed & chopped vegetables to get started.</p>
            <Link to="/" className="inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-emerald-700 text-white text-xs font-bold">
              Browse Vegetables <ArrowRight className="w-4 h-4" />
            </Link>
          </div>
        ) : (
          <div className="bg-white rounded-3xl p-6 border border-emerald-900/10 space-y-4">
            <div className="p-4 rounded-2xl bg-amber-50 border border-amber-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="text-xs text-amber-950 font-medium">
                Sign in as a Customer to persist your cart, calculate local delivery charges, and place your order.
              </div>
              <button
                onClick={() => onOpenAuth('login')}
                className="px-4 py-2 rounded-full bg-emerald-700 text-white text-xs font-bold shrink-0"
              >
                Login / Register to Checkout
              </button>
            </div>
            {guestDrafts.map((g, idx) => (
              <div key={idx} className="flex items-center justify-between gap-3 py-3 border-b border-emerald-900/10">
                <div className="flex items-center gap-3">
                  <img src={g.vegetable.image_url} alt={g.vegetable.english_name} className="w-14 h-12 object-contain rounded-xl bg-emerald-50 p-1" />
                  <div>
                    <div className="text-sm font-bold text-emerald-950">{g.vegetable.english_name}</div>
                    <div className="text-xs text-emerald-800/75">
                      {g.quantity_label} ({g.quantity_grams}g) • {g.cut_preference} • {g.packets} pack(s)
                    </div>
                  </div>
                </div>
                <button onClick={() => removeGuestDraft(idx)} className="p-2 text-rose-600 hover:bg-rose-50 rounded-full">
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-6">
        <h1 className="text-3xl font-bold text-emerald-950">Shopping Cart & Checkout</h1>
        {!feedbackSubmitted && (items.length > 0 || recoveryPrompt) && (
          <button
            type="button"
            onClick={() => setFeedbackOpen((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-white border border-emerald-900/15 text-xs font-bold text-emerald-900 hover:bg-emerald-50"
          >
            <MessageSquare className="w-3.5 h-3.5 text-emerald-700" />
            Help us improve checkout
          </button>
        )}
      </div>

      {/* Personalized AI Cart Recovery Prompt */}
      {recoveryPrompt && !promptDismissed && !optedOut && (
        <div className="mb-6 rounded-3xl bg-gradient-to-r from-emerald-50 via-[#EFF5EC] to-amber-50 border border-emerald-700/20 p-5 shadow-xs space-y-3">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-start gap-3">
              <div className="p-2.5 rounded-2xl bg-[#133224] text-[#9AE633] shrink-0">
                <Sparkles className="w-4 h-4" />
              </div>
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-sm font-extrabold text-[#133224]">{recoveryPrompt.title}</h2>
                  <span className="px-2 py-0.5 rounded-full bg-white border border-emerald-900/15 text-[10px] font-bold text-emerald-800 uppercase">
                    {recoveryPrompt.suspected_reason.replace(/_/g, ' ')}
                  </span>
                </div>
                <p className="text-xs text-emerald-950/85 mt-1 leading-relaxed">{recoveryPrompt.message}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setPromptDismissed(true)}
              className="p-1.5 rounded-full hover:bg-white text-emerald-900/60"
              aria-label="Dismiss reminder"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <div className="flex flex-wrap items-center gap-2">
              {recoveryPrompt.coupon_code && recoveryPrompt.discount_amount_inr > 0 && (
                <button
                  type="button"
                  onClick={() => handleApplyCoupon(recoveryPrompt.coupon_code || undefined)}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-[#133224] text-[#9AE633] text-xs font-extrabold hover:bg-[#1c4632]"
                >
                  <Gift className="w-3.5 h-3.5" />
                  Apply {recoveryPrompt.coupon_code} (Save ₹{recoveryPrompt.discount_amount_inr.toFixed(0)})
                </button>
              )}
              {recoveryPrompt.alternative_vegetable && (
                <button
                  type="button"
                  onClick={handleAddSubstitute}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-emerald-700 text-white text-xs font-bold hover:bg-emerald-800"
                >
                  + Add Substitute: {recoveryPrompt.alternative_vegetable.english_name} (₹
                  {recoveryPrompt.alternative_vegetable.base_price_250g})
                </button>
              )}
            </div>
            <button
              type="button"
              onClick={handleOptOut}
              className="text-[11px] font-semibold text-emerald-800/70 hover:text-emerald-950 underline"
            >
              Opt out of cart reminders
            </button>
          </div>
        </div>
      )}

      {/* Optional Voluntary Customer Abandonment Feedback Form */}
      {feedbackOpen && !feedbackSubmitted && (
        <form
          onSubmit={handleSubmitFeedback}
          className="mb-6 rounded-3xl bg-white border border-emerald-900/15 p-5 shadow-xs space-y-3"
        >
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-emerald-950">What stopped you from completing your order?</h3>
            <button
              type="button"
              onClick={() => setFeedbackOpen(false)}
              className="p-1 rounded-full hover:bg-stone-100 text-emerald-900/60"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-2">
            {FEEDBACK_REASONS.map((r) => (
              <button
                key={r}
                type="button"
                onClick={() => setFeedbackReason(r)}
                className={`px-3 py-2 rounded-xl border text-left text-xs font-semibold transition-colors ${
                  feedbackReason === r
                    ? 'border-emerald-700 bg-emerald-50 text-emerald-950'
                    : 'border-emerald-900/15 text-emerald-900/80 hover:bg-stone-50'
                }`}
              >
                {r}
              </button>
            ))}
          </div>
          <div className="flex flex-col sm:flex-row gap-2">
            <input
              type="text"
              value={feedbackComment}
              onChange={(e) => setFeedbackComment(e.target.value)}
              placeholder="Optional comment (e.g. preferred slot or item)..."
              className="flex-1 px-3.5 py-2 rounded-xl border border-emerald-900/15 text-xs"
            />
            <button
              type="submit"
              disabled={submittingFeedback}
              className="px-4 py-2 rounded-xl bg-emerald-700 text-white text-xs font-bold hover:bg-emerald-800 disabled:opacity-60"
            >
              {submittingFeedback ? 'Sending...' : 'Share Feedback'}
            </button>
          </div>
        </form>
      )}

      {feedbackSubmitted && (
        <div className="mb-4 px-4 py-2.5 rounded-2xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs font-semibold flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 text-emerald-700" />
          Thank you for sharing your checkout feedback!
        </div>
      )}

      {items.length === 0 && !pendingUpiOrder ? (
        <div className="bg-white rounded-3xl p-12 text-center border border-emerald-900/10">
          <ShoppingBag className="w-12 h-12 text-emerald-700 mx-auto mb-3" />
          <h2 className="text-xl font-bold text-[#133224]">Your VegMitra cart is empty</h2>
          <p className="text-sm text-emerald-900/70 mt-1 mb-5">
            Select vegetables and your preferred chopping style to save time in the kitchen.
          </p>
          <Link
            to="/"
            className="inline-flex items-center gap-2 px-6 py-3 rounded-full bg-emerald-700 text-white text-sm font-bold"
          >
            Order Fresh-Cut Vegetables <ArrowRight className="w-4 h-4" />
          </Link>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
          {/* Left: Cart Items */}
          <div className="lg:col-span-7 space-y-4">
            <div className="bg-white rounded-3xl p-5 sm:p-6 border border-emerald-900/10 space-y-4">
              <div className="flex items-center justify-between pb-3 border-b border-emerald-900/10">
                <h2 className="text-lg font-bold text-emerald-950">
                  Selected Fresh-Cut Items ({summary.total_packets} packets)
                </h2>
                <Link to="/" className="text-xs font-bold text-emerald-700 hover:underline">
                  + Add more vegetables
                </Link>
              </div>

              {items.map((item) => (
                <div
                  key={item.id}
                  className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 py-3 border-b border-emerald-900/5 last:border-b-0"
                >
                  <div className="flex items-start gap-3.5">
                    <img
                      src={item.vegetable.image_url}
                      alt={item.vegetable.english_name}
                      className="w-16 h-14 object-cover rounded-2xl bg-emerald-50/70 shrink-0"
                    />
                    <div className="space-y-1">
                      <div className="text-sm font-bold text-emerald-950">{item.vegetable.english_name}</div>
                      <div className="text-xs text-emerald-800/75">
                        Weight: <span className="font-semibold">{item.quantity_label}</span> ({item.quantity_grams}g)
                      </div>
                      <div className="flex items-center gap-2">
                        <label className="text-[11px] font-semibold text-emerald-900/70">Cut:</label>
                        <select
                          value={item.cut_preference}
                          onChange={(e) => updateCartItem(item.id, { cut_preference: e.target.value })}
                          className="text-xs font-semibold bg-emerald-50 border border-emerald-200 rounded-lg px-2 py-1 text-emerald-950"
                        >
                          {item.vegetable.available_cut_options.map((cut) => (
                            <option key={cut} value={cut}>
                              {cut}
                            </option>
                          ))}
                        </select>
                      </div>
                      {item.special_instructions && (
                        <div className="text-[11px] italic text-emerald-800/70">Note: {item.special_instructions}</div>
                      )}
                    </div>
                  </div>

                  <div className="flex items-center justify-between sm:justify-end gap-4">
                    <div className="inline-flex items-center border border-emerald-900/15 rounded-xl bg-stone-50 p-0.5">
                      <button
                        type="button"
                        onClick={() =>
                          item.packets > 1
                            ? updateCartItem(item.id, { packets: item.packets - 1 })
                            : removeCartItem(item.id)
                        }
                        className="p-1.5 hover:bg-white rounded-lg"
                      >
                        <Minus className="w-3.5 h-3.5" />
                      </button>
                      <span className="w-8 text-center text-xs font-bold tabular-nums">{item.packets}</span>
                      <button
                        type="button"
                        onClick={() => updateCartItem(item.id, { packets: item.packets + 1 })}
                        className="p-1.5 hover:bg-white rounded-lg"
                      >
                        <Plus className="w-3.5 h-3.5" />
                      </button>
                    </div>

                    <div className="text-right min-w-[78px]">
                      <div className="text-sm font-extrabold text-emerald-950 tabular-nums">₹{item.line_total}</div>
                      <div className="text-[10px] text-emerald-800/70 tabular-nums">+₹{item.prep_fee} prep</div>
                    </div>

                    <button
                      type="button"
                      onClick={() => removeCartItem(item.id)}
                      className="p-2 rounded-full text-rose-600 hover:bg-rose-50"
                      title="Remove item"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                </div>
              ))}
            </div>

            {/* Bill Breakdown */}
            <div className="bg-white rounded-3xl p-5 sm:p-6 border border-emerald-900/10 space-y-2.5 text-sm">
              <div className="flex justify-between text-emerald-900/80">
                <span>Vegetables Subtotal</span>
                <span className="font-semibold tabular-nums">₹{summary.items_subtotal.toFixed(2)}</span>
              </div>
              <div className="flex justify-between text-emerald-900/80">
                <span>Washing, Peeling & Chopping Fee</span>
                <span className="font-semibold tabular-nums">₹{summary.prep_fee_total.toFixed(2)}</span>
              </div>
              <div className="flex justify-between text-emerald-900/80">
                <span>
                  Hyperlocal Delivery Charge{' '}
                  {summary.delivery_charge === 0 && (
                    <span className="text-xs font-bold text-emerald-700">(FREE above ₹{summary.free_delivery_threshold})</span>
                  )}
                </span>
                <span className="font-semibold tabular-nums">₹{summary.delivery_charge.toFixed(2)}</span>
              </div>

              {/* Coupon Input */}
              <div className="pt-2 space-y-1.5">
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={couponInput}
                    onChange={(e) => setCouponInput(e.target.value.toUpperCase())}
                    placeholder="Have a recovery coupon code? (e.g. VM...)"
                    className="flex-1 px-3 py-2 rounded-xl border border-emerald-900/15 text-xs uppercase"
                  />
                  <button
                    type="button"
                    onClick={() => handleApplyCoupon()}
                    className="px-4 py-2 rounded-xl bg-emerald-50 border border-emerald-700/25 text-emerald-900 font-bold text-xs hover:bg-emerald-100"
                  >
                    Apply
                  </button>
                </div>
                {couponMsg && (
                  <div className={`text-[11px] font-semibold ${appliedCoupon ? 'text-emerald-700' : 'text-rose-700'}`}>
                    {couponMsg}
                  </div>
                )}
              </div>

              {appliedCoupon && (
                <div className="flex justify-between text-emerald-700 font-semibold">
                  <span>Recovery Coupon ({appliedCoupon.code})</span>
                  <span className="tabular-nums">-₹{appliedCoupon.discount.toFixed(2)}</span>
                </div>
              )}

              <div className="pt-3 border-t border-emerald-900/10 flex justify-between text-base font-extrabold text-emerald-950">
                <span>Final Total</span>
                <span className="tabular-nums">₹{payableTotal.toFixed(2)}</span>
              </div>
            </div>
          </div>

          {/* Right: Checkout Form */}
          <form
            onSubmit={handleCheckout}
            className="lg:col-span-5 bg-white rounded-3xl p-5 sm:p-6 border border-emerald-900/10 space-y-4"
          >
            <div className="flex items-center gap-2 pb-2 border-b border-emerald-900/10">
              <MapPin className="w-4 h-4 text-emerald-700" />
              <h2 className="text-lg font-bold text-emerald-950">Delivery & Payment</h2>
            </div>

            {error && (
              <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs font-medium">
                {error}
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold mb-1">Recipient Name</label>
                <input
                  type="text"
                  required
                  value={customerName}
                  onChange={(e) => setCustomerName(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-emerald-900/15 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold mb-1">Mobile Number</label>
                <input
                  type="tel"
                  required
                  value={mobile}
                  onChange={(e) => setMobile(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-emerald-900/15 text-sm"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold mb-1">Flat / House / Street Address</label>
              <textarea
                required
                rows={2}
                value={deliveryAddress}
                onChange={(e) => setDeliveryAddress(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-emerald-900/15 text-sm"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold mb-1">Area & Locality</label>
                <input
                  type="text"
                  required
                  value={areaLocality}
                  onChange={(e) => setAreaLocality(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-emerald-900/15 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold mb-1">PIN Code</label>
                <input
                  type="text"
                  required
                  value={pincode}
                  onChange={(e) => setPincode(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-emerald-900/15 text-sm"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold mb-1">Landmark (Optional)</label>
                <input
                  type="text"
                  value={landmark}
                  onChange={(e) => setLandmark(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-emerald-900/15 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold mb-1">Delivery Slot</label>
                <select
                  value={deliverySlot}
                  onChange={(e) => {
                    setDeliverySlot(e.target.value);
                    trackCartEvent({
                      event_type: 'DELIVERY_SLOT_SELECTED',
                      checkout_stage: 'delivery_slot',
                      event_data: { delivery_slot: e.target.value },
                    });
                  }}
                  className="w-full px-3 py-2 rounded-xl border border-emerald-900/15 text-sm bg-white"
                >
                  <option>Express (45-60 mins)</option>
                  <option>Morning (8 AM - 10 AM)</option>
                  <option>Evening (5 PM - 7 PM)</option>
                  <option>Dinner Prep (7 PM - 9 PM)</option>
                </select>
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold mb-1">Delivery Instructions</label>
              <input
                type="text"
                value={deliveryInstructions}
                onChange={(e) => setDeliveryInstructions(e.target.value)}
                placeholder="e.g. Call before ringing bell"
                className="w-full px-3 py-2 rounded-xl border border-emerald-900/15 text-sm"
              />
            </div>

            {/* Payment Option */}
            <div className="space-y-2 pt-1">
              <label className="block text-xs font-bold uppercase tracking-wider text-emerald-900/70">
                Payment Method
              </label>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <button
                  type="button"
                  onClick={() => {
                    setPaymentMethod('UPI_DEMO');
                    trackCartEvent({
                      event_type: 'PAYMENT_METHOD_SELECTED',
                      checkout_stage: 'payment_method',
                      event_data: { payment_method: 'UPI_DEMO' },
                    });
                  }}
                  className={`p-3 rounded-2xl border text-left transition-all ${
                    paymentMethod === 'UPI_DEMO'
                      ? 'border-emerald-700 bg-emerald-50 ring-2 ring-emerald-600/20'
                      : 'border-emerald-900/15'
                  }`}
                >
                  <div className="flex items-center gap-1.5 text-xs font-bold text-emerald-950">
                    <CreditCard className="w-4 h-4 text-emerald-700" />
                    UPI / Online
                  </div>
                  <div className="text-[11px] text-emerald-800/75 mt-0.5">
                    {systemStatus?.payment_mode === 'razorpay_live'
                      ? 'Razorpay Checkout'
                      : 'Simulated Demo Mode'}
                  </div>
                </button>

                <button
                  type="button"
                  onClick={() => {
                    setPaymentMethod('COD');
                    trackCartEvent({
                      event_type: 'PAYMENT_METHOD_SELECTED',
                      checkout_stage: 'payment_method',
                      event_data: { payment_method: 'COD' },
                    });
                  }}
                  className={`p-3 rounded-2xl border text-left transition-all ${
                    paymentMethod === 'COD'
                      ? 'border-emerald-700 bg-emerald-50 ring-2 ring-emerald-600/20'
                      : 'border-emerald-900/15'
                  }`}
                >
                  <div className="flex items-center gap-1.5 text-xs font-bold text-emerald-950">
                    <Wallet className="w-4 h-4 text-emerald-700" />
                    Cash on Delivery
                  </div>
                  <div className="text-[11px] text-emerald-800/75 mt-0.5">Pay cash after OTP</div>
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={placing}
              className="w-full py-3.5 rounded-2xl bg-emerald-700 hover:bg-emerald-800 text-white font-bold text-sm shadow-md transition-colors disabled:opacity-60 tabular-nums"
            >
              {placing ? 'Placing Order...' : `Place Order • ₹${payableTotal.toFixed(2)}`}
            </button>

            <p className="text-[11px] text-emerald-800/70 flex items-center gap-1.5">
              <ShieldCheck className="w-4 h-4 text-emerald-700 shrink-0" />
              Your exact street address is never shared with unrelated partners.
            </p>
          </form>
        </div>
      )}

      {/* Simulated UPI Payment Modal */}
      {pendingUpiOrder && (
        <div className="fixed inset-0 z-50 bg-emerald-950/60 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-3xl max-w-md w-full p-6 shadow-2xl border border-emerald-900/15 space-y-4">
            <div className="p-3 rounded-2xl bg-amber-50 border border-amber-300 flex items-start gap-2.5">
              <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
              <div className="text-xs text-amber-950">
                <div className="font-bold">SIMULATED UPI DEMO ENVIRONMENT</div>
                Razorpay API keys are not configured. This screen simulates a UPI payment for testing—no real money is charged.
              </div>
            </div>

            <div>
              <div className="text-xs text-emerald-800/70">Order Reference</div>
              <div className="text-lg font-extrabold text-emerald-950">{pendingUpiOrder.orderCode}</div>
              <div className="text-xs text-emerald-800/70">Gateway Ref: {pendingUpiOrder.gatewayRef}</div>
            </div>

            <div className="p-4 rounded-2xl bg-emerald-50 flex items-center justify-between">
              <span className="text-sm font-semibold text-emerald-950">Demo Payable Amount</span>
              <span className="text-xl font-extrabold text-emerald-800 tabular-nums">
                ₹{pendingUpiOrder.amount.toFixed(2)}
              </span>
            </div>

            <div>
              <label className="block text-xs font-semibold text-emerald-950 mb-1">Demo UPI ID / VPA</label>
              <input
                type="text"
                value={upiVpa}
                onChange={(e) => setUpiVpa(e.target.value)}
                className="w-full px-3.5 py-2.5 rounded-xl border border-emerald-900/15 text-sm"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-2">
              <button
                type="button"
                disabled={simulatingPay}
                onClick={() => handleSimulateUpi(true)}
                className="py-3 px-4 rounded-2xl bg-emerald-700 hover:bg-emerald-800 text-white font-bold text-xs"
              >
                {simulatingPay ? 'Processing...' : 'Simulate UPI Success'}
              </button>
              <button
                type="button"
                disabled={simulatingPay}
                onClick={() => handleSimulateUpi(false)}
                className="py-3 px-4 rounded-2xl bg-rose-50 hover:bg-rose-100 text-rose-800 border border-rose-200 font-bold text-xs"
              >
                Simulate Payment Failed
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
