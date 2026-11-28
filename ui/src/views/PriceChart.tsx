import { useMemo, useState } from "react";
import { useApi, useLoad } from "../api";
import { day, nights, price, shortDay } from "../format";
import type { Offer } from "../types";

/** Cheapest fare per departure date on one route: "is this date the cheap one?"
 *  One series, so no legend; the dashed line is the typical price; hover for details. */
export function PriceChart({ route, scope, highlightId, currency }: {
  route: string;
  scope: string;
  highlightId?: number;
  currency: string;
}) {
  const api = useApi();
  const { data, error, loading } = useLoad(() => api.offers({ route, scope, sort: "date" }), [route, scope]);
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);

  const bars = useMemo(() => {
    const best = new Map<string, Offer>();
    for (const o of data?.offers ?? []) {
      const cur = best.get(o.depart_date);
      if (!cur || o.price < cur.price || o.id === highlightId) best.set(o.depart_date, o);
    }
    return [...best.values()].sort((a, b) => a.depart_date.localeCompare(b.depart_date));
  }, [data, highlightId]);

  if (loading) return <div className="dlr-muted dlr-chart-box">Loading dates…</div>;
  if (error) return <div className="dlr-error dlr-chart-box">{error}</div>;
  if (bars.length < 2) return <div className="dlr-muted dlr-chart-box">No other dates found on this route yet.</div>;

  const W = 640, H = 170, padL = 44, padR = 8, padT = 10, padB = 26;
  const max = Math.max(...bars.map((b) => b.price), ...bars.map((b) => b.baseline ?? 0)) * 1.08;
  const y = (v: number) => padT + (H - padT - padB) * (1 - v / max);
  const slot = (W - padL - padR) / bars.length;
  const bw = Math.max(3, Math.min(22, slot - 2)); // 2px gap between bars
  const baseline = bars.find((b) => b.baseline !== null)?.baseline ?? null;
  const ticks = [0, max / 2, max].map((v) => Math.round(v));
  const labelEvery = Math.ceil(bars.length / 8);
  const h = hover !== null ? bars[hover] : null;

  return (
    <div className="dlr-chart-box">
      <div className="dlr-chart-head">
        <span className="dlr-small dlr-muted">Cheapest fare by departure date{baseline !== null && " · dashed line = typical"}</span>
        <button className="dlr-link" onClick={() => setTable(!table)}>{table ? "Chart" : "Table"}</button>
      </div>
      {table ? (
        <table className="dlr-table">
          <thead><tr><th>Depart</th><th>Return</th><th>Nights</th><th>Price</th></tr></thead>
          <tbody>
            {bars.map((b) => (
              <tr key={b.id} className={b.id === highlightId ? "on" : ""}>
                <td>{day(b.depart_date)}</td><td>{day(b.return_date)}</td><td>{b.nights ?? "–"}</td>
                <td>{price(b.price, b.currency)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="dlr-chart" onMouseLeave={() => setHover(null)}>
          <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Fares by departure date on ${route}`}>
            {ticks.map((t) => (
              <g key={t}>
                <line x1={padL} x2={W - padR} y1={y(t)} y2={y(t)} className="dlr-gridline" />
                <text x={padL - 6} y={y(t) + 4} textAnchor="end" className="dlr-axis">{price(t, currency)}</text>
              </g>
            ))}
            {bars.map((b, i) => {
              const x = padL + i * slot + (slot - bw) / 2;
              const top = y(b.price);
              const r = Math.min(4, bw / 2);
              const hgt = H - padB - top;
              // Rounded top, square base anchored to the axis.
              const d = `M${x},${H - padB} V${top + r} Q${x},${top} ${x + r},${top} H${x + bw - r} Q${x + bw},${top} ${x + bw},${top + r} V${H - padB} Z`;
              return (
                <g key={b.id}>
                  <path d={hgt > r ? d : `M${x},${H - padB} h${bw} v${-Math.max(hgt, 1)} h${-bw} Z`}
                    className={`dlr-bar ${b.grade ? "deal" : ""} ${b.id === highlightId ? "on" : ""} ${hover === i ? "hover" : ""}`} />
                  {/* hit target wider and taller than the bar */}
                  <rect x={padL + i * slot} y={padT} width={slot} height={H - padT - padB} fill="transparent"
                    onMouseEnter={() => setHover(i)} />
                  {i % labelEvery === 0 && (
                    <text x={x + bw / 2} y={H - 8} textAnchor="middle" className="dlr-axis">{shortDay(b.depart_date)}</text>
                  )}
                </g>
              );
            })}
            {baseline !== null && (
              <line x1={padL} x2={W - padR} y1={y(baseline)} y2={y(baseline)} className="dlr-baseline" />
            )}
          </svg>
          {h && (
            <div className="dlr-tip" style={{ left: `${((padL + (hover! + 0.5) * slot) / W) * 100}%` }}>
              <strong>{price(h.price, h.currency)}</strong>
              <div>{day(h.depart_date)}{h.return_date && ` → ${day(h.return_date)}`}</div>
              <div className="dlr-muted">{nights(h.nights)}{h.grade && ` · ${h.grade} deal`}</div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
