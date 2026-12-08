export interface UserSummary {
  id: number;
  full_name: string;
  mobile: string;
  email?: string | null;
  role: 'customer' | 'prep_partner' | 'delivery_partner' | 'admin';
  is_active: boolean;
}

export interface Vegetable {
  id: number;
  category_id: number;
  category_name: string;
  category_slug: string;
  is_leafy: boolean;
  slug: string;
  english_name: string;
  hindi_name: string;
  marathi_name?: string | null;
  keywords: string;
  description: string;
  image_url: string;
  available_cut_options: string[];
  available_quantities: string[];
  base_price_250g: number;
  base_price_500g: number;
  base_price_1kg: number;
  price_per_kg_custom: number;
  prep_fee_per_packet: number;
  prep_time_minutes: number;
  is_available: boolean;
  is_popular: boolean;
}

export interface Category {
  id: number;
  name: string;
  slug: string;
  description: string;
  is_leafy: boolean;
}

export interface CartItem {
  id: number;
  vegetable_id: number;
  vegetable: Vegetable;
  quantity_label: string;
  quantity_grams: number;
  cut_preference: string;
  packets: number;
  special_instructions?: string | null;
  unit_price: number;
  line_total: number;
  prep_fee: number;
}

export interface CartSummary {
  total_packets: number;
  items_subtotal: number;
  prep_fee_total: number;
  delivery_charge: number;
  free_delivery_threshold: number;
  final_total: number;
}

export interface SystemStatus {
  environment: string;
  demo_mode: boolean;
  payment_mode: string;
  maps_mode: string;
  otp_mode: string;
}

const TOKEN_KEY = 'vegmitra_token';

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function apiRequest<T = any>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getToken();
  const headers = new Headers(options.headers || {});
  if (!(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }

  const res = await fetch(path, { ...options, headers });
  const text = await res.text();
  let data: any = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { detail: text };
  }

  if (!res.ok) {
    throw new ApiError(res.status, data?.detail || data?.message || `Request failed (${res.status})`);
  }
  return data as T;
}
