"""Duffel: a live price for one exact trip (the "check live price" button), not for sweeping.

POST /air/offer_requests?return_offers=true with Duffel-Version v2. Offer requests are free;
only bookings cost money, and this app never books.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx

from .base import LiveOffer, ProviderError

BASE_URL = "https://api.duffel.com"


class DuffelPricer:
    name = "duffel"

    def __init__(self, token: str, client: httpx.Client | None = None):
        self.token = token
        self.client = client or httpx.Client(timeout=60)

    def cheapest(self, origin: str, destination: str, depart: date, ret: date | None,
                 max_connections: int = 1) -> LiveOffer | None:
        slices = [{"origin": origin, "destination": destination, "departure_date": depart.isoformat()}]
        if ret:
            slices.append({"origin": destination, "destination": origin, "departure_date": ret.isoformat()})
        body = {"data": {"slices": slices, "passengers": [{"type": "adult"}], "cabin_class": "economy",
                         "max_connections": max_connections}}
        try:
            r = self.client.post(f"{BASE_URL}/air/offer_requests", params={"return_offers": "true"}, json=body,
                                 headers={"Authorization": f"Bearer {self.token}", "Duffel-Version": "v2",
                                          "Accept": "application/json", "Content-Type": "application/json"})
        except httpx.HTTPError as e:
            raise ProviderError(f"Duffel unreachable: {e.__class__.__name__}") from e
        if r.status_code in (401, 403):
            raise ProviderError("Duffel rejected the token (check DUFFEL_TOKEN)")
        if r.status_code >= 400:
            raise ProviderError(f"Duffel error {r.status_code}: {r.text[:200]}")
        offers: list[dict[str, Any]] = (r.json().get("data") or {}).get("offers") or []
        best = None
        for o in offers:
            try:
                amount = float(o.get("total_amount"))
            except (TypeError, ValueError):
                continue
            if best is None or amount < best[0]:
                best = (amount, o)
        if not best:
            return None
        amount, o = best
        segs = [len(s.get("segments") or []) for s in o.get("slices") or []]
        transfers = max(segs) - 1 if segs else None
        airline = (o.get("owner") or {}).get("name") or ""
        stops = "direct" if transfers == 0 else f"{transfers} stop(s)" if transfers is not None else ""
        return LiveOffer(price=amount, currency=str(o.get("total_currency") or ""), airline=airline,
                         transfers=transfers, summary=", ".join(x for x in (airline, stops) if x))
