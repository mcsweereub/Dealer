"""Google Flights checks for your trips, kept inside SerpApi's monthly allowance.

Per trip and destination, one check costs:
- 1 calendar search per 2-month slice of the departure window (a price for every date pair), and
- 1 flights search on the cheapest pair, for Google's typical price range (if google_insights).

Automatic checks run at most every `google_check_hours` per trip and spread the monthly budget
evenly over the days left in the month. "Check now" on a trip skips the timer and the daily
spread, but still stops when SerpApi says the account has no searches left.
"""

from __future__ import annotations

import calendar
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from .places import LONDON, LONDON_AIRPORTS, city_of
from .providers.base import Fare, ProviderError, google_flights_url
from .providers.serpapi import SerpApiGoogleFlights
from .store import Store

PROVIDER = "serpapi"
SLICE_DAYS = 61


def google_grade(price: float, level: str | None, typical_low: float | None) -> str | None:
    """Google's own verdict: under its typical range = good, 15%+ under = great."""
    if typical_low:
        if price <= typical_low * 0.85:
            return "great"
        if price < typical_low:
            return "good"
    return "good" if level == "low" else None


def slices(start: date, end: date) -> list[tuple[date, date]]:
    out = []
    while start <= end:
        stop = min(end, start + timedelta(days=SLICE_DAYS - 1))
        out.append((start, stop))
        start = stop + timedelta(days=1)
    return out


def calendar_nights(w: dict[str, Any]) -> int | None:
    if w["trip"] == "oneway":
        return None
    lo, hi = w.get("min_nights"), w.get("max_nights")
    if lo is not None and hi is not None:
        return (lo + hi) // 2
    return lo if lo is not None else hi if hi is not None else 7


@dataclass
class GoogleRun:
    fares: dict[int, list[Fare]] = field(default_factory=dict)   # watch id -> fares
    checked: list[int] = field(default_factory=list)
    failed: list[int] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    searches: int = 0


class GoogleChecker:
    def __init__(self, store: Store, google: SerpApiGoogleFlights, today: Callable[[], date] = date.today):
        self.store = store
        self.google = google
        self.today = today

    # --- budget ---------------------------------------------------------------------------

    def budget(self, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = cfg or self.store.get_settings()
        today = self.today()
        used = self.store.usage(PROVIDER, today)
        budget = int(cfg["google_monthly_budget"])
        days_left = calendar.monthrange(today.year, today.month)[1] - today.day + 1
        daily = math.ceil(max(0, budget - (used["month"] - used["today"])) / days_left)
        return {"budget": budget, "used_month": used["month"], "used_today": used["today"],
                "allowance_today": max(0, min(budget - used["month"], daily - used["today"]))}

    def cost(self, w: dict[str, Any], cfg: dict[str, Any]) -> int:
        start = max(date.fromisoformat(w["depart_from"]), self.today() + timedelta(days=1))
        end = date.fromisoformat(w["depart_to"])
        if end < start or not w["destinations"]:
            return 0
        per_dest = len(slices(start, end)) + (1 if cfg["google_insights"] else 0)
        return per_dest * len(w["destinations"])

    def last_checked(self, wid: int) -> datetime | None:
        v = self.store.get_kv(f"google_last:{wid}")
        return datetime.fromisoformat(v) if v else None

    def due(self, w: dict[str, Any], cfg: dict[str, Any]) -> bool:
        last = self.last_checked(w["id"])
        return last is None or datetime.now() - last >= timedelta(hours=float(cfg["google_check_hours"]))

    def estimate(self, watches: list[dict[str, Any]], cfg: dict[str, Any] | None = None) -> dict[str, int]:
        """Searches a scan run now would spend, using the same rules as run() (trips that are due,
        inside today's allowance), without asking SerpApi anything."""
        cfg = cfg or self.store.get_settings()
        if not cfg["google_enabled"]:
            return {"searches": 0, "trips": 0, "waiting": 0}
        allowance = self.budget(cfg)["allowance_today"]
        searches = trips = waiting = 0
        due = [w for w in watches if w["enabled"] and w["destinations"] and self.cost(w, cfg) and self.due(w, cfg)]
        for w in sorted(due, key=lambda w: self.last_checked(w["id"]) or datetime.min):
            c = self.cost(w, cfg)
            if c > allowance - searches:
                waiting += 1  # over today's share of the budget: waits for a later day
                continue
            searches += c
            trips += 1
        return {"searches": searches, "trips": trips, "waiting": waiting}

    # --- checks ---------------------------------------------------------------------------

    def run(self, watches: list[dict[str, Any]], cfg: dict[str, Any], *, forced: bool = False,
            say: Callable[[str], None] = lambda m: None) -> GoogleRun:
        res = GoogleRun()
        if not cfg["google_enabled"]:
            return res
        candidates = []
        for w in watches:
            if not w["destinations"]:
                res.skipped.append(f"{w['name']}: Google needs at least one destination")
            elif self.cost(w, cfg) and (forced or self.due(w, cfg)):
                candidates.append(w)
        if not candidates:
            return res
        try:
            acct = self.google.account()
            left = acct.get("total_searches_left", acct.get("plan_searches_left"))
        except ProviderError:
            left = None  # can't tell; rely on our own count
        allowance = self.budget(cfg)["allowance_today"]
        if forced:
            allowance = left if left is not None else 10**6
        elif left is not None:
            allowance = min(allowance, left)
        candidates.sort(key=lambda w: self.last_checked(w["id"]) or datetime.min)
        for w in candidates:
            c = self.cost(w, cfg)
            if c > allowance:
                res.skipped.append(f"{w['name']}: needs {c} Google searches, {allowance} left in today's budget")
                continue
            say(f"Google Flights: {w['name']}")
            before = self.google.calls
            try:
                res.fares[w["id"]] = self.check_watch(w, cfg, notes=res.skipped)
                res.checked.append(w["id"])
                self.store.put_kv(f"google_last:{w['id']}", datetime.now().isoformat(timespec="seconds"))
            except ProviderError as e:
                res.errors.append(f"{w['name']}: {e}")
                res.failed.append(w["id"])
            used = self.google.calls - before
            self.store.add_usage(PROVIDER, used, self.today())
            res.searches += used
            allowance -= used
        return res

    def check_watch(self, w: dict[str, Any], cfg: dict[str, Any], notes: list[str] | None = None) -> list[Fare]:
        today = self.today()
        start = max(date.fromisoformat(w["depart_from"]), today + timedelta(days=1))
        end = date.fromisoformat(w["depart_to"])
        return_by = date.fromisoformat(w["return_by"]) if w.get("return_by") else None
        airports = [o for o in w["origins"] if o in LONDON_AIRPORTS]
        origin = ",".join(airports) if airports else LONDON
        label = "/".join(airports) if airports else LONDON
        nights = calendar_nights(w)
        direct = bool(w["direct_only"])
        cap = w.get("max_price")
        out: list[Fare] = []
        for dest in w["destinations"]:
            found: list[Fare] = []
            for a, b in slices(start, end):
                for p in self.google.calendar(origin, dest, a, b, nights=nights, direct=direct):
                    if not (start <= p.outbound <= end) or (return_by and p.ret and p.ret > return_by):
                        continue
                    found.append(Fare(
                        origin=LONDON, destination=city_of(dest), origin_airport=label, destination_airport=dest,
                        depart_date=p.outbound, return_date=p.ret, price=p.price, currency="GBP",
                        link=google_flights_url(label, dest, p.outbound, p.ret), source="google"))
            if not found and notes is not None:  # say so, rather than a silent "0 fares"
                notes.append(f"{w['name']}: Google returned no prices for {label} to {dest} "
                             f"({start:%d %b} to {end:%d %b})")
            if found and cfg["google_insights"]:
                best = min(found, key=lambda f: f.price)
                ins = self.google.insights(origin, dest, best.depart_date, best.return_date, direct=direct)
                if ins.price is not None:
                    best.price = ins.price
                best.airline, best.transfers, best.link = ins.airline, ins.transfers, ins.url
                best.extra.update(google_level=ins.level, google_low=ins.typical_low, google_high=ins.typical_high)
            out.extend(found)
        # Keep the list readable: the cheapest 60 per trip (plus anything under budget).
        out.sort(key=lambda f: f.price)
        return [f for i, f in enumerate(out) if i < 60 or (cap is not None and f.price <= cap)]
