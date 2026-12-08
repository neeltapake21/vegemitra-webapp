import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { apiRequest, CartItem, CartSummary, Vegetable } from '../lib/api';
import { trackCartEvent } from '../lib/cartTracker';
import { useAuth } from './AuthContext';

export interface GuestCartDraft {
  vegetable: Vegetable;
  quantity_label: string;
  quantity_grams: number;
  cut_preference: string;
  packets: number;
  special_instructions?: string;
}

interface CartContextValue {
  items: CartItem[];
  summary: CartSummary;
  guestDrafts: GuestCartDraft[];
  loading: boolean;
  refreshCart: () => Promise<void>;
  addToCart: (draft: GuestCartDraft) => Promise<void>;
  updateCartItem: (
    itemId: number,
    patch: Partial<{ quantity_label: string; quantity_grams: number; cut_preference: string; packets: number }>
  ) => Promise<void>;
  removeCartItem: (itemId: number) => Promise<void>;
  removeGuestDraft: (idx: number) => void;
  totalCount: number;
}

const EMPTY_SUMMARY: CartSummary = {
  total_packets: 0,
  items_subtotal: 0,
  prep_fee_total: 0,
  delivery_charge: 0,
  free_delivery_threshold: 299,
  final_total: 0,
};

const GUEST_CART_KEY = 'vegmitra_guest_cart';
const CartContext = createContext<CartContextValue | null>(null);

export const CartProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user } = useAuth();
  const [items, setItems] = useState<CartItem[]>([]);
  const [summary, setSummary] = useState<CartSummary>(EMPTY_SUMMARY);
  const [guestDrafts, setGuestDrafts] = useState<GuestCartDraft[]>(() => {
    try {
      const raw = localStorage.getItem(GUEST_CART_KEY);
      return raw ? JSON.parse(raw) : [];
    } catch {
      return [];
    }
  });
  const [loading, setLoading] = useState(false);

  const saveGuestDrafts = (next: GuestCartDraft[]) => {
    setGuestDrafts(next);
    localStorage.setItem(GUEST_CART_KEY, JSON.stringify(next));
  };

  const refreshCart = useCallback(async () => {
    if (!user || user.role !== 'customer') {
      setItems([]);
      setSummary(EMPTY_SUMMARY);
      return;
    }
    setLoading(true);
    try {
      const data = await apiRequest<{ items: CartItem[]; summary: CartSummary }>('/api/cart');
      setItems(data.items);
      setSummary(data.summary);
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }, [user]);

  // Sync guest drafts into backend cart as soon as customer logs in
  useEffect(() => {
    const syncAndLoad = async () => {
      if (user && user.role === 'customer') {
        if (guestDrafts.length > 0) {
          for (const d of guestDrafts) {
            try {
              await apiRequest('/api/cart/items', {
                method: 'POST',
                body: JSON.stringify({
                  vegetable_id: d.vegetable.id,
                  quantity_label: d.quantity_label,
                  quantity_grams: d.quantity_grams,
                  cut_preference: d.cut_preference,
                  packets: d.packets,
                  special_instructions: d.special_instructions || null,
                }),
              });
            } catch {
              // skip invalid item
            }
          }
          saveGuestDrafts([]);
        }
        await refreshCart();
      } else {
        setItems([]);
        setSummary(EMPTY_SUMMARY);
      }
    };
    syncAndLoad();
  }, [user, refreshCart]);

  const addToCart = async (draft: GuestCartDraft) => {
    if (user && user.role === 'customer') {
      const data = await apiRequest<{ items: CartItem[]; summary: CartSummary }>('/api/cart/items', {
        method: 'POST',
        body: JSON.stringify({
          vegetable_id: draft.vegetable.id,
          quantity_label: draft.quantity_label,
          quantity_grams: draft.quantity_grams,
          cut_preference: draft.cut_preference,
          packets: draft.packets,
          special_instructions: draft.special_instructions || null,
        }),
      });
      setItems(data.items);
      setSummary(data.summary);
      return;
    }

    const next = [...guestDrafts];
    const existingIdx = next.findIndex(
      (g) =>
        g.vegetable.id === draft.vegetable.id &&
        g.quantity_label === draft.quantity_label &&
        g.quantity_grams === draft.quantity_grams &&
        g.cut_preference === draft.cut_preference
    );
    if (existingIdx >= 0) {
      next[existingIdx] = { ...next[existingIdx], packets: next[existingIdx].packets + draft.packets };
    } else {
      next.push(draft);
    }
    saveGuestDrafts(next);
    const snapshot = next.map((g) => ({
      vegetable_id: g.vegetable.id,
      english_name: g.vegetable.english_name,
      quantity_label: g.quantity_label,
      quantity_grams: g.quantity_grams,
      cut_preference: g.cut_preference,
      packets: g.packets,
    }));
    const estValue = next.reduce(
      (sum, g) =>
        sum +
        (Math.round((g.quantity_grams / 250) * g.vegetable.base_price_250g) + g.vegetable.prep_fee_per_packet) *
          g.packets,
      0
    );
    trackCartEvent({
      event_type: 'CART_ITEM_ADDED',
      product_ids: [draft.vegetable.id],
      quantities: [draft.packets],
      prices: [draft.vegetable.base_price_250g],
      cart_snapshot: snapshot,
      cart_value: Math.round(estValue * 100) / 100,
    });
  };

  const updateCartItem = async (
    itemId: number,
    patch: Partial<{ quantity_label: string; quantity_grams: number; cut_preference: string; packets: number }>
  ) => {
    const data = await apiRequest<{ items: CartItem[]; summary: CartSummary }>(`/api/cart/items/${itemId}`, {
      method: 'PATCH',
      body: JSON.stringify(patch),
    });
    setItems(data.items);
    setSummary(data.summary);
  };

  const removeCartItem = async (itemId: number) => {
    const data = await apiRequest<{ items: CartItem[]; summary: CartSummary }>(`/api/cart/items/${itemId}`, {
      method: 'DELETE',
    });
    setItems(data.items);
    setSummary(data.summary);
  };

  const removeGuestDraft = (idx: number) => {
    const removed = guestDrafts[idx];
    const next = guestDrafts.filter((_, i) => i !== idx);
    saveGuestDrafts(next);
    const snapshot = next.map((g) => ({
      vegetable_id: g.vegetable.id,
      english_name: g.vegetable.english_name,
      quantity_label: g.quantity_label,
      quantity_grams: g.quantity_grams,
      cut_preference: g.cut_preference,
      packets: g.packets,
    }));
    const estValue = next.reduce(
      (sum, g) =>
        sum +
        (Math.round((g.quantity_grams / 250) * g.vegetable.base_price_250g) + g.vegetable.prep_fee_per_packet) *
          g.packets,
      0
    );
    trackCartEvent({
      event_type: 'CART_ITEM_REMOVED',
      product_ids: removed ? [removed.vegetable.id] : [],
      cart_snapshot: snapshot,
      cart_value: Math.round(estValue * 100) / 100,
    });
  };

  const totalCount =
    user && user.role === 'customer'
      ? summary.total_packets
      : guestDrafts.reduce((acc, g) => acc + g.packets, 0);

  return (
    <CartContext.Provider
      value={{
        items,
        summary,
        guestDrafts,
        loading,
        refreshCart,
        addToCart,
        updateCartItem,
        removeCartItem,
        removeGuestDraft,
        totalCount,
      }}
    >
      {children}
    </CartContext.Provider>
  );
};

export function useCart() {
  const ctx = useContext(CartContext);
  if (!ctx) throw new Error('useCart must be used inside CartProvider');
  return ctx;
}
