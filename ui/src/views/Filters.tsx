import type { ReactNode } from "react";
import { REGION_TREE } from "../regions";

/** Region filter: a whole region or one area in it (the API accepts either). */
export function RegionSelect({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} aria-label="Region">
      <option value="">Anywhere</option>
      {REGION_TREE.map(([region, areas]) => (
        <optgroup key={region} label={region}>
          <option value={region}>All of {region}</option>
          {areas.length > 1 && areas.map((a) => <option key={a} value={a}>{a}</option>)}
        </optgroup>
      ))}
    </select>
  );
}

export const LENGTHS = {
  any: [undefined, undefined],
  short: [1, 3],
  weekend: [1, 4],
  week: [5, 9],
  fortnight: [10, 16],
  long: [17, 60],
} as const;
export type Length = keyof typeof LENGTHS;

export function LengthSelect({ value, onChange }: { value: Length; onChange: (v: Length) => void }) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value as Length)} aria-label="Trip length">
      <option value="any">Any length</option>
      <option value="short">Short break (1–3 nights)</option>
      <option value="weekend">Weekend (1–4)</option>
      <option value="week">About a week (5–9)</option>
      <option value="fortnight">About two weeks (10–16)</option>
      <option value="long">Longer (17+)</option>
    </select>
  );
}

export function SourceSelect({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} aria-label="Source">
      <option value="">Any source</option>
      <option value="travelpayouts">Travelpayouts (cached)</option>
      <option value="ryanair">Ryanair (live)</option>
      <option value="google">Google Flights</option>
    </select>
  );
}

const AIRPORTS: [string, string][] = [
  ["LHR", "Heathrow"], ["LGW", "Gatwick"], ["STN", "Stansted"], ["LTN", "Luton"], ["LCY", "City"], ["SEN", "Southend"],
];

export function AirportSelect({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} aria-label="Departure airport">
      <option value="">Any London airport</option>
      {AIRPORTS.map(([code, name]) => <option key={code} value={code}>{name} ({code})</option>)}
    </select>
  );
}

export function Check({ checked, onChange, children, title }: {
  checked: boolean; onChange: (v: boolean) => void; children: ReactNode; title?: string;
}) {
  return (
    <label className="dlr-inline dlr-check" title={title}>
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} /> {children}
    </label>
  );
}
