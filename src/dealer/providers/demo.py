"""Made-up fares so the app can be tried without any API key. The UI labels them as demo data.

Prices are deterministic per (route, date, day of scan) with occasional dips, so the deal
scoring has something to find.
"""

from __future__ import annotations

import calendar
import hashlib
from datetime import date, timedelta

from ..places import LONDON_AIRPORTS, PLACES, city_of
from .base import Fare, FareQuery, google_flights_url

# Rough typical return fares from London, in GBP.
_BASE = {"Europe": 110, "Middle East & Africa": 380, "Asia": 620, "North America": 480,
         "Caribbean & Latin America": 640, "Oceania": 980}
_AIRLINES = {"Europe": ["FR", "U2", "W6", "BA", "VY"], "Middle East & Africa": ["EK", "QR", "BA", "MS"],
             "Asia": ["QR", "EK", "TG", "SQ", "BA"], "North America": ["BA", "VS", "AA", "DY"],
             "Caribbean & Latin America": ["BA", "VS", "IB"], "Oceania": ["QF", "SQ", "EK"]}


def _h(*parts: object) -> float:
    d = hashlib.sha256("|".join(map(str, parts)).encode()).digest()
    return int.from_bytes(d[:8], "big") / 2**64


class NoFares:
    """Stands in for the discovery source when a real key is set but not Travelpayouts': no fares
    rather than demo ones, so real and made-up data never mix. Extras (Ryanair, Google) still run."""
    name = "none"
    cached = False

    def search(self, query: FareQuery) -> list[Fare]:
        return []


class DemoProvider:
    name = "demo"
    cached = True

    def __init__(self, today: date | None = None, per_dest: int = 6):
        self.today = today
        self.per_dest = per_dest

    def search(self, query: FareQuery) -> list[Fare]:
        today = self.today or date.today()
        origin_city = city_of(query.origin)
        from_london = origin_city == "LON"
        dests = [city_of(query.destination)] if query.destination else [c for c in PLACES
                                                                         if c not in ("LON", origin_city)]
        days = self._days(query.depart, today)
        out: list[Fare] = []
        for dest in dests:
            place = PLACES.get(dest)
            region = place.region if place else "Europe"
            # Far-flung places are sampled less often, as real cached data is sparser there.
            if not query.destination and _h("pick", dest, query.depart) > (0.8 if region == "Europe" else 0.45):
                continue
            n = self.per_dest if query.destination is None else max(self.per_dest * 3, 12)
            for i in range(min(n, len(days))):
                dep = days[int(_h("day", dest, query.depart, i) * len(days))]
                nights = 0 if query.one_way else (2 + int(_h("n", dest, dep) * 12) if region == "Europe"
                                                  else 6 + int(_h("n", dest, dep) * 12))
                if not query.one_way and query.return_at and len(query.return_at) == 10:
                    nights = (date.fromisoformat(query.return_at) - dep).days
                ret = None if query.one_way else dep + timedelta(days=nights)
                base = _BASE[region] * (0.55 if query.one_way else 1.0)
                if not from_london and region != "Europe":  # e.g. Dublin: no UK air passenger duty
                    base *= 0.7
                season = 1.0 + 0.35 * (dep.month in (7, 8, 12)) - 0.15 * (dep.month in (1, 2, 11))
                noise = 0.75 + 0.5 * _h("p", dest, dep, nights)
                dip = 0.5 if _h("dip", dest, dep, today) < 0.06 else 1.0   # the "deals"
                price = round(base * season * noise * dip * (0.9 + 0.2 * _h("d", today, dest)))
                airline = _AIRLINES[region][int(_h("a", dest, dep) * len(_AIRLINES[region]))]
                if from_london:
                    o_ap = query.origin if query.origin in LONDON_AIRPORTS else \
                        list(LONDON_AIRPORTS)[int(_h("o", dest, dep) * 4)]
                else:
                    o_ap = query.origin
                transfers = 0 if region == "Europe" or _h("t", dest, dep) < 0.4 else 1
                if query.direct and transfers:
                    continue
                out.append(Fare(origin="LON" if from_london else origin_city, destination=dest,
                                origin_airport=o_ap, destination_airport=dest,
                                depart_date=dep, return_date=ret, price=float(price), airline=airline,
                                transfers=transfers, return_transfers=None if ret is None else transfers,
                                link=google_flights_url(o_ap, dest, dep, ret), source="demo"))
        return out

    @staticmethod
    def _days(depart: str, today: date) -> list[date]:
        if len(depart) == 10:
            return [date.fromisoformat(depart)]
        y, m = map(int, depart.split("-"))
        last = calendar.monthrange(y, m)[1]
        return [d for d in (date(y, m, k) for k in range(1, last + 1)) if d > today]
