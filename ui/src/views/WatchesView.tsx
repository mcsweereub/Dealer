import { useEffect, useState } from "react";
import type { Shell } from "../App";
import { useApi, useLoad } from "../api";
import { day, nights, price } from "../format";
import type { Watch, WatchInput } from "../types";
import { FareCard } from "./FareCard";
import { WatchForm } from "./WatchForm";

/** "My trips": routes and date windows you care about this year. */
export function WatchesView({ shell, draft, clearDraft }: {
  shell: Shell;
  draft: Partial<WatchInput> | null;
  clearDraft: () => void;
}) {
  const api = useApi();
  const watches = useLoad(() => api.watches(), [shell.dataVersion]);
  const [editing, setEditing] = useState<Watch | "new" | null>(null);
  const [openId, setOpenId] = useState<number | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (draft) setEditing("new");
  }, [draft]);

  const save = async (w: WatchInput) => {
    const res = editing && editing !== "new" ? await api.updateWatch(editing.id, w) : await api.createWatch(w);
    setEditing(null);
    clearDraft();
    watches.reload();
    shell.scan(`watch:${res.watch.id}`); // look straight away for the new criteria
    setOpenId(res.watch.id);
  };

  const remove = (w: Watch) => {
    if (!window.confirm(`Delete “${w.name}”?`)) return;
    api.deleteWatch(w.id).then(() => watches.reload(), (e) => setErr(String(e.message ?? e)));
  };

  const toggle = (w: Watch) => {
    const { id: _id, created_at: _c, best_price: _b, offers: _o, deals: _d, unread: _u, destination_names: _n,
      expired: _e, ...input } = w;
    api.updateWatch(w.id, { ...input, enabled: !w.enabled }).then(() => watches.reload(), (e) => setErr(String(e.message ?? e)));
  };

  const running = shell.status?.scan.status === "running";
  const list = watches.data?.watches ?? [];

  if (editing) {
    return (
      <section>
        <WatchForm initial={editing === "new" ? draft ?? undefined : editing} onSave={save}
          onCancel={() => { setEditing(null); clearDraft(); }} />
      </section>
    );
  }

  return (
    <section>
      <header className="dlr-head">
        <div>
          <h1>My trips</h1>
          <p className="dlr-muted">
            Places and dates you want to go. Each scan checks them, and anything under your budget or well below typical shows up in Deals.
          </p>
        </div>
        <button className="dlr-primary" onClick={() => setEditing("new")}>+ New trip</button>
      </header>
      {(watches.error || err) && <p className="dlr-error">{watches.error || err}</p>}
      {!watches.loading && list.length === 0 && (
        <div className="dlr-empty">
          <p>No trips yet. Add one, e.g. “Lisbon, any 3–5 nights in April, under £120”.</p>
          <button className="dlr-primary" onClick={() => setEditing("new")}>+ New trip</button>
        </div>
      )}
      <div className="dlr-list">
        {list.map((w) => (
          <article key={w.id} className={`dlr-watch ${w.enabled && !w.expired ? "" : "dlr-off"}`}>
            <div className="dlr-watch-head">
              <div>
                <h3>
                  {w.name}
                  {w.unread > 0 && <span className="dlr-badge new">{w.unread} new</span>}
                  {w.expired && <span className="dlr-badge">window passed</span>}
                  {!w.enabled && <span className="dlr-badge">paused</span>}
                </h3>
                <div className="dlr-muted">
                  {w.destination_names.length ? w.destination_names.join(", ") : "Anywhere"} · from{" "}
                  {w.origins.join("/")} · {day(w.depart_from)} – {day(w.depart_to)}
                  {w.trip === "oneway" ? " · one way" : w.min_nights !== null || w.max_nights !== null
                    ? ` · ${w.min_nights ?? 0}–${w.max_nights ?? "any"} nights` : ""}
                  {w.return_by && ` · back by ${day(w.return_by)}`}
                  {w.direct_only && " · direct only"}
                </div>
                {w.notes && <div className="dlr-small dlr-muted">{w.notes}</div>}
              </div>
              <div className="dlr-watch-stats">
                <div className="dlr-price">{w.best_price !== null ? price(w.best_price) : "–"}</div>
                <div className="dlr-muted dlr-small">
                  {w.best_price !== null ? "best now" : "no fares yet"}
                  {w.max_price !== null && <> · budget {price(w.max_price)}</>}
                </div>
                <div className="dlr-small">{w.deals} deal{w.deals === 1 ? "" : "s"} · {w.offers} fares</div>
              </div>
            </div>
            <div className="dlr-actions">
              <button onClick={() => setOpenId(openId === w.id ? null : w.id)} aria-expanded={openId === w.id}>
                {openId === w.id ? "Hide fares" : "Show fares"}
              </button>
              <button disabled={running || !w.enabled || w.expired} onClick={() => shell.scan(`watch:${w.id}`)}>Check now</button>
              <button onClick={() => setEditing(w)}>Edit</button>
              <button onClick={() => toggle(w)}>{w.enabled ? "Pause" : "Resume"}</button>
              <button className="dlr-quiet" onClick={() => remove(w)}>Delete</button>
            </div>
            {openId === w.id && <WatchFares watch={w} shell={shell} />}
          </article>
        ))}
      </div>
    </section>
  );
}

function WatchFares({ watch, shell }: { watch: Watch; shell: Shell }) {
  const api = useApi();
  const [sort, setSort] = useState<"price" | "date">("price");
  const { data, loading, error } = useLoad(() => api.offers({ watch_id: watch.id, sort, limit: 30 }),
    [watch.id, sort, shell.dataVersion]);
  const rows = (data?.offers ?? []).filter((o) => o.status !== "dismissed");
  return (
    <div className="dlr-watch-fares">
      <div className="dlr-toolbar">
        <span className="dlr-muted dlr-small">Top {rows.length} current fares</span>
        <select value={sort} onChange={(e) => setSort(e.target.value as "price" | "date")} aria-label="Sort fares">
          <option value="price">Cheapest</option>
          <option value="date">By date</option>
        </select>
      </div>
      {loading && <p className="dlr-muted">Loading…</p>}
      {error && <p className="dlr-error">{error}</p>}
      {!loading && rows.length === 0 && (
        <p className="dlr-muted">
          No fares found for these criteria yet{shell.status?.scan.status === "running" ? " (scan running…)" : ""}. Cached data can be thin
          for exact dates far ahead; widening the window or nights range helps.
        </p>
      )}
      {rows.map((o) => (
        <FareCard key={o.id} offer={o} compact liveCheck={!!shell.status?.live_check} />
      ))}
      {rows.length > 0 && watch.trip === "return" && (
        <p className="dlr-muted dlr-small">Showing return trips of {nights(watch.min_nights ?? 0)} or more that fit the window.</p>
      )}
    </div>
  );
}
