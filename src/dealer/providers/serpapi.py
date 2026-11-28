"""Google Flights through SerpApi: real Google prices for your trips, on a small monthly budget.

Three calls are used (docs read 2026-11-28):
- engine=google_flights_calendar: one search returns a price for every date pair in a window
  (date_range_start/end, round_trip_days or type=2 for one way) -> `prices[]`.
- engine=google_flights: one exact trip -> best_flights/other_flights + `price_insights`
  (typical_price_range [low, high], price_level low/typical/high). Used for the cheapest
  pair of a calendar and for the "Live price" button.
- account.json: searches left this month; free, doesn't count.
Identical searches within an hour come from SerpApi's cache and don't count either.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx

from ..places import airports_for
from .base import LiveOffer, ProviderError, google_flights_url

BASE_URL = "https://serpapi.com"
COMMON = {"gl": "uk", "hl": "en", "currency": "GBP"}


@dataclass
class CalendarPrice:
    outbound: date
    ret: date | None
    price: float
    low: bool


@dataclass
class Insights:
    price: float | None
    airline: str
    transfers: int | None
    level: str | None            # "low" | "typical" | "high"
    typical_low: float | None
    typical_high: float | None
    url: str


def _ids(codes: str) -> str:
    """'LON' -> 'LHR,LGW,...'; 'LGW,STN' stays; city codes become their airports."""
    parts = codes.replace("/", ",").split(",")
    return ",".join(a for c in parts if c.strip() for a in airports_for(c.strip()))


class SerpApiGoogleFlights:
    name = "google"

    def __init__(self, api_key: str, client: httpx.Client | None = None):
        self.api_key = api_key
        self.client = client or httpx.Client(timeout=90)
        self.calls = 0   # searches sent by this process (account() isn't one)

    def _get(self, params: dict[str, Any], *, counts: bool = True) -> dict[str, Any]:
        try:
            r = self.client.get(f"{BASE_URL}/search", params={**COMMON, **params, "api_key": self.api_key})
        except httpx.HTTPError as e:
            raise ProviderError(f"SerpApi unreachable: {e.__class__.__name__}") from e
        if counts:
            self.calls += 1
        try:
            body = r.json()
        except ValueError as e:
            raise ProviderError(f"SerpApi returned non-JSON ({r.status_code})") from e
        err = body.get("error") if isinstance(body, dict) else None
        if err and "hasn't returned any results" in str(err):
            return {}
        if r.status_code in (401, 403) or (err and "api key" in str(err).lower()):
            raise ProviderError("SerpApi rejected the key (check SERPAPI_KEY)")
        if r.status_code == 429 or (err and "run out of searches" in str(err).lower()):
            raise ProviderError("SerpApi: no searches left this month")
        if r.status_code >= 400 or err:
            raise ProviderError(f"SerpApi: {err or r.status_code}")
        return body

    def account(self) -> dict[str, Any]:
        try:
            r = self.client.get(f"{BASE_URL}/account.json", params={"api_key": self.api_key})
            r.raise_for_status()
            return r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise ProviderError(f"SerpApi account check failed: {e.__class__.__name__}") from e

    def calendar(self, origin: str, destination: str, start: date, end: date, *, nights: int | None,
                 direct: bool = False) -> list[CalendarPrice]:
        params: dict[str, Any] = {"engine": "google_flights_calendar", "departure_id": _ids(origin),
                                  "arrival_id": _ids(destination), "date_range_start": start.isoformat(),
                                  "date_range_end": end.isoformat()}
        if nights is None:
            params["type"] = 2
        else:
            params["type"] = 1
            params["round_trip_days"] = max(1, nights)
        if direct:
            params["stops"] = 1
        out = []
        for p in self._get(params).get("prices") or []:
            try:
                ob = date.fromisoformat(p["outbound_date"])
                rt = date.fromisoformat(p["return_date"]) if p.get("return_date") else None
                out.append(CalendarPrice(ob, rt, float(p["price"]), bool(p.get("low_price"))))
            except (KeyError, TypeError, ValueError):
                continue
        return out

    def insights(self, origin: str, destination: str, depart: date, ret: date | None,
                 direct: bool = False) -> Insights:
        params: dict[str, Any] = {"engine": "google_flights", "departure_id": _ids(origin),
                                  "arrival_id": _ids(destination), "outbound_date": depart.isoformat(),
                                  "type": 1 if ret else 2, "sort_by": 2}
        if ret:
            params["return_date"] = ret.isoformat()
        if direct:
            params["stops"] = 1
        body = self._get(params)
        options = [o for o in (body.get("best_flights") or []) + (body.get("other_flights") or [])
                   if isinstance(o, dict) and isinstance(o.get("price"), (int, float))]
        best = min(options, key=lambda o: o["price"]) if options else None
        pi = body.get("price_insights") or {}
        rng = pi.get("typical_price_range") or []
        segs = (best or {}).get("flights") or []
        airlines = sorted({s.get("airline") for s in segs if s.get("airline")})
        url = (body.get("search_metadata") or {}).get("google_flights_url") or google_flights_url(
            origin, destination, depart, ret)
        price = float(best["price"]) if best else (float(pi["lowest_price"]) if pi.get("lowest_price") else None)
        return Insights(
            price=price, airline=" / ".join(airlines), transfers=len(segs) - 1 if segs else None,
            level=pi.get("price_level"),
            typical_low=float(rng[0]) if len(rng) == 2 else None,
            typical_high=float(rng[1]) if len(rng) == 2 else None, url=url)

    # LivePricer: the "Live price" button.
    def cheapest(self, origin: str, destination: str, depart: date, ret: date | None,
                 max_connections: int = 1) -> LiveOffer | None:
        ins = self.insights(origin, destination, depart, ret)
        if ins.price is None:
            return None
        stops = "direct" if ins.transfers == 0 else f"{ins.transfers} stop(s)" if ins.transfers is not None else ""
        return LiveOffer(price=ins.price, currency="GBP", airline=ins.airline, transfers=ins.transfers,
                         summary=", ".join(x for x in ("Google Flights", ins.airline, stops) if x), insights=ins)
