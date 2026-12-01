from __future__ import annotations

import time
from datetime import date, datetime, timedelta

from conftest import AUTH, TOKEN
from fastapi.testclient import TestClient

from dealer.api.app import create_app
from dealer.feeds import FeedItem
from dealer.notify import Notifier
from dealer.providers.base import Fare
from dealer.providers.demo import DemoProvider
from dealer.scoring import Score
from dealer.store import Store

NOW = "2026-11-30T12:00:00"
FUTURE = (date.today() + timedelta(days=60))


def fare(dest: str, price: float, depart: date = FUTURE) -> Fare:
    return Fare(origin="LON", destination=dest, origin_airport="LGW", destination_airport=dest,
                depart_date=depart, return_date=depart + timedelta(days=4), price=price, currency="GBP",
                airline="TP", flight_number=None, transfers=0, return_transfers=0, duration_min=None,
                link=f"https://example.com/{dest}", source="travelpayouts")


def great() -> Score:
    return Score(baseline=100, discount=0.5, samples=10, grade="great", new_low=True)


def plain() -> Score:
    return Score(baseline=100, discount=0.0, samples=10, grade=None, new_low=False)


def post(guid: str, dest: str | None, origin: str = "london") -> FeedItem:
    return FeedItem(guid=guid, feed="Fly4free", title=f"London to {dest} for £99", link=f"https://f/{guid}",
                    published_at=None, summary="", price=99, currency="GBP", origin_match=origin, destination=dest)


def setup():
    store = Store(":memory:")
    sent: list[tuple] = []
    n = Notifier(store, send=lambda t, b, link: sent.append((t, b, link)))
    w = store.create_watch({"name": "Lisbon spring", "origins": ["LON"], "destinations": ["LIS"],
                            "depart_from": date.today().isoformat(),
                            "depart_to": (date.today() + timedelta(days=200)).isoformat(),
                            "trip": "return", "max_price": 80, "enabled": True})
    return store, n, sent, w


def test_baseline_then_alerts_and_toast():
    store, n, sent, w = setup()
    store.upsert_offer("discover", None, fare("BCN", 30), great(), False, NOW)
    store.commit()
    assert n.collect() == [] and sent == []  # first run only sets the baseline

    store.upsert_offer(f"watch:{w['id']}", w["id"], fare("LIS", 60), plain(), True, NOW)  # under budget
    store.upsert_offer("discover", None, fare("ROM", 25), great(), False, NOW)
    store.upsert_offer("discover", None, fare("PAR", 90), Score(100, .3, 10, "good", False), False, NOW)
    store.commit()
    alerts = n.collect()
    assert [a["kind"] for a in alerts] == ["watch", "discover"]  # good discover deals don't alert
    assert alerts[0]["title"] == "Lisbon £60" and "under your budget" in alerts[0]["body"]
    assert "Lisbon spring" in alerts[0]["body"]
    assert len(sent) == 1 and sent[0][0] == "Dealer: 2 new deals"
    assert n.collect() == []  # nothing new
    assert store.notifications_unread() == 2

    # The same Rome fare 10% cheaper becomes "new" again and alerts again.
    store.upsert_offer("discover", None, fare("ROM", 22), great(), False, NOW)
    store.commit()
    [again] = n.collect()
    assert again["title"] == "Rome £22" and sent[-1][2] == "https://example.com/ROM"


def test_spotted_alerts_follow_setting():
    store, n, sent, _ = setup()
    n.collect()  # baseline
    store.upsert_feed_items([post("a", "LIS"), post("b", "BKK"), post("c", "LIS", origin="other")], NOW)
    alerts = n.collect()
    assert [a["title"][:30] for a in alerts] == ["Spotted for “Lisbon spring”: L"]

    store.put_settings({"notify_spotted": "london"})
    store.upsert_feed_items([post("d", "BKK"), post("e", None)], NOW)
    assert len(n.collect()) == 2

    store.put_settings({"notify_enabled": False})
    store.upsert_feed_items([post("f", "LIS")], NOW)
    assert n.collect() == []
    store.put_settings({"notify_enabled": True})
    assert n.collect() == []  # turning alerts back on doesn't replay what came in meanwhile


def test_toast_failure_is_recorded_not_raised():
    store = Store(":memory:")

    def boom(*_a):
        raise OSError("no toasts here")

    n = Notifier(store, send=boom)
    assert n.send_safely("t", "b", None) is False and "no toasts here" in n.last_error


def test_notifications_api():
    store, n, sent, w = setup()
    app = create_app(store, DemoProvider(), auto_scan=False, token=TOKEN, notifier=n)
    with TestClient(app, base_url="http://127.0.0.1", headers=AUTH) as c:
        n.collect()
        store.upsert_offer(f"watch:{w['id']}", w["id"], fare("LIS", 50), plain(), True, NOW)
        store.commit()
        n.collect()
        r = c.get("/api/notifications").json()
        assert r["unread"] == 1 and r["notifications"][0]["kind"] == "watch"
        last = r["notifications"][0]["id"]
        assert c.get(f"/api/notifications?after={last}").json()["notifications"] == []
        assert c.get("/api/status").json()["alerts"]["unread"] == 1
        assert c.post("/api/notifications/read", json={}).json()["updated"] == 1
        assert c.post("/api/notifications/test").json()["ok"] and sent[-1][0] == "Dealer: test alert"
        assert c.put("/api/settings", json={"notify_spotted": "bogus"}).status_code == 422


def test_scan_job_triggers_collect():
    store = Store(":memory:")
    calls: list[str] = []
    n = Notifier(store, send=lambda *a: calls.append("toast"))
    n.collect = lambda: calls.append("collect") or []  # type: ignore[method-assign]
    app = create_app(store, DemoProvider(per_dest=2), auto_scan=False, token=TOKEN, notifier=n)
    with TestClient(app, base_url="http://127.0.0.1", headers=AUTH) as c:
        c.post("/api/scan", json={"scope": "discover"})
        deadline = datetime.now() + timedelta(seconds=60)
        while c.get("/api/scan").json()["scan"]["status"] == "running" and datetime.now() < deadline:
            time.sleep(0.2)
        time.sleep(0.2)  # on_done runs just after the state flips
        assert "collect" in calls
