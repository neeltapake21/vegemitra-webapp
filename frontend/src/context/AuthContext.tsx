import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { apiRequest, getToken, setToken, SystemStatus, UserSummary } from '../lib/api';
import { mergeGuestHistoryOnLogin } from '../lib/cartTracker';

interface NotificationItem {
  id: number;
  title: string;
  message: string;
  event_type: string;
  order_id?: number | null;
  is_read: boolean;
  created_at: string;
}

interface AuthContextValue {
  user: UserSummary | null;
  partnerStatus: string | null;
  loading: boolean;
  systemStatus: SystemStatus | null;
  selectedLocality: string;
  setSelectedLocality: (loc: string) => void;
  notifications: NotificationItem[];
  unreadCount: number;
  refreshNotifications: () => Promise<void>;
  markAllNotificationsRead: () => Promise<void>;
  loginWithToken: (token: string, user: UserSummary, partnerStatus?: string | null) => void;
  refreshMe: () => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<UserSummary | null>(null);
  const [partnerStatus, setPartnerStatus] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [systemStatus, setSystemStatus] = useState<SystemStatus | null>(null);
  const [selectedLocality, setSelectedLocalityState] = useState<string>(
    () => localStorage.getItem('vegmitra_locality') || 'Kothrud, Pune'
  );
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);

  const setSelectedLocality = (loc: string) => {
    setSelectedLocalityState(loc);
    localStorage.setItem('vegmitra_locality', loc);
  };

  const refreshNotifications = useCallback(async () => {
    if (!getToken()) {
      setNotifications([]);
      setUnreadCount(0);
      return;
    }
    try {
      const data = await apiRequest<{ unread_count: number; notifications: NotificationItem[] }>(
        '/api/notifications'
      );
      setNotifications(data.notifications);
      setUnreadCount(data.unread_count);
    } catch {
      // ignore transient errors
    }
  }, []);

  const markAllNotificationsRead = async () => {
    try {
      await apiRequest('/api/notifications/read-all', { method: 'POST' });
      setUnreadCount(0);
      setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
    } catch {
      // ignore
    }
  };

  const refreshMe = useCallback(async () => {
    const token = getToken();
    if (!token) {
      setUser(null);
      setPartnerStatus(null);
      setLoading(false);
      return;
    }
    try {
      const data = await apiRequest<{ user: UserSummary; partner_status: string | null }>('/api/auth/me');
      setUser(data.user);
      setPartnerStatus(data.partner_status);
    } catch {
      setToken(null);
      setUser(null);
      setPartnerStatus(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    apiRequest<SystemStatus>('/api/system-status')
      .then(setSystemStatus)
      .catch(() => {});
    refreshMe();
  }, [refreshMe]);

  useEffect(() => {
    if (!user) return;
    if (user.role === 'customer') {
      mergeGuestHistoryOnLogin();
    }
    refreshNotifications();

    const token = getToken();
    if (!token) return;

    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${proto}//${window.location.host}/ws/notifications?token=${encodeURIComponent(token)}`;
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(wsUrl);
      ws.onmessage = (evt) => {
        try {
          const payload = JSON.parse(evt.data);
          if (payload?.type === 'location_update') {
            window.dispatchEvent(new CustomEvent('vegmitra:location-update', { detail: payload }));
            return;
          }
        } catch {
          // ignore non-json
        }
        refreshNotifications();
        window.dispatchEvent(new CustomEvent('vegmitra:realtime-update'));
      };
    } catch {
      // fallback polling handles updates
    }
    return () => {
      if (ws) ws.close();
    };
  }, [user, refreshNotifications]);

  const loginWithToken = (token: string, u: UserSummary, pStatus?: string | null) => {
    setToken(token);
    setUser(u);
    setPartnerStatus(pStatus ?? null);
  };

  const logout = () => {
    setToken(null);
    setUser(null);
    setPartnerStatus(null);
    setNotifications([]);
    setUnreadCount(0);
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        partnerStatus,
        loading,
        systemStatus,
        selectedLocality,
        setSelectedLocality,
        notifications,
        unreadCount,
        refreshNotifications,
        markAllNotificationsRead,
        loginWithToken,
        refreshMe,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
