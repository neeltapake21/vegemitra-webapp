import React from 'react';
import { Link } from 'react-router-dom';
import { Leaf, Mail, MapPin, Phone, ShieldCheck } from 'lucide-react';

export const Footer: React.FC = () => {
  return (
    <footer className="bg-[#133224] text-[#FAF6EA] mt-16 border-t border-emerald-900">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12 grid grid-cols-1 md:grid-cols-4 gap-8">
        <div>
          <div className="flex items-center gap-2 mb-3">
            <div className="w-8 h-8 rounded-xl bg-[#9AE633] text-[#133224] flex items-center justify-center">
              <Leaf className="w-4 h-4" />
            </div>
            <span className="text-lg font-extrabold text-white">VegMitra</span>
          </div>
          <p className="text-xs text-emerald-100/85 leading-relaxed mb-2">
            A women-powered ready-to-cook marketplace. Fresh prep. Faster cooking. Stronger women.
          </p>
          <p className="text-[11px] font-semibold text-[#9AE633]">
            Founder: Bhakti Jokare • Pune Hyperlocal Pilot
          </p>
        </div>

        <div>
          <h4 className="text-xs font-bold uppercase tracking-wider text-[#9AE633] mb-3">VegMitra Cloud Apps</h4>
          <ul className="space-y-2 text-xs text-emerald-100/80">
            <li><Link to="/" className="hover:text-white">Customer App (Discovery + Orders)</Link></li>
            <li><Link to="/orders" className="hover:text-white">Live Order & Batch Traceability</Link></li>
            <li><Link to="/prep" className="hover:text-white">Seller App (Women Kitchens + Prep)</Link></li>
            <li><Link to="/delivery" className="hover:text-white">Rider App (Pickup + Delivery)</Link></li>
            <li><Link to="/admin" className="hover:text-white">Admin Web (Quality + Unit Economics)</Link></li>
          </ul>
        </div>

        <div>
          <h4 className="text-xs font-bold uppercase tracking-wider text-[#9AE633] mb-3">Food Safety & Trust</h4>
          <ul className="space-y-2 text-xs text-emerald-100/80">
            <li className="flex items-start gap-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-[#9AE633] shrink-0 mt-0.5" />
              <span>FSSAI hygiene SOPs, cold-chain controls & batch traceability on every pouch</span>
            </li>
            <li>Women as Business Owners — Verified clean kitchen identity & transparent payouts</li>
            <li>Honest Delivery SLA — 10-min express target for pre-packed hub stock; zone-verified prep</li>
            <li>COD & Simulated UPI Demo — Instant customer OTP & support resolution</li>
          </ul>
        </div>

        <div>
          <h4 className="text-xs font-bold uppercase tracking-wider text-[#9AE633] mb-3">Contact & Mission</h4>
          <ul className="space-y-2 text-xs text-emerald-100/80">
            <li className="flex items-center gap-2"><MapPin className="w-3.5 h-3.5 text-[#9AE633]" /> Kothrud, Karve Nagar & Baner Hub, Pune</li>
            <li className="flex items-center gap-2"><Phone className="w-3.5 h-3.5 text-[#9AE633]" /> +91 20 4852 1900</li>
            <li className="flex items-center gap-2"><Mail className="w-3.5 h-3.5 text-[#9AE633]" /> care@vegmitra.local</li>
          </ul>
        </div>
      </div>

      <div className="border-t border-white/10 py-4 px-4 text-center text-[11px] text-emerald-100/70">
        © {new Date().getFullYear()} VegMitra — Prep Less. Cook Fresh. Empowering Local Women Entrepreneurs.
      </div>
    </footer>
  );
};
