"""What every fare source returns, so the scanner never depends on one provider's field names."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol
from urllib.parse import quote


class ProviderError(RuntimeError):
    """A provider call failed (network, auth, quota, bad response). Message is safe to show."""


@dataclass(frozen=True)
class FareQuery:
    origin: str                      # IATA city or airport, e.g. LON or STN
    depart: str                      # YYYY-MM (whole month) or YYYY-MM-DD
    destination: str | None = None   # None = anywhere
    one_way: bool = False
    direct: bool = False
    return_at: str | None = None     # YYYY-MM or YYYY-MM-DD (return trips only)
    min_nights: int | None = None    # hints for providers that search by trip length (Ryanair)
    max_nights: int | None = None


@dataclass
class Fare:
    origin: str                 # city code (LON)
    destination: str            # city code (BCN)
    origin_airport: str         # STN
    destination_airport: str    # BCN
    depart_date: date
    return_date: date | None
    price: float
    currency: str = "GBP"
    airline: str = ""
    flight_number: str = ""
    transfers: int | None = None
    return_transfers: int | None = None
    duration_min: int | None = None
    link: str = ""
    source: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def nights(self) -> int | None:
        return (self.return_date - self.depart_date).days if self.return_date else None

    @property
    def one_way(self) -> bool:
        return self.return_date is None


class FareProvider(Protocol):
    name: str
    #: True when prices are cached/indicative (searches people ran recently), False when live.
    cached: bool

    def search(self, query: FareQuery) -> list[Fare]: ...


@dataclass
class LiveOffer:
    price: float
    currency: str
    airline: str
    transfers: int | None
    summary: str
    insights: Any = None   # serpapi.Insights when the price came from Google Flights


class LivePricer(Protocol):
    name: str

    def cheapest(self, origin: str, destination: str, depart: date, ret: date | None,
                 max_connections: int = 1) -> LiveOffer | None: ...


def google_flights_url(origin: str, destination: str, depart: date, ret: date | None) -> str:
    """A plain search link (no scraping): opens Google Flights on this route and these dates."""
    q = f"Flights from {origin} to {destination} on {depart.isoformat()}"
    if ret:
        q += f" through {ret.isoformat()}"
    return "https://www.google.com/travel/flights?q=" + quote(q)
