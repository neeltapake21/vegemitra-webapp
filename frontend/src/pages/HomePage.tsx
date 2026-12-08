import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import {
  ArrowRight,
  Award,
  CheckCircle2,
  Clock,
  Droplets,
  HeartHandshake,
  Leaf,
  Scissors,
  Search,
  ShieldCheck,
  Star,
  ThermometerSnowflake,
  Truck,
} from 'lucide-react';
import { apiRequest, Category, Vegetable } from '../lib/api';
import { trackCartEvent } from '../lib/cartTracker';
import { useAuth } from '../context/AuthContext';
import { ProductDetailModal } from '../components/ProductDetailModal';
import { OnionScrollBackdrop } from '../components/onionSlice/OnionScrollBackdrop';

gsap.registerPlugin(ScrollTrigger);

interface HomePageProps {
  searchQuery: string;
  onSearchChange: (q: string) => void;
}

interface ZoneStatus {
  locality: string;
  resolved_zone: string;
  is_serviceable: boolean;
  online_sellers_count: number;
  online_riders_count: number;
  active_sellers: {
    id: number;
    store_name: string;
    owner_name: string;
    locality: string;
    distance_km: number;
    rating_avg: number;
    fssai_verified: boolean;
    cold_storage_verified: boolean;
  }[];
  target_delivery_note: string;
}

export const HomePage: React.FC<HomePageProps> = ({ searchQuery, onSearchChange }) => {
  const [searchParams] = useSearchParams();
  const { slug } = useParams();
  const { selectedLocality } = useAuth();

  const pageRef = useRef<HTMLDivElement | null>(null);

  const [categories, setCategories] = useState<Category[]>([]);
  const [vegetables, setVegetables] = useState<Vegetable[]>([]);
  const [zoneStatus, setZoneStatus] = useState<ZoneStatus | null>(null);
  const [selectedCategory, setSelectedCategory] = useState<string>('all');
  const [loading, setLoading] = useState(true);
  const [activeVeg, setActiveVeg] = useState<Vegetable | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    const qParam = searchParams.get('q');
    if (qParam !== null && qParam !== searchQuery) {
      onSearchChange(qParam);
    }
  }, [searchParams, searchQuery, onSearchChange]);

  useEffect(() => {
    Promise.all([
      apiRequest<{ categories: Category[] }>('/api/catalogue/categories'),
      apiRequest<{ vegetables: Vegetable[] }>('/api/catalogue/vegetables'),
    ])
      .then(([catRes, vegRes]) => {
        setCategories(catRes.categories);
        setVegetables(vegRes.vegetables);
        if (slug) {
          const found = vegRes.vegetables.find((v) => v.slug === slug);
          if (found) setActiveVeg(found);
        }
      })
      .finally(() => setLoading(false));
  }, [slug]);

  useEffect(() => {
    apiRequest<ZoneStatus>(`/api/catalogue/zone-status?locality=${encodeURIComponent(selectedLocality)}`)
      .then(setZoneStatus)
      .catch(() => {});
  }, [selectedLocality]);

  useEffect(() => {
    const q = searchQuery.trim();
    if (!q || q.length < 2) return;
    const timer = window.setTimeout(() => {
      trackCartEvent({
        event_type: 'PRODUCT_SEARCHED',
        event_data: { query: q.slice(0, 60) },
      });
    }, 600);
    return () => window.clearTimeout(timer);
  }, [searchQuery]);

  const handleSelectCategory = (slugVal: string) => {
    setSelectedCategory(slugVal);
    trackCartEvent({
      event_type: 'CATEGORY_VIEWED',
      event_data: { category_slug: slugVal },
    });
  };

  // Scroll-triggered card bounces & section reveals (respecting reduced motion)
  useEffect(() => {
    const root = pageRef.current;
    if (!root || loading) return;

    const mm = gsap.matchMedia();
    mm.add('(prefers-reduced-motion: no-preference)', () => {
      const bounceCards = gsap.utils.toArray<HTMLElement>('.vm-bounce-card', root);
      if (bounceCards.length > 0) {
        gsap.set(bounceCards, { opacity: 0, y: 54, scale: 0.85 });
        ScrollTrigger.batch(bounceCards, {
          start: 'top 92%',
          once: true,
          onEnter: (batch) => {
            gsap.to(batch, {
              opacity: 1,
              y: 0,
              scale: 1,
              duration: 0.72,
              stagger: 0.075,
              ease: 'back.out(2.2)',
              clearProps: 'transform',
              overwrite: true,
            });
          },
        });
      }

      gsap.utils.toArray<HTMLElement>('.vm-reveal-section').forEach((sec) => {
        gsap.fromTo(
          sec,
          { y: 24, opacity: 0.35 },
          {
            y: 0,
            opacity: 1,
            duration: 0.65,
            ease: 'power2.out',
            scrollTrigger: {
              trigger: sec,
              start: 'top 86%',
              once: true,
            },
          }
        );
      });

      gsap.fromTo(
        '.vm-step-connector',
        { scaleX: 0 },
        {
          scaleX: 1,
          transformOrigin: 'left center',
          ease: 'none',
          scrollTrigger: {
            trigger: '#how-it-works',
            start: 'top 75%',
            end: 'center center',
            scrub: 0.8,
          },
        }
      );

      ScrollTrigger.refresh();
    });

    return () => mm.revert();
  }, [loading]);

  // Bounce newly filtered catalogue cards without hiding previously revealed sections above
  useEffect(() => {
    const root = pageRef.current;
    if (!root || loading) return;
    if (selectedCategory === 'all' && !searchQuery.trim()) return;

    const mm = gsap.matchMedia();
    mm.add('(prefers-reduced-motion: no-preference)', () => {
      const catCards = gsap.utils.toArray<HTMLElement>('.vm-cat-card', root);
      if (catCards.length > 0) {
        gsap.fromTo(
          catCards,
          { opacity: 0, y: 42, scale: 0.88 },
          {
            opacity: 1,
            y: 0,
            scale: 1,
            duration: 0.64,
            stagger: 0.055,
            ease: 'back.out(2.1)',
            clearProps: 'transform',
            overwrite: true,
          }
        );
      }
      ScrollTrigger.refresh();
    });

    return () => mm.revert();
  }, [selectedCategory, searchQuery, loading]);

  const comboPacks = useMemo(
    () => vegetables.filter((v) => v.category_slug === 'ready-to-cook-packs'),
    [vegetables]
  );

  const filteredVegetables = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return vegetables.filter((v) => {
      if (selectedCategory === 'leafy' && !v.is_leafy) return false;
      if (selectedCategory !== 'all' && selectedCategory !== 'leafy' && v.category_slug !== selectedCategory) {
        return false;
      }
      if (!q) return true;
      return (
        v.english_name.toLowerCase().includes(q) ||
        v.hindi_name.toLowerCase().includes(q) ||
        (v.marathi_name || '').toLowerCase().includes(q) ||
        v.keywords.toLowerCase().includes(q) ||
        v.category_name.toLowerCase().includes(q)
      );
    });
  }, [vegetables, selectedCategory, searchQuery]);

  const popularVegetables = useMemo(
    () => vegetables.filter((v) => v.is_popular).slice(0, 8),
    [vegetables]
  );

  const leafyVegetables = useMemo(
    () => vegetables.filter((v) => v.is_leafy),
    [vegetables]
  );

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 3200);
  };

  return (
    <div ref={pageRef} className="relative bg-[#FAF6EA] text-[#133224]">
      {/* Fixed Full-Viewport 3D Onion Cutting Backdrop (Hero -> #final-cta) */}
      <OnionScrollBackdrop layoutReady={!loading} />

      {toast && (
        <div className="fixed bottom-5 right-5 z-50 bg-emerald-900 text-white px-4 py-3 rounded-2xl shadow-xl flex items-center gap-2 text-xs sm:text-sm font-semibold animate-bounce">
          <CheckCircle2 className="w-4 h-4 text-emerald-300 shrink-0" />
          {toast}
        </div>
      )}

      {/* 1. HERO SECTION — "Freshness in Motion — From Fresh Vegetables to Your Doorstep" */}
      <section
        id="hero-section"
        className="relative z-10 overflow-hidden bg-transparent border-b border-[#133224]/10 py-12 lg:py-16"
      >
        <div className="relative z-10 w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-10 items-center">
          <div className="lg:col-span-7 space-y-6">
            <div className="inline-flex items-center gap-2 px-4 py-1.5 rounded-full bg-[#133224] text-[#9AE633] text-xs font-extrabold shadow-sm">
              <Leaf className="w-3.5 h-3.5" />
              Freshness in Motion — From Fresh Vegetables to Your Doorstep
            </div>

            <h1 className="text-4xl sm:text-5xl lg:text-[3.5rem] font-normal tracking-tight text-[#133224] leading-[1.04]">
              Fresh Vegetables. <br />
              <span className="italic text-[#276749]">Perfectly Prepared.</span> <br />
              Delivered to Your Door.
            </h1>

            <p className="text-base sm:text-lg text-[#133224]/80 max-w-xl leading-relaxed">
              Skip the chopping. Enjoy farm-fresh vegetables, cleaned, peeled and freshly cut by local preparation partners and delivered to your doorstep.
            </p>

            {/* Primary & Secondary CTAs */}
            <div className="flex flex-wrap items-center gap-3 pt-1">
              <a
                href="#catalogue"
                className="inline-flex items-center gap-2 px-6 py-3.5 rounded-full bg-[#133224] hover:bg-[#1e4b36] text-[#9AE633] font-extrabold text-sm shadow-lg shadow-[#133224]/15 transition-all"
              >
                Explore Fresh Vegetables
                <ArrowRight className="w-4 h-4" />
              </a>
              <a
                href="#how-it-works"
                className="inline-flex items-center gap-2 px-5 py-3.5 rounded-full bg-white hover:bg-emerald-50 border border-[#133224]/20 text-[#133224] font-bold text-sm shadow-xs transition-colors"
              >
                How VeggieMitra Works
              </a>
            </div>

            {/* Live Zone-Filtered Availability Bar */}
            {zoneStatus && (
              <div
                className={`p-3.5 rounded-2xl border text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-2 shadow-xs ${
                  zoneStatus.is_serviceable
                    ? 'bg-white/95 border-emerald-700/20 text-[#133224]'
                    : 'bg-amber-50 border-amber-300 text-amber-950'
                }`}
              >
                <div className="space-y-0.5">
                  <div className="font-bold flex items-center gap-1.5">
                    <span
                      className={`w-2 h-2 rounded-full ${
                        zoneStatus.is_serviceable ? 'bg-emerald-600' : 'bg-amber-500'
                      }`}
                    />
                    Zone: {zoneStatus.resolved_zone} —{' '}
                    {zoneStatus.is_serviceable
                      ? `${zoneStatus.online_sellers_count} Verified Clean Kitchen(s) • ${zoneStatus.online_riders_count} Rider(s) Online`
                      : 'Local hub offline in this zone'}
                  </div>
                  <div className="text-[11px] text-[#133224]/70">{zoneStatus.target_delivery_note}</div>
                </div>
                {zoneStatus.active_sellers[0] && (
                  <span className="px-3 py-1 rounded-full bg-[#133224] text-[#9AE633] font-extrabold text-[11px] shrink-0 self-start sm:self-center">
                    Hub: {zoneStatus.active_sellers[0].store_name}
                  </span>
                )}
              </div>
            )}

            <div className="grid grid-cols-3 gap-3 pt-1 max-w-lg">
              <div className="p-3 rounded-2xl bg-white/90 border border-[#133224]/10 shadow-xs">
                <div className="text-lg font-extrabold text-[#133224] tabular-nums">{vegetables.length || 43}</div>
                <div className="text-[11px] font-medium text-[#133224]/70">Combos &amp; Fresh Cuts</div>
              </div>
              <div className="p-3 rounded-2xl bg-white/90 border border-[#133224]/10 shadow-xs">
                <div className="text-lg font-extrabold text-emerald-700">RO 3× Wash</div>
                <div className="text-[11px] font-medium text-[#133224]/70">Batch-Tracked Hygiene</div>
              </div>
              <div className="p-3 rounded-2xl bg-white/90 border border-[#133224]/10 shadow-xs">
                <div className="text-lg font-extrabold text-[#133224] tabular-nums">1°C–5°C</div>
                <div className="text-[11px] font-medium text-[#133224]/70">Cold-Chain Verified</div>
              </div>
            </div>
          </div>

          {/* Hero Right: Signature Ready-to-Cook Packs Dock */}
          <div className="lg:col-span-5">
            <div className="bg-white/90 backdrop-blur-sm rounded-3xl p-4 shadow-lg border border-[#133224]/10 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-extrabold uppercase tracking-wider text-emerald-800">
                  Signature Ready-to-Cook Packs
                </span>
                <span className="px-2.5 py-0.5 rounded-full bg-[#133224] text-[#9AE633] text-[10px] font-bold">
                  Tap to Customize
                </span>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                {(comboPacks.length > 0
                  ? comboPacks.slice(0, 4).map((p) => ({
                      veg: p,
                      name: p.english_name,
                      cut: p.available_cut_options[0],
                      img: p.image_url,
                      price: `₹${p.base_price_250g}`,
                    }))
                  : [
                      { veg: null, name: 'Everyday Curry Cut', cut: 'Consistent Chop', img: '/vegetables/everyday-curry-cut.jpg', price: '₹59' },
                      { veg: null, name: 'Stir-Fry Mix Pack', cut: 'Julienne Strips', img: '/vegetables/stir-fry-mix.jpg', price: '₹69' },
                      { veg: null, name: 'Sambar-Ready Pack', cut: 'Sambar Cubes', img: '/vegetables/sambar-ready-pack.jpg', price: '₹65' },
                      { veg: null, name: 'Palak Paneer Pack', cut: 'Blanch-Ready', img: '/vegetables/palak-paneer-prep-pack.jpg', price: '₹72' },
                    ]
                ).map((item) => (
                  <button
                    key={item.name}
                    type="button"
                    onClick={() => item.veg && setActiveVeg(item.veg)}
                    className="p-2 rounded-2xl bg-[#FAF6EA] border border-[#133224]/10 hover:border-[#133224]/40 flex flex-col items-center text-center transition-all hover:-translate-y-0.5"
                  >
                    <img
                      src={item.img}
                      alt={item.name}
                      className="w-full h-14 object-cover rounded-xl mb-1.5"
                    />
                    <div className="text-[11px] font-bold text-[#133224] leading-tight line-clamp-1">{item.name}</div>
                    <div className="text-[10px] text-emerald-800/75">{item.cut}</div>
                    <div className="text-[11px] font-extrabold text-emerald-800 mt-0.5 tabular-nums">{item.price}</div>
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 2. POPULAR FRESHLY CUT VEGETABLES */}
      <section id="popular" className="vm-reveal-section relative z-10 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-14">
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3 mb-7">
          <div>
            <span className="text-xs font-extrabold uppercase tracking-wider text-emerald-700">
              Prepared Fresh on Order
            </span>
            <h2 className="text-2xl sm:text-3xl font-bold text-[#133224] mt-0.5">
              Popular Freshly Cut Vegetables
            </h2>
          </div>
          <a href="#catalogue" className="text-xs font-bold text-emerald-800 hover:underline">
            Explore all {vegetables.length || 43} items →
          </a>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-4">
          {popularVegetables.map((veg) => (
            <button
              key={veg.id}
              onClick={() => setActiveVeg(veg)}
              className="vm-bounce-card group text-left bg-white/85 backdrop-blur-sm rounded-3xl p-4 border border-[#133224]/10 hover:border-emerald-700/40 hover:shadow-xl hover:-translate-y-1.5 hover:scale-[1.02] transition-all duration-300 ease-[cubic-bezier(0.34,1.56,0.64,1)] flex flex-col"
            >
              <div className="relative bg-emerald-50/50 rounded-2xl overflow-hidden mb-3 flex items-center justify-center">
                <img
                  src={veg.image_url}
                  alt={veg.english_name}
                  loading="lazy"
                  decoding="async"
                  className="h-36 w-full object-cover group-hover:scale-105 transition-transform duration-300"
                />
                <span className="absolute top-2 left-2 px-2.5 py-0.5 rounded-full bg-white/95 text-[10px] font-bold text-emerald-900 border border-emerald-200 shadow-xs">
                  {veg.prep_time_minutes}m prep
                </span>
              </div>
              <div className="text-sm font-bold text-[#133224]">{veg.english_name}</div>
              <div className="text-xs text-emerald-800/70 mb-2">
                {veg.hindi_name}
                {veg.marathi_name ? ` • ${veg.marathi_name}` : ''}
              </div>
              <div className="mt-auto pt-2 border-t border-[#133224]/10 flex items-center justify-between">
                <span className="text-sm font-extrabold text-emerald-800 tabular-nums">
                  ₹{veg.base_price_250g}{' '}
                  <span className="text-[11px] font-medium text-emerald-800/60">/250g</span>
                </span>
                <span className="px-3 py-1 rounded-full bg-emerald-100 group-hover:bg-[#133224] group-hover:text-[#9AE633] text-emerald-900 text-xs font-bold transition-colors">
                  Select Cut
                </span>
              </div>
            </button>
          ))}
        </div>
      </section>

      {/* Leafy Vegetables Spotlight */}
      <section className="vm-reveal-section relative z-10 bg-[#EFF5EC]/18 border-y border-[#133224]/10 py-11">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3 mb-6">
            <div>
              <span className="inline-flex items-center gap-1 text-xs font-bold uppercase tracking-wider text-emerald-800">
                <Leaf className="w-3.5 h-3.5" /> Zero-Mud Guarantee
              </span>
              <h2 className="text-2xl sm:text-3xl font-bold text-[#133224]">
                Sorted &amp; Triple-Washed Leafy Greens ({leafyVegetables.length})
              </h2>
              <p className="text-xs sm:text-sm text-[#133224]/75 mt-1">
                Plucked leaf-by-leaf, stems removed, rinsed 3× in RO potable water—saving 30 minutes of prep.
              </p>
            </div>
            <button
              onClick={() => {
                setSelectedCategory('leafy');
                document.getElementById('catalogue')?.scrollIntoView({ behavior: 'smooth' });
              }}
              className="px-4 py-2 rounded-full bg-[#133224] text-[#9AE633] text-xs font-bold self-start sm:self-auto"
            >
              Filter All Leafy Greens
            </button>
          </div>

          <div className="flex gap-4 overflow-x-auto pb-2">
            {leafyVegetables.map((veg) => (
              <button
                key={veg.id}
                onClick={() => setActiveVeg(veg)}
                className="vm-bounce-card min-w-[185px] max-w-[185px] bg-white/85 backdrop-blur-sm rounded-3xl p-3.5 border border-[#133224]/10 hover:border-emerald-700/40 text-left shrink-0 transition-all duration-300 ease-[cubic-bezier(0.34,1.56,0.64,1)] hover:-translate-y-1.5 hover:shadow-lg"
              >
                <img
                  src={veg.image_url}
                  alt={veg.english_name}
                  loading="lazy"
                  decoding="async"
                  className="h-28 w-full object-cover rounded-2xl mb-2"
                />
                <div className="text-xs font-bold text-[#133224] truncate">{veg.english_name}</div>
                <div className="text-[11px] text-emerald-800/70 truncate">{veg.hindi_name}</div>
                <div className="mt-2 flex items-center justify-between text-xs font-bold text-emerald-800 tabular-nums">
                  <span>₹{veg.base_price_250g}/250g</span>
                  <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200">
                    +Cut
                  </span>
                </div>
              </button>
            ))}
          </div>
        </div>
      </section>

      {/* 3. SHOP BY VEGETABLE CATEGORY (Full Searchable Catalogue) */}
      <section id="catalogue" className="vm-reveal-section relative z-10 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-14">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 mb-6">
          <div>
            <span className="text-xs font-extrabold uppercase tracking-wider text-emerald-700">
              Shop by Vegetable Category
            </span>
            <h2 className="text-2xl sm:text-3xl font-bold text-[#133224]">
              Full Fresh-Cut Catalogue
            </h2>
            <p className="text-xs sm:text-sm text-[#133224]/70">
              Search in English, Hindi, or Marathi (e.g. &quot;Kanda&quot;, &quot;Palak&quot;, &quot;Bhindi&quot;, &quot;Diced&quot;)
            </p>
          </div>

          <div className="relative w-full md:w-80">
            <Search className="w-4 h-4 text-emerald-700/60 absolute left-3.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Search any vegetable..."
              className="w-full pl-10 pr-4 py-2.5 rounded-full bg-white border border-[#133224]/15 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-600/30"
            />
          </div>
        </div>

        {/* Category filter pills */}
        <div className="flex flex-wrap gap-2 mb-6">
          <button
            onClick={() => handleSelectCategory('all')}
            className={`px-4 py-2 rounded-full text-xs font-bold border transition-colors ${
              selectedCategory === 'all'
                ? 'bg-[#133224] text-[#9AE633] border-[#133224]'
                : 'bg-white text-[#133224] border-[#133224]/15 hover:bg-emerald-50'
            }`}
          >
            All Vegetables ({vegetables.length})
          </button>
          <button
            onClick={() => handleSelectCategory('leafy')}
            className={`px-4 py-2 rounded-full text-xs font-bold border transition-colors ${
              selectedCategory === 'leafy'
                ? 'bg-[#133224] text-[#9AE633] border-[#133224]'
                : 'bg-white text-[#133224] border-[#133224]/15 hover:bg-emerald-50'
            }`}
          >
            Leafy Greens ({leafyVegetables.length})
          </button>
          {categories
            .filter((c) => !c.is_leafy)
            .map((cat) => (
              <button
                key={cat.id}
                onClick={() => handleSelectCategory(cat.slug)}
                className={`px-4 py-2 rounded-full text-xs font-bold border transition-colors ${
                  selectedCategory === cat.slug
                    ? 'bg-[#133224] text-[#9AE633] border-[#133224]'
                    : 'bg-white text-[#133224] border-[#133224]/15 hover:bg-emerald-50'
                }`}
              >
                {cat.name}
              </button>
            ))}
        </div>

        {loading ? (
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-4">
            {Array.from({ length: 8 }).map((_, idx) => (
              <div key={idx} className="h-64 rounded-3xl bg-emerald-100/40 animate-pulse" />
            ))}
          </div>
        ) : filteredVegetables.length === 0 ? (
          <div className="bg-white rounded-3xl p-10 text-center border border-[#133224]/10">
            <p className="text-base font-bold text-[#133224]">No vegetables matched &quot;{searchQuery}&quot;</p>
            <button
              onClick={() => {
                onSearchChange('');
                setSelectedCategory('all');
              }}
              className="mt-3 px-4 py-2 rounded-full bg-[#133224] text-[#9AE633] text-xs font-bold"
            >
              Reset Filters
            </button>
          </div>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-4">
            {filteredVegetables.map((veg) => (
              <div
                key={veg.id}
                className="vm-bounce-card vm-cat-card group bg-white/85 backdrop-blur-sm rounded-3xl p-4 border border-[#133224]/10 hover:border-emerald-700/40 hover:shadow-xl hover:-translate-y-1.5 hover:scale-[1.02] transition-all duration-300 ease-[cubic-bezier(0.34,1.56,0.64,1)] flex flex-col"
              >
                <button onClick={() => setActiveVeg(veg)} className="text-left">
                  <div className="bg-emerald-50/50 rounded-2xl overflow-hidden mb-3 flex items-center justify-center relative">
                    <img
                      src={veg.image_url}
                      alt={veg.english_name}
                      loading="lazy"
                      decoding="async"
                      className="h-32 w-full object-cover"
                    />
                    <span className="absolute bottom-2 right-2 px-2 py-0.5 rounded-full bg-white/95 text-[10px] font-semibold text-emerald-900 border border-emerald-200">
                      {veg.available_cut_options[0]}
                    </span>
                  </div>
                  <h3 className="text-sm font-bold text-[#133224] leading-snug">{veg.english_name}</h3>
                  <p className="text-xs text-emerald-800/75">
                    {veg.hindi_name}
                    {veg.marathi_name ? ` • ${veg.marathi_name}` : ''}
                  </p>
                </button>

                <div className="mt-3 pt-2.5 border-t border-[#133224]/10 flex items-center justify-between gap-2">
                  <div>
                    <div className="text-sm font-extrabold text-emerald-800 tabular-nums">₹{veg.base_price_500g}</div>
                    <div className="text-[10px] text-emerald-800/60">for 500g</div>
                  </div>
                  <button
                    onClick={() => setActiveVeg(veg)}
                    className="px-3.5 py-2 rounded-full bg-[#133224] hover:bg-emerald-800 text-[#9AE633] text-xs font-bold transition-colors"
                  >
                    Customize &amp; Add
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* 4. HOW VEGGIEMITRA WORKS (with scroll-connected transition line) */}
      <section id="how-it-works" className="vm-reveal-section relative z-10 bg-white/15 border-y border-[#133224]/10 py-14">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 relative">
          <div className="text-center max-w-2xl mx-auto mb-10">
            <span className="text-xs font-extrabold uppercase tracking-wider text-emerald-700">
              How VeggieMitra Works
            </span>
            <h2 className="text-2xl sm:text-3xl font-bold text-[#133224] mt-1">
              From Zone Check to Kitchen Prep &amp; Traceable Delivery in 5 Steps
            </h2>
          </div>

          <div className="relative">
            <div className="hidden lg:block vm-step-connector absolute top-10 left-[8%] right-[8%] h-0.5 bg-gradient-to-r from-[#9AE633] via-emerald-600 to-[#133224] opacity-40" />
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4 relative z-10">
              {[
                {
                  icon: Search,
                  title: '1. Select Zone',
                  desc: 'Only see ready-to-cook packs and fresh cuts that verified local women hubs in your locality can fulfil.',
                },
                {
                  icon: Scissors,
                  title: '2. Choose Fresh Cuts',
                  desc: 'Pick combo packs or 39+ vegetables with chopped, sliced, diced, or peeled options.',
                },
                {
                  icon: Clock,
                  title: '3. Place Order',
                  desc: 'Checkout via Simulated UPI Demo or Cash on Delivery with transparent prep breakdown.',
                },
                {
                  icon: Award,
                  title: '4. Local Clean Prep',
                  desc: 'Verified kitchen partners triple-wash, cut, seal, verify 7 QC checks, and store at 1°C–5°C.',
                },
                {
                  icon: Truck,
                  title: '5. OTP + Live GPS',
                  desc: 'Two-stage 6-digit OTP handover & live doorstep map tracking with batch traceability.',
                },
              ].map((step) => (
                <div
                  key={step.title}
                  className="vm-bounce-card p-5 rounded-3xl bg-[#FAF6EA]/90 border border-[#133224]/10 shadow-xs hover:shadow-lg hover:-translate-y-1.5 transition-all duration-300 ease-[cubic-bezier(0.34,1.56,0.64,1)]"
                >
                  <div className="w-10 h-10 rounded-2xl bg-[#133224] text-[#9AE633] flex items-center justify-center mb-3 shadow-xs">
                    <step.icon className="w-5 h-5" />
                  </div>
                  <h3 className="text-sm font-bold text-[#133224] mb-1">{step.title}</h3>
                  <p className="text-xs text-[#133224]/75 leading-relaxed">{step.desc}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* 5. WHY CHOOSE VEGGIEMITRA */}
      <section id="why-veggiemitra" className="vm-reveal-section relative z-10 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-14">
        <div className="text-center max-w-2xl mx-auto mb-9">
          <span className="text-xs font-extrabold uppercase tracking-wider text-emerald-700">
            Why Choose VeggieMitra
          </span>
          <h2 className="text-2xl sm:text-3xl font-bold text-[#133224] mt-1">
            Built for Clean Kitchens, Zero Food Waste &amp; Verified Trust
          </h2>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {[
            {
              icon: Droplets,
              title: 'Potable 3× RO Wash',
              desc: 'Leafy greens plucked leaf-by-leaf, mud removed, and rinsed 3 times in potable water before packing.',
            },
            {
              icon: ThermometerSnowflake,
              title: 'Audited 1°C–5°C Storage',
              desc: 'Every batch is logged with storage unit ID & temperature verification right before rider pickup.',
            },
            {
              icon: ShieldCheck,
              title: 'Dual 6-Digit OTP Handover',
              desc: 'Kitchen-to-Rider OTP and Rider-to-Customer OTP keep packages sealed, tamper-evident, and accountable.',
            },
            {
              icon: Scissors,
              title: 'Zero Peels, Exact Portions',
              desc: 'Order exact 250g, 500g, or custom gram cuts so half-used vegetables never spoil in the fridge.',
            },
          ].map((pillar) => (
            <div
              key={pillar.title}
              className="vm-bounce-card p-5 rounded-3xl bg-white/85 backdrop-blur-sm border border-[#133224]/10 shadow-xs hover:border-emerald-700/35 hover:shadow-lg hover:-translate-y-1.5 transition-all duration-300 ease-[cubic-bezier(0.34,1.56,0.64,1)] space-y-2"
            >
              <div className="w-10 h-10 rounded-2xl bg-[#EFF5EC] text-[#133224] flex items-center justify-center">
                <pillar.icon className="w-5 h-5 text-emerald-700" />
              </div>
              <h3 className="text-sm font-extrabold text-[#133224]">{pillar.title}</h3>
              <p className="text-xs text-[#133224]/75 leading-relaxed">{pillar.desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* 6. LOCAL WOMEN PREPARATION PARTNER SECTION */}
      <section className="vm-reveal-section relative z-10 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pb-12">
        <div className="bg-[#133224] text-[#FAF6EA] rounded-3xl p-8 sm:p-10 grid grid-cols-1 lg:grid-cols-12 gap-8 items-center border border-[#9AE633]/25 shadow-xl">
          <div className="lg:col-span-7 space-y-4">
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-white/10 text-[#9AE633] text-xs font-bold">
              <HeartHandshake className="w-3.5 h-3.5" /> Women as Owners, Not Only Workers
            </span>
            <h2 className="text-3xl sm:text-4xl font-normal leading-tight text-white">
              Building Trusted Neighborhood Food Businesses Together
            </h2>
            <p className="text-sm text-emerald-100/85 leading-relaxed">
              Our mission is to make everyday cooking easier while enabling local women preparation partners to build independent food micro-businesses—backed by verified hygiene SOPs and transparent payouts.
            </p>
            <div className="p-3.5 rounded-2xl bg-white/10 border border-white/10 text-xs text-emerald-50 space-y-1">
              <div className="font-bold text-[#9AE633]">Vision — Founder: Bhakti Jokare</div>
              <p className="text-emerald-100/85">
                &ldquo;A responsible hyperlocal network where household convenience and women&apos;s economic agency grow together.&rdquo;
              </p>
            </div>
            <div className="flex flex-wrap gap-3 pt-2">
              <Link
                to="/prep"
                className="px-5 py-3 rounded-full bg-[#9AE633] hover:bg-[#8cd629] text-[#133224] font-extrabold text-xs sm:text-sm transition-colors"
              >
                Open Women Seller App
              </Link>
              <Link
                to="/delivery"
                className="px-5 py-3 rounded-full bg-white/10 hover:bg-white/20 text-white font-semibold text-xs sm:text-sm border border-white/20 transition-colors"
              >
                Open Rider App
              </Link>
            </div>
          </div>

          <div className="lg:col-span-5 grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="p-4 rounded-2xl bg-white/10 border border-white/15">
              <div className="text-xs font-bold text-[#9AE633] mb-1">Sunita&apos;s Clean Kitchen • Kothrud</div>
              <p className="text-xs text-emerald-100/90 leading-relaxed">
                &ldquo;Having my own verified kitchen storefront badge and weekly payouts helped me turn home vegetable prep into a steady local micro-business.&rdquo;
              </p>
            </div>
            <div className="p-4 rounded-2xl bg-white/10 border border-white/15">
              <div className="text-xs font-bold text-[#9AE633] mb-1">Kavita Home Prep Hub • Karve Nagar</div>
              <p className="text-xs text-emerald-100/90 leading-relaxed">
                &ldquo;The batch code &amp; cold-chain checklist builds real customer trust—families re-order our methi and sambar packs every week.&rdquo;
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* 7. CUSTOMER TESTIMONIALS */}
      <section className="vm-reveal-section relative z-10 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
        <div className="mb-5">
          <span className="text-xs font-extrabold uppercase tracking-wider text-emerald-700">
            Loved Across Pune Zones
          </span>
          <h2 className="text-2xl font-bold text-[#133224]">What Busy Families Say</h2>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {[
            {
              name: 'Riya Sharma',
              loc: 'IT Engineer, Kothrud',
              quote:
                'Coming home at 7:30 PM and having triple-washed palak, peeled potatoes, and shelled green peas ready to cook has changed weeknight dinners.',
            },
            {
              name: 'Aarav Joshi',
              loc: 'Graduate Student, Karve Nagar',
              quote:
                'No more half-used veggies rotting in the fridge. Ordering exact 250g diced bhindi and chopped onions saves time and waste.',
            },
            {
              name: 'Dr. Sneha Gokhale',
              loc: 'Paediatrician, Baner',
              quote:
                'Knowing every rupee of prep fee supports a verified woman in my neighborhood—and seeing live OTP delivery—gives complete peace of mind.',
            },
          ].map((t) => (
            <div key={t.name} className="vm-bounce-card p-5 rounded-3xl bg-white/85 backdrop-blur-sm border border-[#133224]/10 shadow-xs hover:shadow-lg hover:-translate-y-1.5 transition-all duration-300 ease-[cubic-bezier(0.34,1.56,0.64,1)]">
              <div className="flex items-center gap-0.5 text-amber-500 mb-2">
                {Array.from({ length: 5 }).map((_, i) => (
                  <Star key={i} className="w-3.5 h-3.5 fill-current" />
                ))}
              </div>
              <p className="text-xs text-[#133224]/80 leading-relaxed mb-3">&ldquo;{t.quote}&rdquo;</p>
              <div className="text-xs font-bold text-[#133224]">{t.name}</div>
              <div className="text-[11px] text-emerald-800/65">{t.loc}</div>
            </div>
          ))}
        </div>
      </section>

      {/* 8. FINAL CALL TO ACTION — Vegetables settle naturally near this concluding band */}
      <section id="final-cta" className="vm-reveal-section relative z-10 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-10 pb-4">
        <div className="rounded-[2rem] bg-gradient-to-r from-[#EFF5EC]/82 via-[#E5F0E1]/82 to-[#FAF6EA]/82 backdrop-blur-sm border-2 border-[#133224]/15 p-8 sm:p-10 text-center space-y-4 shadow-sm">
          <span className="inline-flex items-center gap-1.5 px-3.5 py-1 rounded-full bg-[#133224] text-[#9AE633] text-xs font-extrabold">
            Freshness Settled at Your Doorstep
          </span>
          <h2 className="text-3xl sm:text-4xl font-normal text-[#133224]">
            Cook Fresh Tonight Without the 45-Minute Prep
          </h2>
          <p className="text-sm text-[#133224]/75 max-w-xl mx-auto">
            Browse 43 triple-washed, portion-cut vegetables and ready-to-cook packs from verified neighborhood kitchens.
          </p>
          <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
            <a
              href="#catalogue"
              className="inline-flex items-center gap-2 px-6 py-3.5 rounded-full bg-[#133224] hover:bg-[#1d4834] text-[#9AE633] font-extrabold text-sm shadow-md transition-colors"
            >
              Explore Fresh Vegetables <ArrowRight className="w-4 h-4" />
            </a>
            <Link
              to="/orders"
              className="inline-flex items-center gap-2 px-5 py-3.5 rounded-full bg-white hover:bg-emerald-50 border border-[#133224]/20 text-[#133224] font-bold text-sm transition-colors"
            >
              Track Live Orders
            </Link>
          </div>
        </div>
      </section>

      <ProductDetailModal
        vegetable={activeVeg}
        onClose={() => setActiveVeg(null)}
        onAdded={showToast}
      />
    </div>
  );
};
