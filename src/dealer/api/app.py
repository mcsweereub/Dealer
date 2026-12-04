"""Dealer's local API (hub backend contract v1: loopback only, /health open, token on the rest)."""

from __future__ import annotations

import re
import time
from contextlib import asynccontextmanager
from datetime import date, timedelta
from importlib.metadata import version
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator, model_validator

from .. import APP_ID, costs, holidays, places, settings
from ..feeds import FeedJobs, FeedPoller
from ..google_checks import GoogleChecker
from ..hubcontract import HubGuard, SecurityHeaders
from ..notify import Notifier, in_quiet_hours
from ..providers.base import FareProvider, LivePricer, ProviderError
from ..providers.serpapi import SerpApiGoogleFlights
from ..scanner import ScanJobs, Scanner, add_months
from ..store import SETTINGS_DEFAULTS, Store


def iata_list(v: list[str]) -> list[str]:
    out: list[str] = []
    for c in v:
        c = c.strip().upper()
        if len(c) != 3 or not c.isalpha():
            raise ValueError(f"'{c}' is not a 3-letter IATA code")
        if c not in out:
            out.append(c)
    return out


class WatchIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    origins: list[str] = Field(default_factory=lambda: ["LON"])
    destinations: list[str] = Field(default_factory=list, description="IATA codes; empty = anywhere")
    depart_from: date
    depart_to: date
    return_by: date | None = None
    trip: Literal["return", "oneway"] = "return"
    min_nights: int | None = Field(default=None, ge=0, le=90)
    max_nights: int | None = Field(default=None, ge=0, le=90)
    max_price: float | None = Field(default=None, gt=0)
    direct_only: bool = False
    enabled: bool = True
    notes: str = Field(default="", max_length=500)

    @field_validator("origins", "destinations")
    @classmethod
    def _codes(cls, v: list[str]) -> list[str]:
        return iata_list(v)

    @model_validator(mode="after")
    def _window(self) -> WatchIn:
        if self.depart_to < self.depart_from:
            raise ValueError("depart_to is before depart_from")
        if (self.depart_to - self.depart_from).days > 366:
            raise ValueError("the departure window can be at most a year")
        if self.return_by and self.return_by < self.depart_from:
            raise ValueError("return_by is before depart_from")
        if self.min_nights is not None and self.max_nights is not None and self.min_nights > self.max_nights:
            raise ValueError("min_nights is more than max_nights")
        if not self.origins:
            self.origins = ["LON"]
        if len(self.destinations) * len(self.origins) > 12:
            raise ValueError("at most 12 origin x destination pairs per watch (split it into several)")
        return self


class SettingsIn(BaseModel):
    origins: list[str] | None = None
    discover_months: int | None = Field(default=None, ge=1, le=12)
    discover_trip: Literal["return", "oneway"] | None = None
    discover_min_nights: int | None = Field(default=None, ge=0, le=60)
    discover_max_nights: int | None = Field(default=None, ge=0, le=90)
    discover_max_price: float | None = Field(default=None, ge=0)
    discover_direct_only: bool | None = None
    scan_interval_hours: float | None = Field(default=None, ge=1, le=168)
    auto_scan: bool | None = None
    good_discount: float | None = Field(default=None, gt=0, lt=1)
    great_discount: float | None = Field(default=None, gt=0, lt=1)
    min_samples: int | None = Field(default=None, ge=2, le=100)
    min_history_days: int | None = Field(default=None, ge=1, le=60)
    watch_drop_alert: float | None = Field(default=None, ge=0, lt=1)
    positioning_enabled: bool | None = None
    holidays_enabled: bool | None = None
    holidays_stretch_leave: int | None = Field(default=None, ge=0, le=10)
    airport_costs: dict[str, float] | None = None
    bags: Literal["none", "cabin", "hold"] | None = None
    bag_fees: dict[str, dict[str, float]] | None = Field(default=None, max_length=40)
    leave_count_travel_days: bool | None = None
    positioning_hubs: list[str] | None = Field(default=None, max_length=5)
    positioning_months: int | None = Field(default=None, ge=1, le=12)
    lookback_days: int | None = Field(default=None, ge=7, le=365)
    google_enabled: bool | None = None
    google_monthly_budget: int | None = Field(default=None, ge=0, le=100000)
    google_check_hours: float | None = Field(default=None, ge=1, le=24 * 31)
    google_insights: bool | None = None
    feeds_enabled: bool | None = None
    feed_urls: list[str] | None = Field(default=None, max_length=12)
    feeds_interval_minutes: int | None = Field(default=None, ge=15, le=24 * 60)
    feeds_include_uk: bool | None = None
    ryanair_enabled: bool | None = None
    ryanair_airports: list[str] | None = Field(default=None, max_length=6)
    mail_enabled: bool | None = None
    mail_senders: list[str] | None = Field(default=None, max_length=20)
    mail_lookback_days: int | None = Field(default=None, ge=1, le=60)
    notify_enabled: bool | None = None
    notify_toast: bool | None = None
    notify_email: bool | None = None
    notify_email_to: str | None = Field(default=None, max_length=200)
    quiet_enabled: bool | None = None
    quiet_start: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    quiet_end: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    notify_watch: bool | None = None
    notify_discover_great: bool | None = None
    notify_spotted: Literal["trips", "london", "off"] | None = None

    @field_validator("notify_email_to")
    @classmethod
    def _email_to(cls, v: str | None) -> str | None:
        if v and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v.strip()):
            raise ValueError(f"'{v}' is not an email address")
        return v.strip() if v else v

    @field_validator("mail_senders")
    @classmethod
    def _senders(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        out = []
        for x in (s.strip() for s in v):
            if x and x not in out:
                if not re.fullmatch(r"[\w.@+-]{3,100}", x):
                    raise ValueError(f"'{x}' is not an email address or domain")
                out.append(x)
        return out

    @field_validator("feed_urls")
    @classmethod
    def _urls(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        out: list[str] = []
        for u in (x.strip() for x in v):
            if not u:
                continue
            if not re.match(r"^https?://[^\s/]+\.[^\s]+$", u):
                raise ValueError(f"'{u}' is not an http(s) feed URL")
            if u not in out:
                out.append(u)
        return out


class ScanIn(BaseModel):
    scope: str = "all"   # all | discover | watches | watch:<id>

    @field_validator("scope")
    @classmethod
    def _scope(cls, v: str) -> str:
        if v in ("all", "discover", "watches", "positioning", "holidays") or (v.startswith("watch:") and v[6:].isdigit()):
            return v
        raise ValueError("scope must be all, discover, watches, positioning, holidays or watch:<id>")


def _decorate(o: dict[str, Any], cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or {}
    d = places.describe(o["destination"])
    o["destination_name"], o["country"], o["region"] = d["name"], d["country"], d["region"]
    o["subregion"] = d["subregion"]
    o["destination_airport_name"] = places.describe(o["destination_airport"])["name"]
    o["origin_airport_name"] = places.describe(o["origin_airport"])["name"]
    km = places.distance_km(o["destination"], o["origin"])
    o["distance_km"] = km
    # Pence per km flown (both ways for a return): a fair way to compare a cheap hop with a long trip.
    o["pence_per_km"] = round(o["price"] * 100 / (km * (2 if o["return_date"] else 1)), 2) if km else None
    fp = o.get("first_price")
    o["drop"] = round(1 - o["price"] / fp, 3) if fp and o["price"] < fp else None
    o.update(costs.extras(o, cfg))
    o["airline_code"] = costs.airline_code(o.get("airline"))
    o["history_needed"] = int(cfg.get("min_history_days") or 7)
    if o["return_date"]:
        dep, ret = date.fromisoformat(o["depart_date"]), date.fromisoformat(o["return_date"])
        o["days_away"] = (ret - dep).days + 1
        o["leave_days"] = holidays.leave_days(dep, ret, bool(cfg.get("leave_count_travel_days", True)))
    else:
        o["days_away"] = o["leave_days"] = None
    return o


def create_app(store: Store, provider: FareProvider, *, live: LivePricer | None = None,
               google: SerpApiGoogleFlights | None = None, token: str, origins: list[str] | None = None,
               docs: bool = False,
               static_dir: Path | None = None, auto_scan: bool = True,
               feeds: FeedPoller | None = None, notifier: Notifier | None = None,
               extras: list[Any] | None = None) -> Any:
    """The API wrapped in the hub contract: token (header only) + loopback Host, security headers,
    and CORS/framing only for `origins` (the hub, or the Vite dev server)."""
    scanner = Scanner(store, provider, google=google, extras=extras)
    if provider.name != "demo":  # a key is set: drop demo fares left from before, never mix them in
        store.purge_demo()

    def dec(o: dict[str, Any]) -> dict[str, Any]:
        return _decorate(o, store.get_settings())
    collect = notifier.collect if notifier else None
    feed_jobs = FeedJobs(feeds, auto=auto_scan, on_done=collect) if feeds else None

    def feed_origins() -> tuple[str, ...]:
        return Store._origins(bool(store.get_settings()["feeds_include_uk"]))

    def feeds_status() -> dict[str, Any] | None:
        if not feeds:
            return None
        cfg = store.get_settings()
        return {"enabled": cfg["feeds_enabled"], "unread": store.feed_unread(feed_origins()),
                "last_poll": store.get_kv(FeedPoller.KV_LAST), "next_poll": feeds.next_poll(cfg),
                "sources": feeds.sources(cfg)}
    account_cache: dict[str, Any] = {}

    def google_status() -> dict[str, Any] | None:
        if not google:
            return None
        checker = GoogleChecker(store, google)
        out = checker.budget()
        out["next_scan"] = checker.estimate(store.watches())
        # SerpApi's own count (free to ask); refreshed at most every 10 minutes.
        now = time.monotonic()
        if now - account_cache.get('at', -1e9) > 600:
            try:
                acct = google.account()
                account_cache.update(at=now, left=acct.get('total_searches_left', acct.get('plan_searches_left')),
                                     per_month=acct.get('searches_per_month'))
            except ProviderError:
                account_cache.update(at=now, left=None, per_month=None)
        out['account_left'], out['account_per_month'] = account_cache.get('left'), account_cache.get('per_month')
        return out
    jobs = ScanJobs(scanner, auto=auto_scan, on_done=collect, on_tick=notifier.flush if notifier else None)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        jobs.shutdown()
        if feed_jobs:
            feed_jobs.shutdown()

    app = FastAPI(title="Dealer API", version=version("dealer"), lifespan=lifespan,
                  docs_url="/docs" if docs else None, redoc_url=None, openapi_url="/openapi.json" if docs else None)
    app.state.jobs = jobs
    app.state.store = store

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "app": APP_ID, "version": app.version}

    @app.get("/api/status")
    def status() -> dict[str, Any]:
        """Which sources are active; reports whether keys are set, never their values."""
        return {
            "provider": provider.name, "demo": provider.name == "demo", "cached_prices": provider.cached,
            "keys": {"travelpayouts": bool(settings.travelpayouts_token()), "duffel": bool(settings.duffel_token()),
                     "serpapi": bool(settings.serpapi_key()), "imap": settings.imap_config() is not None},
            "google": google_status(), "feeds": feeds_status(),
            "alerts": {"unread": store.notifications_unread(), "toast_error": notifier.last_error,
                       "email_ready": notifier.mailer is not None, "email_error": notifier.last_email_error,
                       "quiet_now": in_quiet_hours(store.get_settings(), notifier.now()),
                       "held": len(store.undelivered_notifications())}
            if notifier else None,
            "live_check": live is not None, "live_source": live.name if live else None, "scan": jobs.snapshot(), "next_scan": jobs.next_auto_scan(),
            "history_since": store.history_since(),
            "min_history_days": int(store.get_settings()["min_history_days"]),
            "last_scan": store.last_finished_scan("all"), "recent_scans": store.scans(5), "counts": store.counts(),
        }

    # --- deals & offers -------------------------------------------------------------------

    def with_alts(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Adds `alts`: what other sources (Ryanair live, Google, cached) say for the same trip."""
        alts = store.alternatives(r["id"] for r in rows)
        for r in rows:
            r["alts"] = alts.get(r["id"], [])
        return rows

    def trip_filter(r: dict[str, Any], *, direct: bool, source: str | None, origin_airport: str | None,
                    min_nights: int | None, max_nights: int | None) -> bool:
        if direct and (r["transfers"] or r["return_transfers"]):
            return False
        if source and r["source"] != source:
            return False
        if origin_airport and r["origin_airport"] != origin_airport:
            return False
        n = r["nights"]
        if n is not None and ((min_nights is not None and n < min_nights) or (max_nights is not None and n > max_nights)):
            return False
        return True

    @app.get("/api/deals")
    def deals(kind: Literal["all", "discover", "watch"] = "all", watch_id: int | None = None,
              region: str | None = None, month: str | None = None, max_price: float | None = None,
              sort: Literal["score", "price", "date", "recent"] = "score", limit: int = 300,
              show: Literal["all", "top", "rated", "budget"] = "all", unread: bool = False, direct: bool = False,
              source: str | None = None, origin_airport: str | None = None,
              min_nights: int | None = None, max_nights: int | None = None) -> dict[str, Any]:
        """show: top = great deals or under your budget, rated = good or great, budget = under budget."""
        rows = store.offers(scope="discover" if kind == "discover" else None, watch_id=watch_id,
                            no_positioning=True,
                            watches_only=kind == "watch", interesting=True, month=month, max_price=max_price,
                            order=sort, limit=1000)
        keep = {"all": lambda r: True, "top": lambda r: r["grade"] == "great" or bool(r["under_budget"]),
                "rated": lambda r: r["grade"] in ("good", "great"), "budget": lambda r: bool(r["under_budget"])}[show]
        rows = [r for r in rows if keep(r) and (not unread or r["status"] == "new")
                and trip_filter(r, direct=direct, source=source, origin_airport=origin_airport,
                                min_nights=min_nights, max_nights=max_nights)]
        rows = [dec(r) for r in rows]
        if region:
            rows = [r for r in rows if places.in_region(r, region)]
        return {"deals": with_alts(rows[:min(limit, 1000)])}

    @app.get("/api/explore")
    def explore(month: str | None = None, max_price: float | None = None, region: str | None = None,
                min_nights: int | None = None, max_nights: int | None = None,
                sort: Literal["price", "value", "saving", "distance"] = "price", direct: bool = False,
                source: str | None = None, origin_airport: str | None = None,
                rated: bool = False) -> dict[str, Any]:
        """The cheapest current fare to each destination from the discovery sweep."""
        cfg = store.get_settings()
        rows = [_decorate(r, cfg) for r in store.cheapest_per_destination(
            "discover", month, max_price, min_nights, max_nights, extra=costs.extra_cost(cfg),
            direct_only=direct, source=source, origin_airport=origin_airport)]
        if region:
            rows = [r for r in rows if places.in_region(r, region)]
        if rated:
            rows = [r for r in rows if r["grade"]]
        if sort == "value":  # cheapest per km first; places with no known distance last
            rows.sort(key=lambda r: (r["pence_per_km"] is None, r["pence_per_km"] or 0, r["price"]))
        elif sort == "saving":
            rows.sort(key=lambda r: (-(r["discount"] or -1), r["price"]))
        elif sort == "distance":
            rows.sort(key=lambda r: (r["distance_km"] is None, r["distance_km"] or 0, r["price"]))
        return {"destinations": with_alts(rows)}

    @app.get("/api/positioning")
    def positioning(month: str | None = None, region: str | None = None) -> dict[str, Any]:
        """Long-haul trips that are cheaper by starting from a nearby hub (two separate tickets)."""
        from ..positioning import combos

        out = combos(store, store.get_settings()["positioning_hubs"], month=month)
        for c in out:
            dec(c["long"])
            dec(c["position"])
            if c["london"]:
                dec(c["london"])
        if region:
            out = [c for c in out if places.in_region(c["long"], region)]
        return {"combos": out, "hubs": store.get_settings()["positioning_hubs"]}

    @app.get("/api/holidays")
    def bank_holidays(region: str | None = None, per_break: int = 24) -> dict[str, Any]:
        """Each bank-holiday break in the discovery window, with the cheapest trip to each place."""
        cfg = store.get_settings()
        today = date.today()
        until = add_months(today, max(1, int(cfg["discover_months"]))) - timedelta(days=1)
        rows = [_decorate(r, cfg) for r in store.offers(scope="holiday", order="price", limit=5000)]
        rows.sort(key=lambda r: (r["total_price"], r["price"]))  # cheapest all in, per place
        if region:
            rows = [r for r in rows if places.in_region(r, region)]
        limit = max(1, min(per_break, 100))

        def cheapest(match: Any) -> list[dict[str, Any]]:
            best: dict[str, dict[str, Any]] = {}
            for r in rows:  # cheapest first, so the first per place wins
                if match(date.fromisoformat(r["depart_date"]), date.fromisoformat(r["return_date"])):
                    best.setdefault(r["destination"], r)
            return list(best.values())[:limit]

        leave = int(cfg["holidays_stretch_leave"] or 0)
        out = []
        for b in holidays.breaks(today, until):
            stretch = [{"side": side, "start": d.isoformat(), "end": r.isoformat(), "days": (r - d).days + 1,
                        "leave": leave, "trips": cheapest(lambda dd, rr, d=d, r=r: (dd, rr) == (d, r))}
                       for side, d, r in b.stretched(leave)]
            out.append({"name": b.name, "start": b.start.isoformat(), "end": b.end.isoformat(), "days": b.days,
                        "trips": cheapest(b.covers), "stretch": stretch})
        return {"breaks": out, "enabled": cfg["holidays_enabled"],
                "count_travel_days": cfg["leave_count_travel_days"]}

    @app.get("/api/offers")
    def offers(route: str | None = None, scope: str | None = None, watch_id: int | None = None,
               month: str | None = None, sort: Literal["score", "price", "date", "recent"] = "date",
               limit: int = 500) -> dict[str, Any]:
        """All current fares for a route/scope (e.g. other dates on the same route)."""
        rows = store.offers(scope=scope, watch_id=watch_id, route=route, month=month, order=sort, include_dismissed=True,
                            limit=min(limit, 2000))
        return {"offers": with_alts([dec(r) for r in rows])}

    @app.get("/api/offers/{oid}")
    def offer(oid: int) -> dict[str, Any]:
        o = store.offer(oid)
        if not o:
            raise HTTPException(404, "no such offer")
        return {"offer": with_alts([dec(o)])[0]}

    @app.post("/api/offers/{oid}/status")
    def set_status(oid: int, body: dict[str, str]) -> dict[str, Any]:
        st = body.get("status")
        if st not in ("new", "seen", "dismissed"):
            raise HTTPException(422, "status must be new, seen or dismissed")
        if not store.set_status(oid, st):
            raise HTTPException(404, "no such offer")
        return {"ok": True}

    @app.post("/api/deals/mark-seen")
    def mark_seen(body: dict[str, str] | None = None) -> dict[str, Any]:
        kind = (body or {}).get("kind", "all")
        return {"updated": store.mark_all_seen(kind)}

    @app.post("/api/offers/{oid}/live")
    def live_check(oid: int) -> dict[str, Any]:
        if live is None:
            raise HTTPException(409, "Live checks need DUFFEL_TOKEN in .env")
        try:
            return {"offer": with_alts([dec(scanner.check_live(live, oid))])[0]}
        except KeyError:
            raise HTTPException(404, "no such offer") from None
        except ProviderError as e:
            raise HTTPException(502, str(e)) from e

    @app.get("/api/history")
    def history(route: str, days: int = 90) -> dict[str, Any]:
        since = date.today() - timedelta(days=min(days, 400))
        return {"route": route, "daily": store.history_daily(route, since)}

    # --- spotted: deal-site feeds ---------------------------------------------------------

    @app.get("/api/spotted")
    def spotted(show: Literal["default", "london", "all"] = "default", limit: int = 200) -> dict[str, Any]:
        """Posts from deal sites, newest first, with your matching trips and our own cheapest fare."""
        origins = {"london": ("london",), "all": Store._origins(True, everything=True)}.get(show) or feed_origins()
        rows = store.feed_items(origins=origins, limit=min(limit, 500))
        ours = store.cheapest_to(r["destination"] for r in rows if r["destination"])
        watch_dests: dict[str, list[dict[str, Any]]] = {}
        for w in store.watches():
            if w["enabled"] and date.fromisoformat(w["depart_to"]) >= date.today():
                for d in w["destinations"]:
                    watch_dests.setdefault(places.city_of(d), []).append({"id": w["id"], "name": w["name"]})
        for r in rows:
            code = r["destination"]
            d = places.describe(code) if code else None
            r["destination_name"] = d["name"] if d else None
            r["country"] = d["country"] if d else None
            r["region"] = d["region"] if d else None
            r["subregion"] = d["subregion"] if d else None
            r["ours"] = ours.get(code) if code else None
            r["watches"] = watch_dests.get(code, []) if code else []
        return {"items": rows}

    @app.post("/api/spotted/{fid}/status")
    def spotted_status(fid: int, body: dict[str, str]) -> dict[str, Any]:
        st = body.get("status")
        if st not in ("new", "seen", "dismissed"):
            raise HTTPException(422, "status must be new, seen or dismissed")
        if not store.set_feed_status(fid, st):
            raise HTTPException(404, "no such post")
        return {"ok": True}

    @app.post("/api/spotted/mark-seen")
    def spotted_mark_seen() -> dict[str, Any]:
        return {"updated": store.mark_feed_seen()}

    @app.post("/api/feeds/refresh")
    def feeds_refresh() -> dict[str, Any]:
        if not feed_jobs:
            raise HTTPException(409, "Deal feeds are not available")
        run = feed_jobs.poll(force=True)
        assert run is not None
        return {"fetched": run.fetched, "new": run.new, "errors": run.errors, "skipped": run.skipped,
                "feeds": feeds_status()}

    # --- alerts (also the hub's feed of notifications) -----------------------------------

    @app.get("/api/notifications")
    def notifications(after: int = 0, unread: bool = False, limit: int = 50) -> dict[str, Any]:
        """Newest first. A hub can poll with ?after=<last id seen> and show its own notifications."""
        return {"notifications": store.notifications(after=after, unread_only=unread, limit=min(limit, 200)),
                "unread": store.notifications_unread()}

    @app.post("/api/notifications/read")
    def notifications_read(body: dict[str, int] | None = None) -> dict[str, Any]:
        return {"updated": store.mark_notifications_read((body or {}).get("up_to"))}

    @app.post("/api/notifications/test")
    def notifications_test(body: dict[str, str] | None = None) -> dict[str, Any]:
        if not notifier:
            raise HTTPException(409, "Alerts are not available")
        if (body or {}).get("channel") == "email":
            sample = [{"kind": "watch", "title": "Lisbon £59 (example)", "link": None,
                       "body": "Sat 10 Apr → Wed 14 Apr · under your budget · this is a test email"}]
            ok = notifier.email_safely(sample, store.get_settings())
            return {"ok": ok, "error": notifier.last_email_error, "to": notifier.email_to(store.get_settings())}
        ok = notifier.send_safely("Dealer: test alert", "Deal alerts will look like this.", None)
        return {"ok": ok, "error": notifier.last_error}

    # --- watches --------------------------------------------------------------------------

    @app.get("/api/watches")
    def watches() -> dict[str, Any]:
        summ = store.watch_summaries()
        out = []
        for w in store.watches():
            s = summ.get(w["id"]) or {}
            w["best_price"], w["offers"] = s.get("best"), int(s.get("offers") or 0)
            w["deals"], w["unread"] = int(s.get("deals") or 0), int(s.get("unread") or 0)
            w["destination_names"] = [places.describe(c)["name"] for c in w["destinations"]]
            w["expired"] = date.fromisoformat(w["depart_to"]) <= date.today()
            out.append(w)
        return {"watches": out}

    @app.post("/api/watches", status_code=201)
    def create_watch(body: WatchIn) -> dict[str, Any]:
        return {"watch": store.create_watch(body.model_dump(mode="json"))}

    @app.put("/api/watches/{wid}")
    def update_watch(wid: int, body: WatchIn) -> dict[str, Any]:
        if not store.watch(wid):
            raise HTTPException(404, "no such watch")
        return {"watch": store.update_watch(wid, body.model_dump(mode="json"))}

    @app.delete("/api/watches/{wid}")
    def delete_watch(wid: int) -> dict[str, Any]:
        if not store.delete_watch(wid):
            raise HTTPException(404, "no such watch")
        return {"ok": True}

    # --- scans & settings -----------------------------------------------------------------

    @app.post("/api/scan", status_code=202)
    def scan(body: ScanIn | None = None) -> dict[str, Any]:
        try:
            return {"scan": jobs.start((body or ScanIn()).scope)}
        except RuntimeError as e:
            raise HTTPException(409, str(e)) from e

    @app.get("/api/scan")
    def scan_state() -> dict[str, Any]:
        return {"scan": jobs.snapshot()}

    @app.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        return {"settings": store.get_settings(), "defaults": SETTINGS_DEFAULTS}

    @app.put("/api/settings")
    def put_settings(body: SettingsIn) -> dict[str, Any]:
        nullable = {"discover_max_price", "discover_min_nights", "discover_max_nights"}
        changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None or k in nullable}
        if "airport_costs" in changes:
            costs = changes["airport_costs"] or {}
            bad = [k for k in costs if k.upper() not in places.LONDON_AIRPORTS]
            if bad or any(not (0 <= v <= 500) for v in costs.values()):
                raise HTTPException(422, "airport_costs: London airport codes (LHR, LGW, STN, LTN, LCY, SEN), £0-500")
            changes["airport_costs"] = {k.upper(): round(v, 2) for k, v in costs.items() if v}
        if "bag_fees" in changes:
            fees: dict[str, dict[str, float]] = {}
            for code, f in (changes["bag_fees"] or {}).items():
                code = code.strip().upper()
                if not re.fullmatch(r"[A-Z0-9]{2}", code) or set(f) - {"cabin", "hold"} \
                        or any(not (0 <= v <= 300) for v in f.values()):
                    raise HTTPException(422, "bag_fees: 2-letter airline codes, cabin/hold fees £0-300")
                fees[code] = {k: round(v, 2) for k, v in f.items()}
            changes["bag_fees"] = fees
        if "positioning_hubs" in changes:
            try:
                changes["positioning_hubs"] = [h for h in iata_list(changes["positioning_hubs"] or [])
                                               if places.city_of(h) != "LON"]
            except ValueError as e:
                raise HTTPException(422, str(e)) from e
        if "ryanair_airports" in changes:
            try:
                changes["ryanair_airports"] = iata_list(changes["ryanair_airports"] or [])
            except ValueError as e:
                raise HTTPException(422, str(e)) from e
        if "origins" in changes:
            try:
                changes["origins"] = iata_list(changes["origins"] or ["LON"])
            except ValueError as e:
                raise HTTPException(422, str(e)) from e
        merged = {**store.get_settings(), **changes}
        if merged["great_discount"] < merged["good_discount"]:
            raise HTTPException(422, "great_discount must be at least good_discount")
        return {"settings": store.put_settings(changes)}

    @app.get("/api/places")
    def find_places(q: str = "") -> dict[str, Any]:
        return {"places": places.search(q), "regions": places.REGIONS, "subregions": places.SUBREGIONS, "london": places.LONDON_AIRPORTS}

    # --- the built UI (standalone mode) ---------------------------------------------------

    # The page shell and assets hold no data and must load before the UI can send the token.
    if static_dir and (static_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="ui")
    guarded = HubGuard(app, token, open_paths={"/", "/index.html", "/favicon.svg"}, open_prefixes=("/assets/",))
    origins = list(origins or [])
    secured = SecurityHeaders(guarded, origins=origins)
    if not origins:
        return secured  # same origin only (the desktop window loads the UI from this server)
    # The hub (or Vite dev server) is another loopback origin. CORS sits outside the guard so
    # preflights, which never carry the token, are answered.
    return CORSMiddleware(secured, allow_origins=origins, allow_methods=["GET", "POST", "PUT", "DELETE"],
                          allow_headers=["X-Hub-Token", "Content-Type"])
