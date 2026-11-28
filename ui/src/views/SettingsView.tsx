import { useEffect, useState } from "react";
import type { Shell } from "../App";
import { useApi, useLoad } from "../api";
import { when } from "../format";
import type { Settings } from "../types";

export function SettingsView({ shell }: { shell: Shell }) {
  const api = useApi();
  const loaded = useLoad(() => api.settings(), []);
  const [s, setS] = useState<Settings | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => {
    if (loaded.data) setS(loaded.data.settings);
  }, [loaded.data]);

  const st = shell.status;
  if (!s) return <section><h1>Settings</h1>{loaded.error ? <p className="dlr-error">{loaded.error}</p> : <p className="dlr-muted">Loading…</p>}</section>;

  const set = <K extends keyof Settings>(k: K, v: Settings[K]) => setS({ ...s, [k]: v });
  const num = (v: string) => (v === "" ? null : Number(v));
  const save = () => {
    setMsg(null);
    api.saveSettings(s).then(
      (r) => { setS(r.settings); setMsg({ ok: true, text: "Saved. Changes apply from the next scan." }); shell.refreshStatus(); },
      (e) => setMsg({ ok: false, text: String(e.message ?? e) }),
    );
  };

  return (
    <section className="dlr-settings">
      <h1>Settings</h1>

      <h2>Fare sources</h2>
      <dl className="dlr-kv">
        <dt>Discovery &amp; trips</dt>
        <dd>
          {st?.demo ? <>Demo data (no key set)</> : <>Travelpayouts / Aviasales <span className="dlr-muted">(cached prices from recent searches)</span></>}
          <span className={`dlr-dot ${st?.keys.travelpayouts ? "ok" : ""}`} /> {st?.keys.travelpayouts ? "token set" : "TRAVELPAYOUTS_TOKEN not set"}
        </dd>
        <dt>Live price checks</dt>
        <dd>
          {st?.live_check ? "Duffel" : "Off"}
          <span className={`dlr-dot ${st?.keys.duffel ? "ok" : ""}`} /> {st?.keys.duffel ? "token set" : "DUFFEL_TOKEN not set (optional)"}
        </dd>
      </dl>
      <p className="dlr-muted dlr-small">
        Keys go in <code>.env</code> in the Dealer folder (copy <code>.env.example</code>), then restart. The app only reports
        whether a key is set, never its value.
      </p>

      <h2>Discovery sweep</h2>
      <div className="dlr-row">
        <label className="dlr-field"><span>Months ahead</span>
          <input className="dlr-num" type="number" min={1} max={12} value={s.discover_months}
            onChange={(e) => set("discover_months", Number(e.target.value))} /></label>
        <label className="dlr-field"><span>Trip</span>
          <select value={s.discover_trip} onChange={(e) => set("discover_trip", e.target.value as Settings["discover_trip"])}>
            <option value="return">Return</option><option value="oneway">One way</option>
          </select></label>
        <label className="dlr-field"><span>Nights</span>
          <span className="dlr-inline">
            <input className="dlr-num" type="number" min={0} value={s.discover_min_nights ?? ""} onChange={(e) => set("discover_min_nights", num(e.target.value))} />
            –
            <input className="dlr-num" type="number" min={0} value={s.discover_max_nights ?? ""} onChange={(e) => set("discover_max_nights", num(e.target.value))} />
          </span></label>
        <label className="dlr-field"><span>Ignore fares over</span>
          <input className="dlr-num" type="number" min={0} placeholder="£ (none)" value={s.discover_max_price ?? ""}
            onChange={(e) => set("discover_max_price", num(e.target.value))} /></label>
      </div>
      <label className="dlr-inline dlr-check">
        <input type="checkbox" checked={s.discover_direct_only} onChange={(e) => set("discover_direct_only", e.target.checked)} /> Direct flights only
      </label>
      <label className="dlr-field"><span>Departure airports (IATA, comma-separated; LON = all London)</span>
        <input value={s.origins.join(", ")} onChange={(e) => set("origins", e.target.value.split(/[,\s]+/).filter(Boolean))} /></label>

      <h2>What counts as a deal</h2>
      <div className="dlr-row">
        <label className="dlr-field"><span>Good: at least % below typical</span>
          <input className="dlr-num" type="number" min={1} max={95} value={Math.round(s.good_discount * 100)}
            onChange={(e) => set("good_discount", Number(e.target.value) / 100)} /></label>
        <label className="dlr-field"><span>Great: at least % below</span>
          <input className="dlr-num" type="number" min={1} max={95} value={Math.round(s.great_discount * 100)}
            onChange={(e) => set("great_discount", Number(e.target.value) / 100)} /></label>
        <label className="dlr-field"><span>Typical = median of last N days</span>
          <input className="dlr-num" type="number" min={7} max={365} value={s.lookback_days}
            onChange={(e) => set("lookback_days", Number(e.target.value))} /></label>
        <label className="dlr-field"><span>Min. prices before judging</span>
          <input className="dlr-num" type="number" min={2} max={100} value={s.min_samples}
            onChange={(e) => set("min_samples", Number(e.target.value))} /></label>
      </div>

      <h2>Schedule</h2>
      <div className="dlr-row">
        <label className="dlr-inline dlr-check">
          <input type="checkbox" checked={s.auto_scan} onChange={(e) => set("auto_scan", e.target.checked)} /> Scan automatically while Dealer is running
        </label>
        <label className="dlr-inline">every
          <input className="dlr-num" type="number" min={1} max={168} value={s.scan_interval_hours}
            onChange={(e) => set("scan_interval_hours", Number(e.target.value))} /> hours</label>
      </div>
      <p className="dlr-muted dlr-small">
        To scan when the app is closed, schedule <code>uv run dealer-scan</code> with Windows Task Scheduler.
      </p>

      <div className="dlr-actions">
        <button className="dlr-primary" onClick={save}>Save settings</button>
        {msg && <span className={msg.ok ? "dlr-ok" : "dlr-error"}>{msg.text}</span>}
      </div>

      <h2>Recent scans</h2>
      <table className="dlr-table">
        <thead><tr><th>When</th><th>Scope</th><th>Result</th><th>Searches</th><th>Fares</th><th>Deals</th></tr></thead>
        <tbody>
          {(st?.recent_scans ?? []).map((r) => (
            <tr key={r.id}>
              <td>{when(r.started_at)}</td><td>{r.scope}</td>
              <td className={r.status === "error" ? "dlr-error" : r.status === "partial" ? "dlr-warn" : ""} title={r.message ?? ""}>
                {r.status}{r.message && r.status !== "ok" ? `: ${r.message.slice(0, 80)}` : ""}
              </td>
              <td>{r.queries}</td><td>{r.fares}</td><td>{r.deals}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
