"""What a fare really costs you: the ticket, getting to the airport, and bags the fare doesn't include.

Bag fees are rough guesses per bag per flight in GBP. Airlines price bags by route, date and how early
you add them, so these are starting points for comparing fares: edit them in Settings, and check the
airline before booking. An airline not in the table counts as including the bag (most full-service
fares include a cabin bag) and is flagged, so the UI can say there's no estimate.
"""

from __future__ import annotations

import re
from typing import Any

BAG_MODES = ("none", "cabin", "hold")

DEFAULT_BAG_FEES: dict[str, dict[str, float]] = {
    "FR": {"cabin": 20, "hold": 30},  # Ryanair: small under-seat bag free; 10kg cabin bag via Priority
    "U2": {"cabin": 15, "hold": 30},  # easyJet: large cabin bag is an add-on
    "W6": {"cabin": 22, "hold": 35},  # Wizz Air: trolley bag via Priority
    "VY": {"cabin": 12, "hold": 25},  # Vueling
    "HV": {"cabin": 15, "hold": 30},  # Transavia
    "V7": {"cabin": 15, "hold": 25},  # Volotea
    "DY": {"cabin": 15, "hold": 30},  # Norwegian LowFare
    "LS": {"cabin": 0, "hold": 30},   # Jet2: 10kg cabin bag included
}

# Providers name airlines differently (Travelpayouts: "FR", Ryanair: "Ryanair", Google: "easyJet / Ryanair").
AIRLINE_NAMES = {
    "ryanair": "FR", "easyjet": "U2", "wizz air": "W6", "wizz": "W6", "wizzair": "W6", "vueling": "VY",
    "transavia": "HV", "volotea": "V7", "norwegian": "DY", "jet2": "LS", "jet2.com": "LS",
    "british airways": "BA", "virgin atlantic": "VS", "aer lingus": "EI", "klm": "KL", "lufthansa": "LH",
}


def airline_code(airline: str | None) -> str:
    """The first airline on a fare as an IATA code where we can tell ("easyJet / Ryanair" -> "U2")."""
    first = re.split(r"\s*[/,]\s*", (airline or "").strip())[0].strip()
    if not first:
        return ""
    if re.fullmatch(r"[A-Za-z0-9]{2}", first):
        return first.upper()
    return AIRLINE_NAMES.get(first.lower(), first)


def ground_cost(o: dict[str, Any], airport_costs: dict[str, float] | None) -> float:
    """Getting to the (first) departure airport and back; half of that for a one-way."""
    cost = float((airport_costs or {}).get(o["origin_airport"][:3], 0) or 0)
    return cost if o["return_date"] else cost / 2


def bag_cost(o: dict[str, Any], mode: str, fees: dict[str, dict[str, float]] | None) -> tuple[float, bool]:
    """(cost for the bag on every flight of the trip, whether we had a price for this airline)."""
    if mode not in ("cabin", "hold"):
        return 0.0, True
    fee = (fees or {}).get(airline_code(o.get("airline")), {}).get(mode)
    if fee is None:
        return 0.0, False
    return float(fee) * (2 if o["return_date"] else 1), True


def extras(o: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    ground = ground_cost(o, cfg.get("airport_costs"))
    bags, known = bag_cost(o, cfg.get("bags", "none"), cfg.get("bag_fees"))
    return {"ground_cost": ground, "bag_cost": bags, "bag_known": known,
            "total_price": round(o["price"] + ground + bags, 2)}


def extra_cost(cfg: dict[str, Any]):
    """A function giving each offer's added cost, or None when nothing is added (the fast path)."""
    if not any((cfg.get("airport_costs") or {}).values()) and cfg.get("bags", "none") == "none":
        return None

    def f(o: dict[str, Any]) -> float:
        e = extras(o, cfg)
        return e["ground_cost"] + e["bag_cost"]

    return f
