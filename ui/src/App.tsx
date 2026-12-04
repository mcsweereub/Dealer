import { useCallback, useEffect, useRef, useState } from "react";
import { useApi } from "./api";
import { when } from "./format";
import type { Status, WatchInput } from "./types";
import { DealsView } from "./views/DealsView";
import { ExploreView } from "./views/ExploreView";
import { SettingsView } from "./views/SettingsView";
import { SpottedView } from "./views/SpottedView";
import { WatchesView } from "./views/WatchesView";

export type View = "deals" | "spotted" | "explore" | "watches" | "settings";

/** Shared across views: the backend status, a counter that bumps when a scan finishes,
 *  and a way to open the watch form prefilled (e.g. "watch this destination"). */
export interface Shell {
  status: Status | null;
  dataVersion: number;
  scan: (scope?: string) => void;
  refreshStatus: () => void;
  openWatchDraft: (draft: Partial<WatchInput>) => void;
}

export function App() {
  const api = useApi();
  const [view, setView] = useState<View>("deals");
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dataVersion, setDataVersion] = useState(0);
  const [draft, setDraft] = useState<Partial<WatchInput> | null>(null);
  const wasRunning = useRef(false);

  const refreshStatus = useCallback(() => {
    api.status().then(
      (s) => {
        setStatus(s);
        setError(null);
        const running = s.scan.status === "running";
        if (wasRunning.current && !running) setDataVersion((v) => v + 1);
        wasRunning.current = running;
      },
      (e) => setError(String(e.message ?? e)),
    );
  }, [api]);

  const running = status?.scan.status === "running";
  useEffect(() => {
    refreshStatus();
    const t = window.setInterval(refreshStatus, running ? 1500 : 30000);
    return () => window.clearInterval(t);
  }, [refreshStatus, running]);

  const scan = useCallback(
    (scope = "all") => {
      api.scan(scope).then(refreshStatus, (e) => setError(String(e.message ?? e)));
    },
    [api, refreshStatus],
  );

  const shell: Shell = {
    status,
    dataVersion,
    scan,
    refreshStatus,
    openWatchDraft: (d) => {
      setDraft(d);
      setView("watches");
    },
  };

  const c = status?.counts;
  const nav: [View, string, number?][] = [
    ["deals", "Deals", c ? c.watch.unread + c.discover.unread : undefined],
    ["spotted", "Spotted", status?.feeds?.unread],
    ["explore", "Explore"],
    ["watches", "My trips", c?.watch.unread],
    ["settings", "Settings"],
  ];

  return (
    <div className="dlr-shell">
      <nav className="dlr-nav" aria-label="Dealer">
        <div className="dlr-brand">
          <span aria-hidden>✈</span> Dealer
        </div>
        {nav.map(([id, label, badge]) => (
          <button key={id} className={view === id ? "on" : ""} onClick={() => setView(id)}>
            {label}
            {badge ? <span className="dlr-count">{badge}</span> : null}
          </button>
        ))}
        <div className="dlr-nav-foot">
          <ScanBox status={status} onScan={() => scan("all")} />
        </div>
      </nav>
      <main className="dlr-main">
        {status?.demo && (
          <div className="dlr-banner">
            <strong>Demo data.</strong> These fares are made up so you can try the app. Add a free{" "}
            <code>TRAVELPAYOUTS_TOKEN</code> to <code>.env</code> for real prices (see Settings).
          </div>
        )}
        {error && <div className="dlr-banner dlr-banner-error">Can't reach the Dealer backend: {error}</div>}
        {view === "deals" && <DealsView shell={shell} />}
        {view === "spotted" && <SpottedView shell={shell} />}
        {view === "explore" && <ExploreView shell={shell} />}
        {view === "watches" && <WatchesView shell={shell} draft={draft} clearDraft={() => setDraft(null)} />}
        {view === "settings" && <SettingsView shell={shell} />}
      </main>
    </div>
  );
}

function ScanBox({ status, onScan }: { status: Status | null; onScan: () => void }) {
  const s = status?.scan;
  const running = s?.status === "running";
  const pctDone = running && s?.total ? Math.round(((s.done ?? 0) / s.total) * 100) : 0;
  return (
    <div className="dlr-scanbox">
      <button className="dlr-primary" onClick={onScan} disabled={!status || running}>
        {running ? "Scanning…" : "Scan now"}
      </button>
      {running ? (
        <>
          <div className="dlr-progress" role="progressbar" aria-valuenow={pctDone} aria-valuemin={0} aria-valuemax={100}>
            <div style={{ width: `${pctDone}%` }} />
          </div>
          <div className="dlr-muted dlr-small dlr-clip" title={s?.message}>{s?.message}</div>
        </>
      ) : (
        <div className="dlr-muted dlr-small">
          {status?.last_scan ? <>Last scan {when(status.last_scan.started_at)}</> : "No scans yet"}
          {status?.next_scan && <><br />Next {when(status.next_scan)}</>}
          {s && (s.status === "error" || s.status === "partial") && (
            <div className={s.status === "error" ? "dlr-error" : "dlr-warn"} title={s.message}>
              {s.status === "error" ? "Last scan failed" : "Some searches failed"}
            </div>
          )}
        </div>
      )}
      <SerpApiMeter status={status} />
    </div>
  );
}

/** SerpApi (Google Flights) searches: what Dealer used this month against your budget, and SerpApi's own count. */
function SerpApiMeter({ status }: { status: Status | null }) {
  if (!status) return null;
  const g = status.google;
  if (!g) {
    return (
      <div className="dlr-meter dlr-muted dlr-small" title="Set SERPAPI_KEY in .env for Google Flights checks">
        SerpApi: {status.keys.serpapi ? "off" : "no key"}
      </div>
    );
  }
  const pctUsed = g.budget ? Math.min(100, Math.round((g.used_month / g.budget) * 100)) : 0;
  const level = pctUsed >= 100 ? "full" : pctUsed >= 80 ? "high" : "";
  return (
    <div className="dlr-meter dlr-small"
      title={`Google Flights searches through SerpApi. Automatic checks stop at your budget of ${g.budget} (Settings).`}>
      <div className="dlr-meter-head">
        <span>SerpApi</span>
        <strong>{g.used_month}/{g.budget}</strong>
      </div>
      <div className={`dlr-progress ${level}`} role="meter" aria-label="SerpApi searches used this month"
        aria-valuenow={g.used_month} aria-valuemin={0} aria-valuemax={g.budget}>
        <div style={{ width: `${pctUsed}%` }} />
      </div>
      <div className="dlr-muted">
        {g.used_today} today
        {g.account_left !== null && <> · {g.account_left} left on account</>}
      </div>
      {g.next_scan && (
        <div className="dlr-muted" title="Google checks only cover your trips (My trips), each at most once per check interval">
          Next scan: {g.next_scan.searches ? `~${g.next_scan.searches} searches (${g.next_scan.trips} trip${g.next_scan.trips === 1 ? "" : "s"})` : "no searches"}
          {g.next_scan.waiting > 0 && <>, {g.next_scan.waiting} waiting for budget</>}
        </div>
      )}
    </div>
  );
}
