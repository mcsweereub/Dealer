import { useState } from "react";
import type { Shell } from "../App";
import { useApi, useLoad } from "../api";
import { day, isoDate, monthName, nextMonths, nights, pct, price, stops } from "../format";
import type { Offer } from "../types";
import { AltPrices, FareCard } from "./FareCard";
import { HolidayList } from "./HolidayList";
import { PositioningList } from "./PositioningList";
import { SourceTag } from "./SourceTag";
import { AirportSelect, Check, LENGTHS, LengthSelect, RegionSelect, SourceSelect, type Length } from "./Filters";

/** "Anywhere from London": the cheapest current fare to each destination. */
export function ExploreView({ shell }: { shell: Shell }) {
  const api = useApi();
  const [month, setMonth] = useState("");
  const [region, setRegion] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [length, setLength] = useState<Length>("any");
  const [sort, setSort] = useState<"price" | "value" | "saving" | "distance">("price");
  const [more, setMore] = useState(false);
  const [direct, setDirect] = useState(false);
  const [source, setSource] = useState("");
  const [airport, setAirport] = useState("");
  const [rated, setRated] = useState(false);
  const extraFilters = [direct, source, airport, rated].filter(Boolean).length;
  const [mode, setMode] = useState<"london" | "hub" | "holiday">("london");
  const [open, setOpen] = useState<Offer | null>(null);
  const [lo, hi] = LENGTHS[length];

  const { data, error, loading } = useLoad(
    () => api.explore({ month, region, max_price: maxPrice ? Number(maxPrice) : undefined, min_nights: lo, max_nights: hi, sort,
      direct, source, origin_airport: airport, rated }),
    [month, region, maxPrice, length, sort, direct, source, airport, rated, shell.dataVersion],
  );
  const rows = data?.destinations ?? [];

  const watchThis = (o: Offer) => {
    const d = new Date(`${o.depart_date}T12:00:00`);
    const from = new Date(d.getFullYear(), d.getMonth(), 1);
    const to = new Date(d.getFullYear(), d.getMonth() + 1, 0);
    shell.openWatchDraft({
      name: `${o.destination_name} in ${monthName(o.depart_date.slice(0, 7))}`,
      destinations: [o.destination],
      depart_from: isoDate(from < new Date() ? new Date() : from),
      depart_to: isoDate(to),
      trip: o.return_date ? "return" : "oneway",
      min_nights: lo ?? null,
      max_nights: hi ?? null,
      max_price: Math.round(o.price * 1.1),
    });
  };

  return (
    <section>
      <header className="dlr-head">
        <div>
          <h1>Anywhere from London</h1>
          <p className="dlr-muted">The cheapest fare to every destination in the latest sweep. Pick one to see its other dates.</p>
        </div>
      </header>
      <div className="dlr-toolbar">
        <div className="dlr-seg" role="tablist">
          {([["london", "From London"], ["holiday", "Bank holidays"], ["hub", "Via a hub"]] as const).map(([k, label]) => (
            <button key={k} role="tab" aria-selected={mode === k} className={mode === k ? "on" : ""} onClick={() => setMode(k)}
              title={k === "hub" ? "Long-haul from Dublin, Amsterdam… plus a cheap flight there"
                : k === "holiday" ? "Trips around each bank-holiday weekend, with the leave they use" : undefined}>
              {label}
            </button>
          ))}
        </div>
        {mode !== "holiday" && <select value={month} onChange={(e) => setMonth(e.target.value)} aria-label="Departure month">
          <option value="">Any month</option>
          {nextMonths(12).map((m) => <option key={m} value={m}>{monthName(m)}</option>)}
        </select>}
        {mode === "london" && <LengthSelect value={length} onChange={setLength} />}
        <RegionSelect value={region} onChange={setRegion} />
        {mode === "london" && <>
        <input className="dlr-num" type="number" min={0} placeholder="Max £" value={maxPrice}
          onChange={(e) => setMaxPrice(e.target.value)} aria-label="Maximum price" />
        <select value={sort} onChange={(e) => setSort(e.target.value as typeof sort)} aria-label="Sort"
          title="Best value = fewest pence per km flown, so long trips can beat short cheap hops">
          <option value="price">Cheapest</option>
          <option value="value">Best value per km</option>
          <option value="saving">Biggest saving</option>
          <option value="distance">Nearest first</option>
        </select>
        <button className="dlr-quiet" aria-expanded={more} onClick={() => setMore(!more)}>
          More filters{extraFilters ? ` (${extraFilters})` : ""}
        </button>
        <span className="dlr-muted dlr-small">{loading ? "Loading…" : `${rows.length} destinations`}</span>
        </>}
      </div>
      {mode === "london" && more && (
        <div className="dlr-toolbar dlr-more">
          <AirportSelect value={airport} onChange={setAirport} />
          <SourceSelect value={source} onChange={setSource} />
          <Check checked={direct} onChange={setDirect}>Direct only</Check>
          <Check checked={rated} onChange={setRated} title="Only places whose cheapest fare is rated good or great">Deals only</Check>
          <button className="dlr-link" onClick={() => { setDirect(false); setSource(""); setAirport(""); setRated(false); }}>Clear</button>
        </div>
      )}
      {mode === "holiday" && <HolidayList shell={shell} region={region} />}
      {mode === "hub" && <PositioningList shell={shell} month={month} region={region} />}
      {mode === "london" && error && <p className="dlr-error">{error}</p>}
      {mode === "london" && !loading && rows.length === 0 && (
        <div className="dlr-empty">
          <p>Nothing here yet. {shell.status?.last_scan ? "Try loosening the filters." : "Run a scan first."}</p>
        </div>
      )}

      {mode === "london" && open && (
        <div className="dlr-detail">
          <div className="dlr-detail-bar">
            <button className="dlr-link" onClick={() => setOpen(null)}>← All destinations</button>
            <button onClick={() => watchThis(open)}>Watch this trip</button>
          </div>
          <FareCard key={open.id} offer={open} liveCheck={!!shell.status?.live_check} />
        </div>
      )}

      <div className="dlr-grid" hidden={mode !== "london"}>
        {rows.map((o) => (
          <button key={o.id} className={`dlr-tile ${o.grade ? `dlr-${o.grade}` : ""} ${open?.id === o.id ? "on" : ""}`}
            onClick={() => setOpen(o)}>
            <div className="dlr-tile-top">
              <div>
                <div className="dlr-tile-name">{o.destination_name}</div>
                <div className="dlr-muted dlr-small">{o.country || o.destination}</div>
              </div>
              <div className="dlr-tile-price">{price(o.price, o.currency)}</div>
            </div>
            <div className="dlr-small">
              {day(o.depart_date)}{o.return_date && ` → ${day(o.return_date)}`}
            </div>
            <div className="dlr-muted dlr-small">
              {nights(o.nights)}{stops(o.transfers) && ` · ${stops(o.transfers)}`} · from {o.origin_airport}
            </div>
            {o.total_price > o.price && (
              <div className="dlr-muted dlr-small">{price(o.total_price, o.currency)} all in</div>
            )}
            <div className="dlr-muted dlr-small">
              {o.distance_km !== null ? `${o.distance_km.toLocaleString("en-GB")} km` : ""}
              {o.pence_per_km !== null && <span title="Pence per km flown (both ways for a return)"> · {o.pence_per_km.toFixed(1)}p/km</span>}
            </div>
            <AltPrices o={o} />
            <div className="dlr-badges">
              <SourceTag source={o.source} seen={o.last_seen} />
              {o.grade && o.discount !== null && (
                <span className={`dlr-badge ${o.grade}`}>{o.grade === "great" ? "★ " : ""}{pct(o.discount)} below typical</span>
              )}
              {o.options && o.options > 1 ? <span className="dlr-muted dlr-small">{o.options} date options</span> : null}
            </div>
          </button>
        ))}
      </div>
    </section>
  );
}
