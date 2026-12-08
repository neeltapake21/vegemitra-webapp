import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  Bot,
  CheckCircle2,
  Cpu,
  KeyRound,
  Play,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sliders,
  XCircle,
} from 'lucide-react';
import { apiRequest } from '../lib/api';

export const AdminAIControlCenter: React.FC = () => {
  const [data, setData] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [approvalNotes, setApprovalNotes] = useState<Record<number, string>>({});
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');

  const loadData = useCallback(async () => {
    try {
      const res = await apiRequest('/api/ai/control-center');
      setData(res);
    } catch (e: any) {
      setErr(e.message || 'Could not load AI Control Center.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleModeChange = async (mode: string) => {
    setErr('');
    setMsg('');
    try {
      const res = await apiRequest<{ message: string }>('/api/ai/operating-mode', {
        method: 'POST',
        body: JSON.stringify({ mode }),
      });
      setMsg(res.message);
      await loadData();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleToggleAgent = async (slug: string, isEnabled: boolean) => {
    setErr('');
    setMsg('');
    try {
      await apiRequest(`/api/ai/agents/${slug}/toggle`, {
        method: 'POST',
        body: JSON.stringify({ is_enabled: !isEnabled }),
      });
      setMsg(`Agent '${slug}' ${!isEnabled ? 'enabled' : 'disabled'}.`);
      await loadData();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleRunAgent = async (slug: string) => {
    setErr('');
    setMsg('');
    try {
      const res = await apiRequest<{ result: any }>(`/api/ai/agents/${slug}/run`, {
        method: 'POST',
        body: JSON.stringify({ payload: {} }),
      });
      setMsg(res.result?.summary || `Executed ${slug}`);
      await loadData();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleApprovalDecision = async (id: number, decision: 'approve' | 'reject') => {
    setErr('');
    setMsg('');
    try {
      const res = await apiRequest<{ message: string }>(`/api/ai/approvals/${id}/decide`, {
        method: 'POST',
        body: JSON.stringify({ decision, note: approvalNotes[id] || '' }),
      });
      setMsg(res.message);
      await loadData();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  if (loading) {
    return <div className="h-48 rounded-3xl bg-emerald-100/50 animate-pulse" />;
  }
  if (!data) {
    return <div className="p-6 rounded-3xl bg-rose-50 text-rose-800 text-xs font-bold">{err || 'Unavailable'}</div>;
  }

  const g = data.gemini_status;
  const pendingApprovals = (data.approvals || []).filter((a: any) => a.status === 'pending');

  return (
    <div className="space-y-6">
      {/* Header + Refresh */}
      <div className="bg-[#133224] text-[#FAF6EA] rounded-3xl p-5 sm:p-6 border border-[#9AE633]/25 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-[#9AE633]">
            <Bot className="w-4 h-4" /> FreshKart / VegMitra AI Control Center
          </div>
          <h2 className="text-xl font-extrabold mt-1">
            Centralized Gemini Orchestrator, Tool Governance &amp; Human Approvals
          </h2>
          <p className="text-xs text-emerald-100/80 mt-0.5">
            Gemini provides reasoning and recommendations; verified backend rules control authentication, OTPs, payments, and permissions.
          </p>
        </div>
        <button
          type="button"
          onClick={loadData}
          className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-2xl bg-[#9AE633] hover:bg-[#8cd629] text-[#133224] text-xs font-extrabold shrink-0"
        >
          <RefreshCw className="w-3.5 h-3.5" /> Refresh Telemetry
        </button>
      </div>

      {msg && <div className="p-3 rounded-2xl bg-emerald-50 border border-emerald-300 text-emerald-900 text-xs font-semibold">{msg}</div>}
      {err && <div className="p-3 rounded-2xl bg-rose-50 border border-rose-300 text-rose-800 text-xs font-semibold">{err}</div>}

      {/* 1. Gemini Connection Status + 2. Operating Modes */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-5 bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-extrabold uppercase tracking-wider text-emerald-900 flex items-center gap-1.5">
              <Cpu className="w-4 h-4 text-emerald-700" /> Gemini API Connection Status
            </span>
            <span
              className={`px-2.5 py-0.5 rounded-full text-[11px] font-extrabold uppercase ${
                g.connection_status === 'connected'
                  ? 'bg-emerald-100 text-emerald-900'
                  : g.connection_status === 'degraded_error'
                  ? 'bg-rose-100 text-rose-800'
                  : 'bg-amber-100 text-amber-900'
              }`}
            >
              {g.connection_status.replace(/_/g, ' ')}
            </span>
          </div>

          <div className="grid grid-cols-2 gap-2.5 text-xs">
            <div className="p-3 rounded-2xl bg-[#FAFBF7] border border-emerald-900/10">
              <div className="text-emerald-800/70 text-[10px]">Configured Model</div>
              <div className="font-extrabold text-emerald-950">{g.model}</div>
            </div>
            <div className="p-3 rounded-2xl bg-[#FAFBF7] border border-emerald-900/10">
              <div className="text-emerald-800/70 text-[10px]">API Key Security</div>
              <div className="font-extrabold text-emerald-950">
                {g.configured ? 'Configured (Backend Only)' : 'Fallback Deterministic'}
              </div>
            </div>
            <div className="p-3 rounded-2xl bg-[#FAFBF7] border border-emerald-900/10">
              <div className="text-emerald-800/70 text-[10px]">Requests (OK / Fail)</div>
              <div className="font-extrabold text-emerald-950 tabular-nums">
                {g.total_requests} ({g.successful_requests} / {g.failed_requests})
              </div>
            </div>
            <div className="p-3 rounded-2xl bg-[#FAFBF7] border border-emerald-900/10">
              <div className="text-emerald-800/70 text-[10px]">Tokens / Est. Cost</div>
              <div className="font-extrabold text-emerald-950 tabular-nums">
                {g.total_tokens_used} tok (~${g.estimated_cost_usd})
              </div>
            </div>
          </div>

          {g.last_error && (
            <div className="p-2.5 rounded-xl bg-rose-50 border border-rose-200 text-[11px] text-rose-800">
              Last API Error: {g.last_error}
            </div>
          )}
          <div className="text-[11px] text-emerald-800/70">
            Last success: {g.last_success_at ? new Date(g.last_success_at).toLocaleString() : 'Not called yet (deterministic fallback active when unconfigured)'}
          </div>
        </div>

        <div className="lg:col-span-7 bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
          <div className="text-xs font-extrabold uppercase tracking-wider text-emerald-900 flex items-center gap-1.5">
            <Sliders className="w-4 h-4 text-emerald-700" /> Agent Operating Mode (Audit-Logged)
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            {(data.operating_modes_available || []).map((m: any) => {
              const active = data.operating_mode === m.id;
              return (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => handleModeChange(m.id)}
                  className={`text-left p-3.5 rounded-2xl border transition-all ${
                    active
                      ? 'bg-[#133224] text-[#FAF6EA] border-[#133224]'
                      : 'bg-[#FAFBF7] hover:bg-emerald-50 border-emerald-900/15 text-emerald-950'
                  }`}
                >
                  <div className={`text-xs font-extrabold ${active ? 'text-[#9AE633]' : 'text-emerald-950'}`}>
                    {active ? `✓ ${m.label}` : m.label}
                  </div>
                  <div className={`text-[11px] mt-0.5 ${active ? 'text-emerald-100/80' : 'text-emerald-800/75'}`}>
                    {m.detail}
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* 3. Six Specialized Agents Grid */}
      <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-4">
        <div className="text-sm font-extrabold text-emerald-950 flex items-center gap-2">
          <Activity className="w-4 h-4 text-emerald-700" /> Registered AI Agents (6 Specialized Operational Modules)
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
          {(data.agents || []).map((a: any) => (
            <div key={a.slug} className="p-4 rounded-2xl bg-[#FAFBF7] border border-emerald-900/10 space-y-2.5 flex flex-col justify-between">
              <div className="space-y-1.5">
                <div className="flex items-start justify-between gap-2">
                  <div className="font-extrabold text-xs text-emerald-950">{a.name}</div>
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase shrink-0 ${
                      a.is_enabled ? 'bg-emerald-100 text-emerald-900' : 'bg-stone-200 text-stone-700'
                    }`}
                  >
                    {a.operational_state}
                  </span>
                </div>
                <p className="text-[11px] text-emerald-900/75 leading-snug">{a.description}</p>
                <div className="text-[11px] text-emerald-950 font-semibold tabular-nums">
                  Tasks: {a.tasks_processed} • OK: {a.successful_actions} • Fail: {a.failed_actions}
                </div>
                {a.last_executed_at && (
                  <div className="text-[10px] text-emerald-800/65">
                    Last run: {new Date(a.last_executed_at).toLocaleString()}
                  </div>
                )}
              </div>

              <div className="flex flex-wrap gap-2 pt-2 border-t border-emerald-900/10">
                <button
                  type="button"
                  onClick={() => handleToggleAgent(a.slug, a.is_enabled)}
                  className={`px-3 py-1.5 rounded-xl text-[11px] font-bold ${
                    a.is_enabled
                      ? 'bg-rose-50 text-rose-800 border border-rose-200 hover:bg-rose-100'
                      : 'bg-emerald-700 text-white hover:bg-emerald-800'
                  }`}
                >
                  {a.is_enabled ? 'Disable' : 'Enable'}
                </button>
                {(a.slug === 'business_intelligence' || a.slug === 'customer_retention') && a.is_enabled && (
                  <button
                    type="button"
                    onClick={() => handleRunAgent(a.slug)}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-white border border-emerald-300 text-emerald-950 text-[11px] font-bold hover:bg-emerald-50"
                  >
                    <Play className="w-3 h-3" /> Run Now
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* 4. Human Approval Queue */}
      <div className="bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
        <div className="flex items-center justify-between">
          <div className="text-sm font-extrabold text-emerald-950 flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 text-amber-600" /> Human Approval Queue ({pendingApprovals.length} Pending)
          </div>
          <span className="text-[11px] text-emerald-800/70">
            Refunds, payouts, major discounts (&gt;12%), price edits &amp; account actions require Admin confirmation.
          </span>
        </div>

        {(data.approvals || []).length === 0 ? (
          <p className="text-xs text-emerald-800/70">No sensitive approval requests queued yet.</p>
        ) : (
          <div className="space-y-2.5">
            {(data.approvals || []).map((req: any) => (
              <div
                key={req.id}
                className={`p-4 rounded-2xl border text-xs space-y-2 ${
                  req.status === 'pending'
                    ? 'bg-amber-50/70 border-amber-300'
                    : 'bg-[#FAFBF7] border-emerald-900/10'
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-extrabold text-emerald-950">#{req.id} • {req.title}</span>
                    <span className="ml-2 px-2 py-0.5 rounded-full bg-white border border-emerald-900/15 text-[10px] font-bold uppercase">
                      {req.action_type}
                    </span>
                  </div>
                  <span
                    className={`px-2.5 py-0.5 rounded-full text-[10px] font-extrabold uppercase ${
                      req.status === 'pending'
                        ? 'bg-amber-200 text-amber-950'
                        : req.status === 'executed' || req.status === 'approved'
                        ? 'bg-emerald-100 text-emerald-900'
                        : 'bg-rose-100 text-rose-800'
                    }`}
                  >
                    {req.status}
                  </span>
                </div>
                <p className="text-emerald-900/80">{req.description}</p>
                {req.status === 'pending' && (
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <input
                      type="text"
                      placeholder="Optional Admin review note..."
                      value={approvalNotes[req.id] || ''}
                      onChange={(e) => setApprovalNotes({ ...approvalNotes, [req.id]: e.target.value })}
                      className="flex-1 min-w-[180px] px-3 py-1.5 rounded-xl border border-amber-300 bg-white text-xs"
                    />
                    <button
                      type="button"
                      onClick={() => handleApprovalDecision(req.id, 'approve')}
                      className="inline-flex items-center gap-1 px-3.5 py-1.5 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white font-bold"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" /> Approve &amp; Execute
                    </button>
                    <button
                      type="button"
                      onClick={() => handleApprovalDecision(req.id, 'reject')}
                      className="inline-flex items-center gap-1 px-3.5 py-1.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-bold"
                    >
                      <XCircle className="w-3.5 h-3.5" /> Reject
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* 5. Agent Execution Audit Logs + OTP Security Audit Stream */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-8 bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
          <div className="text-sm font-extrabold text-emerald-950 flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-emerald-700" /> Agent Execution Audit Logs (Secrets Redacted)
          </div>
          {(data.execution_logs || []).length === 0 ? (
            <p className="text-xs text-emerald-800/70">No agent executions logged yet.</p>
          ) : (
            <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
              {(data.execution_logs || []).map((l: any) => (
                <div key={l.id} className="p-3 rounded-2xl bg-[#FAFBF7] border border-emerald-900/10 text-xs space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-extrabold text-emerald-950">
                      [{l.agent_slug}] {l.trigger_event} → {l.action_executed}
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-900 text-[10px] font-bold uppercase">
                      {l.execution_result} • {l.operating_mode}
                    </span>
                  </div>
                  <p className="text-emerald-900/80">{l.summary}</p>
                  <div className="text-[10px] text-emerald-800/65 flex flex-wrap gap-3">
                    <span>Tool: {l.tool_name || 'none'}</span>
                    <span>Approval: {l.approval_status}</span>
                    <span>{new Date(l.created_at).toLocaleString()}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-4 bg-white rounded-3xl p-5 border border-emerald-900/10 space-y-3">
          <div className="text-sm font-extrabold text-emerald-950 flex items-center gap-2">
            <KeyRound className="w-4 h-4 text-sky-700" /> OTP Security Audit Log
          </div>
          {(data.otp_audit_logs || []).length === 0 ? (
            <p className="text-xs text-emerald-800/70">No OTP events audited yet.</p>
          ) : (
            <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
              {(data.otp_audit_logs || []).map((o: any) => (
                <div key={o.id} className="p-2.5 rounded-xl bg-sky-50/70 border border-sky-200 text-[11px]">
                  <div className="font-bold text-sky-950 uppercase">
                    {o.otp_stage} • {o.event_type} (Order #{o.order_id})
                  </div>
                  <div className="text-sky-900/80">{o.detail}</div>
                  <div className="text-[10px] text-sky-800/60">{new Date(o.created_at).toLocaleTimeString()}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
