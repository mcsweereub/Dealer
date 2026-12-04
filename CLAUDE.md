# Dealer

Flight deal finder for trips out of London. It is one module of the user's planned central hub (see
../TheInformantGUI/CLAUDE.md for the hub design: pywebview + React + FastAPI, hub contract v1).
It must work both standalone (`dealer-gui`) and as a hub tab (`manifest.json`, `DealerModule`).

## Rules
- Keep `hubcontract.py` identical in behaviour to TheInformantGUI's copy, with no dealer imports:
  it moves into a shared hub-kit package later.
- The session token is never optional (create_app needs one; tests use conftest TOKEN/AUTH) and is
  only accepted as the X-Hub-Token header. CORS/framing only for explicit origins (HUB_ORIGIN, --dev).
- External links in the UI go through `safeUrl()` (ui/src/safe-url.ts); feeds keep http(s) links only.
- Colours come from tokens: `--dlr-*` map from the hub theme's `--hub-*` (styles.css, src/theme.ts),
  with Dealer's own light/dark values (`--dlr-d-*`) as fallbacks. Never hard-code colours in rules.
- UI styles stay scoped under `.dlr` and use `--dlr-*` variables. No global CSS, and no router that
  touches the URL (the hub owns it).
- Providers return the common `Fare` shape; the scanner/store never see provider field names.
  Travelpayouts v3 field names are unverified (docs 403'd): keep parsing tolerant of v1/v2 names.
- No scraping of Google Flights/Skyscanner ourselves; Google data comes only through SerpApi.
  Never book anything. Links only open a search.
- SerpApi searches cost the user's quota (250/month free): every new call path must record usage
  (`store.add_usage("serpapi", ...)`) and respect GoogleChecker's budget. Tests use MockTransport;
  never hit the real API from tests.
- Travelpayouts prices are cached/indicative: label them as such, offer the Duffel live check.
- Demo data must always be labelled as demo in the UI.
- Deal feeds: plain RSS requests with our own honest User-Agent, at most hourly, back off a day on
  401/403/404. Never spoof a browser UA to get past a refusal. Feed prices are "price in the post".
- API reports whether keys are set, never their values.
- Ryanair's fare finder is unofficial: keep it opt-in (`ryanair_enabled` false by default), honest
  User-Agent, one call per airport/month/scan (memoised), and never retry around a 403/429.
- Mail (IMAP) stays read-only: `select(readonly=True)` and `BODY.PEEK` only; never STORE/COPY/EXPUNGE.
  Never put the IMAP password in errors, logs or responses (see `mail._safe_error`).
- Alert emails only go to the user's own configured address, off by default; same password hygiene
  (`SmtpMailer` scrubs it). Tests use a fake mailer, never real SMTP.

- Region filters accept a region or an area in it: `places.SUBREGIONS` is mirrored in ui/src/regions.ts
  (keep both in step). No deal grade until a route's history spans `min_history_days` (default 7).
- Scans run every 48h (app setting) plus a Windows task "Dealer scan" every 2 days at 09:00 running
  `dealer-scan -q --skip-if-recent 40`, so the two never double up. Don't make scans more frequent
  without asking: it spends quota for little extra price history.

## Checks
- `uv run pytest`, `uv run ruff check src tests`; UI: `cd ui; npm run build` (runs tsc).
  Node is at `C:\Program Files\nodejs` (on the PowerShell PATH, not Git Bash).
- Smoke test: `HUB_TOKEN=<16+ chars> uv run dealer-api --port 8817 --db <scratch>.sqlite3 --no-auto-scan`
  (8799 is often taken by TheInformant), then with header X-Hub-Token POST /api/scan and GET
  /api/explore, /api/deals. Don't scan against the user's .dealer_data
  with a real token without asking: it spends their API quota.

## Ideas not built yet
- easyJet / Wizz low-fare calendars: no clean public endpoint; their bot detection blocks automated
  clients and we don't work around it. Their sale emails come in through the mail reader instead.
