"""Travelpayouts / Aviasales Data API: cached fares that Aviasales users found recently.

Why this source: one call can answer "cheapest fares from LON to anywhere in March", which is
what discovery needs, and the token is free (travelpayouts.com, join the Aviasales programme).
Prices are indicative, not live: confirm a fare before booking (the Duffel live check, or the link).

Endpoint: GET /aviasales/v3/prices_for_dates, token in the X-Access-Token header.
The v3 response fields aren't in the public mirrors of the docs, so parsing accepts both the
v3 names (price, departure_at, transfers, link) and the v1/v2 ones (value, depart_date,
number_of_changes) and treats every field as optional.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import httpx

from ..places import city_of
from .base import Fare, FareQuery, ProviderError, google_flights_url

BASE_URL = "https://api.travelpayouts.com"
SITE = "https://www.aviasales.com"


def _date(v: Any) -> date | None:
    if not v or not isinstance(v, str):
        return None
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00")).date() if "T" in v else date.fromisoformat(v[:10])
    except ValueError:
        return None


def _int(v: Any) -> int | None:
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def parse_item(item: dict[str, Any], currency: str) -> Fare | None:
    depart = _date(item.get("departure_at") or item.get("depart_date"))
    price = item.get("price", item.get("value"))
    origin_ap = (item.get("origin_airport") or item.get("origin") or "").upper()
    dest_ap = (item.get("destination_airport") or item.get("destination") or "").upper()
    if not depart or price is None or not origin_ap or not dest_ap:
        return None
    try:
        price = float(price)
    except (TypeError, ValueError):
        return None
    ret = _date(item.get("return_at") or item.get("return_date"))
    origin = city_of((item.get("origin") or origin_ap).upper())
    dest = city_of((item.get("destination") or dest_ap).upper())
    link = item.get("link") or ""
    if link.startswith("/"):
        link = SITE + link
    if not link:
        link = google_flights_url(origin_ap, dest_ap, depart, ret)
    return Fare(
        origin=origin, destination=dest, origin_airport=origin_ap, destination_airport=dest_ap,
        depart_date=depart, return_date=ret, price=price, currency=currency.upper(),
        airline=str(item.get("airline") or ""), flight_number=str(item.get("flight_number") or ""),
        transfers=_int(item.get("transfers", item.get("number_of_changes"))),
        return_transfers=_int(item.get("return_transfers")),
        duration_min=_int(item.get("duration")), link=link, source="travelpayouts",
    )


class TravelpayoutsProvider:
    name = "travelpayouts"
    cached = True

    def __init__(self, token: str, *, market: str | None = None, currency: str = "gbp",
                 client: httpx.Client | None = None):
        self.token = token
        self.market = market
        self.currency = currency
        self.client = client or httpx.Client(timeout=30)

    def search(self, query: FareQuery) -> list[Fare]:
        params: dict[str, Any] = {
            "origin": query.origin, "departure_at": query.depart, "one_way": str(query.one_way).lower(),
            "direct": str(query.direct).lower(), "currency": self.currency, "sorting": "price",
            "unique": "false", "limit": 1000, "page": 1,
        }
        if query.destination:
            params["destination"] = query.destination
        if query.return_at and not query.one_way:
            params["return_at"] = query.return_at
        if self.market:
            params["market"] = self.market
        try:
            r = self.client.get(f"{BASE_URL}/aviasales/v3/prices_for_dates", params=params,
                                headers={"X-Access-Token": self.token, "Accept-Encoding": "gzip, deflate"})
        except httpx.HTTPError as e:
            raise ProviderError(f"Travelpayouts unreachable: {e.__class__.__name__}") from e
        if r.status_code in (401, 403):
            raise ProviderError("Travelpayouts rejected the token (check TRAVELPAYOUTS_TOKEN)")
        if r.status_code == 429:
            raise ProviderError("Travelpayouts rate limit hit; try again later")
        if r.status_code >= 400:
            raise ProviderError(f"Travelpayouts error {r.status_code}: {r.text[:200]}")
        try:
            body = r.json()
        except ValueError as e:
            raise ProviderError("Travelpayouts returned non-JSON") from e
        if isinstance(body, dict) and body.get("success") is False:
            raise ProviderError(f"Travelpayouts: {body.get('error') or 'request failed'}")
        items = body.get("data") if isinstance(body, dict) else None
        if isinstance(items, dict):  # v1-style {"BCN": {...}} maps
            items = list(items.values())
        currency = (body.get("currency") if isinstance(body, dict) else None) or self.currency
        fares = [parse_item(i, currency) for i in (items or []) if isinstance(i, dict)]
        return [f for f in fares if f]
