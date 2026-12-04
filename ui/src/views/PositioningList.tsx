import type { Shell } from "../App";
import { useApi, useLoad } from "../api";
import { day, nights, price } from "../format";
import type { PositioningCombo } from "../types";
import { safeUrl } from "../safe-url";
import { SourceTags } from "./SourceTag";

/** Long-haul trips that come out cheaper by starting from a nearby hub (two separate tickets). */
export function PositioningList({ shell, month, region }: { shell: Shell; month: string; region: string }) {
  const api = useApi();
  const { data, error, loading } = useLoad(() => api.positioning({ month, region }), [month, region, shell.dataVersion]);
  const combos = data?.combos ?? [];
  const hubs = data?.hubs ?? [];

  return (
    <>
      <div className="dlr-banner">
        <strong>Separate tickets.</strong> You'd book the flight to {hubs.join(" / ") || "the hub"} and the long-haul flight
        separately. If the first is late, the airline doesn't have to help with the second, so leave plenty of time (ideally
        travel the day before) and bring hand luggage you can carry through.
      </div>
      {error && <p className="dlr-error">{error}</p>}
      {!loading && combos.length === 0 && (
        <div className="dlr-empty">
          <p>No cheaper routes via {hubs.join(" or ") || "a hub"} right now.</p>
          <p className="dlr-muted dlr-small">
            {hubs.length ? "Positioning searches run with each full scan; try another month." : "Add hub airports in Settings → Positioning."}
          </p>
        </div>
      )}
      <div className="dlr-list">
        {combos.map((c) => <ComboCard key={`${c.hub}-${c.destination}`} c={c} />)}
      </div>
    </>
  );
}

function ComboCard({ c }: { c: PositioningCombo }) {
  const l = c.long, p = c.position;
  return (
    <article className={`dlr-card ${c.saving && c.london && c.saving >= c.london.price * 0.25 ? "dlr-great" : c.saving ? "dlr-good" : ""}`}>
      <div className="dlr-card-main">
        <div className="dlr-card-where">
          <h3>
            {l.destination_name}
            {l.country && <span className="dlr-muted"> · {l.country}</span>}
            <span className="dlr-muted"> via {l.origin_airport_name}</span>
          </h3>
          <div className="dlr-badges"><SourceTags sources={[p.source, l.source]} /></div>
          <div className="dlr-dates">
            <strong>{day(l.depart_date)}</strong> → <strong>{day(l.return_date)}</strong>
            <span className="dlr-muted"> · {nights(l.nights)}{l.airline && ` · ${l.airline}`}</span>
          </div>
          <div className="dlr-small">
            1. {p.origin_airport_name} → {p.destination_airport_name}: {day(p.depart_date)} → {day(p.return_date)},{" "}
            {price(p.price, p.currency)}
            {c.approx && <span className="dlr-warn" title="No London fare on matching dates in the data; this is the cheapest that month"> (approx: cheapest that month)</span>}
          </div>
          <div className="dlr-small">
            2. {l.origin_airport_name} → {l.destination_airport_name}: {price(l.price, l.currency)}
          </div>
        </div>
        <div className="dlr-card-price">
          <div className="dlr-price">{price(c.total, c.currency)}</div>
          <div className="dlr-muted dlr-small">both tickets</div>
          {c.saving !== null && c.london ? (
            <div className="dlr-saving">save {price(c.saving, c.currency)} vs {price(c.london.price, c.london.currency)} from London</div>
          ) : (
            <div className="dlr-muted dlr-small">no London fare to compare</div>
          )}
        </div>
      </div>
      <div className="dlr-actions">
        {safeUrl(l.link) && <a className="dlr-btn dlr-primary" href={safeUrl(l.link)} target="_blank" rel="noreferrer">Search long-haul ↗</a>}
        {safeUrl(p.link) && <a className="dlr-btn" href={safeUrl(p.link)} target="_blank" rel="noreferrer">Search London ↔ {p.destination_name} ↗</a>}
        <span className="dlr-muted dlr-small dlr-push">
          {[p.source, l.source].includes("travelpayouts") ? "includes cached prices · " : "fares as at the last scan · "}
          confirm both before booking
        </span>
      </div>
    </article>
  );
}
