import { useMemo, useState } from "react";
import type { Shell } from "../App";
import { useApi, useLoad } from "../api";
import { day, isoDate, monthName, nextMonths } from "../format";
import { FareCard } from "./FareCard";
import { AirportSelect, Check, LENGTHS, LengthSelect, RegionSelect, SourceSelect, type Length } from "./Filters";

type Show = "top" | "rated" | "budget" | "all";
const SHOWS: [Show, string, string][] = [
  ["top", "Top deals", "Great deals, plus anything under the budget on your trips"],
  ["rated", "Good or better", "Every fare rated good or great against its usual price"],
  ["budget", "Under budget", "Fares under the budget you set on a trip"],
  ["all", "Everything", "Every fare flagged for any reason, including price drops"],
];

export function DealsView({ shell }: { shell: Shell }) {
  const api = useApi();
  const [kind, setKind] = useState<"all" | "watch" | "discover">("all");
  const [sort, setSort] = useState<"score" | "price" | "date" | "recent">("score");
  const [region, setRegion] = useState("");
  const [month, setMonth] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [show, setShow] = useState<Show>("top");
  const [more, setMore] = useState(false);
  const [unread, setUnread] = useState(false);
  const [direct, setDirect] = useState(false);
  const [source, setSource] = useState("");
  const [airport, setAirport] = useState("");
  const [length, setLength] = useState<Length>("any");
  const [gone, setGone] = useState<Set<number>>(new Set());
  const [lo, hi] = LENGTHS[length];
  const extraFilters = [unread, direct, source, airport, length !== "any"].filter(Boolean).length;
  const clear = () => {
    setRegion(""); setMonth(""); setMaxPrice(""); setUnread(false); setDirect(false); setSource(""); setAirport(""); setLength("any");
  };

  const deals = useLoad(
    () => api.deals({ kind, sort, region, month, max_price: maxPrice ? Number(maxPrice) : undefined, show,
      unread, direct, source, origin_airport: airport, min_nights: lo, max_nights: hi }),
    [kind, sort, region, month, maxPrice, show, unread, direct, source, airport, length, shell.dataVersion],
  );
  const watches = useLoad(() => api.watches(), [shell.dataVersion]);
  const watchNames = useMemo(
    () => new Map((watches.data?.watches ?? []).map((w) => [w.id, w.name])),
    [watches.data],
  );
  const list = (deals.data?.deals ?? []).filter((d) => !gone.has(d.id));
  const c = shell.status?.counts;
  const since = shell.status?.history_since;
  const ratingsFrom = since
    ? isoDate(new Date(new Date(`${since}T12:00:00`).getTime() + (shell.status!.min_history_days - 1) * 864e5))
    : null;
  const pending = ratingsFrom !== null && ratingsFrom > isoDate(new Date());
  const noScans = shell.status && !shell.status.last_scan && shell.status.scan.status !== "running";
  const empty = !noScans && !deals.loading && !deals.error && list.length === 0;
  // No deals (e.g. while price history builds): show the cheapest fares instead of an empty page.
  const cheapest = useLoad(
    () => empty
      ? api.explore({ month, region, max_price: maxPrice ? Number(maxPrice) : undefined, min_nights: lo, max_nights: hi,
          direct, source, origin_airport: airport, sort: "price" })
      : Promise.resolve(null),
    [empty, month, region, maxPrice, length, direct, source, airport, shell.dataVersion],
  );
  const fallback = (cheapest.data?.destinations ?? []).slice(0, 30);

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
        <RegionSelect value={region} onChange={setRegion} />
        <input className="dlr-num" type="number" min={0} placeholder="Max £" value={maxPrice}
          onChange={(e) => setMaxPrice(e.target.value)} aria-label="Maximum price" />
        <select value={sort} onChange={(e) => setSort(e.target.value as typeof sort)} aria-label="Sort">
          <option value="score">Biggest saving</option>
          <option value="price">Cheapest</option>
          <option value="date">Soonest</option>
          <option value="recent">Newest</option>
        </select>
        <button className="dlr-quiet" aria-expanded={more} onClick={() => setMore(!more)}>
          More filters{extraFilters ? ` (${extraFilters})` : ""}
        </button>
      </div>
      <div className="dlr-toolbar">
        <div className="dlr-seg" role="tablist" aria-label="Which deals">
          {SHOWS.map(([k, label, title]) => (
            <button key={k} role="tab" aria-selected={show === k} className={show === k ? "on" : ""} title={title}
              onClick={() => setShow(k)}>{label}</button>
          ))}
        </div>
        <span className="dlr-muted dlr-small">{deals.loading ? "Loading…" : `${list.length} shown`}</span>
      </div>
      {more && (
        <div className="dlr-toolbar dlr-more">
          <LengthSelect value={length} onChange={setLength} />
          <AirportSelect value={airport} onChange={setAirport} />
          <SourceSelect value={source} onChange={setSource} />
          <Check checked={direct} onChange={setDirect}>Direct only</Check>
          <Check checked={unread} onChange={setUnread}>Unread only</Check>
          <button className="dlr-link" onClick={clear}>Clear filters</button>
        </div>
      )}

      {deals.error && <p className="dlr-error">{deals.error}</p>}
      {noScans && (
        <div className="dlr-empty">
          <p>No scans yet. Run one to sweep fares out of London for the next few months.</p>
          <button className="dlr-primary" onClick={() => shell.scan("all")}>Scan now</button>
        </div>
      )}
      {empty && (
        <div className="dlr-empty">
          <p>No deals match right now.</p>
          {show !== "all" && !pending && <p><button className="dlr-link" onClick={() => setShow("all")}>Show everything</button></p>}
          <p className="dlr-muted dlr-small">
            {pending
              ? <>Fares are rated once a route has {shell.status!.min_history_days} days of prices. Dealer has been
                  recording since {day(shell.status!.history_since!)}, so ratings start around {day(ratingsFrom)}.</>
              : <>Fares are rated once a route has about a week of prices.</>}
            {" "}Until then only fares under a trip's budget count as deals (set one in My trips).
          </p>
        </div>
      )}
      {empty && fallback.length > 0 && (
        <>
          <h2 className="dlr-break">Cheapest fares right now</h2>
          <p className="dlr-muted dlr-small">
            The cheapest current fare to each place{region || month || maxPrice || extraFilters ? ", with your filters" : ""}.
            Not rated yet; Explore has all {cheapest.data!.destinations.length}.
          </p>
          <div className="dlr-list">
            {fallback.map((o) => <FareCard key={o.id} offer={o} compact liveCheck={!!shell.status?.live_check} />)}
          </div>
        </>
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
