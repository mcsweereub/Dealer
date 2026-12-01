from __future__ import annotations

from datetime import date

from conftest import AUTH, TOKEN
from fastapi.testclient import TestClient

from dealer.api.app import create_app
from dealer.holidays import bank_holidays, breaks, easter, leave_days
from dealer.providers.base import FareQuery
from dealer.providers.demo import DemoProvider
from dealer.providers.ryanair import RyanairFares
from dealer.scanner import Scanner, plan_holidays
from dealer.store import SETTINGS_DEFAULTS, Store

TODAY = date(2026, 12, 1)


def test_bank_holidays_match_published_dates():
    assert easter(2027) == date(2027, 3, 28) and easter(2028) == date(2028, 4, 16)
    assert list(bank_holidays(2026)) == [date(2026, 1, 1), date(2026, 4, 3), date(2026, 4, 6), date(2026, 5, 4),
                                         date(2026, 5, 25), date(2026, 8, 31), date(2026, 12, 25),
                                         date(2026, 12, 28)]
    # Christmas on a Saturday: both days move to Mon/Tue. New Year on a Saturday: Monday 3rd.
    assert date(2027, 12, 27) in bank_holidays(2027) and date(2027, 12, 28) in bank_holidays(2027)
    assert date(2028, 1, 3) in bank_holidays(2028)


def test_breaks_and_leave():
    bs = breaks(TODAY, date(2027, 5, 31))
    assert [(b.name, b.start, b.end) for b in bs] == [
        ("Christmas", date(2026, 12, 25), date(2026, 12, 28)), ("New Year", date(2027, 1, 1), date(2027, 1, 3)),
        ("Easter", date(2027, 3, 26), date(2027, 3, 29)), ("Early May", date(2027, 5, 1), date(2027, 5, 3)),
        ("Spring bank holiday", date(2027, 5, 29), date(2027, 5, 31))]
    easter_break = bs[2]
    assert easter_break.days == 4 and len(easter_break.trip_dates()) == 4
    # Thu 25 Mar -> Tue 30 Mar: the Thursday and Tuesday are workdays.
    assert leave_days(date(2027, 3, 25), date(2027, 3, 30)) == 2
    assert leave_days(date(2027, 3, 25), date(2027, 3, 30), count_travel_days=False) == 0
    assert leave_days(date(2027, 3, 22), date(2027, 3, 29)) == 4  # Mon-Thu, then the long weekend
    # 4 days' leave turns Easter into 10 days off either side; Christmas runs on into New Year.
    assert easter_break.stretched(4) == [("before", date(2027, 3, 20), date(2027, 3, 29)),
                                         ("after", date(2027, 3, 26), date(2027, 4, 4))]
    assert bs[0].stretched(3)[1] == ("after", date(2026, 12, 25), date(2027, 1, 3))
    assert all(leave_days(d, r) == 4 for _, d, r in easter_break.stretched(4)) and bs[0].stretched(0) == []


def test_plan_holidays_exact_dates_and_ryanair_skips_them():
    cfg = {**SETTINGS_DEFAULTS, "discover_months": 6}
    p = plan_holidays(cfg, TODAY)
    assert p and p.scope == "holiday" and len(p.queries) == 30  # 4 per break + 2 stretched
    q = p.queries[0]
    assert len(plan_holidays({**cfg, "holidays_stretch_leave": 0}, TODAY).queries) == 20
    assert (q.depart, q.return_at, q.min_nights) == ("2026-12-24", "2026-12-28", 4)
    assert plan_holidays({**cfg, "holidays_enabled": False}, TODAY) is None
    assert plan_holidays({**cfg, "discover_trip": "oneway"}, TODAY) is None
    rcfg = {"ryanair_airports": ["STN"]}
    assert not RyanairFares().supports(q, rcfg) and RyanairFares().supports(FareQuery("LON", "2027-03"), rcfg)


def test_scan_and_api_group_trips_by_break():
    store = Store(":memory:")
    store.put_settings({"discover_months": 6})
    demo = DemoProvider(today=date.today())
    Scanner(store, demo).run("holidays")
    holiday = store.offers(scope="holiday", limit=5000)
    assert holiday and all(not o["interesting"] for o in holiday)  # not mixed into Deals
    app = create_app(store, demo, auto_scan=False, token=TOKEN)
    with TestClient(app, base_url="http://127.0.0.1", headers=AUTH) as c:
        assert c.post("/api/scan", json={"scope": "holidays"}).status_code in (200, 202)
        body = c.get("/api/holidays").json()
        assert body["enabled"] is True and body["count_travel_days"] is True
        found = [b for b in body["breaks"] if b["trips"]]
        assert found
        for b in found:
            prices = [t["price"] for t in b["trips"]]
            assert prices == sorted(prices) and len({t["destination"] for t in b["trips"]}) == len(prices)
            for t in b["trips"]:
                assert b["start"] >= t["depart_date"] and t["return_date"] >= b["end"]
                assert t["days_away"] >= b["days"] and 0 <= t["leave_days"] <= 2
        stretched = [s for b in body["breaks"] for s in b["stretch"]]
        assert stretched and all(s["leave"] == 4 for s in stretched) and any(s["trips"] for s in stretched)
        for s in stretched:
            for t in s["trips"]:
                assert (t["depart_date"], t["return_date"]) == (s["start"], s["end"]) and t["leave_days"] <= 4
        assert all(o["scope"] != "holiday" for o in c.get("/api/deals").json()["deals"])
        c.put("/api/settings", json={"leave_count_travel_days": False})
        assert all(t["leave_days"] == 0 for b in c.get("/api/holidays").json()["breaks"] for t in b["trips"])
