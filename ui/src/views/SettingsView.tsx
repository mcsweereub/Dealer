import { useEffect, useState } from "react";
import type { Shell } from "../App";
import { useApi, useLoad } from "../api";
import { when } from "../format";
import type { Settings } from "../types";
import { safeUrl } from "../safe-url";

const AIRPORTS: Record<string, string> = { LHR: "Heathrow", LGW: "Gatwick", STN: "Stansted", LTN: "Luton", LCY: "City", SEN: "Southend" };

export function SettingsView({ shell }: { shell: Shell }) {
  const api = useApi();
  const loaded = useLoad(() => api.settings(), []);
  const [s, setS] = useState<Settings | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [testMsg, setTestMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const alerts = useLoad(() => api.notifications(), [shell.dataVersion]);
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
          {st?.demo ? <>Demo data (no key set)</> : st?.provider === "none"
            ? <>Off <span className="dlr-muted">(needs TRAVELPAYOUTS_TOKEN; no demo fares while another key is set)</span></>
            : <>Travelpayouts / Aviasales <span className="dlr-muted">(cached prices from recent searches)</span></>}
          <span className={`dlr-dot ${st?.keys.travelpayouts ? "ok" : ""}`} /> {st?.keys.travelpayouts ? "token set" : "TRAVELPAYOUTS_TOKEN not set"}
        </dd>
        <dt>Google Flights</dt>
        <dd>
          {st?.keys.serpapi ? "Via SerpApi: checks your trips and powers Live price" : "Off"}
          <span className={`dlr-dot ${st?.keys.serpapi ? "ok" : ""}`} /> {st?.keys.serpapi ? "key set" : "SERPAPI_KEY not set (optional)"}
        </dd>
        <dt>Alert emails</dt>
        <dd>
          {st?.keys.imap ? "Reads price-alert emails from your mailbox (read-only)" : "Off"}
          <span className={`dlr-dot ${st?.keys.imap ? "ok" : ""}`} /> {st?.keys.imap ? "mailbox set" : "ALERTS_IMAP_USER / ALERTS_IMAP_PASSWORD not set (optional)"}
        </dd>
        <dt>Live price checks</dt>
        <dd>
          {st?.live_source === "google" ? "Google Flights (1 search each)" : st?.live_source === "duffel" ? "Duffel" : "Off"}
          <span className={`dlr-dot ${st?.keys.duffel ? "ok" : ""}`} /> {st?.keys.duffel ? "Duffel token set" : "DUFFEL_TOKEN not set (optional)"}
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

      <h3 className="dlr-small">Positioning (Explore → Via a hub)</h3>
      <p className="dlr-muted dlr-small">
        Long-haul fares from nearby hubs plus a separate London ↔ hub ticket, shown when the pair beats flying from London.
        Each hub adds 2 searches per month to every full scan.
      </p>
      <div className="dlr-row">
        <label className="dlr-inline dlr-check">
          <input type="checkbox" checked={s.positioning_enabled} onChange={(e) => set("positioning_enabled", e.target.checked)} /> Search via hubs
        </label>
        <label className="dlr-field"><span>Hub airports</span>
          <input value={s.positioning_hubs.join(", ")}
            onChange={(e) => set("positioning_hubs", e.target.value.split(/[,\s]+/).filter(Boolean))} /></label>
        <label className="dlr-field"><span>Months ahead</span>
          <input className="dlr-num" type="number" min={1} max={12} value={s.positioning_months}
            onChange={(e) => set("positioning_months", Number(e.target.value))} /></label>
      </div>

      <h3 className="dlr-small">Getting to the airport</h3>
      <p className="dlr-muted dlr-small">
        What it costs you to get to each airport and back (train, coach, parking). Explore then picks the cheapest fare
        all in, and fare cards show the total. Leave blank for £0.
      </p>
      <div className="dlr-row">
        {Object.entries(AIRPORTS).map(([code, name]) => (
          <label key={code} className="dlr-field"><span>{name} £</span>
            <input className="dlr-num" type="number" min={0} max={500} step={1} value={s.airport_costs[code] ?? ""}
              onChange={(e) => {
                const rest = { ...s.airport_costs };
                delete rest[code];
                const v = Number(e.target.value);
                set("airport_costs", e.target.value && v > 0 ? { ...rest, [code]: v } : rest);
              }} /></label>
        ))}
      </div>

      <h3 className="dlr-small">Bags</h3>
      <p className="dlr-muted dlr-small">
        Low-cost fares usually include only a small under-seat bag. Pick what you travel with and Dealer adds a rough fee
        per flight for these airlines when it picks the cheapest fare. The fees are guesses: airlines change them by route
        and date, so edit them and check before booking. Airlines not listed count as including the bag.
      </p>
      <div className="dlr-row">
        <label className="dlr-field"><span>I travel with</span>
          <select value={s.bags} onChange={(e) => set("bags", e.target.value as typeof s.bags)}>
            <option value="none">Just a small under-seat bag</option>
            <option value="cabin">A cabin bag (overhead locker)</option>
            <option value="hold">A hold bag</option>
          </select></label>
      </div>
      {s.bags !== "none" && (
        <table className="dlr-table dlr-small">
          <thead><tr><th>Airline</th><th>Cabin bag £/flight</th><th>Hold bag £/flight</th><th /></tr></thead>
          <tbody>
            {Object.entries(s.bag_fees).map(([code, f]) => (
              <tr key={code}>
                <td>{code}</td>
                {(["cabin", "hold"] as const).map((k) => (
                  <td key={k}>
                    <input className="dlr-num" type="number" min={0} max={300} value={f[k] ?? ""}
                      onChange={(e) => {
                        const next = { ...f };
                        if (e.target.value === "") delete next[k];
                        else next[k] = Number(e.target.value);
                        set("bag_fees", { ...s.bag_fees, [code]: next });
                      }} />
                  </td>
                ))}
                <td>
                  <button className="dlr-link" onClick={() => {
                    const next = { ...s.bag_fees };
                    delete next[code];
                    set("bag_fees", next);
                  }}>Remove</button>
                </td>
              </tr>
            ))}
            <tr>
              <td colSpan={4}>
                <input placeholder="Add airline code, e.g. BA" maxLength={2} className="dlr-num"
                  onKeyDown={(e) => {
                    const v = e.currentTarget.value.trim().toUpperCase();
                    if (e.key === "Enter" && /^[A-Z0-9]{2}$/.test(v) && !s.bag_fees[v]) {
                      set("bag_fees", { ...s.bag_fees, [v]: {} });
                      e.currentTarget.value = "";
                    }
                  }} />
              </td>
            </tr>
          </tbody>
        </table>
      )}

      <h3 className="dlr-small">Bank holidays (Explore → Bank holidays)</h3>
      <p className="dlr-muted dlr-small">
        Exact-date searches around each England &amp; Wales bank-holiday break in your discovery window: 4 per break with
        each full scan. Fare cards everywhere show the annual leave a trip needs.
      </p>
      <div className="dlr-row">
        <label className="dlr-inline dlr-check">
          <input type="checkbox" checked={s.holidays_enabled} onChange={(e) => set("holidays_enabled", e.target.checked)} /> Search bank-holiday breaks
        </label>
        <label className="dlr-inline dlr-check">
          <input type="checkbox" checked={s.leave_count_travel_days} onChange={(e) => set("leave_count_travel_days", e.target.checked)} /> Travel days need leave
        </label>
        <span className="dlr-muted dlr-small">Untick if you fly after work on the way out and back the night before work.</span>
      </div>
      <div className="dlr-row">
        <label className="dlr-field"><span>Stretch each break by (days' leave)</span>
          <input className="dlr-num" type="number" min={0} max={10} value={s.holidays_stretch_leave} disabled={!s.holidays_enabled}
            onChange={(e) => set("holidays_stretch_leave", Number(e.target.value))} /></label>
        <span className="dlr-muted dlr-small">
          Also searches the longest run of days off that much leave buys, before and after each break (2 more searches
          per break). 4 turns Easter into 10 days off. 0 turns it off.
        </span>
      </div>

      <h3 className="dlr-small">Ryanair fare finder</h3>
      <p className="dlr-muted dlr-small">
        Live Ryanair fares from the endpoint behind ryanair.com's own fare finder. It isn't an official API, so it's off
        by default and may stop working without notice. Dealer asks once per airport per month per scan and reuses the
        answer for 30 minutes.
      </p>
      <div className="dlr-row">
        <label className="dlr-inline dlr-check">
          <input type="checkbox" checked={s.ryanair_enabled} onChange={(e) => set("ryanair_enabled", e.target.checked)} /> Add Ryanair fares to scans
        </label>
        <label className="dlr-field"><span>From airports</span>
          <input value={s.ryanair_airports.join(", ")}
            onChange={(e) => set("ryanair_airports", e.target.value.split(/[,\s]+/).filter(Boolean))} /></label>
      </div>

      <h2>Google Flights checks</h2>
      {st?.google ? (
        <p>
          <strong>{st.google.used_month}</strong> of {st.google.budget} searches used this month
          <span className="dlr-muted"> · {st.google.allowance_today} left in today's share</span>
          {st.google.account_left !== null && (
            <span className="dlr-muted"> · SerpApi says {st.google.account_left} left on the account</span>
          )}
        </p>
      ) : (
        <p className="dlr-muted dlr-small">Add <code>SERPAPI_KEY</code> to <code>.env</code> (free plan: 250 searches a month) to check your trips on Google Flights.</p>
      )}
      <p className="dlr-muted dlr-small">
        Each trip costs 1 search per destination per 2 months of departure window (a price for every date), plus 1 for Google's
        typical price range. Automatic checks spread the budget over the month; “Check now” on a trip ignores the daily share.
        Trips set to “anywhere” are skipped (Google needs a destination).
      </p>
      <div className="dlr-row">
        <label className="dlr-inline dlr-check">
          <input type="checkbox" checked={s.google_enabled} onChange={(e) => set("google_enabled", e.target.checked)} /> Check trips on Google Flights
        </label>
        <label className="dlr-field"><span>Monthly budget (searches)</span>
          <input className="dlr-num" type="number" min={0} value={s.google_monthly_budget}
            onChange={(e) => set("google_monthly_budget", Number(e.target.value))} /></label>
        <label className="dlr-field"><span>Re-check each trip every (hours)</span>
          <input className="dlr-num" type="number" min={1} value={s.google_check_hours}
            onChange={(e) => set("google_check_hours", Number(e.target.value))} /></label>
        <label className="dlr-inline dlr-check">
          <input type="checkbox" checked={s.google_insights} onChange={(e) => set("google_insights", e.target.checked)} /> Get Google's typical price (+1 search)
        </label>
      </div>

      <h2>Deal feeds</h2>
      <p className="dlr-muted dlr-small">
        RSS feeds from deal sites, shown under Spotted. Dealer asks each feed once per interval with a plain request
        (no scraping); a site that refuses is asked again a day later.
      </p>
      <div className="dlr-row">
        <label className="dlr-inline dlr-check">
          <input type="checkbox" checked={s.feeds_enabled} onChange={(e) => set("feeds_enabled", e.target.checked)} /> Check feeds automatically
        </label>
        <label className="dlr-field"><span>Every (minutes)</span>
          <input className="dlr-num" type="number" min={15} max={1440} value={s.feeds_interval_minutes}
            onChange={(e) => set("feeds_interval_minutes", Number(e.target.value))} /></label>
        <label className="dlr-inline dlr-check">
          <input type="checkbox" checked={s.feeds_include_uk} onChange={(e) => set("feeds_include_uk", e.target.checked)} /> Include “from the UK” posts that don't name London
        </label>
      </div>
      <label className="dlr-field"><span>Feed URLs (one per line)</span>
        <textarea rows={3} value={s.feed_urls.join("\n")}
          onChange={(e) => set("feed_urls", e.target.value.split("\n"))} /></label>
      <h3 className="dlr-small">Price-alert emails</h3>
      <p className="dlr-muted dlr-small">
        {st?.keys.imap
          ? "Dealer reads emails from these senders (Google Flights tracked prices, Jack's Flight Club…) with the feeds. It opens the mailbox read-only: nothing is marked read, moved or deleted."
          : <>Set <code>ALERTS_IMAP_USER</code> and <code>ALERTS_IMAP_PASSWORD</code> (for Gmail, an app password) in <code>.env</code> to turn
            Google Flights price alerts and deal newsletters into Spotted posts. That gives free Google prices without SerpApi searches.</>}
      </p>
      <div className="dlr-row">
        <label className="dlr-inline dlr-check">
          <input type="checkbox" checked={s.mail_enabled} disabled={!st?.keys.imap}
            onChange={(e) => set("mail_enabled", e.target.checked)} /> Read alert emails
        </label>
        <label className="dlr-field"><span>Look back (days)</span>
          <input className="dlr-num" type="number" min={1} max={60} value={s.mail_lookback_days}
            onChange={(e) => set("mail_lookback_days", Number(e.target.value))} /></label>
      </div>
      <label className="dlr-field"><span>Senders (address, domain or part of it; one per line)</span>
        <textarea rows={3} value={s.mail_senders.join("\n")}
          onChange={(e) => set("mail_senders", e.target.value.split("\n"))} /></label>
      {(st?.feeds?.sources ?? []).length > 0 && (
        <table className="dlr-table">
          <thead><tr><th>Feed</th><th>Last read</th><th>Posts</th><th>Flight deals</th><th>Problem</th></tr></thead>
          <tbody>
            {st!.feeds!.sources.map((f) => (
              <tr key={f.url}>
                <td title={f.url}>{f.name}</td>
                <td>{f.ok_at ? when(f.ok_at) : "never"}</td>
                <td>{f.items ?? "–"}</td><td>{f.deals ?? "–"}</td>
                <td className={f.error ? "dlr-warn" : ""}>{f.error ?? ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <h2>Alerts</h2>
      <p className="dlr-muted dlr-small">
        After each scan and feed check, Dealer shows one Windows notification for anything new. The first scan on a fresh
        database only sets a starting point, so you aren't sent every cheap fare at once.
      </p>
      <div className="dlr-row">
        <label className="dlr-inline dlr-check">
          <input type="checkbox" checked={s.notify_enabled} onChange={(e) => set("notify_enabled", e.target.checked)} /> Alerts on
        </label>
        <label className="dlr-inline dlr-check">
          <input type="checkbox" checked={s.notify_toast} disabled={!s.notify_enabled}
            onChange={(e) => set("notify_toast", e.target.checked)} /> Windows notifications
        </label>
        <label className="dlr-inline dlr-check" title={st?.alerts?.email_ready ? "" : "Needs a mail account in .env"}>
          <input type="checkbox" checked={s.notify_email} disabled={!s.notify_enabled || !st?.alerts?.email_ready}
            onChange={(e) => set("notify_email", e.target.checked)} /> Email
        </label>
        <label className="dlr-field"><span>Email to</span>
          <input type="email" value={s.notify_email_to} placeholder="your mail account" disabled={!st?.alerts?.email_ready}
            onChange={(e) => set("notify_email_to", e.target.value)} /></label>
        <label className="dlr-inline dlr-check">
          <input type="checkbox" checked={s.notify_watch} disabled={!s.notify_enabled}
            onChange={(e) => set("notify_watch", e.target.checked)} /> New deals on my trips
        </label>
        <label className="dlr-inline dlr-check">
          <input type="checkbox" checked={s.notify_discover_great} disabled={!s.notify_enabled}
            onChange={(e) => set("notify_discover_great", e.target.checked)} /> Great discovered deals
        </label>
        <label className="dlr-field"><span>Spotted posts</span>
          <select value={s.notify_spotted} disabled={!s.notify_enabled}
            onChange={(e) => set("notify_spotted", e.target.value as Settings["notify_spotted"])}>
            <option value="trips">Only when they match a trip</option>
            <option value="london">Every post from London</option>
            <option value="off">Never</option>
          </select></label>
      </div>
      <div className="dlr-row">
        <label className="dlr-inline dlr-check">
          <input type="checkbox" checked={s.quiet_enabled} disabled={!s.notify_enabled}
            onChange={(e) => set("quiet_enabled", e.target.checked)} /> Quiet hours
        </label>
        <label className="dlr-inline">from
          <input type="time" value={s.quiet_start} disabled={!s.quiet_enabled}
            onChange={(e) => set("quiet_start", e.target.value)} /></label>
        <label className="dlr-inline">to
          <input type="time" value={s.quiet_end} disabled={!s.quiet_enabled}
            onChange={(e) => set("quiet_end", e.target.value)} /></label>
        <span className="dlr-muted dlr-small">
          Alerts are still saved; notifications and emails wait and arrive as one summary afterwards.
          {st?.alerts?.quiet_now && <> Quiet now{st.alerts.held ? `, ${st.alerts.held} waiting` : ""}.</>}
        </span>
      </div>
      <div className="dlr-actions">
        <button onClick={() => api.testNotification().then(
          (r) => setTestMsg(r.ok ? { ok: true, text: "Sent. If nothing appeared, check Windows notification settings." }
            : { ok: false, text: r.error ?? "Couldn't show a notification" }),
          (e) => setTestMsg({ ok: false, text: String(e.message ?? e) }))}>
          Send a test notification
        </button>
        {st?.alerts?.email_ready && (
          <button onClick={() => api.testNotification("email").then(
            (r) => setTestMsg(r.ok ? { ok: true, text: `Test email sent to ${r.to}.` } : { ok: false, text: r.error ?? "Email not sent" }),
            (e) => setTestMsg({ ok: false, text: String(e.message ?? e) }))}>
            Send a test email
          </button>
        )}
        {testMsg && <span className={`dlr-small ${testMsg.ok ? "dlr-ok" : "dlr-error"}`}>{testMsg.text}</span>}
        {st?.alerts?.toast_error && <span className="dlr-small dlr-warn">Last notification failed: {st.alerts.toast_error}</span>}
        {st?.alerts?.email_error && <span className="dlr-small dlr-warn">Last email failed: {st.alerts.email_error}</span>}
      </div>
      <div>
        {!st?.alerts?.email_ready && (
          <span className="dlr-muted dlr-small">Email alerts need a mail account in <code>.env</code> (the same Gmail app password as alert emails).</span>
        )}
      </div>
      {(alerts.data?.notifications ?? []).length > 0 && (
        <>
          <div className="dlr-detail-bar">
            <strong className="dlr-small">Recent alerts</strong>
            {(alerts.data?.unread ?? 0) > 0 && (
              <button className="dlr-link dlr-small"
                onClick={() => api.markNotificationsRead().then(() => { alerts.reload(); shell.refreshStatus(); })}>
                Mark all read
              </button>
            )}
          </div>
          <table className="dlr-table">
            <tbody>
              {alerts.data!.notifications.slice(0, 12).map((n) => (
                <tr key={n.id} className={n.read ? "" : "dlr-unread"}>
                  <td className="dlr-muted">{when(n.created_at)}</td>
                  <td>{safeUrl(n.link) ? <a href={safeUrl(n.link)} target="_blank" rel="noreferrer">{n.title}</a> : n.title}</td>
                  <td className="dlr-muted">{n.body}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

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
        <label className="dlr-field"><span>Trips: deal when down % since first seen</span>
          <input className="dlr-num" type="number" min={0} max={95} value={Math.round(s.watch_drop_alert * 100)}
            onChange={(e) => set("watch_drop_alert", Number(e.target.value) / 100)} /></label>
        <label className="dlr-field"><span>Min. prices before judging</span>
          <input className="dlr-num" type="number" min={2} max={100} value={s.min_samples}
            onChange={(e) => set("min_samples", Number(e.target.value))} /></label>
        <label className="dlr-field" title="A route's prices must have been tracked for this long before any fare on it is called a deal">
          <span>Days of price history before judging</span>
          <input className="dlr-num" type="number" min={1} max={60} value={s.min_history_days}
            onChange={(e) => set("min_history_days", Number(e.target.value))} /></label>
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
        Every 48 hours builds a price record without wasting searches. A Windows scheduled task
        ("Dealer scan") also runs <code>dealer-scan --skip-if-recent 40</code> every 2 days, so scans happen when
        the app is closed and don't double up when it's open.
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
