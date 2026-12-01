from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

from dealer.api.app import create_app
from dealer.providers.base import Fare
from dealer.providers.demo import DemoProvider
from dealer.scoring import Score
from dealer.store import Store

DEP = date.today() + timedelta(days=40)


def add(store: Store, dest: str, airport: str, price: float, one_way: bool = False) -> None:
    f = Fare(origin="LON", destination=dest, origin_airport=airport, destination_airport=dest, depart_date=DEP,
             return_date=None if one_way else DEP + timedelta(days=4), price=price)
    store.upsert_offer("discover", None, f, Score(None, None, 0, None, False), False, "2026-12-01T12:00:00")
    store.commit()


def test_explore_picks_cheapest_door_to_door():
    store = Store(":memory:")
    add(store, "BCN", "STN", 30)    # +£40 to Stansted and back = £70
    add(store, "BCN", "LGW", 55)    # +£10 = £65  -> wins
    add(store, "ROM", "STN", 45)    # £85
    add(store, "LIS", "LTN", 60, one_way=True)  # one-way: half of £30 -> £75
    app = create_app(store, DemoProvider(), auto_scan=False)
    with TestClient(app, base_url="http://127.0.0.1") as c:
        before = c.get("/api/explore").json()["destinations"]
        assert [(r["destination"], r["origin_airport"]) for r in before][:1] == [("BCN", "STN")]
        assert all(r["ground_cost"] == 0 and r["door_price"] == r["price"] for r in before)

        assert c.put("/api/settings", json={"airport_costs": {"XXX": 5}}).status_code == 422
        assert c.put("/api/settings", json={"airport_costs": {"STN": 900}}).status_code == 422
        saved = c.put("/api/settings", json={"airport_costs": {"stn": 40, "LGW": 10, "LTN": 30, "LHR": 0}}).json()
        assert saved["settings"]["airport_costs"] == {"STN": 40, "LGW": 10, "LTN": 30}

        rows = c.get("/api/explore").json()["destinations"]
        got = [(r["destination"], r["origin_airport"], r["ground_cost"], r["door_price"]) for r in rows]
        assert got == [("BCN", "LGW", 10, 65), ("LIS", "LTN", 15, 75), ("ROM", "STN", 40, 85)]
        assert rows[0]["options"] == 2
        # Max price still filters on the fare itself.
        assert [r["destination"] for r in c.get("/api/explore", params={"max_price": 50}).json()["destinations"]] \
            == ["BCN", "ROM"]
