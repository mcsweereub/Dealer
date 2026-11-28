import { useEffect, useRef, useState } from "react";
import { useApi } from "../api";
import { isoDate } from "../format";
import type { Place, WatchInput } from "../types";

const LONDON: Record<string, string> = {
  LHR: "Heathrow", LGW: "Gatwick", STN: "Stansted", LTN: "Luton", LCY: "City", SEN: "Southend",
};

const PRESETS: [string, number | null, number | null][] = [
  ["Weekend", 2, 3], ["Long weekend", 3, 5], ["A week", 6, 9], ["Two weeks", 12, 16], ["Any length", null, null],
];

function blank(): WatchInput {
  const now = new Date();
  return {
    name: "", origins: ["LON"], destinations: [], trip: "return",
    depart_from: isoDate(new Date(now.getFullYear(), now.getMonth() + 1, 1)),
    depart_to: isoDate(new Date(now.getFullYear(), now.getMonth() + 3, 0)),
    return_by: null, min_nights: 3, max_nights: 5, max_price: null, direct_only: false, enabled: true, notes: "",
  };
}

export function WatchForm({ initial, onSave, onCancel }: {
  initial?: Partial<WatchInput>;
  onSave: (w: WatchInput) => Promise<void>;
  onCancel: () => void;
}) {
  const [w, setW] = useState<WatchInput>({ ...blank(), ...initial });
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const set = <K extends keyof WatchInput>(k: K, v: WatchInput[K]) => setW((p) => ({ ...p, [k]: v }));
  const anyLondon = w.origins.length === 0 || w.origins.includes("LON");

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const name = w.name.trim() || (w.destinations.length ? `Trip to ${w.destinations.join(", ")}` : "Anywhere");
    setSaving(true);
    setErr(null);
    onSave({ ...w, name, origins: w.origins.length ? w.origins : ["LON"] }).catch((e2) => {
      setSaving(false);
      setErr(String(e2.message ?? e2));
    });
  };

  const toggleAirport = (code: string) => {
    const current = w.origins.filter((o) => o !== "LON");
    const next = current.includes(code) ? current.filter((c) => c !== code) : [...current, code];
    set("origins", next.length ? next : ["LON"]);
  };

  const num = (v: string) => (v === "" ? null : Number(v));

  return (
    <form className="dlr-form" onSubmit={submit}>
      <h1>{initial && "id" in initial ? "Edit trip" : "New trip"}</h1>

      <label className="dlr-field">
        <span>Name</span>
        <input value={w.name} onChange={(e) => set("name", e.target.value)} placeholder="e.g. Easter in Lisbon" maxLength={80} />
      </label>

      <div className="dlr-field">
        <span>Where to</span>
        <PlacePicker value={w.destinations} onChange={(v) => set("destinations", v)} />
        <small className="dlr-muted">Add one or more places, or leave empty for anywhere.</small>
      </div>

      <div className="dlr-field">
        <span>From</span>
        <div className="dlr-chips">
          <button type="button" className={`dlr-chip ${anyLondon ? "on" : ""}`} onClick={() => set("origins", ["LON"])}>
            Any London airport
          </button>
          {Object.entries(LONDON).map(([code, name]) => (
            <button type="button" key={code} className={`dlr-chip ${w.origins.includes(code) ? "on" : ""}`}
              onClick={() => toggleAirport(code)} title={code}>
              {name}
            </button>
          ))}
        </div>
      </div>

      <div className="dlr-row">
        <label className="dlr-field">
          <span>Leave between</span>
          <input type="date" required value={w.depart_from} onChange={(e) => set("depart_from", e.target.value)} />
        </label>
        <label className="dlr-field">
          <span>and</span>
          <input type="date" required value={w.depart_to} min={w.depart_from} onChange={(e) => set("depart_to", e.target.value)} />
        </label>
        {w.trip === "return" && (
          <label className="dlr-field">
            <span>Back by (optional)</span>
            <input type="date" value={w.return_by ?? ""} min={w.depart_from}
              onChange={(e) => set("return_by", e.target.value || null)} />
          </label>
        )}
      </div>

      <div className="dlr-field">
        <span>Trip</span>
        <div className="dlr-seg">
          <button type="button" className={w.trip === "return" ? "on" : ""} onClick={() => set("trip", "return")}>Return</button>
          <button type="button" className={w.trip === "oneway" ? "on" : ""} onClick={() => set("trip", "oneway")}>One way</button>
        </div>
      </div>

      {w.trip === "return" && (
        <div className="dlr-field">
          <span>Length</span>
          <div className="dlr-chips">
            {PRESETS.map(([label, lo, hi]) => (
              <button type="button" key={label} className={`dlr-chip ${w.min_nights === lo && w.max_nights === hi ? "on" : ""}`}
                onClick={() => setW((p) => ({ ...p, min_nights: lo, max_nights: hi }))}>
                {label}
              </button>
            ))}
          </div>
          <div className="dlr-row">
            <label className="dlr-inline">
              min <input className="dlr-num" type="number" min={0} max={90} value={w.min_nights ?? ""}
                onChange={(e) => set("min_nights", num(e.target.value))} />
            </label>
            <label className="dlr-inline">
              max <input className="dlr-num" type="number" min={0} max={90} value={w.max_nights ?? ""}
                onChange={(e) => set("max_nights", num(e.target.value))} /> nights
            </label>
          </div>
        </div>
      )}

      <div className="dlr-row">
        <label className="dlr-field">
          <span>Budget per person (optional)</span>
          <input className="dlr-num" type="number" min={1} placeholder="£" value={w.max_price ?? ""}
            onChange={(e) => set("max_price", num(e.target.value))} />
        </label>
        <label className="dlr-inline dlr-check">
          <input type="checkbox" checked={w.direct_only} onChange={(e) => set("direct_only", e.target.checked)} /> Direct flights only
        </label>
      </div>

      <label className="dlr-field">
        <span>Notes</span>
        <textarea rows={2} value={w.notes} maxLength={500} onChange={(e) => set("notes", e.target.value)} />
      </label>

      {err && <p className="dlr-error">{err}</p>}
      <div className="dlr-actions">
        <button className="dlr-primary" type="submit" disabled={saving}>{saving ? "Saving…" : "Save and check"}</button>
        <button type="button" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

/** Chips + type-ahead over the local places table; also accepts any raw 3-letter IATA code. */
function PlacePicker({ value, onChange }: { value: string[]; onChange: (v: string[]) => void }) {
  const api = useApi();
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<Place[]>([]);
  const [names, setNames] = useState<Record<string, string>>({});
  const timer = useRef<number>(undefined);

  useEffect(() => {
    window.clearTimeout(timer.current);
    if (!q.trim()) {
      setHits([]);
      return;
    }
    timer.current = window.setTimeout(() => {
      api.places(q).then((r) => setHits(r.places), () => setHits([]));
    }, 150);
  }, [q, api]);

  const add = (code: string, name?: string) => {
    code = code.toUpperCase();
    if (!/^[A-Z]{3}$/.test(code) || value.includes(code)) return;
    onChange([...value, code]);
    if (name) setNames((n) => ({ ...n, [code]: name }));
    setQ("");
    setHits([]);
  };

  return (
    <div className="dlr-picker">
      <div className="dlr-chips">
        {value.map((c) => (
          <span key={c} className="dlr-chip on">
            {names[c] ? `${names[c]} (${c})` : c}
            <button type="button" aria-label={`Remove ${c}`} onClick={() => onChange(value.filter((v) => v !== c))}>×</button>
          </span>
        ))}
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={value.length ? "Add another…" : "City, country or IATA code"}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              if (hits[0]) add(hits[0].code, hits[0].name);
              else add(q.trim());
            }
          }} />
      </div>
      {hits.length > 0 && (
        <ul className="dlr-menu" role="listbox">
          {hits.map((p) => (
            <li key={p.code}>
              <button type="button" onClick={() => add(p.code, p.name)}>
                <strong>{p.name}</strong> <span className="dlr-muted">{p.country} · {p.code}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
