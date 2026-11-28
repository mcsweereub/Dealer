# Dealer

Finds flight deals out of London. It does two jobs:

- **Explore / discovery.** It regularly sweeps "London to anywhere" for the next few months and ranks
  every destination by its cheapest fare. Fares that are well below what that route usually costs are
  flagged as deals.
- **My trips (watches).** You list the trips you want this year, for example "Lisbon or Porto, leaving
  in April, 3–5 nights, under £90, from Gatwick or Stansted". Every scan checks them, and you see
  anything under budget or well below the typical price.

It runs as a standalone Windows app, and it also plugs into the hub as a tab, using the same hub contract
as [TheInformantGUI](../TheInformantGUI).

```
src/dealer/
  providers/      fare sources behind one Fare shape: travelpayouts (discovery + trips),
                  duffel (live check of one trip), demo (made-up fares, no key needed)
  scanner.py      turns settings + watches into searches; records history, scores, stores offers;
                  ScanJobs = one scan at a time + a timer while the backend runs
  scoring.py      what counts as a deal (median of recent prices for the route)
  store.py        SQLite: watches, observations (price history), offers, scans, settings
  places.py       London airports + common destinations (names, regions, autocomplete)
  api/app.py      FastAPI; api/serve.py = `dealer-api --port N` (what the hub starts)
  desktop.py      `dealer-gui`: API on a free port + token, native pywebview window
  cli.py          `dealer-scan`: one scan and exit (for Task Scheduler)
  hubcontract.py  backend contract helper (copy of TheInformantGUI's; moves to hub-kit later)
ui/               React + Vite: dist/ (standalone) and dist-module/ (hub module, React external)
  src/module.tsx  hub export: <DealerModule apiBase token theme navigate/> + manifest
  src/views/      DealsView, ExploreView, WatchesView + WatchForm, SettingsView, FareCard, PriceChart
manifest.json     hub contract: how to start the backend and where the module / iframe UI is
```

## Run

You need [uv](https://docs.astral.sh/uv/) and Node.js 20+.

```powershell
uv sync
cd ui; npm install; npm run build; cd ..
copy .env.example .env               # then add TRAVELPAYOUTS_TOKEN (free); without it you get demo data
uv run dealer-gui                    # the desktop app
```

Development (live reload):
```powershell
uv run dealer-api                    # port 8766, no token
cd ui; npm run dev                   # http://localhost:5173 (proxies /api to 8766)
```

Tests: `uv run pytest`. Lint: `uv run ruff check src tests`.

### Scanning while the app is closed

While the backend runs, it scans every `scan_interval_hours` (6 by default). To keep price history
building when the app is closed, add a Windows Task Scheduler job that runs this command in this folder:

```powershell
uv run dealer-scan -q
```

## Data sources (checked November 2026)

| Source | Used for | Cost | Notes |
|---|---|---|---|
| Travelpayouts / Aviasales Data API (`/aviasales/v3/prices_for_dates`) | discovery sweeps and watches | free token | **Cached** prices from searches people ran recently, so they're indicative: confirm before booking. One call covers "LON → anywhere, whole month". |
| Duffel offer requests | "Live price" for one exact trip | searching is free | Optional. Never books anything. |
| Demo | trying the app with no key | – | Made-up fares, labelled as demo data in the UI. |

Options that don't work: Amadeus Self-Service shut down on 17 July 2026, Kiwi Tequila is invite-only,
and scraping Google Flights or Skyscanner breaks their terms. The "Search & book" links just open a
search page.

The public mirrors of the Travelpayouts docs only cover v1/v2, so the v3 parser accepts both naming
styles (`price`/`value`, `departure_at`/`depart_date`, `transfers`/`number_of_changes`) and treats
every field as optional. After adding a real token, run one scan and check that fares appear. If none
do, look at **Settings → Recent scans** for the error.

## How deals are scored

- Each fare seen is recorded once per day per route and dates, keeping that day's lowest price. A fare
  that stays in the cache all week is not counted at every scan.
- **Typical** = the median for the route (e.g. `LON-LIS-rt`) over the last 60 days. Departures in the
  same month are used when there are at least 6 of them (summer and January differ a lot); otherwise
  all months are used.
- **Good** = at least 25% below typical, **great** = at least 40%. **Lowest seen** = cheaper than any
  earlier observation. On a watch, **under your budget** also counts as a deal.
- Until a route has 6 observations it shows "building price history" and gets no verdict.
  One discovery sweep already gives many dates per route, so most routes get a verdict on day one.

All of these thresholds can be changed in Settings.

## Hub contract (v1)

This is the same contract as TheInformantGUI. The backend listens on `127.0.0.1:{port}`, answers
`GET /health` without a token, and requires `X-Hub-Token` (from `HUB_TOKEN`) on everything else. It
refuses non-loopback `Host` headers and allows CORS from loopback origins only. The UI is either the ES
module `DealerModule` (styles scoped under `.dlr`, variables `--dlr-*`) or the iframe page at
`/#token={token}`.
