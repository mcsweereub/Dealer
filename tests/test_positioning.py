from __future__ import annotations

from datetime import date, timedelta

from conftest import AUTH, TOKEN
from fastapi.testclient import TestClient

from dealer.api.app import create_app
from dealer.positioning import combos
from dealer.providers.base import Fare
from dealer.providers.demo import DemoProvider
from dealer.scanner import Scanner, plan_positioning
from dealer.scoring import Score
from dealer.store import SETTINGS_DEFAULTS, Store

NOW = "2026-11-30T12:00:00"
D = date.today() + timedelta(days=40)
PLAIN = Score(baseline=None, discount=None, samples=0, grade=None, new_low=False)


def fare(origin: str, dest: str, price: float, out: date, back: date) -> Fare:
    return Fare(origin=origin, destination=dest, origin_airport="LHR" if origin == "LON" else origin,
                destination_airport=dest, depart_date=out, return_date=back, price=price, source="travelpayouts")


def store_with_legs() -> Store:
    st = Store(":memory:")
    put = lambda scope, f: st.upsert_offer(scope, None, f, PLAIN, False, NOW)  # noqa: E731
    put("discover", fare("LON", "NYC", 480, D, D + timedelta(days=7)))
    put("discover", fare("LON", "BKK", 500, D, D + timedelta(days=10)))
    put("position:DUB", fare("DUB", "NYC", 300, D, D + timedelta(days=7)))
    put("position:DUB", fare("DUB", "BKK", 480, D, D + timedelta(days=10)))  # 480 + 25 or 40 > 500: no saving
    put("position:DUB", fare("DUB", "MIA", 350, D, D + timedelta(days=7)))   # no London fare to compare
    # London <-> Dublin: one fits the NYC dates (out a day before, back a day after), one doesn't.
    put("position:DUB", fare("LON", "DUB", 40, D - timedelta(days=1), D + timedelta(days=8)))
    put("position:DUB", fare("LON", "DUB", 25, D + timedelta(days=15), D + timedelta(days=18)))
    st.commit()
    return st


def test_combos_pair_dates_and_compare_with_london():
    out = combos(store_with_legs(), ["DUB"])
    nyc, mia = out
    assert (nyc["destination"], nyc["total"], nyc["saving"], nyc["approx"]) == ("NYC", 340, 140, False)
    assert nyc["position"]["price"] == 40  # the fitting £40, not the cheaper £25 on other dates
    assert mia["destination"] == "MIA" and mia["saving"] is None and mia["approx"] is False
    assert all(c["destination"] != "BKK" for c in out)


def test_month_fallback_is_marked_approx():
    st = Store(":memory:")
    st.upsert_offer("position:DUB", None, fare("DUB", "NYC", 300, D, D + timedelta(days=7)), PLAIN, False, NOW)
    st.upsert_offer("position:DUB", None, fare("LON", "DUB", 30, D.replace(day=1) if D.day > 3 else D,
                                                 D.replace(day=1) + timedelta(days=2) if D.day > 3 else D + timedelta(days=30)),
                    PLAIN, False, NOW)
    st.commit()
    [c] = combos(st, ["DUB"])
    assert c["approx"] is True and c["total"] == 330


def test_plan_and_demo_scan():
    cfg = {**SETTINGS_DEFAULTS, "positioning_hubs": ["DUB"], "positioning_months": 2}
    [p] = plan_positioning(cfg, date.today())
    assert p.scope == "position:DUB" and len(p.queries) == 4
    assert {q.origin for q in p.queries} == {"DUB", "LON"}
    assert plan_positioning({**cfg, "discover_trip": "oneway"}, date.today()) == []

    st = Store(":memory:")
    st.put_settings({"positioning_hubs": ["DUB"], "positioning_months": 2, "discover_months": 2})
    res = Scanner(st, DemoProvider(per_dest=4), pause=0).run("all")
    assert res.errors == []
    rows = st.offers(scope="position:DUB", limit=5000)
    assert rows and {r["origin"] for r in rows} <= {"DUB", "LON"}
    assert all(r["destination"] == "DUB" for r in rows if r["origin"] == "LON")
    assert not any(r["interesting"] for r in rows)
    app = create_app(st, DemoProvider(), auto_scan=False, token=TOKEN)
    with TestClient(app, base_url="http://127.0.0.1", headers=AUTH) as c:
        deals = c.get("/api/deals").json()["deals"]
        assert not any(d["scope"].startswith("position:") for d in deals)
        body = c.get("/api/positioning").json()
        assert body["hubs"] == ["DUB"]
        for combo in body["combos"]:
            assert combo["long"]["origin"] == "DUB" and combo["position"]["destination"] == "DUB"
            assert combo["saving"] is None or combo["saving"] > 0
        assert c.put("/api/settings", json={"positioning_hubs": ["dub", "LHR"]}).json()["settings"][
            "positioning_hubs"] == ["DUB"]
        assert c.post("/api/scan", json={"scope": "positioning"}).status_code == 202
