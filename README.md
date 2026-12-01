# Dealer

Finds flight deals out of London. It does two jobs:

- **Explore / discovery.** It regularly sweeps "London to anywhere" for the next few months and ranks
  every destination by its cheapest fare. Fares that are well below what that route usually costs are
  flagged as deals.
- **My trips (watches).** You list the trips you want this year, for example "Lisbon or Porto, leaving
  in April, 3–5 nights, under £90, from Gatwick or Stansted". Every scan checks them, and you see
  anything under budget or well below the typical price.
- **Spotted.** It reads deal sites' RSS feeds (Fly4free, Secret Flying) for error fares and flash
  sales out of London, flags posts that match one of your trips, and shows Dealer's own cheapest fare to
  the same place next to each one.

It runs as a standalone Windows app, and it also plugs into the hub as a tab, using the same hub contract
as [TheInformantGUI](../TheInformantGUI).

```
src/dealer/
  providers/      fare sources behind one Fare shape: travelpayouts (discovery + trips),
                  ryanair (live fares, opt-in), serpapi (Google Flights), duffel (live check),
                  demo (made-up fares, no key needed)
  google_checks.py  budgeted Google Flights checks of your trips (calendar + typical price range)
  feeds.py        deal-site RSS/Atom feeds: price, London/UK departure, destination; hourly poller
  mail.py         price-alert emails over IMAP (read-only) -> Spotted posts
  notify.py       alerts after scans/feed checks: stored notifications + one Windows toast per batch
  costs.py        all-in price: getting to the airport, bag fee estimates by airline
  holidays.py     England & Wales bank holidays, the breaks they make, annual leave a trip needs
  positioning.py  long-haul via a hub (DUB/AMS) + a London <-> hub ticket, when cheaper in total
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
  src/module.tsx  hub export: <DealerModule apiBase token themePackage navigate/> + manifest
  src/theme.ts    the hub's ThemePackage shape -> --hub-* properties (Dealer maps --dlr-* from them)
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
uv run dealer-api --dev              # port 8766; prints a link with a fresh session token
cd ui; npm run dev                   # then open that link (http://localhost:5173/#token=...)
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
| Google Flights via SerpApi (`google_flights_calendar`, `google_flights`) | your trips, and "Live price" | free plan: 250 searches/month | Optional. Real Google prices plus Google's typical price range and low/typical/high verdict. Budgeted, see below. |
| Ryanair fare finder (`/api/farfnd/v4`, the endpoint behind ryanair.com's fare finder) | discovery and trips, from STN/LTN/LGW | free | **Opt-in** (Settings): unofficial, can change or be blocked. Live prices. One call per airport per month per scan, shared for 30 min; round trips return the ~25 cheapest per call. Shape checked 30 Nov 2026. |
| Duffel offer requests | "Live price" when there's no SerpApi key | searching is free | Optional. Never books anything. |
| Deal-site RSS (Fly4free, Secret Flying, any RSS/Atom URL) | Spotted | free | Posts by people who hunt error fares. One plain request per feed per hour, honest user agent; a feed that refuses (401/403/404) is retried after a day. Secret Flying may refuse automated readers. |
| Your mailbox over IMAP (Google Flights alerts, Jack's Flight Club, Skyscanner, airline sales) | Spotted | free | Optional, read-only. Uses an app password from `.env`. |
| Demo | trying the app with no key | – | Made-up fares, labelled as demo data in the UI. |

Options that don't work: Amadeus Self-Service shut down on 17 July 2026, Kiwi Tequila is invite-only,
and scraping Google Flights or Skyscanner breaks their terms. The "Search & book" links just open a
search page.

The public mirrors of the Travelpayouts docs only cover v1/v2, so the v3 parser accepts both naming
styles (`price`/`value`, `departure_at`/`depart_date`, `transfers`/`number_of_changes`) and treats
every field as optional. After adding a real token, run one scan and check that fares appear. If none
do, look at **Settings → Recent scans** for the error.

## Google Flights checks (SerpApi)

With `SERPAPI_KEY` set, every saved trip with at least one destination is also checked on Google Flights:

- **1 calendar search** per destination for each 2-month slice of the departure window. This returns a
  Google price for every departure date, using the middle of your nights range as the trip length.
- **1 flights search** on the cheapest of those dates. This gets Google's typical price range and its
  low/typical/high verdict. A fare below Google's typical range counts as **good**; 15% or more below
  counts as **great**.

So a typical trip (one destination, a window under two months) costs 2 searches per check.

**Budget.** Automatic checks run at most once per trip every `google_check_hours` (24 by default).
They spread `google_monthly_budget` (200 by default, leaving 50 of the free 250 for manual use)
evenly over the days left in the month. A trip that would overspend today's share waits until the
next day. "Check now" on a trip ignores the daily share, and so does "Live price" (1 search each).
Both stop only when SerpApi reports no searches left. Usage shows in the sidebar and in Settings.

Trips set to "anywhere" are skipped, because Google needs a destination. Discovery stays on
Travelpayouts.

## Positioning (Explore → Via a hub)

Long-haul is often cheaper from Dublin or Amsterdam (no UK air passenger duty, more competition).
Each full scan also searches long-haul returns from `positioning_hubs` (DUB, AMS) for
`positioning_months` (4) months, plus London ↔ hub returns. `positioning.py` pairs each long-haul fare
with the cheapest London ↔ hub return that leaves 0–2 days before and returns 0–2 days after; if the
cached data has none, it uses that month's cheapest and marks the pair approximate. A pair is shown
only when it beats the cheapest London fare to the same place (or when there is no London fare to
compare). These are two separate tickets, and the UI says so. Positioning fares never count as deals
on their own. Each hub adds 2 Travelpayouts searches per month to a scan.

## All-in price: getting to the airport, and bags

`costs.py` adds two things you set in Settings to each fare's price:
- `airport_costs`: what getting to each London airport and back costs you, e.g. `{"STN": 40, "LGW": 10}`
  (half for a one-way).
- `bags` (`none` / `cabin` / `hold`) with `bag_fees`: a rough fee per bag per flight for low-cost
  airlines (Ryanair, easyJet, Wizz, Vueling, Transavia, Volotea, Norwegian, Jet2). These are guesses to
  edit, not quotes. An airline not in the table counts as including the bag and the card says there's
  no estimate.

Explore and Bank holidays then pick each destination's cheapest fare all in, and fare cards show the
breakdown. The max-price filter still applies to the fare itself. Both are off by default.

## Bank holidays (Explore → Bank holidays)

`holidays.py` works out England & Wales bank holidays from the rules (Easter, first/last Mondays,
substitute days), so nothing is downloaded; one-off holidays such as a coronation aren't known and are
missed. Each run of days off containing a bank holiday is a break (Easter: Fri–Mon). Each full scan
searches exact dates around every break in the discovery window: leave the day before or the first
day, come back on the last day or the day after (4 Travelpayouts searches per break). Ryanair only
answers whole-month searches, so it isn't asked. These fares live in scope `holiday`, don't count as
deals, and appear grouped by break with the cheapest trip to each place. Every return fare also shows
days away and the annual leave it needs (`leave_count_travel_days`: travel days on workdays count).

Stretching: with `holidays_stretch_leave` (4) each break is also searched as the longest run of days
off that many days' leave buys, once with the leave before the break and once after, following on into
any weekend or bank holiday it reaches (Easter + 4 days = 10 days off; Christmas + 3 days runs into New
Year). That's 2 more searches per break; 0 turns it off.

## Spotted (deal feeds)

Every `feeds_interval_minutes` (60) while the backend runs, and on each `dealer-scan`, Dealer reads the
feeds in Settings. From each post it takes:

- **price**: the first £/€/$ amount in the title (or the description),
- **departure**: "london" if the title, tags or description name London or a London airport, "uk" if
  they only say UK (shown unless you turn that off), otherwise "other" (hidden by default, never unread),
- **destination**: the place named after the last "to" in the title, then tags like "london to jamaica",
  matched against `places.py` (place names, countries and a few aliases).

Posts without a price and posts that aren't flights (hotels, cruises, insurance, news, new routes) are
dropped. A post whose destination is in one of your active trips is highlighted. The price is the
post's, not a quote: open the post and check. Posts are kept for 30 days.

### Price-alert emails

With `ALERTS_IMAP_USER` and `ALERTS_IMAP_PASSWORD` in `.env` (for Gmail: an app password from
myaccount.google.com/apppasswords), each feed check also reads recent emails from the senders in
Settings: Google Flights tracked-price alerts, Jack's Flight Club, Skyscanner, Secret Flying, and the
easyJet, Wizz Air and Ryanair sale emails (sign up to their newsletters to get them). Booking emails
(check-in, boarding passes, flight updates) are skipped. Set up
Google Flights "track prices" for the routes you care about and those emails become free Google prices,
with no SerpApi searches. Each email becomes a Spotted post (subject = title; lowest price in the
subject; an email that names no departure counts as London, since you set these alerts up yourself).

The mailbox is opened read-only (`SELECT ... readonly`, `BODY.PEEK`): nothing is marked read, moved or
deleted. Only messages from those senders in the last `mail_lookback_days` (14) are fetched, and
already-stored ones are skipped after reading just their Message-ID. The password stays in `.env`;
the API only reports whether a mailbox is set.

## Alerts

After each scan and each feed check that found something, Dealer shows one Windows notification
(through Windows PowerShell, no extra packages) and stores the alerts:

- new deals on your trips (good/great, or under your budget),
- great deals from the discovery sweep,
- spotted posts whose destination is in one of your trips (or every London post, if you choose).

Alerts can also be emailed (Settings → Alerts → Email, off by default): one email per batch, sent
from the mail account in `.env` (by default the same Gmail app password as the alert-email reader,
via smtp.gmail.com:465) to that account or to the address you set. "Send a test email" checks it.

**Quiet hours** (22:00–07:00 by default, Settings → Alerts): alerts found then are saved as usual,
but the notification and email wait. When quiet hours end (the backend checks every minute, and
`dealer-scan` checks when it runs), everything held goes out as one summary.

A deal alerts again only if it becomes "new" again (for example 5%+ cheaper). The first collect on a
fresh database sets a baseline without alerting. Settings → Alerts has the switches, a test button and
the recent alerts. `GET /api/notifications?after=<id>` lists them for the hub (`x-notifications` in
`manifest.json` is a proposed contract extension).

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

- **Price drops (trips).** Each offer remembers the price it was first seen at. On a trip, a fare at
  least 15% (`watch_drop_alert`) below that counts as a deal and alerts, even with no price history yet.
  Every card shows "↓ N% since first seen" once a fare has fallen 5%.
- **Value per km.** Explore can sort by pence per km flown (both ways for a return), using approximate
  airport coordinates in `places.py`, so a £60 return to Marrakech (1.3p/km) ranks above £35 to Dublin
  (3.7p/km). Cards and tiles show the distance.

All of these thresholds can be changed in Settings.

## Hub contract (v1)

This is the same contract as TheInformantGUI (`hubcontract.py` is a verbatim copy of its
`hub/contract.py`). The backend:
- listens on `127.0.0.1:{port}` and answers `GET /health` without a token;
- requires the session token on everything else, as the `X-Hub-Token` header only (never `?token=`).
  It's never optional: `dealer-api` started by hand without `HUB_TOKEN` makes one and prints a link;
- refuses non-loopback `Host` headers;
- allows cross-origin calls and framing only from `HUB_ORIGIN` (the hub; `--dev` adds the Vite dev
  server). With none, it's same-origin only;
- sends security headers: a self-only CSP, nosniff, no referrer, `no-store` on `/api`. `/docs` only
  with `--dev`.

The manifest passes `{token}` and `{origin}`. The UI is either the ES module `DealerModule` or the
iframe page at `/#token={token}`. The module takes the hub's `themePackage` (the shared theme from
TheInformantGUI's theme package): Dealer's `--dlr-*` colours, font and corner radius map from its
`--hub-*` properties, falling back to Dealer's own light/dark look, so a hub that sets `--hub-*` on a
wrapper works too. Links from feeds and emails only ever render as http(s) links.

The desktop app (`dealer-gui`) uses a stable port, 47616 (`DEALER_GUI_PORT`), next to
TheInformantGUI's 47615.
