import React, { useEffect, useState } from 'react';
import { Check, Clock, Leaf, Minus, Plus, Scissors, X } from 'lucide-react';
import { Vegetable } from '../lib/api';
import { trackCartEvent } from '../lib/cartTracker';
import { useCart } from '../context/CartContext';

interface ProductDetailModalProps {
  vegetable: Vegetable | null;
  onClose: () => void;
  onAdded?: (msg: string) => void;
}

export const ProductDetailModal: React.FC<ProductDetailModalProps> = ({
  vegetable,
  onClose,
  onAdded,
}) => {
  const { addToCart } = useCart();
  const [qtyLabel, setQtyLabel] = useState<'250g' | '500g' | '1kg' | 'custom'>('500g');
  const [customGrams, setCustomGrams] = useState(750);
  const [cutPref, setCutPref] = useState('');
  const [packets, setPackets] = useState(1);
  const [instructions, setInstructions] = useState('');
  const [adding, setAdding] = useState(false);

  useEffect(() => {
    if (vegetable) {
      setQtyLabel('500g');
      setCustomGrams(750);
      setCutPref(vegetable.available_cut_options[0] || 'Chopped');
      setPackets(1);
      setInstructions('');
      trackCartEvent({
        event_type: 'PRODUCT_VIEWED',
        product_ids: [vegetable.id],
        prices: [vegetable.base_price_500g],
        event_data: { slug: vegetable.slug, category: vegetable.category_name },
      });
    }
  }, [vegetable]);

  if (!vegetable) return null;

  const grams =
    qtyLabel === '250g' ? 250 : qtyLabel === '500g' ? 500 : qtyLabel === '1kg' ? 1000 : customGrams;

  const unitPrice =
    qtyLabel === '250g'
      ? vegetable.base_price_250g
      : qtyLabel === '500g'
      ? vegetable.base_price_500g
      : qtyLabel === '1kg'
      ? vegetable.base_price_1kg
      : Math.round((customGrams / 1000) * vegetable.price_per_kg_custom * 100) / 100;

  const lineTotal = Math.round(unitPrice * packets * 100) / 100;
  const prepFee = Math.round(vegetable.prep_fee_per_packet * packets * 100) / 100;

  const handleAdd = async () => {
    setAdding(true);
    try {
      await addToCart({
        vegetable,
        quantity_label: qtyLabel,
        quantity_grams: grams,
        cut_preference: cutPref,
        packets,
        special_instructions: instructions.trim() || undefined,
      });
      trackCartEvent({
        event_type: 'PRODUCT_ADDED_TO_CART',
        product_ids: [vegetable.id],
        quantities: [packets],
        prices: [unitPrice],
        event_data: { quantity_label: qtyLabel, cut_preference: cutPref },
      });
      if (onAdded) {
        onAdded(`Added ${packets} × ${vegetable.english_name} (${qtyLabel}, ${cutPref})`);
      }
      onClose();
    } finally {
      setAdding(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-emerald-950/50 backdrop-blur-xs flex items-center justify-center p-4">
      <div className="bg-white rounded-3xl max-w-2xl w-full overflow-hidden shadow-2xl border border-emerald-900/10 max-h-[92vh] flex flex-col">
        <div className="relative bg-emerald-50/70 p-6 flex flex-col sm:flex-row gap-5 items-center border-b border-emerald-900/10">
          <button
            onClick={onClose}
            className="absolute right-4 top-4 p-2 rounded-full bg-white/90 hover:bg-white text-emerald-950 shadow-xs"
          >
            <X className="w-5 h-5" />
          </button>

          <img
            src={vegetable.image_url}
            alt={vegetable.english_name}
            className="w-40 h-32 object-cover rounded-2xl bg-white border border-emerald-900/10 shrink-0 shadow-xs"
          />

          <div className="flex-1 text-center sm:text-left">
            <div className="flex flex-wrap items-center justify-center sm:justify-start gap-2 mb-1">
              <span className="px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-800 text-[11px] font-bold">
                {vegetable.category_name}
              </span>
              <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-800/75">
                <Clock className="w-3 h-3" /> ~{vegetable.prep_time_minutes} mins prep
              </span>
            </div>
            <h2 className="text-2xl font-bold text-emerald-950">{vegetable.english_name}</h2>
            <p className="text-sm font-medium text-emerald-800/80">
              {vegetable.hindi_name}
              {vegetable.marathi_name ? ` • ${vegetable.marathi_name}` : ''}
            </p>
            <p className="text-xs text-emerald-900/70 mt-2 leading-relaxed">{vegetable.description}</p>
          </div>
        </div>

        <div className="p-6 overflow-y-auto space-y-5">
          {/* Quantity Selector */}
          <div>
            <label className="block text-xs font-bold uppercase tracking-wider text-emerald-900/70 mb-2">
              1. Select Weight per Packet
            </label>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              {(['250g', '500g', '1kg', 'custom'] as const).map((q) => {
                const price =
                  q === '250g'
                    ? vegetable.base_price_250g
                    : q === '500g'
                    ? vegetable.base_price_500g
                    : q === '1kg'
                    ? vegetable.base_price_1kg
                    : null;
                return (
                  <button
                    key={q}
                    type="button"
                    onClick={() => setQtyLabel(q)}
                    className={`p-3 rounded-2xl border text-left transition-all ${
                      qtyLabel === q
                        ? 'border-emerald-700 bg-emerald-50 ring-2 ring-emerald-600/20'
                        : 'border-emerald-900/15 hover:border-emerald-600/40'
                    }`}
                  >
                    <div className="text-sm font-bold text-emerald-950 capitalize">{q}</div>
                    <div className="text-xs font-semibold text-emerald-700 tabular-nums">
                      {price !== null ? `₹${price}` : `₹${vegetable.price_per_kg_custom}/kg`}
                    </div>
                  </button>
                );
              })}
            </div>

            {qtyLabel === 'custom' && (
              <div className="mt-3 p-3.5 rounded-2xl bg-emerald-50/60 border border-emerald-200 flex items-center justify-between gap-4">
                <div>
                  <div className="text-xs font-bold text-emerald-950">Custom Weight (grams)</div>
                  <div className="text-[11px] text-emerald-800/70">100g – 3000g in 50g steps</div>
                </div>
                <div className="flex items-center gap-2">
                  <input
                    type="number"
                    min={100}
                    max={3000}
                    step={50}
                    value={customGrams}
                    onChange={(e) => setCustomGrams(Math.max(100, Math.min(3000, Number(e.target.value) || 250)))}
                    className="w-24 px-3 py-1.5 rounded-xl border border-emerald-300 bg-white text-sm font-bold text-emerald-950 tabular-nums"
                  />
                  <span className="text-xs font-semibold text-emerald-800">g</span>
                </div>
              </div>
            )}
          </div>

          {/* Cutting Preference */}
          <div>
            <label className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-emerald-900/70 mb-2">
              <Scissors className="w-3.5 h-3.5 text-emerald-700" />
              2. Select Cutting & Cleaning Style
            </label>
            <div className="flex flex-wrap gap-2">
              {vegetable.available_cut_options.map((cut) => (
                <button
                  key={cut}
                  type="button"
                  onClick={() => setCutPref(cut)}
                  className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full text-xs font-semibold border transition-all ${
                    cutPref === cut
                      ? 'bg-emerald-700 text-white border-emerald-700 shadow-xs'
                      : 'bg-white text-emerald-900 border-emerald-900/15 hover:bg-emerald-50'
                  }`}
                >
                  {cutPref === cut && <Check className="w-3.5 h-3.5" />}
                  {cut}
                </button>
              ))}
            </div>
          </div>

          {/* Packets & Instructions */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 items-start">
            <div>
              <label className="block text-xs font-bold uppercase tracking-wider text-emerald-900/70 mb-2">
                3. Packets
              </label>
              <div className="inline-flex items-center border border-emerald-900/15 rounded-2xl bg-stone-50 p-1">
                <button
                  type="button"
                  onClick={() => setPackets((p) => Math.max(1, p - 1))}
                  className="p-2 rounded-xl hover:bg-white text-emerald-900"
                >
                  <Minus className="w-4 h-4" />
                </button>
                <span className="w-10 text-center font-bold text-sm tabular-nums">{packets}</span>
                <button
                  type="button"
                  onClick={() => setPackets((p) => Math.min(20, p + 1))}
                  className="p-2 rounded-xl hover:bg-white text-emerald-900"
                >
                  <Plus className="w-4 h-4" />
                </button>
              </div>
            </div>

            <div className="sm:col-span-2">
              <label className="block text-xs font-bold uppercase tracking-wider text-emerald-900/70 mb-2">
                Special Preparation Note (Optional)
              </label>
              <input
                type="text"
                value={instructions}
                onChange={(e) => setInstructions(e.target.value)}
                placeholder="e.g. Medium cubes for paneer sabzi, keep stems separate..."
                className="w-full px-3.5 py-2.5 rounded-xl border border-emerald-900/15 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-600/30"
              />
            </div>
          </div>

          {/* Transparent Pricing Summary */}
          <div className="p-4 rounded-2xl bg-emerald-50/80 border border-emerald-200/80 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="space-y-0.5 text-xs text-emerald-900/80">
              <div className="flex items-center gap-1.5 font-semibold text-emerald-950">
                <Leaf className="w-3.5 h-3.5 text-emerald-700" />
                Vegetables: <span className="tabular-nums font-bold">₹{lineTotal}</span>
                <span className="text-emerald-800/60">•</span>
                Hygienic Wash & Cut Fee: <span className="tabular-nums font-bold">₹{prepFee}</span>
              </div>
              <p className="text-[11px] text-emerald-800/75">
                85% of the preparation fee goes directly to the local woman partner preparing your pack.
              </p>
            </div>
            <button
              type="button"
              disabled={adding}
              onClick={handleAdd}
              className="px-6 py-3 rounded-2xl bg-emerald-700 hover:bg-emerald-800 text-white font-bold text-sm shadow-sm transition-colors shrink-0 tabular-nums"
            >
              {adding ? 'Adding...' : `Add to Cart • ₹${(lineTotal + prepFee).toFixed(0)}`}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
