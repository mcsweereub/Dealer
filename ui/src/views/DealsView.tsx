import { useMemo, useState } from "react";
import type { Shell } from "../App";
import { useApi, useLoad } from "../api";
import { monthName, nextMonths } from "../format";
import { FareCard } from "./FareCard";

const REGIONS = ["Europe", "Middle East & Africa", "Asia", "North America", "Caribbean & Latin America", "Oceania"];

export function DealsView({ shell }: { shell: Shell }) {
  const api = useApi();
  const [kind, setKind] = useState<"all" | "watch" | "discover">("all");
  const [sort, setSort] = useState<"score" | "price" | "date" | "recent">("score");
  const [region, setRegion] = useState("");
  const [month, setMonth] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [gone, setGone] = useState<Set<number>>(new Set());

  const deals = useLoad(
    () => api.deals({ kind, sort, region, month, max_price: maxPrice ? Number(maxPrice) : undefined }),
    [kind, sort, region, month, maxPrice, shell.dataVersion],
  );
  const watches = useLoad(() => api.watches(), [shell.dataVersion]);
  const watchNames = useMemo(
    () => new Map((watches.data?.watches ?? []).map((w) => [w.id, w.name])),
    [watches.data],
  );
  const list = (deals.data?.deals ?? []).filter((d) => !gone.has(d.id));
  const c = shell.status?.counts;
  const noScans = shell.status && !shell.status.last_scan && shell.status.scan.status !== "running";

  return (
    <section>
      <header className="dlr-head">
        <div>
          <h1>Deals</h1>
          <p className="dlr-muted">
            Fares well below what the route usually costs, plus anything under the budget on your trips.
          </p>
        </div>
        <button onClick={() => api.markAllSeen(kind).then(() => { deals.reload(); shell.refreshStatus(); })}>
          Mark all seen
        </button>
      </header>

      <div className="dlr-toolbar">
        <div className="dlr-seg" role="tablist">
          {([["all", "All"], ["watch", "My trips"], ["discover", "Discovered"]] as const).map(([k, label]) => (
            <button key={k} role="tab" aria-selected={kind === k} className={kind === k ? "on" : ""} onClick={() => setKind(k)}>
              {label}
              {c && k !== "all" && c[k].deals ? <span className="dlr-muted"> {c[k].deals}</span> : null}
            </button>
          ))}
        </div>
        <select value={month} onChange={(e) => setMonth(e.target.value)} aria-label="Departure month">
          <option value="">Any month</option>
          {nextMonths(12).map((m) => <option key={m} value={m}>{monthName(m)}</option>)}
        </select>
        <select value={region} onChange={(e) => setRegion(e.target.value)} aria-label="Region">
          <option value="">Anywhere</option>
          {REGIONS.map((r) => <option key={r}>{r}</option>)}
        </select>
        <input className="dlr-num" type="number" min={0} placeholder="Max £" value={maxPrice}
          onChange={(e) => setMaxPrice(e.target.value)} aria-label="Maximum price" />
        <select value={sort} onChange={(e) => setSort(e.target.value as typeof sort)} aria-label="Sort">
          <option value="score">Biggest saving</option>
          <option value="price">Cheapest</option>
          <option value="date">Soonest</option>
          <option value="recent">Newest</option>
        </select>
      </div>

      {deals.error && <p className="dlr-error">{deals.error}</p>}
      {noScans && (
        <div className="dlr-empty">
          <p>No scans yet. Run one to sweep fares out of London for the next few months.</p>
          <button className="dlr-primary" onClick={() => shell.scan("all")}>Scan now</button>
        </div>
      )}
      {!noScans && !deals.loading && list.length === 0 && (
        <div className="dlr-empty">
          <p>No deals match right now.</p>
          <p className="dlr-muted dlr-small">
            Deals need some price history per route: the first scans establish what's typical, so
            more turn up after a few days. Explore lists the cheapest fares in the meantime.
          </p>
        </div>
      )}
      <div className="dlr-list">
        {list.map((d) => (
          <FareCard key={d.id} offer={d} liveCheck={!!shell.status?.live_check}
            watchName={d.watch_id ? watchNames.get(d.watch_id) : undefined}
            onChange={(o) => { if (!o) setGone(new Set(gone).add(d.id)); shell.refreshStatus(); }} />
        ))}
      </div>
    </section>
  );
}
