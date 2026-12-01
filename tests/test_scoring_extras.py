from __future__ import annotations

from datetime import date, timedelta

from conftest import AUTH, TOKEN
from fastapi.testclient import TestClient

from dealer.api.app import create_app
from dealer.notify import offer_alert
from dealer.places import distance_km
from dealer.providers.base import Fare
from dealer.providers.demo import DemoProvider
from dealer.scoring import Score
from dealer.store import Store

NOW = "2026-11-30T12:00:00"
DEP = date.today() + timedelta(days=50)
PLAIN = Score(baseline=None, discount=None, samples=0, grade=None, new_low=False)


def fare(dest: str, price: float) -> Fare:
    return Fare(origin="LON", destination=dest, origin_airport="STN", destination_airport=dest, depart_date=DEP,
                return_date=DEP + timedelta(days=4), price=price, source="ryanair")


def test_distance():
    assert distance_km("PAR") == 337 and 5400 < distance_km("NYC") < 5700
    assert distance_km("BGY") == distance_km("MIL") and distance_km("XXX") is None


def test_watch_drop_becomes_deal_and_stays_one():
    store = Store(":memory:")
    up = lambda p: store.upsert_offer("watch:1", 1, fare("LIS", p), PLAIN, False, NOW, drop_alert=0.15)  # noqa: E731
    up(100)
    [o] = store.offers(watch_id=1)
    assert o["first_price"] == 100 and not o["interesting"]
    up(90)  # 10%: not enough
    assert not store.offers(watch_id=1)[0]["interesting"]
    up(80)  # 20% below first seen: a deal, and new
    o = store.offers(watch_id=1)[0]
    assert o["interesting"] and o["status"] == "new" and o["first_price"] == 100
    up(80)  # same price next scan: still a deal (compared with the first price, not the last)
    assert store.offers(watch_id=1)[0]["interesting"]
    assert "down 20% since first seen" in offer_alert(store.offers(watch_id=1)[0], {1: "Lisbon"})["body"]
    # Discovery offers never become deals just by dropping.
    store.upsert_offer("discover", None, fare("ROM", 100), PLAIN, False, NOW, drop_alert=0.15)
    store.upsert_offer("discover", None, fare("ROM", 50), PLAIN, False, NOW, drop_alert=0.15)
    assert not store.offers(scope="discover")[0]["interesting"]


def test_explore_value_sort_and_fields():
    store = Store(":memory:")
    for dest, p in (("DUB", 35), ("RAK", 60), ("NYC", 300)):
        store.upsert_offer("discover", None, fare(dest, p), PLAIN, False, NOW)
    store.commit()
    app = create_app(store, DemoProvider(), auto_scan=False, token=TOKEN)
    with TestClient(app, base_url="http://127.0.0.1", headers=AUTH) as c:
        cheap = c.get("/api/explore").json()["destinations"]
        assert [r["destination"] for r in cheap] == ["DUB", "RAK", "NYC"]
        value = c.get("/api/explore?sort=value").json()["destinations"]
        assert [r["destination"] for r in value] == ["RAK", "NYC", "DUB"]  # 1.3p, 2.7p, 3.7p per km
        rak = next(r for r in value if r["destination"] == "RAK")
        assert rak["distance_km"] > 2000 and rak["pence_per_km"] == round(6000 / (rak["distance_km"] * 2), 2)
        assert c.put("/api/settings", json={"watch_drop_alert": 0.2}).json()["settings"]["watch_drop_alert"] == 0.2
