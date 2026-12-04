import { when } from "../format";

/** Which API a fare came from, wherever a fare is shown. Demo fares get their own warning style. */
export const SOURCES: Record<string, [label: string, title: string]> = {
  demo: ["Demo", "Made-up demo fare: add a fare API key in .env for real prices"],
  travelpayouts: ["Travelpayouts", "Travelpayouts / Aviasales: cached prices from recent searches, confirm before booking"],
  google: ["Google Flights", "Google Flights via SerpApi: price at the time of the check"],
  ryanair: ["Ryanair", "Ryanair's fare finder: live fare at the time of the scan"],
};

export const sourceLabel = (s: string) => SOURCES[s]?.[0] ?? s;

export function SourceTag({ source, seen }: { source: string | null | undefined; seen?: string }) {
  if (!source) return null;
  const [label, title] = SOURCES[source] ?? [source, `From ${source}`];
  const full = seen ? `${title}. ${source === "travelpayouts" ? "Seen" : "Checked"} ${when(seen)}.` : title;
  return <span className={`dlr-badge dlr-src src-${source}`} title={full}>{label}</span>;
}

/** One tag per distinct source, e.g. for a two-ticket trip. */
export function SourceTags({ sources }: { sources: (string | null | undefined)[] }) {
  const unique = [...new Set(sources.filter(Boolean))];
  return <>{unique.map((s) => <SourceTag key={s} source={s} />)}</>;
}
