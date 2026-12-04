// Mirrors the API's JSON. Treat optional-looking fields as possibly null.

export type Grade = "great" | "good" | null;

export interface Offer {
  id: number;
  scope: string;
  watch_id: number | null;
  route: string;
  origin: string;
  destination: string;
  origin_airport: string;
  destination_airport: string;
  depart_date: string;
  return_date: string | null;
  nights: number | null;
  price: number;
  prev_price: number | null;
  low_price: number | null;
  currency: string;
  airline: string | null;
  flight_number: string | null;
  transfers: number | null;
  return_transfers: number | null;
  duration_min: number | null;
  link: string | null;
  source: string;
  baseline: number | null;
  discount: number | null;
  samples: number | null;
  grade: Grade;
  new_low: number;
  under_budget: number;
  interesting: number;
  status: "new" | "seen" | "dismissed";
  first_seen: string;
  last_seen: string;
  live_price: number | null;
  live_currency: string | null;
  live_summary: string | null;
  live_checked_at: string | null;
  google_level: "low" | "typical" | "high" | null;
  google_low: number | null;
  google_high: number | null;
  google_checked_at: string | null;
  destination_name: string;
  country: string;
  region: string;
  subregion: string | null;
  destination_airport_name: string;
  origin_airport_name: string;
  options?: number;
  first_price: number | null;
  drop: number | null;
  distance_km: number | null;
  pence_per_km: number | null;
  days_away: number | null;
  leave_days: number | null;
  ground_cost: number;
  bag_cost: number;
  bag_known: boolean;
  total_price: number;
  airline_code: string;
  history_days: number | null;
  history_needed: number;
  /** Cheapest price other sources have for the same trip (route and dates). */
  alts?: AltPrice[];
}

export interface AltPrice {
  source: string;
  price: number;
  currency: string;
  last_seen: string;
}

export interface HolidayBreak {
  name: string;
  start: string;
  end: string;
  days: number;
  trips: Offer[];
  stretch: { side: "before" | "after"; start: string; end: string; days: number; leave: number; trips: Offer[] }[];
}

export interface PositioningCombo {
  hub: string;
  destination: string;
  total: number;
  currency: string;
  long: Offer;
  position: Offer;
  london: Offer | null;
  saving: number | null;
  approx: boolean;
}

export interface WatchInput {
  name: string;
  origins: string[];
  destinations: string[];
  depart_from: string;
  depart_to: string;
  return_by: string | null;
  trip: "return" | "oneway";
  min_nights: number | null;
  max_nights: number | null;
  max_price: number | null;
  direct_only: boolean;
  enabled: boolean;
  notes: string;
}

export interface Watch extends WatchInput {
  id: number;
  created_at: string;
  best_price: number | null;
  offers: number;
  deals: number;
  unread: number;
  destination_names: string[];
  expired: boolean;
}

export interface ScanState {
  status: "idle" | "running" | "ok" | "partial" | "error";
  scope?: string;
  done?: number;
  total?: number;
  message?: string;
  started_at?: string;
  finished_at?: string;
}

export interface ScanRow {
  id: number;
  scope: string;
  started_at: string;
  finished_at: string | null;
  status: string;
  queries: number;
  fares: number;
  deals: number;
  errors: number;
  message: string | null;
}

export interface Counts {
  deals: number;
  unread: number;
  offers: number;
}

export interface Status {
  provider: string;
  demo: boolean;
  cached_prices: boolean;
  keys: { travelpayouts: boolean; duffel: boolean; serpapi: boolean; imap: boolean };
  google: GoogleBudget | null;
  feeds: FeedsStatus | null;
  alerts: { unread: number; toast_error: string | null; email_ready: boolean; email_error: string | null; quiet_now: boolean; held: number } | null;
  live_check: boolean;
  live_source: string | null;
  scan: ScanState;
  next_scan: string | null;
  history_since: string | null;
  min_history_days: number;
  last_scan: ScanRow | null;
  recent_scans: ScanRow[];
  counts: { discover: Counts; watch: Counts };
}

export interface Settings {
  origins: string[];
  discover_months: number;
  discover_trip: "return" | "oneway";
  discover_min_nights: number | null;
  discover_max_nights: number | null;
  discover_max_price: number | null;
  discover_direct_only: boolean;
  scan_interval_hours: number;
  auto_scan: boolean;
  good_discount: number;
  great_discount: number;
  min_samples: number;
  min_history_days: number;
  lookback_days: number;
  watch_drop_alert: number;
  positioning_enabled: boolean;
  positioning_hubs: string[];
  positioning_months: number;
  holidays_enabled: boolean;
  holidays_stretch_leave: number;
  airport_costs: Record<string, number>;
  bags: "none" | "cabin" | "hold";
  bag_fees: Record<string, { cabin?: number; hold?: number }>;
  leave_count_travel_days: boolean;
  google_enabled: boolean;
  google_monthly_budget: number;
  google_check_hours: number;
  google_insights: boolean;
  feeds_enabled: boolean;
  feed_urls: string[];
  feeds_interval_minutes: number;
  feeds_include_uk: boolean;
  ryanair_enabled: boolean;
  ryanair_airports: string[];
  mail_enabled: boolean;
  mail_senders: string[];
  mail_lookback_days: number;
  notify_enabled: boolean;
  notify_toast: boolean;
  notify_email: boolean;
  notify_email_to: string;
  quiet_enabled: boolean;
  quiet_start: string;
  quiet_end: string;
  notify_watch: boolean;
  notify_discover_great: boolean;
  notify_spotted: "trips" | "london" | "off";
}

export interface Notification {
  id: number;
  kind: "watch" | "discover" | "spotted";
  ref: string | null;
  title: string;
  body: string;
  link: string | null;
  created_at: string;
  read: number;
}

export interface FeedSource {
  url: string;
  name: string;
  ok_at?: string | null;
  error?: string | null;
  error_at?: string | null;
  refused_at?: string | null;
  items?: number;
  deals?: number;
}

export interface FeedsStatus {
  enabled: boolean;
  unread: number;
  last_poll: string | null;
  next_poll: string | null;
  sources: FeedSource[];
}

/** A post from a deal site's feed. */
export interface SpottedItem {
  id: number;
  feed: string;
  title: string;
  link: string | null;
  published_at: string | null;
  summary: string | null;
  categories: string[];
  price: number | null;
  currency: string | null;
  origin_match: "london" | "uk" | "other";
  destination: string | null;
  destination_name: string | null;
  country: string | null;
  region: string | null;
  status: "new" | "seen" | "dismissed";
  first_seen: string;
  ours: { price: number; currency: string; depart_date: string; return_date: string | null; source: string } | null;
  watches: { id: number; name: string }[];
}

export interface GoogleBudget {
  budget: number;
  used_month: number;
  used_today: number;
  allowance_today: number;
  account_left: number | null;
  account_per_month: number | null;
  next_scan: { searches: number; trips: number; waiting: number };
}

export interface Place {
  code: string;
  name: string;
  country: string;
  region: string;
}
