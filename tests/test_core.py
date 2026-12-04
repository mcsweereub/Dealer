from __future__ import annotations

from datetime import date, timedelta

import httpx
import pytest

from dealer.providers.base import Fare, FareQuery, ProviderError
from dealer.providers.duffel import DuffelPricer
from dealer.providers.travelpayouts import TravelpayoutsProvider, parse_item
from dealer.scanner import Scanner, months_between, plan_watch
from dealer.scoring import score_price
from dealer.store import Store

TODAY = date(2026, 11, 28)


def hist(prices, depart=date(2027, 3, 10), seen=date(2026, 11, 20)):
    # Observed every other day, so the history spans more than the week a verdict needs.
    return [(depart, seen - timedelta(days=2 * i), p) for i, p in enumerate(prices)]


def test_no_verdict_without_enough_history():
    s = score_price(50, date(2027, 3, 12), hist([100, 100]), TODAY)
    assert s.grade is None and s.baseline is None and s.samples == 2


def test_grades_against_median():
    h = hist([100, 110, 90, 100, 105, 95])
    assert score_price(55, date(2027, 3, 12), h, TODAY).grade == "great"
    assert score_price(72, date(2027, 3, 12), h, TODAY).grade == "good"
    s = score_price(95, date(2027, 3, 12), h, TODAY)
    assert s.grade is None and s.baseline == 100 and s.new_low is False
    assert score_price(80, date(2027, 3, 12), h, TODAY).new_low is True


def test_no_verdict_until_history_spans_a_week():
    same_day = [(date(2027, 3, 10), date(2026, 11, 27), p) for p in [100, 110, 90, 100, 105, 95]]
    s = score_price(50, date(2027, 3, 12), same_day, TODAY)
    assert s.grade is None and s.baseline == 100 and s.history_days == 1 and s.new_low is False
    week = [(d, seen - timedelta(days=6), p) for d, seen, p in same_day]
    s = score_price(50, date(2027, 3, 12), same_day + week, TODAY)
    assert s.grade == "great" and s.history_days == 7


def test_same_month_baseline_preferred_when_enough():
    summer = hist([300] * 6, depart=date(2027, 8, 1))
    winter = hist([100] * 6, depart=date(2027, 1, 20))
    assert score_price(200, date(2027, 8, 5), summer + winter, TODAY).grade == "good"
    assert score_price(200, date(2027, 1, 22), summer + winter, TODAY).grade is None


def test_months_between():
    assert months_between(date(2026, 11, 28), date(2027, 2, 1)) == ["2026-11", "2026-12", "2027-01", "2027-02"]


# --- Travelpayouts --------------------------------------------------------------------------

V3_ITEM = {"origin": "LON", "destination": "BCN", "origin_airport": "STN", "destination_airport": "BCN",
           "price": 38, "airline": "FR", "flight_number": "8432", "departure_at": "2027-03-12T06:30:00+00:00",
           "return_at": "2027-03-15T21:10:00+00:00", "transfers": 0, "return_transfers": 0, "duration": 270,
           "link": "/search/LON1203BCN15031?t=abc"}


def test_parse_v3_item():
    f = parse_item(V3_ITEM, "gbp")
    assert f and f.origin == "LON" and f.origin_airport == "STN" and f.price == 38.0
    assert f.depart_date == date(2027, 3, 12) and f.nights == 3 and f.currency == "GBP"
    assert f.link.startswith("https://www.aviasales.com/search/")


def test_parse_v2_style_item_and_garbage():
    f = parse_item({"origin": "LON", "destination": "CDG", "value": 70, "depart_date": "2027-01-04",
                    "return_date": "2027-01-06", "number_of_changes": 1}, "gbp")
    assert f and f.destination == "PAR" and f.transfers == 1 and "google.com/travel" in f.link
    assert parse_item({"origin": "LON"}, "gbp") is None


def _tp(handler):
    return TravelpayoutsProvider("tok", client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_travelpayouts_request_and_errors():
    seen = {}

    def ok(req: httpx.Request):
        seen.update(dict(req.url.params), token=req.headers.get("x-access-token"))
        return httpx.Response(200, json={"success": True, "currency": "gbp", "data": [V3_ITEM, {"junk": 1}]})

    fares = _tp(ok).search(FareQuery(origin="LON", depart="2027-03"))
    assert len(fares) == 1 and seen["token"] == "tok" and seen["departure_at"] == "2027-03"
    assert "destination" not in seen and seen["one_way"] == "false"

    with pytest.raises(ProviderError, match="token"):
        _tp(lambda r: httpx.Response(401)).search(FareQuery(origin="LON", depart="2027-03"))


def test_duffel_picks_cheapest_offer():
    def handler(req):
        assert req.headers["Duffel-Version"] == "v2"
        return httpx.Response(201, json={"data": {"offers": [
            {"total_amount": "120.50", "total_currency": "GBP", "owner": {"name": "BA"},
             "slices": [{"segments": [{}]}, {"segments": [{}]}]},
            {"total_amount": "99.00", "total_currency": "GBP", "owner": {"name": "Vueling"},
             "slices": [{"segments": [{}, {}]}, {"segments": [{}]}]}]}})

    o = DuffelPricer("t", client=httpx.Client(transport=httpx.MockTransport(handler))).cheapest(
        "LGW", "BCN", date(2027, 3, 1), date(2027, 3, 4))
    assert o and o.price == 99.0 and o.airline == "Vueling" and o.transfers == 1


# --- watches & scanning ---------------------------------------------------------------------

WATCH = {"id": 7, "name": "Lisbon spring", "origins": ["LGW", "STN"], "destinations": ["LIS"],
         "depart_from": "2027-04-01", "depart_to": "2027-05-15", "return_by": "2027-05-20", "trip": "return",
         "min_nights": 3, "max_nights": 5, "max_price": 80, "direct_only": True, "enabled": True}


def fare(**kw) -> Fare:
    base = dict(origin="LON", destination="LIS", origin_airport="LGW", destination_airport="LIS",
                depart_date=date(2027, 4, 10), return_date=date(2027, 4, 14), price=70.0, transfers=0)
    return Fare(**{**base, **kw})


def test_plan_watch_queries_and_filters():
    p = plan_watch(WATCH, TODAY)
    assert p and len(p.queries) == 2 * 1 * 2  # 2 origins x 1 destination x Apr+May
    assert p.accept(fare()) and p.under_budget(fare())
    assert not p.accept(fare(origin_airport="LHR"))
    assert not p.accept(fare(return_date=date(2027, 4, 20)))          # 10 nights
    assert not p.accept(fare(depart_date=date(2027, 5, 18), return_date=date(2027, 5, 21)))
    assert not p.accept(fare(transfers=1))
    assert not p.accept(fare(return_date=None))
    assert not p.under_budget(fare(price=95))
    assert plan_watch({**WATCH, "depart_to": "2026-10-01", "depart_from": "2026-09-01"}, TODAY) is None


class FixedProvider:
    name = "fixed"
    cached = True

    def __init__(self, fares):
        self.fares = fares

    def search(self, q):
        return list(self.fares)


def test_scan_scores_and_deactivates():
    store = Store(":memory:")
    common = [fare(depart_date=date(2027, 4, d), return_date=date(2027, 4, d + 4), price=100.0)
              for d in range(1, 9)]
    cheap = fare(depart_date=date(2027, 4, 20), return_date=date(2027, 4, 24), price=50.0)
    store.put_settings({"discover_months": 6, "min_history_days": 1})  # scoring here, not the week's wait
    sc = Scanner(store, FixedProvider([*common, cheap]), today=lambda: TODAY, pause=0)
    res = sc.run("discover")
    assert res.fares == 9 and res.deals == 1
    deal = store.offers(scope="discover", interesting=True)[0]
    assert deal["price"] == 50 and deal["grade"] == "great" and deal["status"] == "new"

    sc.provider = FixedProvider(common)  # the cheap fare disappears
    sc.run("discover")
    assert store.offers(scope="discover", interesting=True) == []
