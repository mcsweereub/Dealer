"""Demo fares only when no fare key is set, and never left mixed in with real data."""

from __future__ import annotations

from datetime import date

import pytest

from dealer import providers
from dealer.providers.base import Fare
from dealer.scoring import Score
from dealer.store import Store, route_key

KEYS = ("TRAVELPAYOUTS_TOKEN", "SERPAPI_KEY", "DUFFEL_TOKEN", "DEALER_PROVIDER")


@pytest.fixture
def env(monkeypatch):
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)
    return monkeypatch


@pytest.mark.parametrize(("key", "expected"), [
    (None, "demo"), ("TRAVELPAYOUTS_TOKEN", "travelpayouts"), ("SERPAPI_KEY", "none"), ("DUFFEL_TOKEN", "none")])
def test_demo_only_without_any_key(env, key, expected):
    if key:
        env.setenv(key, "x" * 20)
    p = providers.from_env()
    assert p.name == expected
    if expected == "none":
        assert p.search(providers.FareQuery(origin="LON", depart="2027-03")) == []


def fare(source: str, dest: str = "BCN") -> Fare:
    return Fare(origin="LON", destination=dest, origin_airport="STN", destination_airport=dest,
                depart_date=date(2027, 3, 10), return_date=date(2027, 3, 14), price=80, source=source)


def test_purge_removes_demo_fares_history_and_alerts():
    s = Store(":memory:")
    score = Score(baseline=None, discount=None, samples=0, grade=None, new_low=False)
    for f in (fare("demo"), fare("travelpayouts", "LIS")):
        s.upsert_offer("discover", None, f, score, under_budget=True, now="2026-12-01T10:00:00")
    s.record_observations([fare("demo"), fare("travelpayouts", "LIS")], date(2026, 12, 1))
    s.commit()
    demo_id = next(o["id"] for o in s.offers() if o["source"] == "demo")
    s.add_notifications([{"kind": "deal", "ref": f"offer:{demo_id}", "title": "t", "body": "b"}])

    assert s.purge_demo() == 1
    assert [o["source"] for o in s.offers()] == ["travelpayouts"]
    assert s.history(route_key("LON", "BCN", False), date(2026, 1, 1)) == []
    assert len(s.history(route_key("LON", "LIS", False), date(2026, 1, 1))) == 1
    assert s.notifications() == []
