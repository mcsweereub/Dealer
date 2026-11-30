"""Positioning flights: long-haul from a nearby hub (Dublin, Amsterdam...) plus a cheap separate
London <-> hub return, when the two together beat flying long-haul from London.

The scan stores both legs in scope `position:<hub>` (see scanner.plan_positioning). Here we pair
each long-haul fare with the cheapest London <-> hub return that fits around it: out on the same
day or up to 2 days before, back on the same day or up to 2 days after. When cached data has no
such fare, we use the cheapest London <-> hub return in the same month and mark it approximate.
"""

from __future__ import annotations

from datetime import date
from typing import Any

SLACK_DAYS = 2
PER_DESTINATION = 3   # long-haul date options checked per destination and hub


def _d(s: str | None) -> date | None:
    return date.fromisoformat(s) if s else None


def _fits(pos: dict[str, Any], long: dict[str, Any]) -> bool:
    out, back = _d(pos["depart_date"]), _d(pos["return_date"])
    l_out, l_back = _d(long["depart_date"]), _d(long["return_date"])
    if not (out and back and l_out and l_back):
        return False
    return 0 <= (l_out - out).days <= SLACK_DAYS and 0 <= (back - l_back).days <= SLACK_DAYS


def combos(store: Any, hubs: list[str], month: str | None = None) -> list[dict[str, Any]]:
    london = {r["destination"]: r for r in store.cheapest_per_destination("discover", month)}
    out: list[dict[str, Any]] = []
    for hub in hubs:
        rows = store.offers(scope=f"position:{hub}", month=month, include_dismissed=True, limit=5000)
        legs = [r for r in rows if r["origin"] == "LON"]
        longs = [r for r in rows if r["origin"] != "LON"]
        if not legs or not longs:
            continue
        by_month: dict[str, dict[str, Any]] = {}
        for p in legs:
            m = p["depart_date"][:7]
            if m not in by_month or p["price"] < by_month[m]["price"]:
                by_month[m] = p
        per_dest: dict[str, list[dict[str, Any]]] = {}
        for lng in sorted(longs, key=lambda r: r["price"]):
            per_dest.setdefault(lng["destination"], [])
            if len(per_dest[lng["destination"]]) < PER_DESTINATION:
                per_dest[lng["destination"]].append(lng)
        for dest, options in per_dest.items():
            best = None
            for lng in options:
                fitting = [p for p in legs if _fits(p, lng)]
                pos, approx = (min(fitting, key=lambda p: p["price"]), False) if fitting else \
                    (by_month.get(lng["depart_date"][:7]), True)
                if not pos or pos["currency"] != lng["currency"]:
                    continue
                total = lng["price"] + pos["price"]
                if best is None or total < best["total"]:
                    best = {"hub": hub, "destination": dest, "total": round(total, 2), "currency": lng["currency"],
                            "long": dict(lng), "position": dict(pos), "approx": approx}
            if not best:
                continue
            ldn = london.get(dest)
            best["london"] = dict(ldn) if ldn else None
            best["saving"] = round(ldn["price"] - best["total"], 2) if ldn else None
            if best["saving"] is None or best["saving"] > 0:
                out.append(best)
    # Biggest saving first; combinations with no London fare to compare against go last.
    out.sort(key=lambda c: (c["saving"] is None, -(c["saving"] or 0), c["total"]))
    return out
