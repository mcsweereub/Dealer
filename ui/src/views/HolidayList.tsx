import { useState } from "react";
import type { Shell } from "../App";
import { useApi, useLoad } from "../api";
import { day, leave, price, stops } from "../format";
import type { HolidayBreak, Offer } from "../types";
import { FareCard } from "./FareCard";
import { SourceTag } from "./SourceTag";

/** Trips around each bank-holiday break: days away for the fewest days of annual leave. */
export function HolidayList({ shell, region }: { shell: Shell; region: string }) {
  const api = useApi();
  const { data, error, loading } = useLoad(() => api.holidays({ region }), [region, shell.dataVersion]);
  const [open, setOpen] = useState<Offer | null>(null);
  const breaks = data?.breaks ?? [];

  return (
    <>
      <p className="dlr-muted dlr-small">
        England &amp; Wales bank holidays in your discovery window. Each trip leaves the day before or the first day off and
        comes back on the last day or the day after.{" "}
        {data && (data.count_travel_days
          ? "Travel days on workdays count as leave (change in Settings → Bank holidays)."
          : "Travel days don't count as leave: you fly after or before work.")}
      </p>
      {error && <p className="dlr-error">{error}</p>}
      {data && !data.enabled && <div className="dlr-empty"><p>Bank-holiday searches are off (Settings → Bank holidays).</p></div>}
      {open && (
        <div className="dlr-detail">
          <div className="dlr-detail-bar">
            <button className="dlr-link" onClick={() => setOpen(null)}>← All bank holidays</button>
          </div>
          <FareCard key={open.id} offer={open} liveCheck={!!shell.status?.live_check} />
        </div>
      )}
      {!loading && data?.enabled && breaks.length === 0 && (
        <div className="dlr-empty"><p>No bank holidays in your discovery window.</p></div>
      )}
      {breaks.map((b) => <BreakRow key={b.start} b={b} open={open} onOpen={setOpen} scanned={!!shell.status?.last_scan} />)}
    </>
  );
}

function BreakRow({ b, open, onOpen, scanned }: { b: HolidayBreak; open: Offer | null; onOpen: (o: Offer) => void; scanned: boolean }) {
  return (
    <section className="dlr-break">
      <h3>
        {b.name} <span className="dlr-muted dlr-small">{day(b.start)} – {day(b.end)} · {b.days} days off</span>
      </h3>
      <Tiles trips={b.trips} open={open} onOpen={onOpen} scanned={scanned} />
      {b.stretch.map((s) => (
        <div key={s.side} className="dlr-stretch">
          <h4 className="dlr-small">
            Stretch it: {leave(s.leave)} {s.side} → {s.days} days off{" "}
            <span className="dlr-muted">({day(s.start)} – {day(s.end)})</span>
          </h4>
          <Tiles trips={s.trips} open={open} onOpen={onOpen} scanned={scanned} />
        </div>
      ))}
    </section>
  );
}

function Tiles({ trips, open, onOpen, scanned }: { trips: Offer[]; open: Offer | null; onOpen: (o: Offer) => void; scanned: boolean }) {
  if (trips.length === 0) {
    return <p className="dlr-muted dlr-small">{scanned ? "No fares found for these dates yet." : "Run a scan to search these dates."}</p>;
  }
  return (
        <div className="dlr-grid">
          {trips.map((o) => (
            <button key={o.id} className={`dlr-tile ${open?.id === o.id ? "on" : ""}`} onClick={() => onOpen(o)}>
              <div className="dlr-tile-top">
                <div>
                  <div className="dlr-tile-name">{o.destination_name}</div>
                  <div className="dlr-muted dlr-small">{o.country || o.destination}</div>
                </div>
                <div className="dlr-tile-price">{price(o.price, o.currency)}</div>
              </div>
              <div className="dlr-small">{day(o.depart_date)} → {day(o.return_date)}</div>
              {o.total_price > o.price && <div className="dlr-muted dlr-small">{price(o.total_price, o.currency)} all in</div>}
              <div className="dlr-muted dlr-small">
                {o.days_away} days away · {leave(o.leave_days)}
                {stops(o.transfers) && ` · ${stops(o.transfers)}`} · from {o.origin_airport}
              </div>
              <div className="dlr-badges"><SourceTag source={o.source} /></div>
            </button>
          ))}
        </div>
  );
}
