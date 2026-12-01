from __future__ import annotations

import time
from datetime import date, timedelta

import pytest
from conftest import AUTH, TOKEN
from fastapi.testclient import TestClient

from dealer.api.app import create_app
from dealer.providers.demo import DemoProvider
from dealer.store import Store


@pytest.fixture
def client():
    app = create_app(Store(":memory:"), DemoProvider(per_dest=4), token=TOKEN, auto_scan=False)
    with TestClient(app, base_url="http://127.0.0.1") as c:
        yield c


def test_contract_guard(client):
    assert client.get("/health").json()["app"] == "dealer"
    assert client.get("/api/status").status_code == 401
    assert client.get("/api/status", headers={"X-Hub-Token": "nope"}).status_code == 401
    assert client.get("/api/status", headers={**AUTH, "Host": "evil.example"}).status_code == 421
    st = client.get("/api/status", headers=AUTH).json()
    assert st["demo"] is True and st["live_check"] is False and st["keys"]["travelpayouts"] in (True, False)


def _watch(**kw):
    start = date.today() + timedelta(days=30)
    return {"name": "Rome long weekend", "destinations": ["rom"], "depart_from": start.isoformat(),
            "depart_to": (start + timedelta(days=45)).isoformat(), "min_nights": 2, "max_nights": 4,
            "max_price": 90, **kw}


def test_watch_crud_and_validation(client):
    r = client.post("/api/watches", json=_watch(), headers=AUTH)
    assert r.status_code == 201
    w = r.json()["watch"]
    assert w["destinations"] == ["ROM"] and w["origins"] == ["LON"] and w["enabled"] is True
    bad = client.post("/api/watches", json=_watch(destinations=["ROMA"]), headers=AUTH)
    assert bad.status_code == 422
    back = client.post("/api/watches", json=_watch(depart_to="2020-01-01"), headers=AUTH)
    assert back.status_code == 422
    r = client.put(f"/api/watches/{w['id']}", json=_watch(name="Rome", max_price=60), headers=AUTH)
    assert r.json()["watch"]["max_price"] == 60
    listed = client.get("/api/watches", headers=AUTH).json()["watches"]
    assert listed[0]["destination_names"] == ["Rome"]
    assert client.delete(f"/api/watches/{w['id']}", headers=AUTH).json()["ok"]
    assert client.get("/api/watches", headers=AUTH).json()["watches"] == []


def test_scan_end_to_end(client):
    client.post("/api/watches", json=_watch(), headers=AUTH)
    client.put("/api/settings", json={"discover_months": 2}, headers=AUTH)
    assert client.post("/api/scan", json={"scope": "all"}, headers=AUTH).status_code == 202
    for _ in range(200):
        st = client.get("/api/scan", headers=AUTH).json()["scan"]
        if st["status"] != "running":
            break
        time.sleep(0.05)
    assert st["status"] == "ok", st

    dests = client.get("/api/explore", headers=AUTH).json()["destinations"]
    assert dests and dests == sorted(dests, key=lambda d: d["price"])
    assert len({d["destination"] for d in dests}) == len(dests)
    assert all(d["destination_name"] for d in dests)

    offers = client.get("/api/offers", params={"watch_id": 1}, headers=AUTH).json()["offers"]
    assert offers and all(o["destination"] == "ROM" and 2 <= o["nights"] <= 4 for o in offers)

    deals = client.get("/api/deals", headers=AUTH).json()["deals"]
    if deals:
        oid = deals[0]["id"]
        assert client.post(f"/api/offers/{oid}/status", json={"status": "dismissed"}, headers=AUTH).json()["ok"]
        assert oid not in [d["id"] for d in client.get("/api/deals", headers=AUTH).json()["deals"]]
    route = offers[0]["route"]
    assert client.get("/api/history", params={"route": route}, headers=AUTH).json()["daily"]
    assert client.post(f"/api/offers/{offers[0]['id']}/live", headers=AUTH).status_code == 409


def test_settings_validation(client):
    s = client.put("/api/settings", json={"discover_max_price": 150, "origins": ["stn", "lgw"]}, headers=AUTH)
    assert s.json()["settings"]["origins"] == ["STN", "LGW"]
    assert client.put("/api/settings", json={"discover_max_price": None}, headers=AUTH).json()[
        "settings"]["discover_max_price"] is None
    assert client.put("/api/settings", json={"great_discount": 0.1}, headers=AUTH).status_code == 422
    assert client.post("/api/scan", json={"scope": "nonsense"}, headers=AUTH).status_code == 422


def test_contract_v1_token_origins_and_headers():
    store = Store(":memory:")
    with pytest.raises(ValueError):
        create_app(store, DemoProvider(), token="short", auto_scan=False)
    hub = "http://127.0.0.1:47000"
    app = create_app(store, DemoProvider(), token=TOKEN, origins=[hub], auto_scan=False)
    with TestClient(app, base_url="http://127.0.0.1") as c:
        assert c.get(f"/api/status?token={TOKEN}").status_code == 401  # header only, never in a URL
        r = c.get("/api/status", headers={**AUTH, "Origin": hub})
        assert r.status_code == 200 and r.headers["access-control-allow-origin"] == hub
        assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
        assert f"frame-ancestors 'self' {hub}" in r.headers["content-security-policy"]
        other = c.get("/api/status", headers={**AUTH, "Origin": "http://127.0.0.1:9999"})
        assert "access-control-allow-origin" not in other.headers
        pre = c.options("/api/status", headers={"Origin": hub, "Access-Control-Request-Method": "GET",
                                                "Access-Control-Request-Headers": "x-hub-token"})
        assert pre.status_code == 200
        assert c.get("/docs", headers=AUTH).status_code == 404 and c.get("/health").status_code == 200
    # No origins: same origin only, so no CORS at all.
    with TestClient(create_app(store, DemoProvider(), token=TOKEN, auto_scan=False), base_url="http://127.0.0.1") as c:
        r = c.get("/api/status", headers={**AUTH, "Origin": hub})
        assert "access-control-allow-origin" not in r.headers and "frame-ancestors 'self'" in r.headers["content-security-policy"]
