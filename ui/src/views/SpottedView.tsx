import { useState } from "react";
import type { Shell } from "../App";
import { useApi, useLoad } from "../api";
import { day, price, when } from "../format";
import type { SpottedItem } from "../types";
import { safeUrl } from "../safe-url";
import { SourceTag } from "./SourceTag";

type Show = "default" | "london" | "all";

/** Posts from deal sites (error fares, flash sales), checked against your trips and our own fares. */
export function SpottedView({ shell }: { shell: Shell }) {
  const api = useApi();
  const [show, setShow] = useState<Show>("default");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [gone, setGone] = useState<Set<number>>(new Set());
  const items = useLoad(() => api.spotted(show), [show, shell.dataVersion]);
  const feeds = shell.status?.feeds;
  const list = (items.data?.items ?? []).filter((i) => !gone.has(i.id));

  const refresh = () => {
    setBusy(true);
    setMsg(null);
    api.refreshFeeds().then(
      (r) => {
        setBusy(false);
        const err = r.errors.length ? ` · ${r.errors.join("; ")}` : "";
        setMsg({ ok: !r.errors.length, text: `${r.new} new post${r.new === 1 ? "" : "s"}${err}` });
        items.reload();
        shell.refreshStatus();
      },
      (e) => { setBusy(false); setMsg({ ok: false, text: String(e.message ?? e) }); },
    );
  };

  const setStatus = (i: SpottedItem, status: SpottedItem["status"]) =>
    api.setSpottedStatus(i.id, status).then(() => {
      if (status === "dismissed") setGone(new Set(gone).add(i.id));
      else items.reload();
      shell.refreshStatus();
    }, () => {});

  return (
    <section>
      <header className="dlr-head">
        <div>
          <h1>Spotted</h1>
          <p className="dlr-muted">
            Error fares and flash sales posted by deal sites. Prices are what the post says and often go within
            hours, so check quickly.
          </p>
        </div>
        <div className="dlr-inline">
          <button onClick={() => api.markSpottedSeen().then(() => { items.reload(); shell.refreshStatus(); })}>
            Mark all seen
          </button>
          <button className="dlr-primary" onClick={refresh} disabled={busy || !feeds}>
            {busy ? "Checking…" : "Check feeds"}
          </button>
        </div>
      </header>

      <div className="dlr-toolbar">
        <div className="dlr-seg" role="tablist">
          {([["default", "From London"], ["london", "Names London"], ["all", "Everything"]] as const).map(([k, label]) => (
            <button key={k} role="tab" aria-selected={show === k} className={show === k ? "on" : ""} onClick={() => setShow(k)}>
              {label}
            </button>
          ))}
        </div>
        <span className="dlr-muted dlr-small">
          {feeds?.last_poll ? <>Checked {when(feeds.last_poll)}</> : "Not checked yet"}
          {feeds?.next_poll && feeds.enabled && <> · next {when(feeds.next_poll)}</>}
          {feeds && !feeds.enabled && <> · automatic checks are off (Settings)</>}
        </span>
        {msg && <span className={`dlr-small ${msg.ok ? "dlr-ok" : "dlr-warn"}`}>{msg.text}</span>}
      </div>
      {show === "default" && (
        <p className="dlr-muted dlr-small">
          “From London” includes posts that only say “from the UK” (change this in Settings). “Names London” is strict.
        </p>
      )}

      {items.error && <p className="dlr-error">{items.error}</p>}
      {!items.loading && list.length === 0 && (
        <div className="dlr-empty">
          <p>Nothing spotted yet.</p>
          <p className="dlr-muted dlr-small">Dealer reads the deal feeds listed in Settings about once an hour.</p>
        </div>
      )}
      <div className="dlr-list">
        {list.map((i) => <SpottedCard key={i.id} item={i} shell={shell} onStatus={(s) => setStatus(i, s)} />)}
      </div>
    </section>
  );
}

function SpottedCard({ item: i, shell, onStatus }: {
  item: SpottedItem;
  shell: Shell;
  onStatus: (s: SpottedItem["status"]) => void;
}) {
  const hit = i.watches.length > 0;
  const cheaper = i.ours && i.price !== null && i.currency === i.ours.currency && i.ours.price < i.price;
  return (
    <article className={`dlr-card ${hit ? "dlr-great" : ""}`}>
      <div className="dlr-card-main">
        <div className="dlr-card-where">
          <h3>{i.title}</h3>
          <div className="dlr-route">
            {i.feed} · posted {when(i.published_at ?? i.first_seen)}
            {i.destination_name && <> · {i.destination_name}{i.country && i.country !== i.destination_name ? `, ${i.country}` : ""}</>}
          </div>
          <div className="dlr-badges">
            {hit && <span className="dlr-badge great">Matches your trip “{i.watches.map((w) => w.name).join("”, “")}”</span>}
            {i.origin_match === "london" && <span className="dlr-badge low">From London</span>}
            {i.origin_match === "uk" && <span className="dlr-badge low" title="The post says UK departures but doesn't name London">UK departures</span>}
            {i.status === "new" && <span className="dlr-badge new">New</span>}
          </div>
          {i.summary && <p className="dlr-muted dlr-small dlr-clamp">{i.summary}</p>}
        </div>
        <div className="dlr-card-price">
          {i.price !== null && <div className="dlr-price">{price(i.price, i.currency ?? "GBP")}</div>}
          <div className="dlr-muted dlr-small">price in the post</div>
          {i.ours && (
            <div className={`dlr-small ${cheaper ? "dlr-warn" : "dlr-muted"}`}
              title={`Dealer's cheapest current fare to ${i.destination_name} (${i.ours.source})`}>
              Dealer's cheapest: {price(i.ours.price, i.ours.currency)} on {day(i.ours.depart_date)}{" "}
              <SourceTag source={i.ours.source} />
            </div>
          )}
        </div>
      </div>
      <div className="dlr-actions">
        {i.link && (
          <a className="dlr-btn dlr-primary" href={safeUrl(i.link)} target="_blank" rel="noreferrer"
            onClick={() => i.status === "new" && onStatus("seen")}>
            Open post ↗
          </a>
        )}
        {i.destination && !hit && (
          <button onClick={() => shell.openWatchDraft({ name: i.destination_name ?? i.destination!, destinations: [i.destination!] })}>
            Watch {i.destination_name ?? i.destination}
          </button>
        )}
        <button className="dlr-quiet" onClick={() => onStatus("dismissed")}>Dismiss</button>
      </div>
    </article>
  );
}
