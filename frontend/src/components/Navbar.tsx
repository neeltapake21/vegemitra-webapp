import React, { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  Bell,
  Leaf,
  LogOut,
  MapPin,
  Search,
  ShoppingBag,
  User as UserIcon,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useCart } from '../context/CartContext';
import { apiRequest, UserSummary } from '../lib/api';

interface NavbarProps {
  onOpenAuth: (mode?: 'login' | 'register') => void;
  searchQuery?: string;
  onSearchChange?: (q: string) => void;
}

export const Navbar: React.FC<NavbarProps> = ({
  onOpenAuth,
  searchQuery = '',
  onSearchChange,
}) => {
  const {
    user,
    systemStatus,
    selectedLocality,
    setSelectedLocality,
    loginWithToken,
    notifications,
    unreadCount,
    markAllNotificationsRead,
    logout,
  } = useAuth();
  const { totalCount } = useCart();
  const navigate = useNavigate();
  const location = useLocation();
  const [switchingRole, setSwitchingRole] = useState(false);

  const quickSwitchRole = async (mobile: string, route: string) => {
    setSwitchingRole(true);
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
      onOpenAuth('login');
    } finally {
      setSwitchingRole(false);
    }
  };

  const [localities, setLocalities] = useState<string[]>([
    'Kothrud, Pune',
    'Karve Nagar, Pune',
    'Baner, Pune',
    'Bavdhan, Pune',
    'Aundh, Pune',
    'Viman Nagar, Pune',
  ]);
  const [showNotifs, setShowNotifs] = useState(false);
  const [localSearch, setLocalSearch] = useState(searchQuery);

  useEffect(() => {
    setLocalSearch(searchQuery);
  }, [searchQuery]);

  useEffect(() => {
    apiRequest<{ localities: { locality: string }[] }>('/api/catalogue/localities')
      .then((d) => {
        if (d.localities?.length) setLocalities(d.localities.map((x) => x.locality));
      })
      .catch(() => {});
  }, []);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (onSearchChange) {
      onSearchChange(localSearch);
    } else {
      navigate(`/?q=${encodeURIComponent(localSearch)}#catalogue`);
    }
  };

  return (
    <header className="sticky top-0 z-40 border-b border-[#133224]/10 bg-[#FAF6EA]/95 backdrop-blur-md">
      {systemStatus?.demo_mode && (
        <div className="bg-[#133224] text-[#FAF6EA] text-xs py-1.5 px-4 text-center flex flex-wrap items-center justify-center gap-x-3 gap-y-1">
          <span className="inline-flex items-center gap-1.5 font-bold text-[#9AE633]">
            <Leaf className="w-3.5 h-3.5" /> VEGMITRA CLOUD • DEMO MODE
          </span>
          <span className="text-emerald-100/80 hidden md:inline">
            Quick Role Switch:
          </span>
          <div className="inline-flex flex-wrap items-center gap-1">
            {[
              { label: 'Riya (Customer)', mobile: '9820011001', route: '/orders', role: 'customer' },
              { label: 'Sunita (Seller)', mobile: '9820022001', route: '/prep', role: 'prep_partner' },
              { label: 'Rohan (Rider)', mobile: '9820033001', route: '/delivery', role: 'delivery_partner' },
              { label: 'Admin Cloud', mobile: '9820099001', route: '/admin', role: 'admin' },
            ].map((item) => (
              <button
                key={item.mobile}
                type="button"
                disabled={switchingRole}
                onClick={() => quickSwitchRole(item.mobile, item.route)}
                className={`px-2 py-0.5 rounded-full text-[11px] font-bold transition-colors ${
                  user?.mobile === item.mobile
                    ? 'bg-[#9AE633] text-[#133224]'
                    : 'bg-white/10 hover:bg-white/20 text-white'
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-3">
        {/* Left: Logo + Location */}
        <div className="flex items-center gap-4 min-w-0">
          <Link to="/" className="flex items-center gap-2.5 shrink-0 group">
            <div className="w-9 h-9 rounded-xl bg-[#133224] text-[#9AE633] flex items-center justify-center shadow-sm group-hover:scale-105 transition-transform border border-[#9AE633]/40">
              <Leaf className="w-5 h-5" />
            </div>
            <div>
              <span className="text-xl font-extrabold tracking-tight text-[#133224]">
                Veg<span className="text-emerald-700">Mitra</span>
              </span>
              <span className="hidden sm:block text-[10px] font-semibold text-[#133224]/70 -mt-1">
                Women-Powered Ready-to-Cook
              </span>
            </div>
          </Link>

          <div className="hidden md:flex items-center gap-1.5 bg-white border border-[#133224]/15 rounded-full px-3 py-1.5 text-xs font-semibold text-[#133224] shadow-2xs">
            <MapPin className="w-3.5 h-3.5 text-emerald-700 shrink-0" />
            <select
              aria-label="Select locality"
              value={selectedLocality}
              onChange={(e) => setSelectedLocality(e.target.value)}
              className="bg-transparent focus:outline-none cursor-pointer pr-1 font-semibold"
            >
              {localities.map((loc) => (
                <option key={loc} value={loc}>
                  {loc}
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Center: Search bar */}
        <form onSubmit={handleSearchSubmit} className="hidden lg:flex flex-1 max-w-md relative">
          <Search className="w-4 h-4 text-emerald-700/60 absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={localSearch}
            onChange={(e) => {
              setLocalSearch(e.target.value);
              if (onSearchChange) onSearchChange(e.target.value);
            }}
            placeholder="Search palak, methi, bhindi, diced potato..."
            className="w-full pl-10 pr-4 py-2 rounded-full bg-white border border-emerald-900/15 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-600/30 focus:border-emerald-600"
          />
        </form>

        {/* Right: Role Portals + Cart + Auth */}
        <nav className="flex items-center gap-2 sm:gap-3">
          <div className="hidden xl:flex items-center gap-1 text-xs font-semibold">
            {(!user || user.role === 'customer') && (
              <Link
                to="/orders"
                className={`px-3 py-1.5 rounded-full transition-colors ${
                  location.pathname.startsWith('/orders')
                    ? 'bg-emerald-100 text-emerald-900'
                    : 'text-emerald-900/75 hover:bg-emerald-50'
                }`}
              >
                Track Orders
              </Link>
            )}
            <Link
              to="/prep"
              className={`px-3 py-1.5 rounded-full transition-colors ${
                location.pathname.startsWith('/prep')
                  ? 'bg-[#9AE633]/35 text-[#133224]'
                  : 'text-[#133224]/75 hover:bg-emerald-100/60'
              }`}
            >
              Seller App
            </Link>
            <Link
              to="/delivery"
              className={`px-3 py-1.5 rounded-full transition-colors ${
                location.pathname.startsWith('/delivery')
                  ? 'bg-[#9AE633]/35 text-[#133224]'
                  : 'text-[#133224]/75 hover:bg-emerald-100/60'
              }`}
            >
              Rider App
            </Link>
            {user?.role === 'admin' && (
              <Link
                to="/admin"
                className={`px-3 py-1.5 rounded-full transition-colors ${
                  location.pathname.startsWith('/admin')
                    ? 'bg-[#9AE633]/35 text-[#133224]'
                    : 'text-[#133224]/75 hover:bg-emerald-100/60'
                }`}
              >
                Admin Cloud
              </Link>
            )}
          </div>

          {/* Notifications */}
          {user && (
            <div className="relative">
              <button
                onClick={() => setShowNotifs((v) => !v)}
                className="relative p-2 rounded-full bg-white border border-emerald-900/10 hover:bg-emerald-50 transition-colors"
                aria-label="Notifications"
              >
                <Bell className="w-4 h-4 text-emerald-900" />
                {unreadCount > 0 && (
                  <span className="absolute -top-1 -right-1 w-4 h-4 rounded-full bg-amber-500 text-white text-[10px] font-bold flex items-center justify-center">
                    {unreadCount > 9 ? '9+' : unreadCount}
                  </span>
                )}
              </button>
              {showNotifs && (
                <div className="absolute right-0 mt-2 w-80 bg-white rounded-2xl shadow-xl border border-emerald-900/10 p-3 z-50">
                  <div className="flex items-center justify-between pb-2 mb-2 border-b border-emerald-900/10">
                    <span className="text-xs font-bold text-emerald-950">Notifications</span>
                    <button
                      onClick={markAllNotificationsRead}
                      className="text-[11px] font-semibold text-emerald-700 hover:underline"
                    >
                      Mark all read
                    </button>
                  </div>
                  <div className="max-h-72 overflow-y-auto space-y-2">
                    {notifications.length === 0 ? (
                      <p className="text-xs text-emerald-900/60 py-4 text-center">No notifications yet.</p>
                    ) : (
                      notifications.map((n) => (
                        <div
                          key={n.id}
                          className={`p-2.5 rounded-xl text-xs ${
                            n.is_read ? 'bg-stone-50' : 'bg-emerald-50 border border-emerald-200'
                          }`}
                        >
                          <p className="font-semibold text-emerald-950">{n.title}</p>
                          <p className="text-emerald-900/75 mt-0.5">{n.message}</p>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Cart button */}
          {(!user || user.role === 'customer') && (
            <Link
              to="/cart"
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-full bg-emerald-700 hover:bg-emerald-800 text-white text-xs sm:text-sm font-semibold shadow-sm transition-colors"
            >
              <ShoppingBag className="w-4 h-4" />
              <span className="hidden sm:inline">Cart</span>
              <span className="px-1.5 py-0.5 rounded-full bg-white text-emerald-800 text-xs font-bold tabular-nums">
                {totalCount}
              </span>
            </Link>
          )}

          {/* User / Login */}
          {user ? (
            <div className="flex items-center gap-2">
              <Link
                to={
                  user.role === 'prep_partner'
                    ? '/prep'
                    : user.role === 'delivery_partner'
                    ? '/delivery'
                    : user.role === 'admin'
                    ? '/admin'
                    : '/orders'
                }
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-emerald-50 border border-emerald-200 text-xs font-semibold text-emerald-900"
              >
                <UserIcon className="w-3.5 h-3.5 text-emerald-700" />
                <span className="max-w-[90px] truncate">{user.full_name.split(' ')[0]}</span>
              </Link>
              <button
                onClick={() => {
                  logout();
                  navigate('/');
                }}
                title="Logout"
                className="p-2 rounded-full border border-emerald-900/10 bg-white hover:bg-rose-50 hover:text-rose-700 transition-colors"
              >
                <LogOut className="w-4 h-4" />
              </button>
            </div>
          ) : (
            <button
              onClick={() => onOpenAuth('login')}
              className="px-4 py-2 rounded-full border border-emerald-800/20 bg-white hover:bg-emerald-50 text-emerald-950 text-xs sm:text-sm font-semibold transition-colors"
            >
              Login
            </button>
          )}
        </nav>
      </div>

      {/* Mobile quick navigation strip */}
      <div className="xl:hidden border-t border-emerald-900/5 px-4 py-1.5 flex items-center gap-3 overflow-x-auto text-xs font-semibold text-emerald-900/80">
        <Link to="/" className="shrink-0 hover:text-emerald-700">Shop</Link>
        <Link to="/orders" className="shrink-0 hover:text-emerald-700">My Orders</Link>
        <Link to="/prep" className="shrink-0 hover:text-emerald-700">Prep Dashboard</Link>
        <Link to="/delivery" className="shrink-0 hover:text-emerald-700">Delivery Dashboard</Link>
        <Link to="/admin" className="shrink-0 hover:text-emerald-700">Admin</Link>
      </div>
    </header>
  );
};
