"""Scans: turn settings + watches into provider queries, then record, score and store the fares.

- discover: LON -> anywhere, each month for the next N months; ranks every destination.
- watches:  your own trips: destinations (or anywhere), a date window, nights, a budget.

Every fare seen also feeds the route's price history, so watches and discovery sharpen each
other's sense of what "typical" is.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Any

from .google_checks import PROVIDER as GOOGLE_PROVIDER
from .google_checks import GoogleChecker, google_grade
from .holidays import breaks as holiday_breaks
from .places import LONDON_AIRPORTS, city_of, region_of
from .providers.base import Fare, FareProvider, FareQuery, LivePricer, ProviderError
from .providers.serpapi import SerpApiGoogleFlights
from .scoring import score_price
from .store import Store, route_key

GRADE_RANK = {None: 0, "good": 1, "great": 2}

Progress = Callable[[str], None]


def months_between(start: date, end: date) -> list[str]:
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, 1)


@dataclass
class Planned:
    scope: str
    watch_id: int | None
    queries: list[FareQuery]
    accept: Callable[[Fare], bool]
    under_budget: Callable[[Fare], bool] = lambda f: False


def plan_discover(cfg: dict[str, Any], today: date) -> Planned:
    oneway = cfg["discover_trip"] == "oneway"
    months = months_between(today, add_months(today, max(1, int(cfg["discover_months"])) - 1))
    lo, hi, cap = cfg["discover_min_nights"], cfg["discover_max_nights"], cfg["discover_max_price"]
    queries = [FareQuery(origin=o, depart=m, one_way=oneway, direct=bool(cfg["discover_direct_only"]),
                         min_nights=lo, max_nights=hi)
               for o in cfg["origins"] or ["LON"] for m in months]

    def accept(f: Fare) -> bool:
        if f.depart_date <= today or f.one_way != oneway:
            return False
        if not oneway and ((lo is not None and f.nights < lo) or (hi is not None and f.nights > hi)):
            return False
        return cap is None or f.price <= cap

    return Planned("discover", None, queries, accept)


def plan_positioning(cfg: dict[str, Any], today: date) -> list[Planned]:
    """Per hub (e.g. DUB): long-haul returns from the hub, plus London <-> hub returns to get there.
    Both legs live in scope position:<hub>; the API pairs them up (see positioning.py)."""
    if not cfg["positioning_enabled"] or cfg["discover_trip"] == "oneway":
        return []
    months = months_between(today, add_months(today, max(1, min(int(cfg["positioning_months"]),
                                                                 int(cfg["discover_months"]))) - 1))
    lo, hi = cfg["discover_min_nights"], cfg["discover_max_nights"]
    plans = []
    for hub in cfg["positioning_hubs"]:
        hub_city = city_of(hub)
        queries = [FareQuery(origin=hub, depart=m, min_nights=lo, max_nights=hi) for m in months]
        queries += [FareQuery(origin="LON", destination=hub, depart=m, min_nights=1,
                              max_nights=(hi or 14) + 4) for m in months]

        def accept(f: Fare, hub_city: str = hub_city) -> bool:
            if f.depart_date <= today or f.return_date is None:
                return False
            if f.origin == "LON":  # the London <-> hub ticket
                return f.destination == hub_city
            if f.origin != hub_city or region_of(f.destination) in ("Europe", "Other"):
                return False
            return not ((lo is not None and f.nights < lo) or (hi is not None and f.nights > hi))

        plans.append(Planned(f"position:{hub_city}", None, queries, accept))
    return plans


def plan_holidays(cfg: dict[str, Any], today: date) -> Planned | None:
    """Exact-date returns around each bank-holiday break: leave the day before or the first day off,
    come back on the last day or the day after (4 searches per break and origin)."""
    if not cfg["holidays_enabled"] or cfg["discover_trip"] == "oneway":
        return None
    until = add_months(today, max(1, int(cfg["discover_months"]))) - timedelta(days=1)
    bs = holiday_breaks(today, until)
    stretch = {(d, r) for b in bs for _, d, r in b.stretched(int(cfg["holidays_stretch_leave"] or 0))}
    pairs = list(dict.fromkeys([p for b in bs for p in b.trip_dates()] + sorted(stretch)))
    queries = [FareQuery(origin=o, depart=d.isoformat(), return_at=r.isoformat(),
                         direct=bool(cfg["discover_direct_only"]), min_nights=(r - d).days, max_nights=(r - d).days)
               for o in cfg["origins"] or ["LON"] for d, r in pairs if d > today]
    cap = cfg["discover_max_price"]

    def accept(f: Fare) -> bool:
        if f.return_date is None or f.depart_date <= today or (cap is not None and f.price > cap):
            return False
        return (f.depart_date, f.return_date) in stretch or any(b.covers(f.depart_date, f.return_date) for b in bs)

    return Planned("holiday", None, queries, accept) if queries else None


def plan_watch(w: dict[str, Any], today: date) -> Planned | None:
    start = max(date.fromisoformat(w["depart_from"]), today + timedelta(days=1))
    end = date.fromisoformat(w["depart_to"])
    if end < start:
        return None  # the window has passed
    oneway = w["trip"] == "oneway"
    origins = w["origins"] or ["LON"]
    dests = w["destinations"] or [None]
    queries = [FareQuery(origin=o, destination=d, depart=m, one_way=oneway, direct=bool(w["direct_only"]),
                         min_nights=w.get("min_nights"), max_nights=w.get("max_nights"))
               for o in origins for d in dests for m in months_between(start, end)]
    airports = {o for o in origins if o in LONDON_AIRPORTS}
    return_by = date.fromisoformat(w["return_by"]) if w.get("return_by") else None
    lo, hi, cap = w.get("min_nights"), w.get("max_nights"), w.get("max_price")

    def accept(f: Fare) -> bool:
        if not (start <= f.depart_date <= end) or f.one_way != oneway:
            return False
        if airports and f.origin_airport not in airports:
            return False
        if not oneway:
            if (lo is not None and f.nights < lo) or (hi is not None and f.nights > hi):
                return False
            if return_by and f.return_date > return_by:
                return False
        return not (w["direct_only"] and ((f.transfers or 0) > 0 or (f.return_transfers or 0) > 0))

    return Planned(f"watch:{w['id']}", w["id"], queries, accept,
                   under_budget=lambda f: cap is not None and f.price <= cap)


@dataclass
class ScanResult:
    queries: int = 0
    fares: int = 0
    deals: int = 0
    errors: list[str] = field(default_factory=list)
    google_searches: int = 0
    notes: list[str] = field(default_factory=list)

    def summary(self) -> str:
        msg = f"{self.fares} fares, {self.deals} deals"
        if self.google_searches:
            msg += f"; {self.google_searches} Google searches"
        if self.notes:
            msg += f"; skipped: {'; '.join(self.notes)}"
        return msg


class Scanner:
    def __init__(self, store: Store, provider: FareProvider, *, today: Callable[[], date] = date.today,
                 pause: float | None = None, google: SerpApiGoogleFlights | None = None,
                 extras: list[Any] | None = None):
        self.store = store
        self.provider = provider
        # Extra live sources searched alongside the main provider (e.g. RyanairFares), each with
        # enabled(cfg) / supports(query, cfg) / search(query, cfg).
        self.extras = list(extras or [])
        self.today = today
        self.google = GoogleChecker(store, google, today) if google else None
        # Be polite to real APIs between calls; the demo/no-op providers need no pause.
        self.pause = pause if pause is not None else (0.0 if provider.name in ("demo", "none") else 0.3)

    def plans(self, scope: str) -> list[Planned]:
        cfg, today = self.store.get_settings(), self.today()
        plans: list[Planned] = []
        if scope in ("all", "discover"):
            plans.append(plan_discover(cfg, today))
        if scope in ("all", "discover", "positioning"):
            plans.extend(plan_positioning(cfg, today))
        if scope in ("all", "discover", "holidays") and (h := plan_holidays(cfg, today)):
            plans.append(h)
        if scope in ("all", "watches") or scope.startswith("watch:"):
            only = int(scope.split(":", 1)[1]) if scope.startswith("watch:") else None
            for w in self.store.watches():
                if (only is None and not w["enabled"]) or (only is not None and w["id"] != only):
                    continue
                if p := plan_watch(w, today):
                    plans.append(p)
        return plans

    def run(self, scope: str = "all", progress: Progress | None = None,
            counter: Callable[[int, int], None] | None = None, stop: threading.Event | None = None) -> ScanResult:
        say = progress or (lambda _m: None)
        cfg, today = self.store.get_settings(), self.today()
        # Microseconds: offers last seen before this instant are stale, even if scans run back to back.
        started = datetime.now().isoformat(timespec="microseconds")
        plans = self.plans(scope)
        total = sum(len(p.queries) for p in plans)
        res = ScanResult()
        done = 0
        collected: list[tuple[Planned, list[Fare], bool]] = []
        for p in plans:
            fares: list[Fare] = []
            clean = True
            for q in p.queries:
                if stop and stop.is_set():
                    res.errors.append("stopped")
                    clean = False
                    break
                say(f"{p.scope}: {q.origin} -> {q.destination or 'anywhere'}, {q.depart}")
                try:
                    fares.extend(f for f in self.provider.search(q) if p.accept(f))
                except ProviderError as e:
                    res.errors.append(str(e))
                    clean = False
                for x in self.extras:
                    if x.enabled(cfg) and x.supports(q, cfg):
                        try:
                            fares.extend(f for f in x.search(q, cfg) if p.accept(f))
                        except ProviderError as e:
                            res.errors.append(str(e))
                            clean = False  # keep its earlier fares rather than dropping them
                done += 1
                res.queries += 1
                if counter:
                    counter(done, total)
                if self.pause:
                    time.sleep(self.pause)
            collected.append((p, _cheapest_per_key(fares), clean))

        if self.google and (scope in ("all", "watches") or scope.startswith("watch:")) and not (stop and stop.is_set()):
            only = int(scope.split(":", 1)[1]) if scope.startswith("watch:") else None
            ws = [w for w in self.store.watches() if (w["id"] == only if only is not None else w["enabled"])]
            g = self.google.run(ws, cfg, forced=only is not None, say=say)
            res.google_searches, res.notes = g.searches, g.skipped
            res.errors.extend(f"Google: {e}" for e in g.errors)
            for w in ws:
                if w["id"] in g.fares:
                    cap = w.get("max_price")
                    collected.append((Planned(f"google:{w['id']}", w["id"], [], lambda f: True,
                                              under_budget=lambda f, cap=cap: cap is not None and f.price <= cap),
                                      _cheapest_per_key(g.fares[w["id"]]), True))

        say("Scoring against price history")
        self.store.record_observations((f for _, fs, _ in collected for f in fs), today)
        since = today - timedelta(days=int(cfg["lookback_days"]))
        histories: dict[str, list] = {}
        for p, fares, _ in collected:
            for f in fares:
                route = route_key(f.origin, f.destination, f.one_way)
                if route not in histories:
                    histories[route] = self.store.history(route, since)
                s = score_price(f.price, f.depart_date, histories[route], today, cfg)
                if f.extra.get("google_level") or f.extra.get("google_low"):
                    g_grade = google_grade(f.price, f.extra.get("google_level"), f.extra.get("google_low"))
                    if GRADE_RANK[g_grade] > GRADE_RANK[s.grade]:
                        s = replace(s, grade=g_grade)
                ub = p.under_budget(f)
                self.store.upsert_offer(p.scope, p.watch_id, f, s, ub, started,
                                        drop_alert=float(cfg["watch_drop_alert"] or 0) or None)
                res.fares += 1
                res.deals += bool(s.grade or ub) and not p.scope.startswith("position:") and p.scope != "holiday"
        self.store.commit()
        # Offers not seen again in a scope whose searches all succeeded have gone.
        for p, _, clean in collected:
            if clean:
                self.store.deactivate_stale(p.scope, started)
        self.store.prune(today)
        return res

    def check_live(self, pricer: LivePricer, offer_id: int) -> dict[str, Any]:
        o = self.store.offer(offer_id)
        if not o:
            raise KeyError(offer_id)
        ret = date.fromisoformat(o["return_date"]) if o["return_date"] else None
        origin = o["origin_airport"] if pricer.name == "google" else o["origin_airport"].split("/")[0]
        before = getattr(pricer, "calls", 0)
        try:
            live = pricer.cheapest(origin, o["destination_airport"], date.fromisoformat(o["depart_date"]),
                                   ret, max_connections=1 if (o["transfers"] or 0) <= 1 else 2)
        finally:
            if pricer.name == "google":
                self.store.add_usage(GOOGLE_PROVIDER, getattr(pricer, "calls", 0) - before, self.today())
        if live:
            ins = live.insights
            google = {"level": ins.level, "low": ins.typical_low, "high": ins.typical_high} if ins else None
            self.store.set_live(offer_id, live.price, live.currency, live.summary, google)
        else:
            self.store.set_live(offer_id, None, None, "No live offers for these dates")
        return self.store.offer(offer_id)  # type: ignore[return-value]


def _cheapest_per_key(fares: list[Fare]) -> list[Fare]:
    best: dict[tuple, Fare] = {}
    for f in fares:
        k = (f.origin_airport, f.destination_airport, f.depart_date, f.return_date)
        if k not in best or f.price < best[k].price:
            best[k] = f
    return list(best.values())


class ScanJobs:
    """One scan at a time in a background thread, plus an optional timer that starts
    a full scan every `scan_interval_hours` while the backend is running."""

    def __init__(self, scanner: Scanner, *, auto: bool = True, on_done: Callable[[], Any] | None = None,
                 on_tick: Callable[[], Any] | None = None):
        self.scanner = scanner
        self.on_done = on_done
        self.on_tick = on_tick  # every minute while the backend runs (e.g. send alerts held overnight)
        self.store = scanner.store
        self.lock = threading.Lock()
        self.state: dict[str, Any] = {"status": "idle"}
        self.thread: threading.Thread | None = None
        self.stop_event = threading.Event()
        self.timer: threading.Thread | None = None
        if auto:
            self.timer = threading.Thread(target=self._tick_loop, daemon=True, name="dealer-scheduler")
            self.timer.start()

    def running(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            return dict(self.state)

    def start(self, scope: str = "all") -> dict[str, Any]:
        with self.lock:
            if self.thread is not None and self.thread.is_alive():
                raise RuntimeError("A scan is already running")
            self.state = {"status": "running", "scope": scope, "done": 0, "total": 0, "message": "Starting",
                          "started_at": datetime.now().isoformat(timespec="seconds")}
            self.thread = threading.Thread(target=self._run, args=(scope,), daemon=True, name="dealer-scan")
            self.thread.start()
            return dict(self.state)

    def _set(self, **kw: Any) -> None:
        with self.lock:
            self.state.update(kw)

    def _run(self, scope: str) -> None:
        sid = self.store.start_scan(scope, self.state["started_at"])
        try:
            res = self.scanner.run(scope, progress=lambda m: self._set(message=m),
                                   counter=lambda d, t: self._set(done=d, total=t), stop=self.stop_event)
        except Exception as e:  # noqa: BLE001 - report any failure to the UI, keep the server up
            self.store.finish_scan(sid, "error", message=f"{e.__class__.__name__}: {e}")
            self._set(status="error", message=str(e), finished_at=datetime.now().isoformat(timespec="seconds"))
            return
        if res.errors and len(res.errors) >= max(res.queries, 1):
            status, msg = "error", res.errors[0]
        elif res.errors:
            status, msg = "partial", f"{len(res.errors)} of {res.queries} searches failed: {res.errors[0]}"
        else:
            status, msg = "ok", res.summary()
        self.store.finish_scan(sid, status, queries=res.queries, fares=res.fares, deals=res.deals,
                               errors=len(res.errors), message=msg)
        self._set(status=status, message=msg, fares=res.fares, deals=res.deals,
                  finished_at=datetime.now().isoformat(timespec="seconds"))
        if self.on_done:
            try:
                self.on_done()
            except Exception:  # noqa: BLE001 - alerts must never break the scan job
                pass

    def next_auto_scan(self) -> str | None:
        cfg = self.store.get_settings()
        if not cfg["auto_scan"] or self.timer is None:
            return None
        last = self.store.last_finished_scan("all")
        if not last:
            return datetime.now().isoformat(timespec="seconds")
        due = datetime.fromisoformat(last["started_at"]) + timedelta(hours=float(cfg["scan_interval_hours"]))
        return due.isoformat(timespec="seconds")

    def _tick_loop(self) -> None:
        # Give the UI a moment to load before the first scan starts competing for the network.
        if self.stop_event.wait(15):
            return
        while not self.stop_event.is_set():
            if self.on_tick:
                try:
                    self.on_tick()
                except Exception:  # noqa: BLE001 - the scheduler must keep ticking
                    pass
            due = self.next_auto_scan()
            if due and datetime.fromisoformat(due) <= datetime.now() and not self.running():
                try:
                    self.start("all")
                except RuntimeError:
                    pass
            if self.stop_event.wait(60):
                return

    def shutdown(self) -> None:
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=5)
