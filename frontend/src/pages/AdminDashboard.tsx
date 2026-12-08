import React, { useCallback, useEffect, useState } from 'react';
import {
  BarChart3,
  Bot,
  CheckCircle2,
  CreditCard,
  Gift,
  Leaf,
  Package,
  Plus,
  RefreshCw,
  Settings,
  ShieldCheck,
  Trash2,
  Users,
  XCircle,
} from 'lucide-react';
import { apiRequest, Category, Vegetable } from '../lib/api';
import { useAuth } from '../context/AuthContext';
import { AdminAIControlCenter } from '../components/AdminAIControlCenter';
import { AdminRetentionBI } from '../components/AdminRetentionBI';
import { CartRecoveryDashboard } from '../components/CartRecoveryDashboard';

interface AdminDashboardProps {
  onOpenAuth: (mode?: 'login' | 'register') => void;
}

export const AdminDashboard: React.FC<AdminDashboardProps> = ({ onOpenAuth }) => {
  const { user } = useAuth();
  const [tab, setTab] = useState<'orders' | 'partners' | 'catalogue' | 'finance' | 'complaints' | 'ai_control' | 'cart_recovery' | 'retention' | 'bi'>('orders');
  const [overview, setOverview] = useState<any | null>(null);
  const [orders, setOrders] = useState<any[]>([]);
  const [prepPartners, setPrepPartners] = useState<any[]>([]);
  const [deliveryPartners, setDeliveryPartners] = useState<any[]>([]);
  const [customers, setCustomers] = useState<any[]>([]);
  const [vegetables, setVegetables] = useState<Vegetable[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [transactions, setTransactions] = useState<any[]>([]);
  const [payouts, setPayouts] = useState<any[]>([]);
  const [complaints, setComplaints] = useState<any[]>([]);
  const [settingsList, setSettingsList] = useState<any[]>([]);

  // Order filters
  const [statusFilter, setStatusFilter] = useState('');
  const [locationFilter, setLocationFilter] = useState('');
  const [payFilter, setPayFilter] = useState('');
  const [dateFilter, setDateFilter] = useState('');

  // Vegetable form modal
  const [editingVeg, setEditingVeg] = useState<Partial<Vegetable> | null>(null);
  const [vegForm, setVegForm] = useState({
    category_id: 1,
    english_name: '',
    hindi_name: '',
    marathi_name: '',
    keywords: '',
    description: '',
    base_price_250g: 25,
    base_price_500g: 45,
    base_price_1kg: 85,
    price_per_kg_custom: 88,
    prep_fee_per_packet: 10,
    prep_time_minutes: 12,
    cuts_csv: 'Chopped, Finely Chopped, Diced',
    is_available: true,
    is_popular: false,
  });

  const [reassignTarget, setReassignTarget] = useState<Record<number, number>>({});
  const [riderTarget, setRiderTarget] = useState<Record<number, number>>({});
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');

  const loadAll = useCallback(async () => {
    if (!user || user.role !== 'admin') return;
    try {
      const qs = new URLSearchParams();
      if (statusFilter) qs.set('status', statusFilter);
      if (locationFilter) qs.set('location', locationFilter);
      if (payFilter) qs.set('payment_method', payFilter);
      if (dateFilter) qs.set('date', dateFilter);

      const [ov, ord, pp, dp, cust, veg, cat, tx, po, comp, st] = await Promise.all([
        apiRequest('/api/admin/overview'),
        apiRequest(`/api/admin/orders?${qs.toString()}`),
        apiRequest('/api/admin/partners/prep'),
        apiRequest('/api/admin/partners/delivery'),
        apiRequest('/api/admin/customers'),
        apiRequest('/api/catalogue/vegetables?include_unavailable=true'),
        apiRequest('/api/catalogue/categories'),
        apiRequest('/api/admin/transactions'),
        apiRequest('/api/admin/payouts'),
        apiRequest('/api/admin/complaints'),
        apiRequest('/api/admin/settings'),
      ]);
      setOverview(ov);
      setOrders(ord.orders);
      setPrepPartners(pp.partners);
      setDeliveryPartners(dp.partners);
      setCustomers(cust.customers);
      setVegetables(veg.vegetables);
      setCategories(cat.categories);
      setTransactions(tx.transactions);
      setPayouts(po.payouts);
      setComplaints(comp.complaints);
      setSettingsList(st.settings);
    } catch (e: any) {
      setErr(e.message);
    }
  }, [user, statusFilter, locationFilter, payFilter, dateFilter]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  if (!user || user.role !== 'admin') {
    return (
      <div className="max-w-3xl mx-auto px-4 py-14 text-center">
        <div className="bg-white rounded-3xl p-10 border border-emerald-900/10">
          <ShieldCheck className="w-10 h-10 text-emerald-700 mx-auto mb-3" />
          <h1 className="text-2xl font-bold text-[#133224] mb-2">VegMitra Cloud • Admin Web</h1>
          <p className="text-sm text-emerald-900/75 mb-5">
            Sign in with an administrator account to manage orders, women seller verifications, vegetable pricing, unit economics, and Pune pilot gates.
          </p>
          <button
            onClick={() => onOpenAuth('login')}
            className="px-6 py-3 rounded-full bg-emerald-700 text-white text-sm font-bold"
          >
            Admin Login
          </button>
        </div>
      </div>
    );
  }

  const handleVerifyPrep = async (id: number, status: 'approved' | 'rejected') => {
    setErr('');
    try {
      await apiRequest(`/api/admin/partners/prep/${id}/verify`, {
        method: 'PATCH',
        body: JSON.stringify({
          verification_status: status,
          hygiene_training_status: status === 'approved' ? 'completed' : 'pending',
        }),
      });
      setMsg(`Preparation partner marked ${status}.`);
      await loadAll();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleVerifyDelivery = async (id: number, status: 'approved' | 'rejected') => {
    setErr('');
    try {
      await apiRequest(`/api/admin/partners/delivery/${id}/verify`, {
        method: 'PATCH',
        body: JSON.stringify({
          verification_status: status,
          driving_licence_verified: status === 'approved',
          identity_verified: status === 'approved',
        }),
      });
      setMsg(`Delivery partner marked ${status}.`);
      await loadAll();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleReassignOrder = async (orderId: number) => {
    const partnerId = reassignTarget[orderId];
    if (!partnerId) {
      setErr('Select a verified preparation partner to reassign.');
      return;
    }
    setErr('');
    try {
      await apiRequest(`/api/admin/orders/${orderId}/reassign`, {
        method: 'POST',
        body: JSON.stringify({ prep_partner_id: partnerId, note: 'Manual reassignment via Admin console' }),
      });
      setMsg('Order reassigned!');
      await loadAll();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleAssignRider = async (orderId: number) => {
    const dpId = riderTarget[orderId];
    if (!dpId) {
      setErr('Select a verified online rider to assign.');
      return;
    }
    setErr('');
    try {
      const res = await apiRequest<{ message: string }>(`/api/admin/orders/${orderId}/assign-delivery`, {
        method: 'POST',
        body: JSON.stringify({ delivery_partner_id: dpId }),
      });
      setMsg(res.message);
      await loadAll();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleAutoDispatch = async (orderId: number) => {
    setErr('');
    try {
      const res = await apiRequest<{ message: string }>(`/api/admin/orders/${orderId}/auto-dispatch`, {
        method: 'POST',
      });
      setMsg(res.message);
      await loadAll();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleRefundAction = async (orderId: number, action: 'mark_refund_pending' | 'mark_refunded') => {
    setErr('');
    try {
      await apiRequest(`/api/admin/orders/${orderId}/refund`, {
        method: 'POST',
        body: JSON.stringify({ action }),
      });
      setMsg(`Order refund updated (${action}).`);
      await loadAll();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const openNewVegModal = () => {
    setEditingVeg({});
    setVegForm({
      category_id: categories[0]?.id || 1,
      english_name: '',
      hindi_name: '',
      marathi_name: '',
      keywords: '',
      description: '',
      base_price_250g: 25,
      base_price_500g: 45,
      base_price_1kg: 85,
      price_per_kg_custom: 88,
      prep_fee_per_packet: 10,
      prep_time_minutes: 12,
      cuts_csv: 'Chopped, Finely Chopped, Diced',
      is_available: true,
      is_popular: false,
    });
  };

  const openEditVegModal = (v: Vegetable) => {
    setEditingVeg(v);
    setVegForm({
      category_id: v.category_id,
      english_name: v.english_name,
      hindi_name: v.hindi_name,
      marathi_name: v.marathi_name || '',
      keywords: v.keywords,
      description: v.description,
      base_price_250g: v.base_price_250g,
      base_price_500g: v.base_price_500g,
      base_price_1kg: v.base_price_1kg,
      price_per_kg_custom: v.price_per_kg_custom,
      prep_fee_per_packet: v.prep_fee_per_packet,
      prep_time_minutes: v.prep_time_minutes,
      cuts_csv: v.available_cut_options.join(', '),
      is_available: v.is_available,
      is_popular: v.is_popular,
    });
  };

  const handleSaveVeg = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr('');
    const body = {
      category_id: Number(vegForm.category_id),
      english_name: vegForm.english_name,
      hindi_name: vegForm.hindi_name,
      marathi_name: vegForm.marathi_name || null,
      keywords: vegForm.keywords,
      description: vegForm.description,
      available_cut_options: vegForm.cuts_csv
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean),
      available_quantities: ['250g', '500g', '1kg', 'custom'],
      base_price_250g: Number(vegForm.base_price_250g),
      base_price_500g: Number(vegForm.base_price_500g),
      base_price_1kg: Number(vegForm.base_price_1kg),
      price_per_kg_custom: Number(vegForm.price_per_kg_custom),
      prep_fee_per_packet: Number(vegForm.prep_fee_per_packet),
      prep_time_minutes: Number(vegForm.prep_time_minutes),
      is_available: vegForm.is_available,
      is_popular: vegForm.is_popular,
    };

    try {
      if (editingVeg?.id) {
        await apiRequest(`/api/admin/vegetables/${editingVeg.id}`, {
          method: 'PUT',
          body: JSON.stringify(body),
        });
        setMsg(`Updated ${vegForm.english_name}!`);
      } else {
        await apiRequest('/api/admin/vegetables', {
          method: 'POST',
          body: JSON.stringify(body),
        });
        setMsg(`Added ${vegForm.english_name} to catalogue!`);
      }
      setEditingVeg(null);
      await loadAll();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleDeleteVeg = async (id: number) => {
    if (!window.confirm('Delete or disable this vegetable?')) return;
    try {
      const res = await apiRequest<{ message: string }>(`/api/admin/vegetables/${id}`, { method: 'DELETE' });
      setMsg(res.message);
      await loadAll();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleProcessPayout = async (id: number, action: 'complete' | 'reject') => {
    try {
      const res = await apiRequest<{ message: string }>(`/api/admin/payouts/${id}/process?action=${action}`, {
        method: 'POST',
      });
      setMsg(res.message);
      await loadAll();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleResolveComplaint = async (id: number) => {
    const note = window.prompt('Resolution note for customer:', 'Issue resolved & credit approved.');
    if (!note) return;
    try {
      await apiRequest(`/api/admin/complaints/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({ status: 'resolved', resolution_note: note }),
      });
      setMsg('Complaint marked resolved.');
      await loadAll();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleUpdateSetting = async (key: string, current: string) => {
    const val = window.prompt(`Update ${key}:`, current);
    if (val === null) return;
    try {
      await apiRequest(`/api/admin/settings/${key}`, {
        method: 'PATCH',
        body: JSON.stringify({ value: val }),
      });
      setMsg(`Updated ${key} = ${val}`);
      await loadAll();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const m = overview?.metrics;

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold text-[#133224]">VegMitra Cloud • Admin Control Center</h1>
          <p className="text-xs text-emerald-900/70">
            AI-assisted. Cloud-coordinated. Human-accountable. Quality, unit economics &amp; Pune pilot rollout gates.
          </p>
        </div>
        <button
          onClick={loadAll}
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-white border border-emerald-900/15 text-xs font-bold hover:bg-emerald-50"
        >
          <RefreshCw className="w-3.5 h-3.5" /> Refresh Data
        </button>
      </div>

      {msg && <div className="p-3 rounded-2xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs font-bold">{msg}</div>}
      {err && <div className="p-3 rounded-2xl bg-rose-50 border border-rose-200 text-rose-800 text-xs font-bold">{err}</div>}

      {/* Analytics KPIs */}
      {m && (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          <div className="p-4 rounded-2xl bg-white border border-emerald-900/10">
            <div className="text-[11px] font-semibold text-emerald-800/70">Total Orders</div>
            <div className="text-2xl font-black text-emerald-950 tabular-nums">{m.total_orders}</div>
          </div>
          <div className="p-4 rounded-2xl bg-white border border-emerald-900/10">
            <div className="text-[11px] font-semibold text-emerald-800/70">Active Live</div>
            <div className="text-2xl font-black text-amber-600 tabular-nums">{m.active_orders}</div>
          </div>
          <div className="p-4 rounded-2xl bg-white border border-emerald-900/10">
            <div className="text-[11px] font-semibold text-emerald-800/70">Total GMV</div>
            <div className="text-2xl font-black text-emerald-700 tabular-nums">₹{m.total_gmv}</div>
          </div>
          <div className="p-4 rounded-2xl bg-white border border-emerald-900/10">
            <div className="text-[11px] font-semibold text-emerald-800/70">Sellers Online</div>
            <div className="text-2xl font-black text-emerald-950 tabular-nums">
              {m.prep_partners_online}/{m.prep_partners_total}
            </div>
          </div>
          <div className="p-4 rounded-2xl bg-white border border-emerald-900/10">
            <div className="text-[11px] font-semibold text-emerald-800/70">Pending / Alerts</div>
            <div className="text-2xl font-black text-rose-600 tabular-nums">
              {m.prep_partners_pending + m.delivery_partners_pending + (m.storage_alerts || 0) + (m.cod_exceptions || 0)}
            </div>
            <div className="text-[10px] text-rose-800/80">
              Temp Alerts: {m.storage_alerts || 0} • COD Exc: {m.cod_exceptions || 0}
            </div>
          </div>
          <div className="p-4 rounded-2xl bg-white border border-emerald-900/10">
            <div className="text-[11px] font-semibold text-emerald-800/70">Customers</div>
            <div className="text-2xl font-black text-emerald-950 tabular-nums">{m.total_customers}</div>
          </div>
        </div>
      )}

      {/* Unit Economics & Pune Pilot Rollout Gates */}
      {overview?.unit_economics && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-6 bg-[#133224] text-[#FAF6EA] rounded-3xl p-5 border border-[#9AE633]/25">
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-extrabold uppercase tracking-wider text-[#9AE633]">
                Live Unit Economics (Pune Pilot)
              </span>
              <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-white/10 font-bold">
                Avg Basket: ₹{overview.unit_economics.avg_basket_inr}
              </span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
              <div className="p-2.5 rounded-2xl bg-white/10">
                <div className="text-emerald-200/80 text-[10px]">Commission (15%)</div>
                <div className="text-base font-extrabold text-[#9AE633] tabular-nums">
                  ₹{overview.unit_economics.marketplace_commission_inr}
                </div>
              </div>
              <div className="p-2.5 rounded-2xl bg-white/10">
                <div className="text-emerald-200/80 text-[10px]">Delivery Fees</div>
                <div className="text-base font-extrabold tabular-nums">
                  ₹{overview.unit_economics.delivery_fees_inr}
                </div>
              </div>
              <div className="p-2.5 rounded-2xl bg-white/10">
                <div className="text-emerald-200/80 text-[10px]">Seller Prep Fees</div>
                <div className="text-base font-extrabold tabular-nums">
                  ₹{overview.unit_economics.prep_partner_fees_inr}
                </div>
              </div>
              <div className="p-2.5 rounded-2xl bg-white/10">
                <div className="text-emerald-200/80 text-[10px]">Repeat Rate</div>
                <div className="text-base font-extrabold text-[#9AE633] tabular-nums">
                  {overview.unit_economics.repeat_rate_pct}%
                </div>
              </div>
            </div>
            <div className="mt-3 text-[11px] text-emerald-100/80">
              Target ₹300 Benchmark Basket: ₹45 revenue + ₹25 delivery − ₹35 rider − ₹15 support ={' '}
              <strong className="text-[#9AE633]">₹20 contribution</strong> before fixed ops.
            </div>
          </div>

          <div className="lg:col-span-6 bg-white rounded-3xl p-5 border border-[#133224]/10">
            <div className="text-xs font-extrabold uppercase tracking-wider text-emerald-800 mb-3">
              Pune Pilot Rollout Gates
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              {(overview.pilot_stages || []).map((st: any) => (
                <div
                  key={st.step}
                  className={`p-3 rounded-2xl border text-xs ${
                    st.status === 'active'
                      ? 'bg-[#9AE633]/25 border-emerald-500'
                      : st.status === 'completed'
                      ? 'bg-emerald-50 border-emerald-200'
                      : 'bg-stone-50 border-stone-200'
                  }`}
                >
                  <div className="text-[10px] font-black text-emerald-800">
                    {st.step} • {st.title}
                  </div>
                  <div className="text-[11px] text-[#133224]/80 mt-1 leading-snug">{st.detail}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Navigation Tabs */}
      <div className="flex flex-wrap gap-2 bg-emerald-50 p-1.5 rounded-2xl">
        {[
          { id: 'orders', label: 'Orders & Reassign', icon: Package },
          { id: 'partners', label: 'Partners & Customers', icon: Users },
          { id: 'catalogue', label: `Catalogue (${vegetables.length})`, icon: Leaf },
          { id: 'finance', label: 'Transactions & Payouts', icon: CreditCard },
          { id: 'complaints', label: 'Complaints & Settings', icon: Settings },
          { id: 'ai_control', label: 'AI Control Center', icon: Bot },
          { id: 'cart_recovery', label: 'Cart Recovery Intelligence', icon: RefreshCw },
          { id: 'retention', label: 'Churn & Retention', icon: Gift },
          { id: 'bi', label: 'BI & Margins', icon: BarChart3 },
        ].map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id as any)}
            className={`inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl text-xs font-bold transition-colors ${
              tab === t.id ? 'bg-white text-emerald-950 shadow-xs' : 'text-emerald-900/75'
            }`}
          >
            <t.icon className="w-3.5 h-3.5" />
            {t.label}
          </button>
        ))}
      </div>

      {/* TAB 1: ORDERS */}
      {tab === 'orders' && (
        <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="px-3 py-2 rounded-xl border border-emerald-900/15 text-xs bg-white"
            >
              <option value="">All Statuses</option>
              {[
                'payment_pending', 'finding_prep_partner', 'partner_assigned', 'partner_accepted',
                'preparation_started', 'packaging_completed', 'ready_for_pickup',
                'delivery_assigned', 'picked_up', 'out_for_delivery', 'delivered',
                'failed_assignment', 'quality_issue', 'cancelled', 'refund_pending', 'refunded',
              ].map((st) => (
                <option key={st} value={st}>
                  {st.replace(/_/g, ' ')}
                </option>
              ))}
            </select>
            <input
              type="text"
              placeholder="Filter locality (e.g. Kothrud)"
              value={locationFilter}
              onChange={(e) => setLocationFilter(e.target.value)}
              className="px-3 py-2 rounded-xl border border-emerald-900/15 text-xs"
            />
            <select
              value={payFilter}
              onChange={(e) => setPayFilter(e.target.value)}
              className="px-3 py-2 rounded-xl border border-emerald-900/15 text-xs bg-white"
            >
              <option value="">All Payment Methods</option>
              <option value="UPI_DEMO">UPI Demo</option>
              <option value="COD">Cash on Delivery</option>
            </select>
            <input
              type="date"
              value={dateFilter}
              onChange={(e) => setDateFilter(e.target.value)}
              className="px-3 py-2 rounded-xl border border-emerald-900/15 text-xs"
            />
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-emerald-900/10 text-emerald-900/70">
                <tr>
                  <th className="py-2.5 pr-3">Order</th>
                  <th className="py-2.5 pr-3">Customer & Locality</th>
                  <th className="py-2.5 pr-3">Status</th>
                  <th className="py-2.5 pr-3">Partners</th>
                  <th className="py-2.5 pr-3">Amount / Pay</th>
                  <th className="py-2.5">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-emerald-900/10">
                {orders.map((o) => (
                  <tr key={o.id} className="align-top">
                    <td className="py-3 pr-3">
                      <div className="font-extrabold text-emerald-950">{o.order_code}</div>
                      <div className="text-[11px] text-emerald-800/70">{o.items.length} items</div>
                    </td>
                    <td className="py-3 pr-3">
                      <div className="font-bold">{o.customer_name}</div>
                      <div className="text-emerald-800/75">{o.area_locality} - {o.pincode}</div>
                    </td>
                    <td className="py-3 pr-3 space-y-1">
                      <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-900 font-bold uppercase text-[10px]">
                        {o.status.replace(/_/g, ' ')}
                      </span>
                      {o.storage_summary && (
                        <div className="text-[10px] text-sky-900 font-semibold">
                          {o.storage_summary.storage_unit_id} @ {o.storage_summary.temperature_c}°C
                        </div>
                      )}
                      <div className="text-[10px] text-emerald-800/80">
                        OTP Status — Handover: <strong>{o.handover_otp_status}</strong> • Delivery:{' '}
                        <strong>{o.delivery_otp_status}</strong>
                      </div>
                    </td>
                    <td className="py-3 pr-3 space-y-0.5">
                      <div>Prep: <strong>{o.prep_partner?.name || 'Unassigned'}</strong></div>
                      <div>Deliv: <strong>{o.delivery_partner?.name || 'Unassigned'}</strong></div>
                      {o.tracking?.driver_location && (
                        <div className="text-[10px] text-emerald-700 font-semibold tabular-nums">
                          GPS: {o.tracking.driver_location.lat.toFixed(4)}, {o.tracking.driver_location.lng.toFixed(4)}
                        </div>
                      )}
                    </td>
                    <td className="py-3 pr-3 tabular-nums">
                      <div className="font-bold">₹{o.total_amount}</div>
                      <div className="text-[11px]">{o.payment_method} ({o.payment_status})</div>
                    </td>
                    <td className="py-3 space-y-1.5">
                      {!['delivered', 'cancelled', 'refunded', 'ready_for_pickup', 'delivery_assigned', 'picked_up', 'out_for_delivery', 'otp_verified'].includes(o.status) && (
                        <div className="flex flex-wrap items-center gap-1.5">
                          <select
                            value={reassignTarget[o.id] || ''}
                            onChange={(e) => setReassignTarget({ ...reassignTarget, [o.id]: Number(e.target.value) })}
                            className="px-2 py-1 rounded-lg border border-emerald-900/15 text-[11px] bg-white"
                          >
                            <option value="">Select Prep Partner</option>
                            {prepPartners
                              .filter((p) => p.verification_status === 'approved')
                              .map((p) => (
                                <option key={p.id} value={p.id}>
                                  {p.full_name} ({p.locality})
                                </option>
                              ))}
                          </select>
                          <button
                            onClick={() => handleReassignOrder(o.id)}
                            className="px-2.5 py-1 rounded-lg bg-emerald-700 text-white font-bold text-[11px]"
                          >
                            Reassign
                          </button>
                          {o.status === 'failed_assignment' && (
                            <button
                              onClick={() => handleAutoDispatch(o.id)}
                              className="px-2.5 py-1 rounded-lg bg-amber-500 text-[#133224] font-bold text-[11px]"
                            >
                              Auto-Dispatch
                            </button>
                          )}
                        </div>
                      )}
                      {o.status === 'ready_for_pickup' && (
                        <div className="flex flex-wrap items-center gap-1.5">
                          <select
                            value={riderTarget[o.id] || ''}
                            onChange={(e) => setRiderTarget({ ...riderTarget, [o.id]: Number(e.target.value) })}
                            className="px-2 py-1 rounded-lg border border-sky-300 text-[11px] bg-white"
                          >
                            <option value="">Select Online Rider</option>
                            {deliveryPartners
                              .filter((d) => d.verification_status === 'approved' && d.is_online)
                              .map((d) => (
                                <option key={d.id} value={d.id}>
                                  {d.full_name} ({d.service_area})
                                </option>
                              ))}
                          </select>
                          <button
                            onClick={() => handleAssignRider(o.id)}
                            className="px-2.5 py-1 rounded-lg bg-sky-700 text-white font-bold text-[11px]"
                          >
                            Assign Rider
                          </button>
                        </div>
                      )}
                      {['cancelled', 'refund_pending', 'quality_issue', 'failed_assignment'].includes(o.status) && (
                        <div className="flex gap-1.5">
                          {o.status !== 'refund_pending' && (
                            <button
                              onClick={() => handleRefundAction(o.id, 'mark_refund_pending')}
                              className="px-2 py-1 rounded-lg bg-amber-100 text-amber-950 font-bold text-[10px]"
                            >
                              Queue Refund
                            </button>
                          )}
                          <button
                            onClick={() => handleRefundAction(o.id, 'mark_refunded')}
                            className="px-2 py-1 rounded-lg bg-emerald-100 text-emerald-950 font-bold text-[10px]"
                          >
                            Mark Refunded
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 2: PARTNERS & CUSTOMERS */}
      {tab === 'partners' && (
        <div className="space-y-6">
          <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
            <h2 className="text-base font-bold text-emerald-950">Preparation Partners (Women Micro-Entrepreneurs)</h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-emerald-900/10 text-emerald-900/70">
                  <tr>
                    <th className="py-2 pr-3">Name & Mobile</th>
                    <th className="py-2 pr-3">Locality</th>
                    <th className="py-2 pr-3">Status / Hygiene</th>
                    <th className="py-2 pr-3">Stats & Earnings</th>
                    <th className="py-2">Verification Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-emerald-900/10">
                  {prepPartners.map((p) => (
                    <tr key={p.id}>
                      <td className="py-3 pr-3">
                        <div className="font-bold text-emerald-950">{p.full_name}</div>
                        <div className="text-emerald-800/70">{p.mobile} • {p.payout_destination_masked}</div>
                      </td>
                      <td className="py-3 pr-3">{p.locality} ({p.pincode})</td>
                      <td className="py-3 pr-3">
                        <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-900 font-bold uppercase text-[10px]">
                          {p.verification_status}
                        </span>{' '}
                        • {p.is_online ? 'Online' : 'Offline'}
                        <div className="text-[11px] text-emerald-800/70">Hygiene: {p.hygiene_training_status}</div>
                      </td>
                      <td className="py-3 pr-3 tabular-nums">
                        {p.total_completed} done • ★ {p.rating_avg} • Released ₹{p.total_earnings_released}
                      </td>
                      <td className="py-3 flex gap-2">
                        <button
                          onClick={() => handleVerifyPrep(p.id, 'approved')}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl bg-emerald-700 text-white font-bold text-[11px]"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" /> Approve
                        </button>
                        <button
                          onClick={() => handleVerifyPrep(p.id, 'rejected')}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl bg-rose-50 text-rose-700 border border-rose-200 font-bold text-[11px]"
                        >
                          <XCircle className="w-3.5 h-3.5" /> Reject
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
            <h2 className="text-base font-bold text-emerald-950">Delivery Partners</h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-emerald-900/10 text-emerald-900/70">
                  <tr>
                    <th className="py-2 pr-3">Name & Mobile</th>
                    <th className="py-2 pr-3">Area & Vehicle</th>
                    <th className="py-2 pr-3">Status & Licence</th>
                    <th className="py-2 pr-3">Deliveries & Earnings</th>
                    <th className="py-2">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-emerald-900/10">
                  {deliveryPartners.map((d) => (
                    <tr key={d.id}>
                      <td className="py-3 pr-3">
                        <div className="font-bold text-emerald-950">{d.full_name}</div>
                        <div className="text-emerald-800/70">{d.mobile}</div>
                      </td>
                      <td className="py-3 pr-3">{d.service_area} • {d.vehicle_type}</td>
                      <td className="py-3 pr-3">
                        <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-900 font-bold uppercase text-[10px]">
                          {d.verification_status}
                        </span>{' '}
                        • {d.is_online ? 'Online' : 'Offline'}
                        <div className="text-[11px] text-emerald-800/70">DL: {d.driving_licence_no || 'N/A'}</div>
                      </td>
                      <td className="py-3 pr-3 tabular-nums">
                        {d.total_deliveries} trips • ★ {d.rating_avg} • ₹{d.total_earnings_released}
                      </td>
                      <td className="py-3 flex gap-2">
                        <button
                          onClick={() => handleVerifyDelivery(d.id, 'approved')}
                          className="px-2.5 py-1.5 rounded-xl bg-emerald-700 text-white font-bold text-[11px]"
                        >
                          Approve
                        </button>
                        <button
                          onClick={() => handleVerifyDelivery(d.id, 'rejected')}
                          className="px-2.5 py-1.5 rounded-xl bg-rose-50 text-rose-700 border border-rose-200 font-bold text-[11px]"
                        >
                          Reject
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
            <h2 className="text-base font-bold text-emerald-950">Registered Customers ({customers.length})</h2>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              {customers.map((c) => (
                <div key={c.id} className="p-3.5 rounded-2xl bg-[#FAFBF7] border border-emerald-900/10 text-xs">
                  <div className="font-bold text-emerald-950">{c.full_name}</div>
                  <div className="text-emerald-800/75">{c.mobile} • {c.locality}</div>
                  <div className="text-emerald-700 font-semibold mt-1">{c.orders_count} order(s)</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* TAB 3: CATALOGUE & PRICING */}
      {tab === 'catalogue' && (
        <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-bold text-emerald-950">Database-Driven Vegetable Catalogue & Pricing</h2>
            <button
              onClick={openNewVegModal}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-emerald-700 text-white text-xs font-bold"
            >
              <Plus className="w-4 h-4" /> Add New Vegetable
            </button>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-emerald-900/10 text-emerald-900/70">
                <tr>
                  <th className="py-2 pr-3">Vegetable</th>
                  <th className="py-2 pr-3">Category</th>
                  <th className="py-2 pr-3">Prices (250g / 500g / 1kg)</th>
                  <th className="py-2 pr-3">Prep Fee & Time</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-emerald-900/10">
                {vegetables.map((v) => (
                  <tr key={v.id}>
                    <td className="py-2.5 pr-3">
                      <div className="font-bold text-emerald-950">{v.english_name}</div>
                      <div className="text-emerald-800/70">{v.hindi_name} {v.marathi_name ? `• ${v.marathi_name}` : ''}</div>
                    </td>
                    <td className="py-2.5 pr-3">{v.category_name}</td>
                    <td className="py-2.5 pr-3 tabular-nums font-semibold">
                      ₹{v.base_price_250g} / ₹{v.base_price_500g} / ₹{v.base_price_1kg}
                    </td>
                    <td className="py-2.5 pr-3 tabular-nums">₹{v.prep_fee_per_packet} • {v.prep_time_minutes}m</td>
                    <td className="py-2.5 pr-3">
                      <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${v.is_available ? 'bg-emerald-100 text-emerald-900' : 'bg-stone-200 text-stone-700'}`}>
                        {v.is_available ? 'Available' : 'Disabled'}
                      </span>
                    </td>
                    <td className="py-2.5 flex gap-2">
                      <button
                        onClick={() => openEditVegModal(v)}
                        className="px-2.5 py-1 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-900 font-bold"
                      >
                        Edit Price
                      </button>
                      <button
                        onClick={() => handleDeleteVeg(v.id)}
                        className="p-1.5 rounded-lg text-rose-600 hover:bg-rose-50"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 4: TRANSACTIONS & PAYOUTS */}
      {tab === 'finance' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
            <h2 className="text-base font-bold text-emerald-950">Transactions Ledger</h2>
            <div className="space-y-2 max-h-96 overflow-y-auto">
              {transactions.map((tx) => (
                <div key={tx.id} className="p-3 rounded-2xl bg-[#FAFBF7] border border-emerald-900/10 flex items-center justify-between text-xs">
                  <div>
                    <div className="font-bold text-emerald-950">{tx.order_code}</div>
                    <div className="text-emerald-800/75">
                      {tx.method} • {tx.gateway} {tx.is_simulated ? '(Simulated)' : ''}
                    </div>
                  </div>
                  <div className="text-right">
                    <div className="font-extrabold tabular-nums">₹{tx.amount}</div>
                    <div className="uppercase text-[10px] font-bold text-emerald-800">{tx.status}</div>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
            <h2 className="text-base font-bold text-emerald-950">Partner Payout Requests</h2>
            {payouts.length === 0 ? (
              <p className="text-xs text-emerald-800/70">No payout requests submitted yet.</p>
            ) : (
              <div className="space-y-2">
                {payouts.map((p) => (
                  <div key={p.id} className="p-3.5 rounded-2xl bg-[#FAFBF7] border border-emerald-900/10 flex items-center justify-between text-xs">
                    <div>
                      <div className="font-bold text-emerald-950">{p.partner_name} ({p.role})</div>
                      <div className="text-emerald-800/75">{p.reference} • {p.destination_masked}</div>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="font-extrabold tabular-nums">₹{p.amount}</span>
                      {p.status === 'pending' ? (
                        <>
                          <button
                            onClick={() => handleProcessPayout(p.id, 'complete')}
                            className="px-2.5 py-1 rounded-lg bg-emerald-700 text-white font-bold text-[11px]"
                          >
                            Pay
                          </button>
                          <button
                            onClick={() => handleProcessPayout(p.id, 'reject')}
                            className="px-2.5 py-1 rounded-lg bg-rose-50 text-rose-700 font-bold text-[11px]"
                          >
                            Reject
                          </button>
                        </>
                      ) : (
                        <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-900 font-bold uppercase text-[10px]">
                          {p.status}
                        </span>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 5: COMPLAINTS & SETTINGS */}
      {tab === 'complaints' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
            <h2 className="text-base font-bold text-emerald-950">Customer Complaints & Support</h2>
            {complaints.length === 0 ? (
              <p className="text-xs text-emerald-800/70">No open complaints.</p>
            ) : (
              complaints.map((c) => (
                <div key={c.id} className="p-4 rounded-2xl bg-[#FAFBF7] border border-emerald-900/10 text-xs space-y-1.5">
                  <div className="flex justify-between font-bold text-emerald-950">
                    <span>{c.subject} ({c.order_code})</span>
                    <span className="uppercase text-[10px] px-2 py-0.5 rounded-full bg-amber-100 text-amber-900">{c.status}</span>
                  </div>
                  <p className="text-emerald-900/80">{c.description}</p>
                  {c.status !== 'resolved' && (
                    <button
                      onClick={() => handleResolveComplaint(c.id)}
                      className="px-3 py-1.5 rounded-xl bg-emerald-700 text-white font-bold text-[11px]"
                    >
                      Resolve Ticket
                    </button>
                  )}
                </div>
              ))
            )}
          </div>

          <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
            <h2 className="text-base font-bold text-emerald-950">Platform Fee & Assignment Settings</h2>
            <div className="divide-y divide-emerald-900/10">
              {settingsList.map((s) => (
                <div key={s.key} className="py-3 flex items-center justify-between gap-3 text-xs">
                  <div>
                    <div className="font-bold text-emerald-950">{s.key}</div>
                    <div className="text-emerald-800/70">{s.description}</div>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="font-extrabold tabular-nums px-2.5 py-1 rounded-lg bg-emerald-50 border border-emerald-200">
                      {s.value}
                    </span>
                    <button
                      onClick={() => handleUpdateSetting(s.key, s.value)}
                      className="px-3 py-1.5 rounded-xl bg-emerald-700 text-white font-bold"
                    >
                      Edit
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Add/Edit Vegetable Modal */}
      {tab === 'ai_control' && <AdminAIControlCenter />}
      {tab === 'cart_recovery' && <CartRecoveryDashboard />}
      {tab === 'retention' && <AdminRetentionBI section="retention" />}
      {tab === 'bi' && <AdminRetentionBI section="bi" />}

      {editingVeg !== null && (
        <div className="fixed inset-0 z-50 bg-emerald-950/50 backdrop-blur-xs flex items-center justify-center p-4">
          <form
            onSubmit={handleSaveVeg}
            className="bg-white rounded-3xl max-w-xl w-full p-6 shadow-2xl space-y-3.5 max-h-[90vh] overflow-y-auto"
          >
            <h3 className="text-lg font-bold text-emerald-950">
              {editingVeg.id ? `Edit ${editingVeg.english_name}` : 'Add New Vegetable'}
            </h3>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <div>
                <label className="font-semibold block mb-1">Category</label>
                <select
                  value={vegForm.category_id}
                  onChange={(e) => setVegForm({ ...vegForm, category_id: Number(e.target.value) })}
                  className="w-full px-3 py-2 rounded-xl border border-emerald-900/15 bg-white"
                >
                  {categories.map((c) => (
                    <option key={c.id} value={c.id}>{c.name}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="font-semibold block mb-1">English Name</label>
                <input
                  required
                  value={vegForm.english_name}
                  onChange={(e) => setVegForm({ ...vegForm, english_name: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
                />
              </div>
              <div>
                <label className="font-semibold block mb-1">Hindi Name</label>
                <input
                  required
                  value={vegForm.hindi_name}
                  onChange={(e) => setVegForm({ ...vegForm, hindi_name: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
                />
              </div>
              <div>
                <label className="font-semibold block mb-1">Marathi Name</label>
                <input
                  value={vegForm.marathi_name}
                  onChange={(e) => setVegForm({ ...vegForm, marathi_name: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
                />
              </div>
              <div>
                <label className="font-semibold block mb-1">250g Price (₹)</label>
                <input
                  type="number"
                  step="0.5"
                  required
                  value={vegForm.base_price_250g}
                  onChange={(e) => setVegForm({ ...vegForm, base_price_250g: Number(e.target.value) })}
                  className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
                />
              </div>
              <div>
                <label className="font-semibold block mb-1">500g Price (₹)</label>
                <input
                  type="number"
                  step="0.5"
                  required
                  value={vegForm.base_price_500g}
                  onChange={(e) => setVegForm({ ...vegForm, base_price_500g: Number(e.target.value) })}
                  className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
                />
              </div>
              <div>
                <label className="font-semibold block mb-1">1kg Price (₹)</label>
                <input
                  type="number"
                  step="0.5"
                  required
                  value={vegForm.base_price_1kg}
                  onChange={(e) => setVegForm({ ...vegForm, base_price_1kg: Number(e.target.value) })}
                  className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
                />
              </div>
              <div>
                <label className="font-semibold block mb-1">Prep Fee / Packet (₹)</label>
                <input
                  type="number"
                  step="0.5"
                  required
                  value={vegForm.prep_fee_per_packet}
                  onChange={(e) => setVegForm({ ...vegForm, prep_fee_per_packet: Number(e.target.value) })}
                  className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
                />
              </div>
            </div>
            <div className="text-xs">
              <label className="font-semibold block mb-1">Cutting Options (comma separated)</label>
              <input
                required
                value={vegForm.cuts_csv}
                onChange={(e) => setVegForm({ ...vegForm, cuts_csv: e.target.value })}
                className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
              />
            </div>
            <div className="text-xs">
              <label className="font-semibold block mb-1">Description</label>
              <textarea
                required
                rows={2}
                value={vegForm.description}
                onChange={(e) => setVegForm({ ...vegForm, description: e.target.value })}
                className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
              />
            </div>
            <div className="flex items-center gap-4 text-xs font-semibold">
              <label className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={vegForm.is_available}
                  onChange={(e) => setVegForm({ ...vegForm, is_available: e.target.checked })}
                />
                Available
              </label>
              <label className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={vegForm.is_popular}
                  onChange={(e) => setVegForm({ ...vegForm, is_popular: e.target.checked })}
                />
                Featured Popular
              </label>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setEditingVeg(null)}
                className="px-4 py-2 rounded-xl bg-stone-100 text-xs font-bold"
              >
                Cancel
              </button>
              <button type="submit" className="px-5 py-2 rounded-xl bg-emerald-700 text-white text-xs font-bold">
                Save Vegetable
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
