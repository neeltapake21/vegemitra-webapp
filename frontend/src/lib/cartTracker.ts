import { apiRequest, getToken } from './api';

const GUEST_SID_KEY = 'vegmitra_guest_sid';
const GUEST_OPT_OUT_KEY = 'vegmitra_recovery_opt_out';

export function getOrCreateGuestSessionId(): string {
  let sid = localStorage.getItem(GUEST_SID_KEY);
  if (!sid || sid.length < 8) {
    sid = `vm_sess_${Math.random().toString(36).slice(2, 10)}${Date.now().toString(36)}`;
    localStorage.setItem(GUEST_SID_KEY, sid);
  }
  return sid;
}

export function getDeviceCategory(): 'mobile' | 'desktop' {
  if (typeof window === 'undefined') return 'desktop';
  return window.innerWidth < 768 ? 'mobile' : 'desktop';
}

export function isRecoveryOptedOut(): boolean {
  return localStorage.getItem(GUEST_OPT_OUT_KEY) === '1';
}

export interface TrackEventPayload {
  event_type: string;
  product_ids?: number[];
  quantities?: number[];
  prices?: number[];
  checkout_stage?: string;
  source_page?: string;
  campaign_attribution?: string;
  event_data?: Record<string, any>;
  cart_snapshot?: Record<string, any>[];
  cart_value?: number;
}

/**
 * Non-blocking customer journey tracker; never slows checkout or records credentials/OTPs.
 */
export function trackCartEvent(payload: TrackEventPayload): void {
  try {
    const sid = getOrCreateGuestSessionId();
    const token = getToken();
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      'X-Guest-Session': sid,
    };
    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }

    const eventId = `ev_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
    fetch('/api/cart-recovery/events', {
      method: 'POST',
      headers,
      keepalive: true,
      body: JSON.stringify({
        event_id: eventId,
        session_id: sid,
        device_category: getDeviceCategory(),
        source_page: payload.source_page || (typeof window !== 'undefined' ? window.location.pathname : '/'),
        ...payload,
      }),
    }).catch(() => {});
  } catch {
    // Telemetry must never interrupt shopping/checkout
  }
}

export async function mergeGuestHistoryOnLogin(): Promise<void> {
  const sid = localStorage.getItem(GUEST_SID_KEY);
  if (!sid || !getToken()) return;
  try {
    await apiRequest('/api/cart-recovery/merge-guest', {
      method: 'POST',
      body: JSON.stringify({ guest_session_id: sid, consent_confirmed: true }),
    });
  } catch {
    // Non-blocking
  }
}

export function markLocalRecoveryOptOut(): void {
  localStorage.setItem(GUEST_OPT_OUT_KEY, '1');
}
