import React, { useCallback, useEffect, useState } from 'react';
import { BarChart3, Gift, RefreshCw, TrendingUp, Users } from 'lucide-react';
import { apiRequest } from '../lib/api';

export const AdminRetentionBI: React.FC<{ section: 'retention' | 'bi' }> = ({ section }) => {
  const [retData, setRetData] = useState<any | null>(null);
  const [biData, setBiData] = useState<any | null>(null);
  const [biQuestion, setBiQuestion] = useState('');
  const [cfg, setCfg] = useState({
    churn_medium_days: 14,
    churn_high_days: 21,
    churn_inactive_days: 30,
    winback_default_discount_pct: 10,
  });
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      if (section === 'retention') {
        const res = await apiRequest<any>('/api/ai/retention/overview');
        setRetData(res);
        if (res?.churn_thresholds) {
          setCfg(res.churn_thresholds);
        }
      } else {
        const res = await apiRequest<any>('/api/ai/bi/overview');
        setBiData(res);
      }
    } catch (e: any) {
      setErr(e.message || 'Could not load analytics.');
    } finally {
      setLoading(false);
    }
  }, [section]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleSaveThresholds = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr('');
    setMsg('');
    try {
      const res = await apiRequest<any>('/api/ai/retention/config', {
        method: 'POST',
        body: JSON.stringify(cfg),
      });
      setRetData(res);
      setMsg('Churn thresholds updated and all customer RFM scores recomputed.');
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleSendCampaign = async (cust: any, discountPct: number, campaignType: string) => {
    setErr('');
    setMsg('');
    const fav = cust.preferred_vegetables?.[0] || 'Fresh-Cut Vegetables';
    try {
      const res = await apiRequest<any>('/api/ai/retention/campaigns', {
        method: 'POST',
        body: JSON.stringify({
          customer_id: cust.user_id,
          campaign_type: campaignType,
          discount_pct: discountPct,
          message: `Hi ${cust.full_name}, your fresh-cut ${fav} can be prepped and chilled in 45 mins!`,
        }),
      });
      if (res.queued_for_approval) {
        setMsg(`Discount queued in Human Approval Queue (#${res.approval_request_id}).`);
      } else {
        const st = res.campaign?.status;
        setMsg(
          st === 'sent'
            ? `Campaign sent to ${cust.full_name} (${res.campaign?.coupon_code || 'Reminder'}).`
            : `Campaign suppressed by policy: ${st}`
        );
      }
      await loadData();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleAskBiAgent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!biQuestion.trim()) return;
    setErr('');
    try {
      const res = await apiRequest<any>(
        `/api/ai/bi/overview?question=${encodeURIComponent(biQuestion.trim())}`
      );
      setBiData(res);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  if (loading) return <div className="h-48 rounded-3xl bg-emerald-100/50 animate-pulse" />;

  if (section === 'retention') {
    const m = retData?.metrics || {};
    return (
      <div className="space-y-6">
        <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-extrabold text-emerald-950 flex items-center gap-2">
              <Users className="w-5 h-5 text-emerald-700" /> Customer Retention, RFM Segmentation &amp; Churn Analytics
            </h2>
            <p className="text-xs text-emerald-800/75">Formula: {retData?.churn_formula}</p>
          </div>
          <button
            type="button"
            onClick={loadData}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-emerald-50 border border-emerald-200 text-xs font-bold text-emerald-900"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Recompute RFM
          </button>
        </div>

        {msg && <div className="p-3 rounded-2xl bg-emerald-50 border border-emerald-300 text-emerald-900 text-xs font-semibold">{msg}</div>}
        {err && <div className="p-3 rounded-2xl bg-rose-50 border border-rose-300 text-rose-800 text-xs font-semibold">{err}</div>}

        {/* KPI Cards */}
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          {[
            ['Churn Rate (30d)', `${m.churn_rate_pct ?? 0}%`],
            ['Retention Rate', `${m.customer_retention_rate_pct ?? 0}%`],
            ['Repeat Purchase', `${m.repeat_purchase_rate_pct ?? 0}%`],
            ['Avg Days Between Orders', m.avg_days_between_orders != null ? `${m.avg_days_between_orders}d` : 'N/A'],
            ['Avg Est. CLV', `₹${m.avg_clv_inr ?? 0}`],
            ['Win-Back Conversion', `${m.winback_conversion_pct ?? 0}%`],
          ].map(([label, val]) => (
            <div key={String(label)} className="p-4 rounded-2xl bg-white border border-emerald-900/10">
              <div className="text-[11px] font-semibold text-emerald-800/70">{label}</div>
              <div className="text-xl font-black text-emerald-950 tabular-nums mt-0.5">{val}</div>
            </div>
          ))}
        </div>

        {/* Configurable Risk Thresholds + Cohort Retention */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <form onSubmit={handleSaveThresholds} className="lg:col-span-5 bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
            <div className="text-xs font-extrabold uppercase tracking-wider text-emerald-900">
              Admin-Configurable Churn Thresholds (Rule-Based RFM v1)
            </div>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <label>
                <span className="block font-semibold mb-1">Medium Risk (days)</span>
                <input
                  type="number"
                  value={cfg.churn_medium_days}
                  onChange={(e) => setCfg({ ...cfg, churn_medium_days: Number(e.target.value) })}
                  className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
                />
              </label>
              <label>
                <span className="block font-semibold mb-1">High Risk (days)</span>
                <input
                  type="number"
                  value={cfg.churn_high_days}
                  onChange={(e) => setCfg({ ...cfg, churn_high_days: Number(e.target.value) })}
                  className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
                />
              </label>
              <label>
                <span className="block font-semibold mb-1">Inactive / Lost (days)</span>
                <input
                  type="number"
                  value={cfg.churn_inactive_days}
                  onChange={(e) => setCfg({ ...cfg, churn_inactive_days: Number(e.target.value) })}
                  className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
                />
              </label>
              <label>
                <span className="block font-semibold mb-1">Default Win-Back %</span>
                <input
                  type="number"
                  value={cfg.winback_default_discount_pct}
                  onChange={(e) => setCfg({ ...cfg, winback_default_discount_pct: Number(e.target.value) })}
                  className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
                />
              </label>
            </div>
            <button type="submit" className="px-4 py-2 rounded-xl bg-emerald-700 text-white text-xs font-bold">
              Update Thresholds &amp; Recompute
            </button>
          </form>

          <div className="lg:col-span-7 bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
            <div className="text-xs font-extrabold uppercase tracking-wider text-emerald-900">
              Cohort Retention &amp; Predictive ML Readiness
            </div>
            <div className="space-y-2 text-xs">
              {(retData?.cohorts || []).map((c: any) => (
                <div key={c.cohort_month} className="p-3 rounded-xl bg-[#FAFBF7] border border-emerald-900/10 flex flex-wrap justify-between gap-2">
                  <span className="font-extrabold text-emerald-950">Cohort {c.cohort_month}</span>
                  <span>
                    Customers: <strong>{c.customers}</strong> • Retained (30d): <strong>{c.retained_in_period}</strong> ({c.retention_pct}%) • Avg CLV: ₹{c.avg_clv_inr}
                  </span>
                </div>
              ))}
            </div>
            {retData?.ml_readiness && (
              <div className="p-3 rounded-2xl bg-sky-50 border border-sky-200 text-[11px] text-sky-950">
                <strong>Model Disclosure:</strong> {retData.ml_readiness.note} Planned models:{' '}
                {retData.ml_readiness.planned_algorithms.join(', ')} ({retData.ml_readiness.validation_design}).
              </div>
            )}
          </div>
        </div>

        {/* Customer RFM & Retention Actions */}
        <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
          <div className="text-sm font-extrabold text-emerald-950">Customer RFM &amp; Behavioral Churn Matrix</div>
          <div className="space-y-2.5">
            {(retData?.customers || []).map((c: any) => (
              <div key={c.user_id} className="p-4 rounded-2xl bg-[#FAFBF7] border border-emerald-900/10 text-xs space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-extrabold text-emerald-950 text-sm">{c.full_name}</span> ({c.mobile}) • Cohort {c.cohort_month}
                    <span className="ml-2 px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-900 font-bold text-[10px]">
                      {c.rfm.segment} (R{c.rfm.recency}/F{c.rfm.frequency}/M{c.rfm.monetary})
                    </span>
                  </div>
                  <span
                    className={`px-2.5 py-0.5 rounded-full font-extrabold text-[11px] ${
                      c.churn_risk.risk_level === 'Low Risk'
                        ? 'bg-emerald-100 text-emerald-900'
                        : c.churn_risk.risk_level === 'Medium Risk'
                        ? 'bg-amber-100 text-amber-900'
                        : 'bg-rose-100 text-rose-800'
                    }`}
                  >
                    {c.churn_risk.risk_level} ({c.churn_risk.risk_score}/100)
                  </span>
                </div>
                <div className="text-emerald-900/80">
                  Orders: {c.total_orders} (Delivered: {c.delivered_orders}, Cancelled: {c.cancelled_orders}, Open Complaints: {c.open_complaints_count}) • Spent: ₹{c.total_spent} • AOV: ₹{c.avg_order_value} • Est CLV: ₹{c.estimated_clv_inr}
                </div>
                <div className="text-[11px] text-emerald-800/75">
                  Reasons: {c.churn_risk.reasons.join(' ')}
                </div>
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <button
                    type="button"
                    onClick={() => handleSendCampaign(c, 0, 'reorder_reminder')}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-white border border-emerald-300 text-emerald-950 font-bold hover:bg-emerald-50"
                  >
                    <TrendingUp className="w-3.5 h-3.5 text-emerald-700" /> Send Reorder Nudge
                  </button>
                  <button
                    type="button"
                    onClick={() => handleSendCampaign(c, Number(cfg.winback_default_discount_pct), 'winback_coupon')}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white font-bold"
                  >
                    <Gift className="w-3.5 h-3.5" /> Send {cfg.winback_default_discount_pct}% Win-Back Offer
                  </button>
                  {!c.notification_preferences?.allow_retention_offers && (
                    <span className="text-[10px] font-bold text-rose-700">Opted out of promo offers</span>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    );
  }

  // BI Dashboard Section
  const w = biData?.bi?.order_windows || {};
  const fin = biData?.bi?.financials || {};
  const sla = biData?.bi?.operations_sla || {};

  return (
    <div className="space-y-6">
      <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-extrabold text-emerald-950 flex items-center gap-2">
            <BarChart3 className="w-5 h-5 text-emerald-700" /> Business Intelligence &amp; Contribution Economics
          </h2>
          <p className="text-xs text-emerald-800/75">
            All revenue, cost, margin, and SLA figures are computed strictly from verified backend DB records.
          </p>
        </div>
        <button
          type="button"
          onClick={loadData}
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-emerald-50 border border-emerald-200 text-xs font-bold text-emerald-900"
        >
          <RefreshCw className="w-3.5 h-3.5" /> Refresh BI
        </button>
      </div>

      {err && <div className="p-3 rounded-2xl bg-rose-50 border border-rose-300 text-rose-800 text-xs font-semibold">{err}</div>}

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="p-4 rounded-2xl bg-white border border-emerald-900/10">
          <div className="text-[11px] text-emerald-800/70 font-semibold">Today Orders / GMV</div>
          <div className="text-xl font-black text-emerald-950 tabular-nums">
            {w.daily?.orders_count ?? 0} / ₹{w.daily?.gmv_inr ?? 0}
          </div>
        </div>
        <div className="p-4 rounded-2xl bg-white border border-emerald-900/10">
          <div className="text-[11px] text-emerald-800/70 font-semibold">Weekly Orders / GMV</div>
          <div className="text-xl font-black text-emerald-950 tabular-nums">
            {w.weekly?.orders_count ?? 0} / ₹{w.weekly?.gmv_inr ?? 0}
          </div>
        </div>
        <div className="p-4 rounded-2xl bg-white border border-emerald-900/10">
          <div className="text-[11px] text-emerald-800/70 font-semibold">Monthly Orders / GMV</div>
          <div className="text-xl font-black text-emerald-950 tabular-nums">
            {w.monthly?.orders_count ?? 0} / ₹{w.monthly?.gmv_inr ?? 0}
          </div>
        </div>
        <div className="p-4 rounded-2xl bg-emerald-50 border border-emerald-300">
          <div className="text-[11px] text-emerald-900 font-semibold">Contribution Margin / Order</div>
          <div className="text-xl font-black text-emerald-950 tabular-nums">
            ₹{fin.contribution_margin_per_order_inr ?? 0}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-7 bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-2.5 text-xs">
          <div className="text-xs font-extrabold uppercase tracking-wider text-emerald-900 flex items-center gap-1.5">
            <TrendingUp className="w-4 h-4 text-emerald-700" /> Verified Financial P&amp;L Breakdown
          </div>
          {[
            ['Total Valid GMV / Revenue', `₹${fin.total_revenue_inr ?? 0}`],
            ['Average Order Value (AOV)', `₹${fin.average_order_value_inr ?? 0}`],
            ['Est. Vegetable Procurement Cost (80%)', `₹${fin.estimated_procurement_cost_inr ?? 0}`],
            ['Women Prep Partner Earnings', `₹${fin.prep_partner_earnings_inr ?? 0}`],
            ['Delivery Rider Earnings', `₹${fin.delivery_partner_earnings_inr ?? 0}`],
            ['Packaging Consumables (₹4/order)', `₹${fin.packaging_expenses_inr ?? 0}`],
            ['Payment Gateway Charges (1.8% online)', `₹${fin.payment_processing_charges_inr ?? 0}`],
            ['Refunds & Cancellations', `₹${fin.refunds_and_cancellations_inr ?? 0}`],
            ['Quality / Wastage Loss', `₹${fin.wastage_quality_issue_inr ?? 0}`],
            ['Net Contribution Margin Total', `₹${fin.contribution_margin_total_inr ?? 0}`],
          ].map(([k, v]) => (
            <div key={String(k)} className="flex justify-between py-1.5 border-b border-emerald-900/10 last:border-0">
              <span className="text-emerald-900/80 font-semibold">{k}</span>
              <span className="font-extrabold text-emerald-950 tabular-nums">{v}</span>
            </div>
          ))}
        </div>

        <div className="lg:col-span-5 space-y-4">
          <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-2 text-xs">
            <div className="text-xs font-extrabold uppercase tracking-wider text-emerald-900">Operations SLA &amp; Top Demand</div>
            <div>Delivered Orders: <strong>{sla.delivered_orders ?? 0}</strong></div>
            <div>Avg Kitchen Prep Time: <strong>{sla.avg_prep_minutes != null ? `${sla.avg_prep_minutes} mins` : 'N/A'}</strong></div>
            <div>Avg Rider Delivery Time: <strong>{sla.avg_delivery_minutes != null ? `${sla.avg_delivery_minutes} mins` : 'N/A'}</strong></div>
            <div>Overdue Prep Tasks: <strong>{sla.overdue_prep_tasks ?? 0}</strong> • Cold-Storage Alerts: <strong>{sla.cold_storage_alerts ?? 0}</strong></div>
            <div className="pt-2 border-t border-emerald-900/10">
              <strong>Top Weekly Vegetables:</strong>
              <ul className="mt-1 space-y-1">
                {(biData?.bi?.top_weekly_vegetables || []).map((v: any) => (
                  <li key={v.name} className="flex justify-between">
                    <span>{v.name}</span>
                    <strong>{v.packets} pkt(s)</strong>
                  </li>
                ))}
              </ul>
            </div>
          </div>

          <form onSubmit={handleAskBiAgent} className="bg-[#133224] text-[#FAF6EA] rounded-3xl p-5 space-y-3 text-xs">
            <div className="font-extrabold uppercase tracking-wider text-[#9AE633]">
              Ask Business Intelligence Agent
            </div>
            <div className="flex gap-2">
              <input
                type="text"
                placeholder="e.g. Where are prep delays or margin leaks?"
                value={biQuestion}
                onChange={(e) => setBiQuestion(e.target.value)}
                className="flex-1 px-3 py-2 rounded-xl bg-white/10 border border-white/20 text-white placeholder:text-emerald-200/60"
              />
              <button type="submit" className="px-4 py-2 rounded-xl bg-[#9AE633] text-[#133224] font-extrabold">
                Analyze
              </button>
            </div>
            {biData?.agent_insight?.summary ? (
              <div className="p-3 rounded-xl bg-white/10 text-emerald-50 whitespace-pre-line">
                {biData.agent_insight.summary}
              </div>
            ) : (
              <ul className="space-y-1 text-emerald-100/85">
                {(biData?.bi?.deterministic_insights || []).map((ins: string, i: number) => (
                  <li key={i}>• {ins}</li>
                ))}
              </ul>
            )}
          </form>
        </div>
      </div>
    </div>
  );
};
