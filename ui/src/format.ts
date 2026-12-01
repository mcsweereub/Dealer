const money = new Map<string, Intl.NumberFormat>();

export function price(v: number | null | undefined, currency = "GBP"): string {
  if (v === null || v === undefined) return "–";
  const c = (currency || "GBP").toUpperCase();
  if (!money.has(c)) {
    try {
      money.set(c, new Intl.NumberFormat("en-GB", { style: "currency", currency: c, maximumFractionDigits: 0 }));
    } catch {
      money.set(c, new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 }));
    }
  }
  return money.get(c)!.format(v);
}

const dayFmt = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short" });
const shortFmt = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });
const monthFmt = new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric" });

const parse = (d: string) => new Date(d.length === 10 ? `${d}T12:00:00` : d);

export const day = (d: string | null) => (d ? dayFmt.format(parse(d)) : "");
export const shortDay = (d: string | null) => (d ? shortFmt.format(parse(d)) : "");
export const monthName = (ym: string) => monthFmt.format(parse(`${ym}-01`));

export function when(iso: string | null | undefined): string {
  if (!iso) return "never";
  const ms = parse(iso).getTime() - Date.now();
  const mins = Math.round(ms / 60000);
  const abs = Math.abs(mins);
  const txt = abs < 1 ? "now" : abs < 60 ? `${abs} min` : abs < 48 * 60 ? `${Math.round(abs / 60)} h` : `${Math.round(abs / 1440)} days`;
  if (txt === "now") return "just now";
  return ms < 0 ? `${txt} ago` : `in ${txt}`;
}

export function stops(n: number | null | undefined): string {
  if (n === null || n === undefined) return "";
  return n === 0 ? "direct" : n === 1 ? "1 stop" : `${n} stops`;
}

export function nights(n: number | null): string {
  if (n === null) return "one way";
  return n === 1 ? "1 night" : `${n} nights`;
}

export function pct(d: number | null): string {
  return d === null ? "" : `${Math.round(d * 100)}%`;
}

/** The next n months as YYYY-MM, starting with the current one. */
export function nextMonths(n: number): string[] {
  const out: string[] = [];
  const now = new Date();
  for (let i = 0; i < n; i++) {
    const d = new Date(now.getFullYear(), now.getMonth() + i, 1);
    out.push(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`);
  }
  return out;
}

export function isoDate(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** Annual leave a trip needs: "no leave", "1 day's leave", "2 days' leave". */
export const leave = (n: number | null) =>
  n === null ? "" : n === 0 ? "no leave" : n === 1 ? "1 day's leave" : `${n} days' leave`;

/** "£85 all in: £10 to LGW and back, £40 bags (estimate)", or "" when nothing is added. */
export function allIn(o: { price: number; currency: string; ground_cost: number; bag_cost: number; total_price: number; origin_airport: string; return_date: string | null }): string {
  if (!(o.ground_cost > 0) && !(o.bag_cost > 0)) return "";
  const parts = [];
  if (o.ground_cost > 0) parts.push(`${price(o.ground_cost, o.currency)} to ${o.origin_airport.slice(0, 3)}${o.return_date ? " and back" : ""}`);
  if (o.bag_cost > 0) parts.push(`${price(o.bag_cost, o.currency)} bags (estimate)`);
  return `${price(o.total_price, o.currency)} all in: ${parts.join(", ")}`;
}
