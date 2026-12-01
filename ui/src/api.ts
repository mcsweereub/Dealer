import { createContext, useContext, useEffect, useState } from "react";
import type { FeedsStatus, HolidayBreak, Notification, Offer, PositioningCombo, Place, ScanState, Settings, SpottedItem, Status, Watch, WatchInput } from "./types";

type Query = Record<string, string | number | boolean | null | undefined>;

function qs(q?: Query): string {
  if (!q) return "";
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(q)) if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
}

export function createApi(base: string, token?: string) {
  const headers: Record<string, string> = token ? { "X-Hub-Token": token } : {};

  async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
    const r = await fetch(base + path, {
      method,
      headers: body === undefined ? headers : { ...headers, "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!r.ok) {
      let msg = (await r.text()).slice(0, 300);
      try {
        const j = JSON.parse(msg);
        const d = j.detail;
        msg = typeof d === "string" ? d : Array.isArray(d) ? d.map((e: any) => e.msg).join("; ") : msg;
      } catch {
        /* not JSON */
      }
      throw new Error(msg || `${r.status}`);
    }
    return r.json() as Promise<T>;
  }
  const get = <T,>(path: string, q?: Query) => call<T>("GET", path + qs(q));

  return {
    status: () => get<Status>("/api/status"),
    deals: (q: Query) => get<{ deals: Offer[] }>("/api/deals", q),
    explore: (q: Query) => get<{ destinations: Offer[] }>("/api/explore", q),
    holidays: (q: Query) =>
      get<{ breaks: HolidayBreak[]; enabled: boolean; count_travel_days: boolean }>("/api/holidays", q),
    positioning: (q: Query) => get<{ combos: PositioningCombo[]; hubs: string[] }>("/api/positioning", q),
    offers: (q: Query) => get<{ offers: Offer[] }>("/api/offers", q),
    history: (route: string) => get<{ daily: { day: string; price: number; n: number }[] }>("/api/history", { route }),
    setStatus: (id: number, status: Offer["status"]) => call<{ ok: boolean }>("POST", `/api/offers/${id}/status`, { status }),
    markAllSeen: (kind: string) => call<{ updated: number }>("POST", "/api/deals/mark-seen", { kind }),
    liveCheck: (id: number) => call<{ offer: Offer }>("POST", `/api/offers/${id}/live`),
    watches: () => get<{ watches: Watch[] }>("/api/watches"),
    createWatch: (w: WatchInput) => call<{ watch: Watch }>("POST", "/api/watches", w),
    updateWatch: (id: number, w: WatchInput) => call<{ watch: Watch }>("PUT", `/api/watches/${id}`, w),
    deleteWatch: (id: number) => call<{ ok: boolean }>("DELETE", `/api/watches/${id}`),
    scan: (scope = "all") => call<{ scan: ScanState }>("POST", "/api/scan", { scope }),
    settings: () => get<{ settings: Settings; defaults: Settings }>("/api/settings"),
    saveSettings: (s: Partial<Settings>) => call<{ settings: Settings }>("PUT", "/api/settings", s),
    spotted: (show: string) => get<{ items: SpottedItem[] }>("/api/spotted", { show }),
    setSpottedStatus: (id: number, status: SpottedItem["status"]) =>
      call<{ ok: boolean }>("POST", `/api/spotted/${id}/status`, { status }),
    markSpottedSeen: () => call<{ updated: number }>("POST", "/api/spotted/mark-seen"),
    refreshFeeds: () =>
      call<{ fetched: number; new: number; errors: string[]; skipped: string[]; feeds: FeedsStatus }>("POST", "/api/feeds/refresh"),
    notifications: () => get<{ notifications: Notification[]; unread: number }>("/api/notifications"),
    markNotificationsRead: () => call<{ updated: number }>("POST", "/api/notifications/read", {}),
    testNotification: (channel: "toast" | "email" = "toast") =>
      call<{ ok: boolean; error: string | null; to?: string | null }>("POST", "/api/notifications/test", { channel }),
    places: (q: string) => get<{ places: Place[]; regions: string[]; london: Record<string, string> }>("/api/places", { q }),
  };
}

export type Api = ReturnType<typeof createApi>;
export const ApiContext = createContext<Api | null>(null);

export function useApi(): Api {
  const api = useContext(ApiContext);
  if (!api) throw new Error("useApi outside DealerModule");
  return api;
}

/** Tiny fetch hook: { data, error, loading, reload }. */
export function useLoad<T>(load: () => Promise<T>, deps: unknown[]) {
  const [state, setState] = useState<{ data?: T; error?: string; loading: boolean }>({ loading: true });
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    setState((s) => ({ ...s, loading: true }));
    load().then(
      (data) => live && setState({ data, loading: false }),
      (e) => live && setState({ error: String(e?.message ?? e), loading: false }),
    );
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { ...state, reload: () => setTick((t) => t + 1) };
}
