import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertCircle,
  Bot,
  CheckCircle2,
  Clock,
  PauseCircle,
  Play,
  RefreshCw,
  Search,
  Settings,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  X,
  XCircle,
} from 'lucide-react';
import { apiRequest } from '../lib/api';

type DateRangeKey = 'today' | '7d' | '30d' | 'custom';
type SubSection = 'carts' | 'campaigns' | 'settings' | 'logs';

export const CartRecoveryDashboard: React.FC = () => {
  const [dateRange, setDateRange] = useState<DateRangeKey>('30d');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [subSection, setSubSection] = useState<SubSection>('carts');

  const [overview, setOverview] = useState<any | null>(null);
  const [carts, setCarts] = useState<any[]>([]);
  const [campaigns, setCampaigns] = useState<any[]>([]);
  const [logs, setLogs] = useState<any[]>([]);
  const [settingsForm, setSettingsForm] = useState<any | null>(null);

  const [statusFilter, setStatusFilter] = useState('');
  const [reasonFilter, setReasonFilter] = useState('');
  const [selectedCartDetail, setSelectedCartDetail] = useState<any | null>(null);

  const [loading, setLoading] = useState(true);
  const [sweeping, setSweeping] = useState(false);
  const [reinvestigating, setReinvestigating] = useState(false);
  const [savingSettings, setSavingSettings] = useState(false);
  const [feedbackBanner, setFeedbackBanner] = useState<string | null>(null);

  const flashBanner = (msg: string) => {
    setFeedbackBanner(msg);
    window.setTimeout(() => setFeedbackBanner(null), 4000);
  };

  const loadAll = useCallback(async () => {
    const qs = new URLSearchParams({ date_range: dateRange });
    if (dateRange === 'custom' && startDate) {
      qs.set('start_date', startDate);
      if (endDate) qs.set('end_date', endDate);
    }

    const cartQs = new URLSearchParams();
    if (statusFilter) cartQs.set('status_filter', statusFilter);
    if (reasonFilter) cartQs.set('reason_filter', reasonFilter);

    try {
      const [ov, cRes, campRes, logRes] = await Promise.all([
        apiRequest<any>(`/api/admin/cart-recovery/overview?${qs.toString()}`),
        apiRequest<{ abandoned_carts: any[] }>(`/api/admin/cart-recovery/carts?${cartQs.toString()}`),
        apiRequest<{ campaigns: any[] }>('/api/admin/cart-recovery/campaigns'),
        apiRequest<{ logs: any[] }>('/api/admin/cart-recovery/logs'),
      ]);
      setOverview(ov);
      setCarts(cRes.abandoned_carts);
      setCampaigns(campRes.campaigns);
      setLogs(logRes.logs);
      if (ov.settings && !settingsForm) {
        setSettingsForm(ov.settings);
      }
    } catch (err: any) {
      flashBanner(err.message || 'Failed to load Cart Recovery analytics');
    } finally {
      setLoading(false);
    }
  }, [dateRange, startDate, endDate, statusFilter, reasonFilter]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleOpenCartDetail = async (cartId: number) => {
    try {
      const detail = await apiRequest<any>(`/api/admin/cart-recovery/carts/${cartId}`);
      setSelectedCartDetail(detail);
    } catch (err: any) {
      flashBanner(err.message || 'Unable to inspect abandoned cart');
    }
  };

  const handleTriggerSweep = async () => {
    setSweeping(true);
    try {
      const res = await apiRequest<any>('/api/admin/cart-recovery/sweep', {
        method: 'POST',
        body: JSON.stringify({ schedule_immediate_step1: true, use_gemini: true }),
      });
      flashBanner(
        `Sweep completed: ${res.detected_new_abandoned ?? 0} newly detected, ${res.actions_delivered ?? 0} reminders delivered.`
      );
      await loadAll();
    } catch (err: any) {
      flashBanner(err.message || 'Sweep failed');
    } finally {
      setSweeping(false);
    }
  };

  const handleReinvestigate = async (cartId: number) => {
    setReinvestigating(true);
    try {
      const res = await apiRequest<any>(`/api/admin/cart-recovery/carts/${cartId}/investigate`, {
        method: 'POST',
      });
      flashBanner(
        `AI Investigation updated: ${res.suspected_reason} (${Math.round((res.confidence_score || 0) * 100)}% via ${res.model_version})`
      );
      await handleOpenCartDetail(cartId);
      await loadAll();
    } catch (err: any) {
      flashBanner(err.message || 'Re-investigation failed');
    } finally {
      setReinvestigating(false);
    }
  };

  const handleCampaignDecision = async (campaignId: number, decision: 'approve' | 'reject' | 'pause' | 'resume') => {
    try {
      await apiRequest(`/api/admin/cart-recovery/campaigns/${campaignId}/decision`, {
        method: 'POST',
        body: JSON.stringify({ decision, note: `Admin action: ${decision}` }),
      });
      flashBanner(`Campaign #${campaignId} updated (${decision}).`);
      await loadAll();
    } catch (err: any) {
      flashBanner(err.message || 'Campaign decision failed');
    }
  };

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!settingsForm) return;
    setSavingSettings(true);
    try {
      const res = await apiRequest<{ settings: any }>('/api/admin/cart-recovery/settings', {
        method: 'POST',
        body: JSON.stringify({
          cart_recovery_agent_mode: settingsForm.cart_recovery_agent_mode,
          cart_abandonment_minutes: Number(settingsForm.cart_abandonment_minutes),
          cart_first_reminder_minutes: Number(settingsForm.cart_first_reminder_minutes),
          cart_second_reminder_hours: Number(settingsForm.cart_second_reminder_hours),
          cart_max_daily_notifications: Number(settingsForm.cart_max_daily_notifications),
          cart_max_discount_pct: Number(settingsForm.cart_max_discount_pct),
          cart_auto_approve_discount_pct: Number(settingsForm.cart_auto_approve_discount_pct),
          cart_min_order_for_discount_inr: Number(settingsForm.cart_min_order_for_discount_inr),
          cart_holdout_pct: Number(settingsForm.cart_holdout_pct),
        }),
      });
      setSettingsForm(res.settings);
      flashBanner('Cart Recovery agent configuration saved.');
      await loadAll();
    } catch (err: any) {
      flashBanner(err.message || 'Failed to save settings');
    } finally {
      setSavingSettings(false);
    }
  };

  const m = overview?.overview_metrics || {};
  const holdout = overview?.holdout_experiment || {};
  const funnel: { stage: string; count: number }[] = overview?.funnel || [];
  const reasons: { reason: string; count: number }[] = overview?.top_abandonment_reasons || [];
  const geminiStatus = overview?.gemini_status || {};
  const maxFunnel = Math.max(1, ...(funnel.map((f) => f.count)));
  const maxReason = Math.max(1, ...(reasons.map((r) => r.count)));

  return (
    <div className="space-y-6">
      {/* Header & Controls */}
      <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-xl font-bold text-[#133224]">Cart Recovery Intelligence</h2>
            <span
              className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold ${
                geminiStatus.gemini_configured
                  ? 'bg-emerald-100 text-emerald-800'
                  : 'bg-amber-100 text-amber-800'
              }`}
            >
              {geminiStatus.gemini_configured
                ? `Gemini Ready (${geminiStatus.model || 'gemini-2.5-flash'})`
                : 'Deterministic Fallback Mode'}
            </span>
            {overview?.settings?.cart_recovery_agent_mode && (
              <span className="px-2.5 py-0.5 rounded-full bg-[#133224] text-[#9AE633] text-[11px] font-bold uppercase">
                Mode: {overview.settings.cart_recovery_agent_mode.replace('_', ' ')}
              </span>
            )}
          </div>
          <p className="text-xs text-emerald-800/75 mt-1">
            {overview?.cohort_definition?.eligible_cohort_rule ||
              'Real-time abandonment investigation, personalized non-discount-first recovery & 20% holdout incrementality.'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex bg-stone-100 p-1 rounded-xl">
            {(['today', '7d', '30d', 'custom'] as DateRangeKey[]).map((key) => (
              <button
                key={key}
                type="button"
                onClick={() => setDateRange(key)}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold uppercase ${
                  dateRange === key ? 'bg-[#133224] text-[#9AE633]' : 'text-emerald-900/75 hover:text-emerald-950'
                }`}
              >
                {key}
              </button>
            ))}
          </div>

          {dateRange === 'custom' && (
            <div className="flex items-center gap-1.5">
              <input
                type="date"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                className="px-2.5 py-1.5 rounded-xl border border-emerald-900/15 text-xs"
              />
              <input
                type="date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className="px-2.5 py-1.5 rounded-xl border border-emerald-900/15 text-xs"
              />
            </div>
          )}

          <button
            type="button"
            onClick={handleTriggerSweep}
            disabled={sweeping}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-bold disabled:opacity-60"
          >
            <Play className="w-3.5 h-3.5" />
            {sweeping ? 'Running Cycle...' : 'Run Recovery Sweep'}
          </button>

          <button
            type="button"
            onClick={loadAll}
            className="p-2 rounded-full bg-emerald-50 hover:bg-emerald-100 text-emerald-900"
            title="Refresh metrics"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {feedbackBanner && (
        <div className="px-4 py-3 rounded-2xl bg-[#133224] text-[#9AE633] text-xs font-bold flex items-center justify-between">
          <span>{feedbackBanner}</span>
          <button type="button" onClick={() => setFeedbackBanner(null)}>
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* KPI Metrics Row */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
        <div className="bg-white rounded-2xl p-4 border border-emerald-900/10">
          <div className="text-[11px] font-bold text-emerald-800/70 uppercase">Carts Created</div>
          <div className="text-2xl font-extrabold text-[#133224] mt-1 tabular-nums">
            {m.total_carts_created ?? 0}
          </div>
          <div className="text-[11px] text-emerald-700 mt-0.5">Active: {m.active_carts ?? 0}</div>
        </div>

        <div className="bg-white rounded-2xl p-4 border border-emerald-900/10">
          <div className="text-[11px] font-bold text-emerald-800/70 uppercase">Abandoned Carts</div>
          <div className="text-2xl font-extrabold text-amber-700 mt-1 tabular-nums">
            {m.abandoned_carts ?? 0}
          </div>
          <div className="text-[11px] text-amber-800/80 mt-0.5 tabular-nums">
            Rate: {m.abandonment_rate_pct ?? 0}%
          </div>
        </div>

        <div className="bg-white rounded-2xl p-4 border border-emerald-900/10">
          <div className="text-[11px] font-bold text-emerald-800/70 uppercase">Recovered Carts</div>
          <div className="text-2xl font-extrabold text-emerald-700 mt-1 tabular-nums">
            {m.recovered_carts ?? 0}
          </div>
          <div className="text-[11px] text-emerald-700 mt-0.5 tabular-nums">
            Recovery: {m.cart_recovery_rate_pct ?? 0}%
          </div>
        </div>

        <div className="bg-white rounded-2xl p-4 border border-emerald-900/10">
          <div className="text-[11px] font-bold text-emerald-800/70 uppercase">Recovered Value</div>
          <div className="text-2xl font-extrabold text-[#133224] mt-1 tabular-nums">
            ₹{(m.recovered_order_value_inr ?? 0).toFixed(0)}
          </div>
          <div className="text-[11px] text-emerald-800/70 mt-0.5 tabular-nums">
            Avg: ₹{(m.average_recovered_order_value_inr ?? 0).toFixed(0)}
          </div>
        </div>

        <div className="bg-white rounded-2xl p-4 border border-emerald-900/10">
          <div className="text-[11px] font-bold text-emerald-800/70 uppercase">Incremental Lift</div>
          <div className="text-2xl font-extrabold text-emerald-700 mt-1 tabular-nums">
            {holdout.incremental_conversion_lift_pct ?? 0}%
          </div>
          <div className="text-[11px] text-emerald-800/70 mt-0.5 tabular-nums">
            Rev Lift: ₹{(holdout.incremental_revenue_inr ?? 0).toFixed(0)}
          </div>
        </div>

        <div className="bg-white rounded-2xl p-4 border border-emerald-900/10">
          <div className="text-[11px] font-bold text-emerald-800/70 uppercase">Payment Failures</div>
          <div className="text-2xl font-extrabold text-rose-700 mt-1 tabular-nums">
            {m.payment_failure_count ?? 0}
          </div>
          <div className="text-[11px] text-emerald-800/70 mt-0.5">
            Pending Approval: {overview?.campaign_summary?.pending_approval ?? 0}
          </div>
        </div>
      </div>

      {/* Funnel + Reason Distribution + Holdout Panel */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* Funnel */}
        <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
          <div className="flex items-center gap-2 text-sm font-bold text-[#133224]">
            <TrendingUp className="w-4 h-4 text-emerald-700" />
            Conversion &amp; Recovery Funnel
          </div>
          <div className="space-y-2.5">
            {funnel.map((step) => (
              <div key={step.stage} className="space-y-1">
                <div className="flex justify-between text-xs font-semibold text-emerald-950">
                  <span>{step.stage}</span>
                  <span className="tabular-nums">{step.count}</span>
                </div>
                <div className="h-2 rounded-full bg-stone-100 overflow-hidden">
                  <div
                    className="h-full rounded-full bg-emerald-600 transition-all"
                    style={{ width: `${Math.min(100, Math.round((step.count / maxFunnel) * 100))}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Reason Distribution */}
        <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
          <div className="flex items-center gap-2 text-sm font-bold text-[#133224]">
            <Sparkles className="w-4 h-4 text-emerald-700" />
            Top Suspected Abandonment Reasons
          </div>
          {reasons.length === 0 ? (
            <p className="text-xs text-emerald-800/65 py-6 text-center">
              No investigated abandonments in the selected window yet.
            </p>
          ) : (
            <div className="space-y-2.5">
              {reasons.map((r) => (
                <div key={r.reason} className="space-y-1">
                  <div className="flex justify-between text-xs font-semibold text-emerald-950">
                    <span>{r.reason.replace(/_/g, ' ')}</span>
                    <span className="tabular-nums">{r.count}</span>
                  </div>
                  <div className="h-2 rounded-full bg-amber-50 overflow-hidden">
                    <div
                      className="h-full rounded-full bg-amber-600"
                      style={{ width: `${Math.min(100, Math.round((r.count / maxReason) * 100))}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Holdout Experiment Card */}
        <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm font-bold text-[#133224]">
              <ShieldCheck className="w-4 h-4 text-emerald-700" />
              Holdout Incrementality ({holdout.holdout_pct_configured ?? 20}%)
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2.5 text-xs">
            <div className="p-3 rounded-2xl bg-emerald-50 border border-emerald-200">
              <div className="text-emerald-800/75 font-semibold">Treatment Group</div>
              <div className="text-lg font-extrabold text-emerald-950 tabular-nums">
                {holdout.treatment_conversion_pct ?? 0}%
              </div>
              <div className="text-[11px] text-emerald-800">
                {holdout.treatment_recovered ?? 0}/{holdout.treatment_carts ?? 0} converted
              </div>
            </div>
            <div className="p-3 rounded-2xl bg-stone-50 border border-stone-200">
              <div className="text-stone-600 font-semibold">Holdout Control</div>
              <div className="text-lg font-extrabold text-stone-900 tabular-nums">
                {holdout.holdout_conversion_pct ?? 0}%
              </div>
              <div className="text-[11px] text-stone-600">
                {holdout.holdout_recovered ?? 0}/{holdout.holdout_carts ?? 0} organic
              </div>
            </div>
          </div>
          <div className="p-3 rounded-2xl bg-[#FAF6EA] border border-emerald-900/10 text-xs space-y-1">
            <div className="flex justify-between">
              <span className="text-emerald-900/75">Discount Cost</span>
              <span className="font-bold tabular-nums">₹{(holdout.discount_cost_inr ?? 0).toFixed(2)}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-emerald-900/75">Est. Incremental Margin</span>
              <span className="font-bold text-emerald-700 tabular-nums">
                ₹{(holdout.estimated_incremental_contribution_margin_inr ?? 0).toFixed(2)}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Sub-Section Switcher */}
      <div className="flex flex-wrap gap-2 bg-white p-1.5 rounded-2xl border border-emerald-900/10">
        {[
          { id: 'carts', label: `Abandoned Carts (${carts.length})`, icon: Search },
          {
            id: 'campaigns',
            label: `Campaigns & Approvals (${campaigns.length})`,
            icon: Bot,
          },
          { id: 'settings', label: 'Agent Controls & Safeguards', icon: Settings },
          { id: 'logs', label: `Agent Execution Logs (${logs.length})`, icon: Activity },
        ].map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => setSubSection(item.id as SubSection)}
            className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-bold transition-colors ${
              subSection === item.id
                ? 'bg-[#133224] text-[#9AE633]'
                : 'text-emerald-900 hover:bg-emerald-50'
            }`}
          >
            <item.icon className="w-3.5 h-3.5" />
            {item.label}
          </button>
        ))}
      </div>

      {/* SUBSECTION 1: ABANDONED CARTS TABLE */}
      {subSection === 'carts' && (
        <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3 className="text-sm font-bold text-[#133224]">Detected Abandoned Carts</h3>
            <div className="flex flex-wrap gap-2 text-xs">
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="px-3 py-1.5 rounded-xl border border-emerald-900/15 bg-white"
              >
                <option value="">All Statuses</option>
                <option value="ABANDONED">Abandoned</option>
                <option value="RECOVERY_IN_PROGRESS">Recovery In Progress</option>
                <option value="RECOVERED">Recovered</option>
              </select>
              <select
                value={reasonFilter}
                onChange={(e) => setReasonFilter(e.target.value)}
                className="px-3 py-1.5 rounded-xl border border-emerald-900/15 bg-white"
              >
                <option value="">All Suspected Reasons</option>
                <option value="DELIVERY_COST_SENSITIVITY">Delivery Cost Sensitivity</option>
                <option value="PAYMENT_FAILURE">Payment Failure</option>
                <option value="PRODUCT_UNAVAILABLE">Product Unavailable</option>
                <option value="DELIVERY_TIME_CONCERN">Delivery Time Concern</option>
                <option value="PRICE_SENSITIVITY">Price Sensitivity</option>
                <option value="GENERAL_BROWSING">General Browsing</option>
              </select>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-emerald-900/10 text-emerald-800/70 uppercase text-[11px]">
                  <th className="py-2.5 pr-3">Cart Ref</th>
                  <th className="py-2.5 pr-3">Customer</th>
                  <th className="py-2.5 pr-3">Items / Stage</th>
                  <th className="py-2.5 pr-3">Value</th>
                  <th className="py-2.5 pr-3">Suspected Reason</th>
                  <th className="py-2.5 pr-3">Group</th>
                  <th className="py-2.5 pr-3">Status</th>
                  <th className="py-2.5 text-right">Inspect</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-emerald-900/5">
                {carts.length === 0 ? (
                  <tr>
                    <td colSpan={8} className="py-8 text-center text-emerald-800/60">
                      No abandoned carts recorded for the current filters.
                    </td>
                  </tr>
                ) : (
                  carts.map((c) => (
                    <tr key={c.id} className="hover:bg-emerald-50/40">
                      <td className="py-3 pr-3 font-bold text-[#133224]">{c.cart_ref}</td>
                      <td className="py-3 pr-3">{c.customer_name}</td>
                      <td className="py-3 pr-3 max-w-[220px]">
                        <div className="truncate font-medium">{c.product_summary}</div>
                        <div className="text-[11px] text-emerald-800/70">Stage: {c.last_checkout_stage}</div>
                      </td>
                      <td className="py-3 pr-3 font-bold tabular-nums">₹{Number(c.cart_value).toFixed(0)}</td>
                      <td className="py-3 pr-3">
                        <span className="px-2 py-0.5 rounded-full bg-amber-50 border border-amber-200 text-amber-900 font-semibold">
                          {c.suspected_reason.replace(/_/g, ' ')}
                        </span>
                        <span className="ml-1 text-[11px] text-emerald-800/70 tabular-nums">
                          {Math.round((c.confidence_score || 0) * 100)}%
                        </span>
                      </td>
                      <td className="py-3 pr-3">
                        <span
                          className={`px-2 py-0.5 rounded-full font-bold uppercase text-[10px] ${
                            c.holdout_group === 'holdout'
                              ? 'bg-stone-100 text-stone-700'
                              : 'bg-emerald-100 text-emerald-800'
                          }`}
                        >
                          {c.holdout_group}
                        </span>
                      </td>
                      <td className="py-3 pr-3">
                        <span
                          className={`px-2 py-0.5 rounded-full font-bold text-[10px] ${
                            c.lifecycle_status === 'RECOVERED'
                              ? 'bg-emerald-700 text-white'
                              : 'bg-amber-100 text-amber-900'
                          }`}
                        >
                          {c.lifecycle_status}
                        </span>
                      </td>
                      <td className="py-3 text-right">
                        <button
                          type="button"
                          onClick={() => handleOpenCartDetail(c.id)}
                          className="px-3 py-1.5 rounded-xl bg-[#133224] text-[#9AE633] font-bold hover:bg-[#1e4b36]"
                        >
                          Inspect AI
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* SUBSECTION 2: CAMPAIGNS & APPROVAL QUEUE */}
      {subSection === 'campaigns' && (
        <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
          <h3 className="text-sm font-bold text-[#133224]">
            Recovery Campaigns &amp; Admin Discount Approval Queue
          </h3>
          {campaigns.length === 0 ? (
            <p className="text-xs text-emerald-800/60 py-8 text-center">No recovery campaigns created yet.</p>
          ) : (
            <div className="space-y-3">
              {campaigns.map((camp) => (
                <div
                  key={camp.id}
                  className="p-4 rounded-2xl border border-emerald-900/10 bg-[#FAF6EA]/60 flex flex-col md:flex-row md:items-center justify-between gap-4"
                >
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-bold text-[#133224]">{camp.campaign_name}</span>
                      <span className="px-2 py-0.5 rounded-full bg-white border border-emerald-900/15 text-[10px] font-bold uppercase">
                        {camp.status.replace(/_/g, ' ')}
                      </span>
                      {camp.coupon_code && (
                        <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-900 text-[11px] font-extrabold">
                          Code: {camp.coupon_code} ({camp.discount_pct}% / ₹{camp.discount_amount_inr})
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-emerald-900/80">{camp.template_body}</p>
                    <div className="text-[11px] text-emerald-800/70">
                      Target Reason: {camp.target_reason} • Est. Margin After Discount: ₹
                      {Number(camp.expected_margin_after_discount_inr || 0).toFixed(2)}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    {camp.status === 'draft_pending_approval' && (
                      <>
                        <button
                          type="button"
                          onClick={() => handleCampaignDecision(camp.id, 'approve')}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-emerald-700 text-white text-xs font-bold"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          Approve &amp; Send
                        </button>
                        <button
                          type="button"
                          onClick={() => handleCampaignDecision(camp.id, 'reject')}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-rose-50 text-rose-700 border border-rose-200 text-xs font-bold"
                        >
                          <XCircle className="w-3.5 h-3.5" />
                          Reject
                        </button>
                      </>
                    )}
                    {(camp.status === 'approved' || camp.status === 'active') && (
                      <button
                        type="button"
                        onClick={() => handleCampaignDecision(camp.id, 'pause')}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-amber-100 text-amber-900 text-xs font-bold"
                      >
                        <PauseCircle className="w-3.5 h-3.5" />
                        Pause
                      </button>
                    )}
                    {camp.status === 'paused' && (
                      <button
                        type="button"
                        onClick={() => handleCampaignDecision(camp.id, 'resume')}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-emerald-700 text-white text-xs font-bold"
                      >
                        <Play className="w-3.5 h-3.5" />
                        Resume
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* SUBSECTION 3: SETTINGS & SAFEGUARDS */}
      {subSection === 'settings' && settingsForm && (
        <form
          onSubmit={handleSaveSettings}
          className="bg-white rounded-3xl p-6 border border-emerald-900/10 space-y-4"
        >
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-[#133224]">
              Autonomous Recovery Safeguards &amp; Margin Rules
            </h3>
            <button
              type="submit"
              disabled={savingSettings}
              className="px-5 py-2 rounded-full bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-bold disabled:opacity-60"
            >
              {savingSettings ? 'Saving...' : 'Save Agent Settings'}
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 text-xs">
            <div>
              <label className="font-bold block mb-1">Operating Mode</label>
              <select
                value={settingsForm.cart_recovery_agent_mode}
                onChange={(e) =>
                  setSettingsForm({ ...settingsForm, cart_recovery_agent_mode: e.target.value })
                }
                className="w-full px-3 py-2 rounded-xl border border-emerald-900/15 bg-white"
              >
                <option value="disabled">Disabled</option>
                <option value="ai_assisted">AI-Assisted (Human Approval for Offers)</option>
                <option value="semi_autonomous">Semi-Autonomous (Auto Small Offers)</option>
              </select>
            </div>

            <div>
              <label className="font-bold block mb-1">Abandonment Inactivity Threshold (mins)</label>
              <input
                type="number"
                min={1}
                value={settingsForm.cart_abandonment_minutes}
                onChange={(e) =>
                  setSettingsForm({ ...settingsForm, cart_abandonment_minutes: e.target.value })
                }
                className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
              />
            </div>

            <div>
              <label className="font-bold block mb-1">Reminder 1 Delay (mins)</label>
              <input
                type="number"
                min={1}
                value={settingsForm.cart_first_reminder_minutes}
                onChange={(e) =>
                  setSettingsForm({ ...settingsForm, cart_first_reminder_minutes: e.target.value })
                }
                className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
              />
            </div>

            <div>
              <label className="font-bold block mb-1">Reminder 2 Delay (hours)</label>
              <input
                type="number"
                min={1}
                value={settingsForm.cart_second_reminder_hours}
                onChange={(e) =>
                  setSettingsForm({ ...settingsForm, cart_second_reminder_hours: e.target.value })
                }
                className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
              />
            </div>

            <div>
              <label className="font-bold block mb-1">Max Daily Notifications Cap</label>
              <input
                type="number"
                min={1}
                value={settingsForm.cart_max_daily_notifications}
                onChange={(e) =>
                  setSettingsForm({ ...settingsForm, cart_max_daily_notifications: e.target.value })
                }
                className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
              />
            </div>

            <div>
              <label className="font-bold block mb-1">Holdout Control Group (%)</label>
              <input
                type="number"
                min={0}
                max={50}
                value={settingsForm.cart_holdout_pct}
                onChange={(e) =>
                  setSettingsForm({ ...settingsForm, cart_holdout_pct: e.target.value })
                }
                className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
              />
            </div>

            <div>
              <label className="font-bold block mb-1">Max Discount Ceiling (%)</label>
              <input
                type="number"
                min={0}
                max={50}
                value={settingsForm.cart_max_discount_pct}
                onChange={(e) =>
                  setSettingsForm({ ...settingsForm, cart_max_discount_pct: e.target.value })
                }
                className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
              />
            </div>

            <div>
              <label className="font-bold block mb-1">Auto-Approve Discount Cap (%)</label>
              <input
                type="number"
                min={0}
                max={30}
                value={settingsForm.cart_auto_approve_discount_pct}
                onChange={(e) =>
                  setSettingsForm({
                    ...settingsForm,
                    cart_auto_approve_discount_pct: e.target.value,
                  })
                }
                className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
              />
            </div>

            <div>
              <label className="font-bold block mb-1">Min Order Value for Discount (₹)</label>
              <input
                type="number"
                min={0}
                value={settingsForm.cart_min_order_for_discount_inr}
                onChange={(e) =>
                  setSettingsForm({
                    ...settingsForm,
                    cart_min_order_for_discount_inr: e.target.value,
                  })
                }
                className="w-full px-3 py-2 rounded-xl border border-emerald-900/15"
              />
            </div>
          </div>
        </form>
      )}

      {/* SUBSECTION 4: EXECUTION LOGS */}
      {subSection === 'logs' && (
        <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
          <h3 className="text-sm font-bold text-[#133224]">Sanitized Agent Execution Audit Logs</h3>
          <div className="space-y-2 max-h-[420px] overflow-y-auto">
            {logs.length === 0 ? (
              <p className="text-xs text-emerald-800/60 py-6 text-center">No execution logs recorded yet.</p>
            ) : (
              logs.map((l) => (
                <div key={l.id} className="p-3 rounded-2xl border border-emerald-900/10 bg-stone-50/70 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-bold text-[#133224]">
                      {l.trigger_event} → {l.action_executed}
                    </span>
                    <span className="text-[11px] text-emerald-800/70">
                      {l.model_used || 'deterministic'} • {new Date(l.created_at).toLocaleString()}
                    </span>
                  </div>
                  <div className="text-emerald-900/80 mt-1">{l.summary}</div>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* DETAIL MODAL: OBSERVED FACTS vs AI HYPOTHESIS */}
      {selectedCartDetail && (
        <div className="fixed inset-0 z-50 bg-emerald-950/60 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-3xl max-w-3xl w-full p-6 shadow-2xl border border-emerald-900/15 max-h-[90vh] overflow-y-auto space-y-5">
            <div className="flex items-start justify-between gap-3 pb-3 border-b border-emerald-900/10">
              <div>
                <div className="text-xs font-bold uppercase text-emerald-700">
                  {selectedCartDetail.cart.cart_ref} • {selectedCartDetail.cart.lifecycle_status}
                </div>
                <h3 className="text-xl font-bold text-[#133224]">
                  {selectedCartDetail.cart.customer_name} — ₹{selectedCartDetail.cart.cart_value}
                </h3>
                <div className="text-xs text-emerald-800/75 mt-0.5">
                  {selectedCartDetail.cart.product_summary}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={reinvestigating}
                  onClick={() => handleReinvestigate(selectedCartDetail.cart.id)}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-emerald-700 text-white text-xs font-bold disabled:opacity-60"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  {reinvestigating ? 'Investigating...' : 'Re-Run Gemini Investigation'}
                </button>
                <button
                  type="button"
                  onClick={() => setSelectedCartDetail(null)}
                  className="p-2 rounded-full bg-stone-100 hover:bg-stone-200"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {/* Left: Observed Facts */}
              <div className="p-4 rounded-2xl bg-emerald-50/60 border border-emerald-200 space-y-2">
                <div className="flex items-center gap-1.5 text-xs font-extrabold uppercase text-emerald-900">
                  <CheckCircle2 className="w-4 h-4 text-emerald-700" />
                  Observed Telemetry Facts
                </div>
                <ul className="space-y-1.5 text-xs text-emerald-950 list-disc pl-4">
                  {(selectedCartDetail.investigation.observed_facts || []).map((f: string, idx: number) => (
                    <li key={idx}>{f}</li>
                  ))}
                </ul>
              </div>

              {/* Right: AI Hypothesis */}
              <div className="p-4 rounded-2xl bg-amber-50/70 border border-amber-200 space-y-2">
                <div className="flex items-center justify-between text-xs font-extrabold uppercase text-amber-950">
                  <span className="flex items-center gap-1.5">
                    <AlertCircle className="w-4 h-4 text-amber-700" />
                    AI Hypothesis ({selectedCartDetail.investigation.model_version})
                  </span>
                  <span>{Math.round((selectedCartDetail.investigation.confidence_score || 0) * 100)}%</span>
                </div>
                <div className="text-xs font-bold text-[#133224]">
                  {selectedCartDetail.investigation.suspected_reason} → Strategy:{' '}
                  {selectedCartDetail.investigation.recommended_strategy}
                </div>
                <p className="text-xs text-amber-950/85 leading-relaxed">
                  {selectedCartDetail.investigation.ai_hypothesis_summary}
                </p>
                {selectedCartDetail.investigation.alternative_explanations?.length > 0 && (
                  <div className="text-[11px] text-amber-900/80 pt-1">
                    Alternatives: {selectedCartDetail.investigation.alternative_explanations.join(' • ')}
                  </div>
                )}
              </div>
            </div>

            {/* Journey Timeline & Actions */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="space-y-2">
                <div className="text-xs font-bold uppercase text-emerald-900">Customer Journey Timeline</div>
                <div className="space-y-1.5 max-h-48 overflow-y-auto pr-1">
                  {(selectedCartDetail.journey_events || []).map((ev: any) => (
                    <div
                      key={ev.event_id}
                      className="p-2.5 rounded-xl bg-stone-50 border border-emerald-900/10 text-xs flex justify-between gap-2"
                    >
                      <span className="font-semibold text-[#133224]">{ev.event_type}</span>
                      <span className="text-[11px] text-emerald-800/70 flex items-center gap-1 shrink-0">
                        <Clock className="w-3 h-3" />
                        {new Date(ev.created_at).toLocaleTimeString()}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="space-y-2">
                <div className="text-xs font-bold uppercase text-emerald-900">Recovery Actions &amp; Feedback</div>
                <div className="space-y-2 max-h-48 overflow-y-auto pr-1">
                  {(selectedCartDetail.recovery_actions || []).map((act: any) => (
                    <div key={act.id} className="p-2.5 rounded-xl bg-emerald-50/50 border border-emerald-200 text-xs">
                      <div className="flex justify-between font-bold text-[#133224]">
                        <span>
                          Step {act.reminder_step}: {act.action_type}
                        </span>
                        <span className="uppercase text-[10px]">{act.execution_status}</span>
                      </div>
                      <div className="text-[11px] text-emerald-900/80 mt-0.5">{act.message_body}</div>
                    </div>
                  ))}
                  {(selectedCartDetail.feedback || []).map((fb: any) => (
                    <div key={fb.id} className="p-2.5 rounded-xl bg-amber-50 border border-amber-200 text-xs">
                      <div className="font-bold text-amber-950">Feedback: {fb.selected_reason}</div>
                      {fb.optional_comment && (
                        <div className="text-[11px] text-amber-900/80">{fb.optional_comment}</div>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
