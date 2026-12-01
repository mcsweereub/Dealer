"""Ryanair's fare finder: live lowest fares from Stansted/Luton/Gatwick to everywhere Ryanair flies.

This is the JSON endpoint behind ryanair.com's own "fare finder" page. It is not an official,
documented API, so it is opt-in (Settings), used sparingly (one call per London airport per month
per scan, memoised for 30 minutes so discovery and trips share results), sent with an honest user
agent, and parsed tolerantly. If Ryanair changes or blocks it, the scan reports the error and
everything else keeps working. Links only open Ryanair's own search page; nothing is booked.

One-way calls return the cheapest fare per destination for the window; round-trip calls return the
~25 cheapest round trips (sorted by price; the `page`/`limit` parameters don't page them). The
prices are live (unlike Travelpayouts' cached ones). Response shape checked against the real
endpoint on 2026-11-30.
"""

from __future__ import annotations

import calendar
import time
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx

from ..places import PLACES, city_of
from .base import Fare, FareQuery, ProviderError

BASE = "https://www.ryanair.com/api/farfnd/v4"
DEFAULT_AIRPORTS = ["STN", "LTN", "LGW"]
USER_AGENT = "Dealer/0.1 (personal fare tracker; a few requests per scan)"
MEMO_SECONDS = 30 * 60


def _window(depart: str, today: date) -> tuple[date, date] | None:
    if len(depart) == 7:
        y, m = map(int, depart.split("-"))
        start, end = date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])
    else:
        start = end = date.fromisoformat(depart)
    start = max(start, today + timedelta(days=1))
    return (start, end) if start <= end else None


def _d(s: Any) -> date | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace("Z", "")).date()
    except ValueError:
        return None


def _price(leg: dict[str, Any] | None) -> tuple[float | None, str | None]:
    p = (leg or {}).get("price") or {}
    v = p.get("value", p.get("amount"))
    return (float(v) if v is not None else None), p.get("currencyCode") or p.get("currency")


def search_link(origin: str, dest: str, out: date, back: date | None) -> str:
    q = {"adults": 1, "teens": 0, "children": 0, "infants": 0, "dateOut": out.isoformat(),
         "dateIn": back.isoformat() if back else "", "isReturn": str(back is not None).lower(),
         "originIata": origin, "destinationIata": dest}
    return "https://www.ryanair.com/gb/en/trip/flights/select?" + urlencode(q)


def parse_fares(data: dict[str, Any], origin_airport: str) -> list[Fare]:
    out: list[Fare] = []
    for f in data.get("fares") or []:
        ob, ib = f.get("outbound") or {}, f.get("inbound")
        arr = (ob.get("arrivalAirport") or {}).get("iataCode")
        dep_day = _d(ob.get("departureDate"))
        if not arr or not dep_day:
            continue
        ret_day = _d((ib or {}).get("departureDate")) if ib else None
        total, cur = _price(f.get("summary"))
        if total is None:
            p1, cur = _price(ob)
            p2, _ = _price(ib) if ib else (0.0, None)
            total = None if p1 is None or (ib and p2 is None) else p1 + (p2 or 0)
        if total is None or total <= 0:
            continue
        # city.code is a name ("EDINBURGH") and macCode is Ryanair's own code (Barcelona = "BAR"), so the
        # destination comes from our airport -> city table; macCode only when it is a city code we know.
        mac = ((ob.get("arrivalAirport") or {}).get("city") or {}).get("macCode")
        dest = city_of(arr)
        if dest == arr and arr not in PLACES and mac in PLACES:
            dest = mac
        out.append(Fare(origin="LON", destination=dest,
                        origin_airport=origin_airport, destination_airport=arr, depart_date=dep_day,
                        return_date=ret_day, price=round(total, 2), currency=(cur or "GBP").upper(),
                        airline="Ryanair", flight_number=ob.get("flightNumber") or "", transfers=0,
                        return_transfers=0 if ib else None,
                        link=search_link(origin_airport, arr, dep_day, ret_day), source="ryanair"))
    return out


class RyanairFares:
    name = "ryanair"
    cached = False

    def __init__(self, client: httpx.Client | None = None, today=date.today, clock=time.monotonic):
        self.client = client or httpx.Client(timeout=25)
        self.today = today
        self.clock = clock
        self.calls = 0
        self._memo: dict[tuple, tuple[float, list[Fare]]] = {}

    @staticmethod
    def airports_for(q: FareQuery, airports: list[str]) -> list[str]:
        if q.origin == "LON":
            return list(airports)
        return [q.origin] if q.origin in airports else []

    def enabled(self, cfg: dict[str, Any]) -> bool:
        return bool(cfg.get("ryanair_enabled") and cfg.get("ryanair_airports"))

    def supports(self, q: FareQuery, cfg: dict[str, Any]) -> bool:
        # Whole months only: exact-date searches (bank holidays) would mean many more calls.
        return len(q.depart) == 7 and bool(self.airports_for(q, cfg["ryanair_airports"]))

    def search(self, q: FareQuery, cfg: dict[str, Any]) -> list[Fare]:
        win = _window(q.depart, self.today())
        if not win:
            return []
        fares: list[Fare] = []
        for ap in self.airports_for(q, cfg["ryanair_airports"]):
            fares.extend(self._fetch(ap, win, q.one_way, q.min_nights, q.max_nights))
        if q.destination:
            want = city_of(q.destination)
            fares = [f for f in fares if f.destination == want or f.destination_airport == q.destination]
        return fares

    def _fetch(self, airport: str, win: tuple[date, date], one_way: bool, lo: int | None,
               hi: int | None) -> list[Fare]:
        lo, hi = max(1, lo or 1), min(max(hi or 14, lo or 1), 30)
        key = (airport, win, one_way, None if one_way else (lo, hi))
        hit = self._memo.get(key)
        if hit and self.clock() - hit[0] < MEMO_SECONDS:
            return hit[1]
        start, end = win
        params: dict[str, Any] = {"departureAirportIataCode": airport, "language": "en", "market": "en-gb",
                                  "currency": "GBP", "outboundDepartureDateFrom": start.isoformat(),
                                  "outboundDepartureDateTo": end.isoformat()}
        if one_way:
            path = "oneWayFares"
        else:
            path = "roundTripFares"
            params.update(inboundDepartureDateFrom=(start + timedelta(days=lo)).isoformat(),
                          inboundDepartureDateTo=(end + timedelta(days=hi)).isoformat(),
                          durationFrom=lo, durationTo=hi)
        self.calls += 1
        try:
            r = self.client.get(f"{BASE}/{path}", params=params,
                                headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        except httpx.HTTPError as e:
            raise ProviderError(f"Ryanair: couldn't connect ({e.__class__.__name__})") from e
        if r.status_code in (403, 429):
            raise ProviderError(f"Ryanair refused the request (HTTP {r.status_code}); try again later")
        if r.status_code >= 400:
            raise ProviderError(f"Ryanair: HTTP {r.status_code}")
        try:
            data = r.json()
        except ValueError as e:
            raise ProviderError("Ryanair sent something that isn't fare data (the endpoint may have changed)") from e
        if not isinstance(data, dict):
            raise ProviderError("Ryanair: unexpected response shape")
        fares = [f for f in parse_fares(data, airport) if one_way or f.return_date]
        self._memo[key] = (self.clock(), fares)
        return fares
