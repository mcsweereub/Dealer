from __future__ import annotations

import smtplib
from datetime import date, timedelta

from conftest import AUTH, TOKEN
from fastapi.testclient import TestClient

from dealer.api.app import create_app
from dealer.notify import Notifier, SmtpConfig, SmtpMailer, email_for
from dealer.providers.base import Fare
from dealer.providers.demo import DemoProvider
from dealer.scoring import Score
from dealer.store import Store

NOW = "2026-11-30T12:00:00"
DEP = date.today() + timedelta(days=30)


class FakeMailer:
    sender = "me@example.com"

    def __init__(self, fail: bool = False):
        self.sent: list[tuple] = []
        self.fail = fail

    def send(self, to, subject, text, html):
        if self.fail:
            raise RuntimeError("email not sent (connection refused)")
        self.sent.append((to, subject, text, html))


def great_offer(store: Store, dest: str, price: float) -> None:
    f = Fare(origin="LON", destination=dest, origin_airport="LGW", destination_airport=dest, depart_date=DEP,
             return_date=DEP + timedelta(days=3), price=price, link=f"https://x.test/{dest}?a=1&b=2")
    store.upsert_offer("discover", None, f, Score(100, .5, 10, "great", True), False, NOW)
    store.commit()


def test_email_content_escapes_and_links():
    alerts = [{"kind": "spotted", "title": "Spotted: <b>£99</b> & more", "body": "Fly4free", "link": "https://a.test/?x=1&y=2"},
              {"kind": "discover", "title": "Rome £25", "body": "great deal", "link": None}]
    subject, text, html = email_for(alerts)
    assert subject == "Dealer: 2 new deals"
    assert "Spotted: <b>£99</b> & more" in text and "https://a.test/?x=1&y=2" in text
    assert "&lt;b&gt;£99&lt;/b&gt; &amp; more" in html and 'href="https://a.test/?x=1&amp;y=2"' in html
    assert email_for(alerts[1:])[0] == "Dealer: Rome £25"


def test_collect_emails_when_enabled():
    store = Store(":memory:")
    mailer = FakeMailer()
    n = Notifier(store, send=None, mailer=mailer)
    n.collect()  # baseline
    great_offer(store, "ROM", 25)
    n.collect()
    assert mailer.sent == []  # email is off by default
    store.put_settings({"notify_email": True})
    great_offer(store, "PAR", 30)
    n.collect()
    [(to, subject, text, _)] = mailer.sent
    assert to == "me@example.com" and subject == "Dealer: Paris £30" and "https://x.test/PAR" in text
    store.put_settings({"notify_email_to": "other@example.org"})
    great_offer(store, "MAD", 20)
    n.collect()
    assert mailer.sent[-1][0] == "other@example.org"


def test_failure_recorded_and_no_mailer():
    store = Store(":memory:")
    store.put_settings({"notify_email": True})
    n = Notifier(store, send=None, mailer=FakeMailer(fail=True))
    alert = [{"kind": "watch", "title": "t", "body": "b", "link": None}]
    assert n.email_safely(alert, store.get_settings()) is False and "connection refused" in n.last_email_error
    n2 = Notifier(store, send=None, mailer=None)
    assert n2.email_safely(alert, store.get_settings()) is False and ".env" in n2.last_email_error


def test_smtp_errors_hide_password(monkeypatch):
    class Boom:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def login(self, user, password):
            raise smtplib.SMTPAuthenticationError(535, f"bad {password}".encode())

    monkeypatch.setattr(smtplib, "SMTP_SSL", Boom)
    m = SmtpMailer(SmtpConfig("smtp.example.com", 465, "me@example.com", "pw-9z8y7x"))
    try:
        m.send("me@example.com", "s", "t", "<p>h</p>")
    except RuntimeError as e:
        assert "pw-9z8y7x" not in str(e) and "login failed" in str(e)
    else:
        raise AssertionError("expected failure")


def test_api_email_test_and_validation():
    store = Store(":memory:")
    mailer = FakeMailer()
    app = create_app(store, DemoProvider(), auto_scan=False, token=TOKEN, notifier=Notifier(store, send=None, mailer=mailer))
    with TestClient(app, base_url="http://127.0.0.1", headers=AUTH) as c:
        r = c.post("/api/notifications/test", json={"channel": "email"}).json()
        assert r["ok"] and r["to"] == "me@example.com" and "test email" in mailer.sent[0][2]
        assert c.get("/api/status").json()["alerts"]["email_ready"] is True
        assert c.put("/api/settings", json={"notify_email_to": "nope"}).status_code == 422
        assert c.put("/api/settings", json={"notify_email_to": " a@b.co "}).json()["settings"]["notify_email_to"] == "a@b.co"
