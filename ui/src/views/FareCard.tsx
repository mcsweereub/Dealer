import { useState } from "react";
import { useApi } from "../api";
import { allIn, day, leave, nights, pct, price, stops, when } from "../format";
import type { Offer } from "../types";
import { PriceChart } from "./PriceChart";
import { safeUrl } from "../safe-url";
import { SOURCES, SourceTag, sourceLabel } from "./SourceTag";

/** One fare: where, when, how much, and why it's interesting. */
export function FareCard({ offer, liveCheck, onChange, compact = false, watchName }: {
  offer: Offer;
  liveCheck: boolean;
  onChange?: (o: Offer | null) => void;
  compact?: boolean;
  watchName?: string;
}) {
  const api = useApi();
  const [o, setO] = useState(offer);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const act = (label: string, fn: () => Promise<Offer | null>) => {
    setBusy(label);
    setErr(null);
    fn().then(
      (next) => {
        setBusy(null);
        if (next) setO(next);
        onChange?.(next);
      },
      (e) => {
        setBusy(null);
        setErr(String(e.message ?? e));
      },
    );
  };

  const markSeen = () => {
    if (o.status === "new") api.setStatus(o.id, "seen").then(() => setO({ ...o, status: "seen" }), () => {});
  };

  return (
    <article className={`dlr-card ${o.grade ? `dlr-${o.grade}` : o.under_budget ? "dlr-budget" : ""} ${compact ? "dlr-compact" : ""}`}>
      <div className="dlr-card-main">
        <div className="dlr-card-where">
          <h3>
            {o.destination_name}
            {o.country && <span className="dlr-muted"> · {o.country}</span>}
          </h3>
          <div className="dlr-route">
            {o.origin_airport_name} → {o.destination_airport_name}
            {watchName && <span className="dlr-muted"> · for “{watchName}”</span>}
          </div>
          <div className="dlr-dates">
            <strong>{day(o.depart_date)}</strong>
            {o.return_date && <> → <strong>{day(o.return_date)}</strong></>}
            <span className="dlr-muted">
              {" "}· {nights(o.nights)}
              {stops(o.transfers) && ` · ${stops(o.transfers)}`}
              {o.airline && ` · ${o.airline}`}
              {o.distance_km !== null && ` · ${o.distance_km.toLocaleString("en-GB")} km`}
              {o.leave_days !== null && o.days_away !== null && (
                <span title="Working days off this trip needs (England & Wales bank holidays count as days off)">
                  {` · ${o.days_away} days away, ${leave(o.leave_days)}`}
                </span>
              )}
            </span>
          </div>
          {allIn(o) && (
            <div className="dlr-small dlr-muted" title="Your figures for getting to the airport and bag fees (Settings)">
              {allIn(o)}
            </div>
          )}
          {!o.bag_known && (
            <div className="dlr-small dlr-muted">No bag price for {o.airline || "this airline"} in Settings: check what the fare includes.</div>
          )}
          <div className="dlr-badges">
            <SourceTag source={o.source} seen={o.last_seen} />
            {o.grade === "great" && <span className="dlr-badge great">★ Great deal</span>}
            {o.grade === "good" && <span className="dlr-badge good">Good deal</span>}
            {o.under_budget ? <span className="dlr-badge budget">Under your budget</span> : null}
            {o.new_low ? <span className="dlr-badge low">Lowest seen</span> : null}
            {o.drop !== null && o.drop >= 0.05 && o.first_price !== null && (
              <span className="dlr-badge budget" title={`First seen at ${price(o.first_price, o.currency)}`}>
                ↓ {pct(o.drop)} since first seen
              </span>
            )}
            {o.google_level && (
              <span className={`dlr-badge ${o.google_level === "low" ? "good" : "low"}`}
                title="Google Flights' own view of this price for the route and dates">
                Google: {o.google_level} price
              </span>
            )}
            {o.status === "new" && o.interesting ? <span className="dlr-badge new">New</span> : null}
          </div>
        </div>
        <div className="dlr-card-price">
          <div className="dlr-price">{price(o.price, o.currency)}</div>
          {o.discount !== null && o.baseline !== null ? (
            <div className={o.discount > 0 && o.grade ? "dlr-saving" : "dlr-muted"}>
              {o.discount > 0 ? `${pct(o.discount)} below` : `${pct(-o.discount)} above`} typical {price(o.baseline, o.currency)}
            </div>
          ) : (
            <div className="dlr-muted dlr-small">building price history</div>
          )}
          <HistoryNote o={o} />
          <AltPrices o={o} />
          {o.google_low !== null && o.google_high !== null && (
            <div className="dlr-muted dlr-small">Google typical {price(o.google_low, o.currency)}–{price(o.google_high, o.currency)}</div>
          )}
          {o.prev_price !== null && o.prev_price !== o.price && (
            <div className="dlr-muted dlr-small">was {price(o.prev_price, o.currency)}</div>
          )}
          {o.live_checked_at && (
            <div className="dlr-small dlr-live" title={`Checked ${when(o.live_checked_at)}`}>
              Live: {o.live_price !== null ? price(o.live_price, o.live_currency ?? o.currency) : "–"}
              {o.live_summary && <span className="dlr-muted"> · {o.live_summary}</span>}
            </div>
          )}
        </div>
      </div>
      <div className="dlr-actions">
        {o.link && (
          <a className="dlr-btn dlr-primary" href={safeUrl(o.link)} target="_blank" rel="noreferrer" onClick={markSeen}>
            Search &amp; book ↗
          </a>
        )}
        <button onClick={() => { setOpen(!open); markSeen(); }} aria-expanded={open}>
          {open ? "Hide dates" : "Other dates"}
        </button>
        {liveCheck && (
          <button disabled={!!busy} onClick={() => act("live", () => api.liveCheck(o.id).then((r) => r.offer))}>
            {busy === "live" ? "Checking…" : "Live price"}
          </button>
        )}
        {o.interesting && o.status !== "dismissed" ? (
          <button className="dlr-quiet" disabled={!!busy}
            onClick={() => act("dismiss", () => api.setStatus(o.id, "dismissed").then(() => null))}>
            Dismiss
          </button>
        ) : null}
      </div>
      {err && <div className="dlr-error dlr-small">{err}</div>}
      {open && <PriceChart route={o.route} scope={o.scope} highlightId={o.id} currency={o.currency} />}
    </article>
  );
}

/** How much price history the rating rests on; ratings wait until there is enough. */
export function HistoryNote({ o }: { o: Offer }) {
  const days = o.history_days ?? 0;
  const needed = o.history_needed ?? 7;
  if (!days) return null;
  const title = "Days between the first and last time Dealer recorded prices for this route";
  return days < needed ? (
    <div className="dlr-muted dlr-small" title={title}>
      {days} of {needed} days of prices: rated once there's a week's record
    </div>
  ) : (
    <div className="dlr-muted dlr-small" title={title}>based on {days} days of prices</div>
  );
}

/** What other sources have for the same trip, e.g. a live Ryanair fare next to a cached one. */
export function AltPrices({ o }: { o: Offer }) {
  if (!o.alts?.length) return null;
  return (
    <div className="dlr-small dlr-alts">
      {o.alts.map((a) => {
        const diff = a.price - o.price;
        return (
          <div key={a.source} title={`${SOURCES[a.source]?.[1] ?? a.source}. Checked ${when(a.last_seen)}.`}>
            <span className="dlr-muted">{sourceLabel(a.source)}:</span> {price(a.price, a.currency)}
            {Math.abs(diff) >= 1 && (
              <span className={diff < 0 ? "dlr-cheaper" : "dlr-muted"}> ({diff < 0 ? "−" : "+"}{price(Math.abs(diff), a.currency)})</span>
            )}
          </div>
        );
      })}
    </div>
  );
}
