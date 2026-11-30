from __future__ import annotations

from datetime import date

import httpx

from dealer.providers.base import FareQuery
from dealer.providers.ryanair import RyanairFares, parse_fares
from dealer.scanner import Scanner
from dealer.store import Store

TODAY = date(2026, 11, 30)


def leg(arr: str, when: str, value: float, mac: str | None = None, flight: str = "FR1") -> dict:
    city = {"code": "X", "countryCode": "xx", "name": "X"}
    if mac:
        city["macCode"] = mac
    return {"departureAirport": {"iataCode": "STN", "city": {"code": "LONDON", "macCode": "LON"}},
            "arrivalAirport": {"iataCode": arr, "name": arr, "city": city},
            "departureDate": when, "price": {"value": value, "currencyCode": "GBP"}, "flightNumber": flight}


# Same shape as the real roundTripFares response (checked 2026-11-30).
ROUND = {"arrivalAirportCategories": None, "size": 3, "nextPage": 1, "fares": [
    {"outbound": leg("BGY", "2027-03-06T13:00:00", 16.07), "inbound": leg("STN", "2027-03-09T22:10:00", 16.71),
     "summary": {"price": {"value": 32.78, "currencyCode": "GBP"}, "tripDurationDays": 3}},
    {"outbound": leg("BCN", "2027-03-08T06:00:00", 20.0, mac="BAR"), "inbound": leg("STN", "2027-03-13T21:00:00", 19.98),
     "summary": {"price": {"value": 39.98, "currencyCode": "GBP"}}},
    {"outbound": leg("LIS", "2027-03-10T06:00:00", 25.0), "inbound": leg("STN", "2027-03-14T21:00:00", 24.0),
     "summary": {}},  # no summary price: add the legs
]}
ONEWAY = {"fares": [{"outbound": leg("EDI", "2027-03-07T07:40:00", 16.07), "summary": {"price": {"value": 16.07}}},
                    {"outbound": {"arrivalAirport": {}}, "summary": {}}]}  # junk is skipped


def test_parse_real_shape():
    rt = parse_fares(ROUND, "STN")
    assert [(f.destination, f.destination_airport, f.nights, f.price) for f in rt] == [
        ("MIL", "BGY", 3, 32.78), ("BCN", "BCN", 5, 39.98), ("LIS", "LIS", 4, 49.0)]
    assert rt[0].source == "ryanair" and rt[0].origin == "LON" and rt[0].transfers == 0
    assert "originIata=STN" in rt[0].link and "dateIn=2027-03-09" in rt[0].link
    [ow] = parse_fares(ONEWAY, "STN")
    assert ow.return_date is None and ow.destination == "EDI"


def fake(log: list):
    def handler(req: httpx.Request):
        p = dict(req.url.params)
        log.append((req.url.path.rsplit("/", 1)[-1], p["departureAirportIataCode"], p.get("durationFrom")))
        assert "Dealer" in req.headers["user-agent"]
        return httpx.Response(200, json=ROUND if "roundTrip" in req.url.path else ONEWAY)
    return RyanairFares(client=httpx.Client(transport=httpx.MockTransport(handler)), today=lambda: TODAY)


def test_search_memo_and_destination_filter():
    log: list = []
    r = fake(log)
    cfg = {"ryanair_enabled": True, "ryanair_airports": ["STN", "LTN"]}
    q = FareQuery(origin="LON", depart="2027-03", min_nights=3, max_nights=5)
    assert r.enabled(cfg) and r.supports(q, cfg) and not r.supports(FareQuery(origin="DUB", depart="2027-03"), cfg)
    assert len(r.search(q, cfg)) == 6  # 3 fares x 2 airports
    assert log == [("roundTripFares", "STN", "3"), ("roundTripFares", "LTN", "3")]
    # The same window again (e.g. a trip to Lisbon) is answered from the memo.
    lis = r.search(FareQuery(origin="LON", depart="2027-03", destination="LIS", min_nights=3, max_nights=5), cfg)
    assert len(log) == 2 and {f.destination for f in lis} == {"LIS"}
    assert r.search(FareQuery(origin="LON", depart="2026-10"), cfg) == []  # month already over


class NoFares:
    name = "fixed"
    cached = True

    def search(self, q):
        return []


def test_scanner_adds_ryanair_only_when_enabled():
    store = Store(":memory:")
    log: list = []
    sc = Scanner(store, NoFares(), today=lambda: TODAY, pause=0, extras=[fake(log)])
    store.put_settings({"discover_months": 1})
    assert sc.run("discover").fares == 0 and log == []
    store.put_settings({"ryanair_enabled": True, "ryanair_airports": ["STN"], "discover_months": 5})
    res = sc.run("discover")
    assert res.errors == [] and res.fares == 3
    assert {o["source"] for o in store.offers(scope="discover")} == {"ryanair"}
