from __future__ import annotations

from datetime import date

import httpx

from dealer.google_checks import GoogleChecker, google_grade, slices
from dealer.providers.serpapi import SerpApiGoogleFlights
from dealer.scanner import Scanner
from dealer.store import Store

TODAY = date(2026, 11, 28)


class NoFares:
    name = "fixed"
    cached = True

    def search(self, q):
        return []


def fake_serpapi(log: list, left: int = 240):
    def handler(req: httpx.Request):
        p = dict(req.url.params)
        if req.url.path == "/account.json":
            return httpx.Response(200, json={"total_searches_left": left, "searches_per_month": 250})
        log.append(p)
        if p["engine"] == "google_flights_calendar":
            assert p["departure_id"] == "LHR,LGW,STN,LTN,LCY,SEN" and p["arrival_id"] == "LIS"
            assert p["round_trip_days"] == "4" and p["currency"] == "GBP"
            return httpx.Response(200, json={"prices": [
                {"outbound_date": "2027-04-03", "return_date": "2027-04-07", "price": 140},
                {"outbound_date": "2027-04-10", "return_date": "2027-04-14", "price": 61, "low_price": True},
                {"outbound_date": "2027-04-17", "return_date": "2027-04-21", "price": 150},
            ]})
        assert p["engine"] == "google_flights" and p["outbound_date"] == "2027-04-10"
        return httpx.Response(200, json={
            "best_flights": [{"price": 64, "flights": [{"airline": "TAP Air Portugal"}]}],
            "other_flights": [{"price": 90, "flights": [{"airline": "BA"}, {"airline": "BA"}]}],
            "price_insights": {"lowest_price": 64, "price_level": "low", "typical_price_range": [95, 160]},
            "search_metadata": {"google_flights_url": "https://www.google.com/travel/flights?x"}})

    return SerpApiGoogleFlights("k", client=httpx.Client(transport=httpx.MockTransport(handler)))


WATCH = {"name": "Lisbon April", "origins": ["LON"], "destinations": ["LIS"], "depart_from": "2027-04-01",
         "depart_to": "2027-04-30", "return_by": None, "trip": "return", "min_nights": 3, "max_nights": 5,
         "max_price": None, "direct_only": False, "enabled": True, "notes": ""}


def test_google_grade_and_slices():
    assert google_grade(80, "low", 100) == "great"
    assert google_grade(95, "typical", 100) == "good"
    assert google_grade(120, "low", None) == "good"
    assert google_grade(120, "typical", 100) is None
    assert len(slices(date(2027, 1, 1), date(2027, 3, 31))) == 2


def test_watch_check_via_google_and_budget():
    store = Store(":memory:")
    w = store.create_watch(WATCH)
    log: list = []
    g = fake_serpapi(log)
    sc = Scanner(store, NoFares(), today=lambda: TODAY, pause=0, google=g)

    res = sc.run(f"watch:{w['id']}")
    assert res.google_searches == 2 and len(log) == 2 and not res.errors
    offers = store.offers(watch_id=w["id"], order="price")
    assert [o["price"] for o in offers] == [64, 140, 150]
    best = offers[0]
    assert best["scope"] == f"google:{w['id']}" and best["source"] == "google"
    assert best["grade"] == "great" and best["google_low"] == 95 and best["google_level"] == "low"
    assert best["airline"] == "TAP Air Portugal" and best["transfers"] == 0 and best["interesting"] == 1
    assert store.usage("serpapi", TODAY) == {"month": 2, "today": 2}

    # An automatic scan soon after doesn't spend searches again (24h per trip).
    res2 = sc.run("watches")
    assert res2.google_searches == 0 and len(log) == 2
    assert store.offers(watch_id=w["id"])  # still there: not marked stale by the skipped check


def test_budget_spreads_and_skips():
    store = Store(":memory:")
    store.put_settings({"google_monthly_budget": 30})
    chk = GoogleChecker(store, fake_serpapi([]), today=lambda: TODAY)
    # 30 searches, 3 days left in November (28, 29, 30) -> 10 a day.
    assert chk.budget()["allowance_today"] == 10
    store.add_usage("serpapi", 9, TODAY)
    assert chk.budget()["allowance_today"] == 1
    w = store.create_watch({**WATCH, "destinations": ["LIS", "OPO"]})   # costs 4
    res = chk.run([w], store.get_settings())
    assert res.searches == 0 and res.skipped and "4 Google searches" in res.skipped[0]
    anywhere = store.create_watch({**WATCH, "destinations": []})
    assert "needs at least one destination" in chk.run([anywhere], store.get_settings()).skipped[0]
