"""Region areas, deal/explore filters, other sources' prices, the SerpApi estimate and scan skipping."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import httpx
import pytest
from conftest import AUTH, TOKEN
from fastapi.testclient import TestClient

from dealer import places
from dealer.api.app import create_app
from dealer.google_checks import GoogleChecker
from dealer.providers.base import Fare
from dealer.providers.serpapi import SerpApiGoogleFlights
from dealer.scoring import Score
from dealer.store import Store

DEP = date.today() + timedelta(days=40)


class NoFareProvider:
    name, cached = "none", False

    def search(self, q):
        return []


def fare(dest="BCN", price=80.0, source="travelpayouts", airport="STN", transfers=0, nights=4):
    return Fare(origin="LON", destination=dest, origin_airport=airport, destination_airport=dest,
                depart_date=DEP, return_date=DEP + timedelta(days=nights), price=price, transfers=transfers,
                return_transfers=transfers, source=source)


def seed(store: Store) -> None:
    great = Score(baseline=200, discount=0.6, samples=10, grade="great", new_low=False, history_days=9)
    plain = Score(baseline=None, discount=None, samples=0, grade=None, new_low=False, history_days=2)
    now = datetime.now().isoformat(timespec="seconds")
    store.upsert_offer("discover", None, fare("BCN", 80), great, False, now)                 # Spain & Portugal
    store.upsert_offer("discover", None, fare("BCN", 65, "ryanair", "LTN"), plain, False, now)  # same trip, live
    store.upsert_offer("discover", None, fare("TFS", 120, transfers=1), great, False, now)   # Canaries
    store.upsert_offer("discover", None, fare("OSL", 90, nights=12), plain, True, now)       # Nordics, under budget
    store.commit()


@pytest.fixture
def client():
    store = Store(":memory:")
    seed(store)
    with TestClient(create_app(store, NoFareProvider(), token=TOKEN, auto_scan=False), base_url="http://127.0.0.1") as c:
        yield c


def test_every_place_has_an_area_inside_its_region():
    for p in places.PLACES.values():
        assert places.subregion_of(p.code, p.country) in places.SUBREGIONS[p.region], p.code
    assert places.describe("TFS")["subregion"] == "Canaries & Atlantic islands"
    assert places.describe("MAD")["subregion"] == "Spain & Portugal"


def get(client, path, **params):
    return client.get(path, params=params, headers=AUTH).json()


def test_explore_filters_by_area_source_airport_and_direct(client):
    dest = lambda **p: sorted(d["destination"] for d in get(client, "/api/explore", **p)["destinations"])  # noqa: E731
    assert dest(region="Europe") == ["BCN", "OSL", "TFS"]
    assert dest(region="Canaries & Atlantic islands") == ["TFS"]
    assert dest(region="Nordics & Baltics") == ["OSL"]
    assert dest(direct=True) == ["BCN", "OSL"]
    assert dest(source="ryanair") == ["BCN"]
    assert dest(origin_airport="STN") == ["BCN", "OSL", "TFS"]
    assert dest(rated=True) == ["TFS"]  # BCN's cheapest fare (Ryanair) is unrated
    near = [d["destination"] for d in get(client, "/api/explore", sort="distance")["destinations"]]
    assert near == ["BCN", "OSL", "TFS"]


def test_alternative_prices_from_other_sources(client):
    bcn = [d for d in get(client, "/api/explore")["destinations"] if d["destination"] == "BCN"][0]
    assert bcn["source"] == "ryanair" and bcn["price"] == 65
    assert [(a["source"], a["price"]) for a in bcn["alts"]] == [("travelpayouts", 80)]
    osl = [d for d in get(client, "/api/explore")["destinations"] if d["destination"] == "OSL"][0]
    assert osl["alts"] == []


def test_deal_filters(client):
    ids = lambda **p: sorted(d["destination"] for d in get(client, "/api/deals", **p)["deals"])  # noqa: E731
    assert ids() == ["BCN", "OSL", "TFS"]
    assert ids(show="top") == ["BCN", "OSL", "TFS"]
    assert ids(show="rated") == ["BCN", "TFS"]
    assert ids(show="budget") == ["OSL"]
    assert ids(min_nights=10) == ["OSL"]
    assert ids(direct=True) == ["BCN", "OSL"]
    assert ids(region="Spain & Portugal") == ["BCN"]
    deal = get(client, "/api/deals", region="Spain & Portugal")["deals"][0]
    assert deal["history_days"] == 9 and deal["history_needed"] == 7 and deal["alts"][0]["source"] == "ryanair"


def test_google_estimate_counts_due_trips_within_budget():
    store = Store(":memory:")
    google = SerpApiGoogleFlights("k", client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500))))
    start = date.today() + timedelta(days=10)
    w = store.create_watch({"name": "Rome", "origins": ["LON"], "destinations": ["ROM"],
                            "depart_from": start.isoformat(), "depart_to": (start + timedelta(days=20)).isoformat(),
                            "trip": "return", "enabled": True})
    checker = GoogleChecker(store, google)
    assert checker.estimate([w]) == {"searches": 2, "trips": 1, "waiting": 0}  # 1 calendar + 1 insights
    store.put_kv(f"google_last:{w['id']}", datetime.now().isoformat())          # just checked: not due
    assert checker.estimate([w])["searches"] == 0
    assert google.calls == 0  # estimating never calls SerpApi


def test_scan_cli_skips_when_a_recent_scan_exists(tmp_path, monkeypatch, capsys):
    from dealer import cli

    db = tmp_path / "d.sqlite3"
    s = Store(db)
    sid = s.start_scan("all", (datetime.now() - timedelta(hours=10)).isoformat(timespec="seconds"))
    s.finish_scan(sid, "ok")
    s.close()
    monkeypatch.setattr("sys.argv", ["dealer-scan", "--db", str(db), "--skip-if-recent", "40"])
    with pytest.raises(SystemExit) as e:
        cli.scan_main()
    assert e.value.code == 0 and "Skipped" in capsys.readouterr().out


def test_google_says_when_it_returns_no_prices():
    store = Store(":memory:")
    empty = {"search_metadata": {"status": "Success"}, "prices": []}
    google = SerpApiGoogleFlights("k", client=httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"total_searches_left": 99} if "account" in r.url.path else empty))))
    start = date.today() + timedelta(days=10)
    w = store.create_watch({"name": "Gran Canaria", "origins": ["LON"], "destinations": ["LPA"],
                            "depart_from": start.isoformat(), "depart_to": (start + timedelta(days=20)).isoformat(),
                            "trip": "return", "enabled": True})
    res = GoogleChecker(store, google).run([w], store.get_settings(), forced=True)
    assert res.fares[w["id"]] == [] and res.searches == 1
    assert any("Google returned no prices" in n and "LPA" in n for n in res.skipped)
    assert store.usage("serpapi", date.today())["month"] == 1  # the empty search still counts
