from __future__ import annotations

from datetime import date, datetime, timedelta

from conftest import AUTH, TOKEN
from fastapi.testclient import TestClient

from dealer.api.app import create_app
from dealer.notify import Notifier, in_quiet_hours
from dealer.providers.base import Fare
from dealer.providers.demo import DemoProvider
from dealer.scoring import Score
from dealer.store import Store

DEP = date.today() + timedelta(days=30)


def at(h: int, m: int = 0) -> datetime:
    return datetime(2026, 11, 30, h, m)


def test_in_quiet_hours_wraps_midnight():
    cfg = {"quiet_enabled": True, "quiet_start": "22:00", "quiet_end": "07:00"}
    assert in_quiet_hours(cfg, at(23)) and in_quiet_hours(cfg, at(3)) and in_quiet_hours(cfg, at(22))
    assert not in_quiet_hours(cfg, at(7)) and not in_quiet_hours(cfg, at(12))
    day = {"quiet_enabled": True, "quiet_start": "13:00", "quiet_end": "14:30"}
    assert in_quiet_hours(day, at(14, 29)) and not in_quiet_hours(day, at(14, 30))
    assert not in_quiet_hours({**cfg, "quiet_enabled": False}, at(23))
    assert not in_quiet_hours({**cfg, "quiet_start": "bad"}, at(23))


def great(store: Store, dest: str, price: float) -> None:
    f = Fare(origin="LON", destination=dest, origin_airport="LGW", destination_airport=dest, depart_date=DEP,
             return_date=DEP + timedelta(days=3), price=price, link=f"https://x.test/{dest}")
    store.upsert_offer("discover", None, f, Score(100, .5, 10, "great", True), False, "2026-11-30T12:00:00")
    store.commit()


def test_held_overnight_then_one_summary():
    store = Store(":memory:")
    store.put_settings({"quiet_enabled": True})
    clock = {"now": at(23)}
    sent: list[tuple] = []
    n = Notifier(store, send=lambda t, b, link: sent.append((t, b, link)), now=lambda: clock["now"])
    n.collect()  # baseline
    great(store, "ROM", 25)
    assert len(n.collect()) == 1 and sent == []  # stored, not shown
    assert store.notifications_unread() == 1 and len(store.undelivered_notifications()) == 1
    great(store, "PAR", 30)
    n.collect()
    clock["now"] = at(6, 59)
    assert n.flush() == 0 and sent == []
    clock["now"] = at(7, 0)
    assert n.flush() == 2
    [(title, body, _)] = sent
    assert title == "Dealer: 2 deals during quiet hours" and "Rome £25" in body and "Paris £30" in body
    assert n.flush() == 0 and len(sent) == 1
    # Daytime alerts go straight out.
    great(store, "MAD", 20)
    n.collect()
    assert sent[-1][0] == "Dealer: Madrid £20"


def test_api_quiet_settings_and_status():
    store = Store(":memory:")
    n = Notifier(store, send=None, now=lambda: at(23))
    app = create_app(store, DemoProvider(), auto_scan=False, token=TOKEN, notifier=n)
    with TestClient(app, base_url="http://127.0.0.1", headers=AUTH) as c:
        assert c.put("/api/settings", json={"quiet_start": "25:00"}).status_code == 422
        s = c.put("/api/settings", json={"quiet_enabled": True, "quiet_start": "21:30", "quiet_end": "06:45"}).json()
        assert s["settings"]["quiet_start"] == "21:30"
        alerts = c.get("/api/status").json()["alerts"]
        assert alerts["quiet_now"] is True and alerts["held"] == 0
