import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Leaf, ShieldCheck, Truck, UserCheck, X } from 'lucide-react';
import { apiRequest, UserSummary } from '../lib/api';
import { useAuth } from '../context/AuthContext';

interface AuthModalProps {
  open: boolean;
  initialMode?: 'login' | 'register';
  onClose: () => void;
}

export const AuthModal: React.FC<AuthModalProps> = ({ open, initialMode = 'login', onClose }) => {
  const { loginWithToken, systemStatus } = useAuth();
  const navigate = useNavigate();

  const [mode, setMode] = useState<'login' | 'register'>(initialMode);
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [mobile, setMobile] = useState('');
  const [email, setEmail] = useState('');
  const [locality, setLocality] = useState('Kothrud, Pune');
  const [pincode, setPincode] = useState('411038');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (open) {
      setMode(initialMode);
      setError('');
    }
  }, [open, initialMode]);

  if (!open) return null;

  const handleLogin = async (ident = identifier, pass = password) => {
    setError('');
    setSubmitting(true);
    try {
      const res = await apiRequest<{
        access_token: string;
        user: UserSummary;
        partner_status?: string | null;
      }>('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ identifier: ident, password: pass }),
      });
      loginWithToken(res.access_token, res.user, res.partner_status);
      onClose();
      if (res.user.role === 'prep_partner') navigate('/prep');
      else if (res.user.role === 'delivery_partner') navigate('/delivery');
      else if (res.user.role === 'admin') navigate('/admin');
    } catch (err: any) {
      const msg = err.message || 'Login failed';
      setError(
        systemStatus?.demo_mode !== false && msg.toLowerCase().includes('invalid')
          ? `${msg} Tip: Use Demo Password "VegMitra@123" or click a one-click role below.`
          : msg
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      const res = await apiRequest<{
        access_token: string;
        user: UserSummary;
      }>('/api/auth/register/customer', {
        method: 'POST',
        body: JSON.stringify({
          full_name: fullName,
          mobile,
          email: email || null,
          password,
          preferred_locality: locality,
          preferred_pincode: pincode,
        }),
      });
      loginWithToken(res.access_token, res.user);
      onClose();
    } catch (err: any) {
      setError(err.message || 'Registration failed');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-emerald-950/50 backdrop-blur-xs flex items-center justify-center p-4">
      <div className="bg-white rounded-3xl max-w-md w-full p-6 shadow-2xl border border-emerald-900/10 relative max-h-[92vh] overflow-y-auto">
        <button
          onClick={onClose}
          className="absolute right-4 top-4 p-2 rounded-full hover:bg-emerald-50 text-emerald-900/60"
        >
          <X className="w-5 h-5" />
        </button>

        <div className="flex items-center gap-2 mb-4">
          <div className="w-8 h-8 rounded-xl bg-[#133224] text-[#9AE633] flex items-center justify-center">
            <Leaf className="w-4 h-4" />
          </div>
          <h2 className="text-xl font-bold text-[#133224]">
            {mode === 'login' ? 'Sign in to VegMitra' : 'Create Customer Account'}
          </h2>
        </div>

        <div className="flex bg-emerald-50 p-1 rounded-xl mb-5 text-xs font-semibold">
          <button
            onClick={() => {
              setMode('login');
              setError('');
            }}
            className={`flex-1 py-2 rounded-lg transition-colors ${
              mode === 'login' ? 'bg-white text-emerald-900 shadow-xs' : 'text-emerald-800/70'
            }`}
          >
            Login
          </button>
          <button
            onClick={() => {
              setMode('register');
              setError('');
            }}
            className={`flex-1 py-2 rounded-lg transition-colors ${
              mode === 'register' ? 'bg-white text-emerald-900 shadow-xs' : 'text-emerald-800/70'
            }`}
          >
            Customer Sign Up
          </button>
        </div>

        {error && (
          <div className="mb-4 p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs font-medium">
            {error}
          </div>
        )}

        {mode === 'login' ? (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleLogin();
            }}
            className="space-y-3.5"
          >
            <div>
              <label className="block text-xs font-semibold text-emerald-950 mb-1">
                Mobile Number or Email
              </label>
              <input
                type="text"
                required
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                placeholder="e.g. 9820011001 or riya@vegmitra.demo"
                className="w-full px-3.5 py-2.5 rounded-xl border border-emerald-900/15 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-600/30"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-emerald-950 mb-1">Password</label>
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter password"
                className="w-full px-3.5 py-2.5 rounded-xl border border-emerald-900/15 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-600/30"
              />
            </div>
            <button
              type="submit"
              disabled={submitting}
              className="w-full py-2.5 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white font-semibold text-sm transition-colors disabled:opacity-60"
            >
              {submitting ? 'Signing in...' : 'Sign In'}
            </button>

            {systemStatus?.demo_mode !== false && (
              <div className="mt-4 pt-4 border-t border-emerald-900/10">
                <p className="text-[11px] font-bold uppercase tracking-wider text-emerald-800/70 mb-1">
                  Dev Demo Mode — One-Click Role Switch
                </p>
                <p className="text-[11px] text-emerald-900/75 mb-2.5">
                  Demo Password: <code className="px-1.5 py-0.5 rounded bg-emerald-100 font-bold">VegMitra@123</code> (e.g. <code>9820011001</code>)
                </p>
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => handleLogin('9820011001', 'VegMitra@123')}
                    className="p-2 rounded-xl bg-emerald-50 hover:bg-emerald-100 text-emerald-950 font-semibold text-left border border-emerald-200"
                  >
                    <UserCheck className="w-3.5 h-3.5 text-emerald-700 mb-0.5" />
                    Riya (Customer)
                  </button>
                  <button
                    type="button"
                    onClick={() => handleLogin('9820022001', 'VegMitra@123')}
                    className="p-2 rounded-xl bg-amber-50 hover:bg-amber-100 text-amber-950 font-semibold text-left border border-amber-200"
                  >
                    <Leaf className="w-3.5 h-3.5 text-amber-700 mb-0.5" />
                    Sunita (Women Seller)
                  </button>
                  <button
                    type="button"
                    onClick={() => handleLogin('9820033001', 'VegMitra@123')}
                    className="p-2 rounded-xl bg-sky-50 hover:bg-sky-100 text-sky-950 font-semibold text-left border border-sky-200"
                  >
                    <Truck className="w-3.5 h-3.5 text-sky-700 mb-0.5" />
                    Rohan (Rider App)
                  </button>
                  <button
                    type="button"
                    onClick={() => handleLogin('9820099001', 'VegMitra@123')}
                    className="p-2 rounded-xl bg-purple-50 hover:bg-purple-100 text-purple-950 font-semibold text-left border border-purple-200"
                  >
                    <ShieldCheck className="w-3.5 h-3.5 text-purple-700 mb-0.5" />
                    VegMitra Cloud Admin
                  </button>
                </div>
              </div>
            )}
          </form>
        ) : (
          <form onSubmit={handleRegister} className="space-y-3">
            <input
              type="text"
              required
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Full Name"
              className="w-full px-3.5 py-2.5 rounded-xl border border-emerald-900/15 text-sm"
            />
            <div className="grid grid-cols-2 gap-2.5">
              <input
                type="tel"
                required
                value={mobile}
                onChange={(e) => setMobile(e.target.value)}
                placeholder="Mobile Number"
                className="w-full px-3.5 py-2.5 rounded-xl border border-emerald-900/15 text-sm"
              />
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="Email (optional)"
                className="w-full px-3.5 py-2.5 rounded-xl border border-emerald-900/15 text-sm"
              />
            </div>
            <div className="grid grid-cols-2 gap-2.5">
              <input
                type="text"
                required
                value={locality}
                onChange={(e) => setLocality(e.target.value)}
                placeholder="Locality (e.g. Kothrud, Pune)"
                className="w-full px-3.5 py-2.5 rounded-xl border border-emerald-900/15 text-sm"
              />
              <input
                type="text"
                required
                value={pincode}
                onChange={(e) => setPincode(e.target.value)}
                placeholder="PIN Code"
                className="w-full px-3.5 py-2.5 rounded-xl border border-emerald-900/15 text-sm"
              />
            </div>
            <input
              type="password"
              required
              minLength={6}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Create Password (min 6 chars)"
              className="w-full px-3.5 py-2.5 rounded-xl border border-emerald-900/15 text-sm"
            />
            <button
              type="submit"
              disabled={submitting}
              className="w-full py-2.5 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white font-semibold text-sm"
            >
              {submitting ? 'Creating Account...' : 'Create Account'}
            </button>
          </form>
        )}

        <div className="mt-5 pt-4 border-t border-emerald-900/10 flex flex-wrap justify-between gap-2 text-xs">
          <button
            type="button"
            onClick={() => {
              onClose();
              navigate('/prep');
            }}
            className="text-emerald-700 font-semibold hover:underline"
          >
            Join as Women Seller →
          </button>
          <button
            type="button"
            onClick={() => {
              onClose();
              navigate('/delivery');
            }}
            className="text-emerald-700 font-semibold hover:underline"
          >
            Join as Rider Partner →
          </button>
        </div>
      </div>
    </div>
  );
};
