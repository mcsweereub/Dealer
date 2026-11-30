"""Alerts: new deals on your trips, great discovered deals, and spotted posts worth a look.

After each scan / feed poll, `Notifier.collect()` picks what's new since last time, stores it as
notifications (the hub or the UI can read them from /api/notifications) and shows one Windows
toast per batch. Everything that was new at the time is marked as notified, so changing the
settings later never replays old deals.

The first collect on a fresh database only sets a baseline (no alerts): otherwise the very first
discovery sweep would announce every cheap fare at once.
"""

from __future__ import annotations

import html
import os
import smtplib
import ssl
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time
from email.message import EmailMessage
from typing import Any
from xml.sax.saxutils import escape, quoteattr

from . import places

KV_BASELINE = "notify_baseline"
MAX_ROWS = 20  # per batch; the rest is summarised as "and N more"

Sender = Callable[[str, str, str | None], None]


def _price(v: float, cur: str | None) -> str:
    sym = {"GBP": "£", "EUR": "€", "USD": "$"}.get((cur or "GBP").upper())
    return f"{sym}{v:,.0f}" if sym else f"{v:,.0f} {cur}"


def _day(iso: str | None) -> str:
    return date.fromisoformat(iso).strftime("%a %d %b").replace(" 0", " ") if iso else ""


def offer_alert(o: dict[str, Any], watch_names: dict[int, str]) -> dict[str, Any]:
    name = places.describe(o["destination"])["name"]
    when = _day(o["depart_date"]) + (f" → {_day(o['return_date'])}" if o["return_date"] else " one way")
    fp = o.get("first_price")
    why = ("great deal" if o["grade"] == "great" else "good deal" if o["grade"] == "good"
           else "under your budget" if o["under_budget"]
           else f"down {round((1 - o['price'] / fp) * 100)}% since first seen" if fp and o["price"] < fp else "deal")
    if o["watch_id"]:
        kind, extra = "watch", f" · for “{watch_names.get(o['watch_id'], 'your trip')}”"
    else:
        kind, extra = "discover", ""
    return {"kind": kind, "ref": f"offer:{o['id']}", "link": o["link"],
            "title": f"{name} {_price(o['price'], o['currency'])}",
            "body": f"{when} · {why}{extra}"}


def feed_alert(i: dict[str, Any], trip: str | None) -> dict[str, Any]:
    price = f" · {_price(i['price'], i['currency'])}" if i.get("price") is not None else ""
    return {"kind": "spotted", "ref": f"spotted:{i['id']}", "link": i["link"],
            "title": f"Spotted{' for “' + trip + '”' if trip else ''}: {i['title'][:90]}",
            "body": f"{i['feed']}{price} (price in the post)"}


def windows_toast(title: str, body: str, link: str | None) -> None:
    """Shows a toast via Windows PowerShell's WinRT bindings (no extra packages). Text goes in
    through an environment variable as escaped XML, never into the script itself."""
    if sys.platform != "win32":
        return
    launch = f" activationType=\"protocol\" launch={quoteattr(link)}" if link else ""
    xml = (f"<toast{launch}><visual><binding template=\"ToastGeneric\"><text>{escape(title)}</text>"
           f"<text>{escape(body)}</text></binding></visual></toast>")
    script = (
        "$ErrorActionPreference='Stop';"
        "[Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]|Out-Null;"
        "[Windows.Data.Xml.Dom.XmlDocument,Windows.Data.Xml.Dom.XmlDocument,ContentType=WindowsRuntime]|Out-Null;"
        "$x=New-Object Windows.Data.Xml.Dom.XmlDocument;$x.LoadXml($env:DEALER_TOAST_XML);"
        "$t=New-Object Windows.UI.Notifications.ToastNotification $x;"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("
        "'{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe').Show($t)")
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                    "-Command", script], env={**os.environ, "DEALER_TOAST_XML": xml}, check=True,
                   timeout=20, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


@dataclass
class SmtpConfig:
    host: str
    port: int
    user: str
    password: str


class SmtpMailer:
    """Sends alert emails from your own account (e.g. Gmail with the same app password as the
    alert-email reader). Port 465 = SSL, anything else = STARTTLS."""

    def __init__(self, cfg: SmtpConfig):
        self.cfg = cfg

    @property
    def sender(self) -> str:
        return self.cfg.user

    def send(self, to: str, subject: str, text: str, html_body: str) -> None:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = f"Dealer <{self.cfg.user}>", to, subject
        msg.set_content(text)
        msg.add_alternative(html_body, subtype="html")
        ctx = ssl.create_default_context()
        try:
            if self.cfg.port == 465:
                with smtplib.SMTP_SSL(self.cfg.host, self.cfg.port, timeout=30, context=ctx) as s:
                    s.login(self.cfg.user, self.cfg.password)
                    s.send_message(msg)
            else:
                with smtplib.SMTP(self.cfg.host, self.cfg.port, timeout=30) as s:
                    s.starttls(context=ctx)
                    s.login(self.cfg.user, self.cfg.password)
                    s.send_message(msg)
        except (smtplib.SMTPException, OSError) as e:
            text_ = str(e).replace(self.cfg.password, "***") if self.cfg.password else str(e)
            if isinstance(e, smtplib.SMTPAuthenticationError):
                text_ = "login failed: check the app password"
            raise RuntimeError(f"email not sent ({text_[:160]})") from None


def mailer_from_env() -> SmtpMailer | None:
    from . import settings

    cfg = settings.smtp_config()
    return SmtpMailer(SmtpConfig(**cfg)) if cfg else None


def email_for(alerts: list[dict[str, Any]]) -> tuple[str, str, str]:
    """(subject, plain text, html) for one batch of alerts."""
    subject = f"Dealer: {alerts[0]['title']}" if len(alerts) == 1 else f"Dealer: {len(alerts)} new deals"
    text_lines, items = [], []
    for a in alerts:
        text_lines.append(f"{a['title']}\n  {a['body']}" + (f"\n  {a['link']}" if a.get("link") else ""))
        title = html.escape(a["title"])
        if a.get("link"):
            title = f'<a href="{html.escape(a["link"], quote=True)}">{title}</a>'
        items.append(f"<li style=\"margin-bottom:10px\"><strong>{title}</strong><br>"
                     f"<span style=\"color:#656b74\">{html.escape(a['body'])}</span></li>")
    footer = ("Prices from Dealer's scans and deal feeds; cached prices and posts can be out of date, "
              "so check before booking. Change alerts in Dealer → Settings → Alerts.")
    text = "\n\n".join(text_lines) + "\n\n" + footer
    html_body = (f"<div style=\"font-family:system-ui,sans-serif;font-size:15px\"><ul style=\"padding-left:18px\">"
                 f"{''.join(items)}</ul><p style=\"color:#656b74;font-size:12px\">{html.escape(footer)}</p></div>")
    return subject, text, html_body


def _hm(s: str) -> time | None:
    try:
        h, m = map(int, (s or "").split(":"))
        return time(h, m)
    except ValueError:
        return None


def in_quiet_hours(cfg: dict[str, Any], now: datetime) -> bool:
    """True inside [quiet_start, quiet_end), which may wrap past midnight (22:00-07:00)."""
    start, end = _hm(cfg.get("quiet_start", "")), _hm(cfg.get("quiet_end", ""))
    if not cfg.get("quiet_enabled") or not start or not end or start == end:
        return False
    t = now.time()
    return start <= t < end if start < end else (t >= start or t < end)


class Notifier:
    def __init__(self, store: Any, send: Sender | None = windows_toast, mailer: Any = None,
                 now=datetime.now):
        self.now = now
        self.store = store
        self.send = send
        self.mailer = mailer  # SmtpMailer (or a fake with .send(to, subject, text, html) and .sender)
        self.lock = threading.Lock()
        self.last_error: str | None = None
        self.last_email_error: str | None = None

    def collect(self) -> list[dict[str, Any]]:
        """Turn what's new into notifications (and one toast). Returns the notifications made."""
        self.flush()  # anything held overnight goes out first
        with self.lock:
            cfg = self.store.get_settings()
            offers = self.store.unnotified_offers()
            posts = self.store.unnotified_feed_items()
            self.store.mark_notified([o["id"] for o in offers], [p["id"] for p in posts])
            if not self.store.get_kv(KV_BASELINE):
                self.store.put_kv(KV_BASELINE, True)
                return []
            if not cfg["notify_enabled"]:
                return []
            watch_names = {w["id"]: w["name"] for w in self.store.watches()}
            alerts = []
            for o in offers:
                if o["watch_id"] and cfg["notify_watch"]:
                    alerts.append(offer_alert(o, watch_names))
                elif not o["watch_id"] and cfg["notify_discover_great"] and o["grade"] == "great":
                    alerts.append(offer_alert(o, watch_names))
            mode = cfg["notify_spotted"]
            if mode != "off" and posts:
                trips = self._trip_destinations()
                origins = ("london", "uk") if cfg["feeds_include_uk"] else ("london",)
                for p in posts:
                    trip = trips.get(p["destination"]) if p["destination"] else None
                    if trip and p["origin_match"] in origins:
                        alerts.append(feed_alert(p, trip))
                    elif mode == "london" and p["origin_match"] in origins:
                        alerts.append(feed_alert(p, None))
            if not alerts:
                return []
            order = {"watch": 0, "spotted": 1, "discover": 2}
            alerts.sort(key=lambda a: order[a["kind"]])
            kept = alerts[:MAX_ROWS]
            if in_quiet_hours(cfg, self.now()):
                self.store.add_notifications(kept, delivered=False)  # sent by flush() after quiet hours
            else:
                self.store.add_notifications(kept)
                self.deliver(alerts, cfg)
            return kept

    def flush(self) -> int:
        """Deliver alerts held during quiet hours, as one summary. Returns how many were sent."""
        with self.lock:
            cfg = self.store.get_settings()
            held = self.store.undelivered_notifications()
            if not held or in_quiet_hours(cfg, self.now()):
                return 0
            self.store.mark_delivered([h["id"] for h in held])
            if cfg["notify_enabled"]:
                self.deliver(held, cfg, held_back=True)
            return len(held)

    def deliver(self, alerts: list[dict[str, Any]], cfg: dict[str, Any], held_back: bool = False) -> None:
        if cfg["notify_toast"]:
            self._toast(alerts, held_back)
        if cfg["notify_email"]:
            self.email_safely(alerts, cfg)

    def email_to(self, cfg: dict[str, Any]) -> str | None:
        if not self.mailer:
            return None
        return (cfg.get("notify_email_to") or "").strip() or self.mailer.sender

    def email_safely(self, alerts: list[dict[str, Any]], cfg: dict[str, Any]) -> bool:
        to = self.email_to(cfg)
        if not to:
            self.last_email_error = "no mail account set up (ALERTS_IMAP_USER / ALERTS_IMAP_PASSWORD in .env)"
            return False
        try:
            self.mailer.send(to, *email_for(alerts))
            self.last_email_error = None
            return True
        except Exception as e:  # noqa: BLE001 - a failed email must never break a scan
            self.last_email_error = str(e)[:300]
            return False

    def _trip_destinations(self) -> dict[str, str]:
        out: dict[str, str] = {}
        today = date.today().isoformat()
        for w in self.store.watches():
            if w["enabled"] and w["depart_to"] >= today:
                for d in w["destinations"]:
                    out.setdefault(places.city_of(d), w["name"])
        return out

    def _toast(self, alerts: list[dict[str, Any]], held_back: bool = False) -> None:
        if len(alerts) == 1 and not held_back:
            a = alerts[0]
            self.send_safely(f"Dealer: {a['title']}", a["body"], a["link"])
            return
        lines = "\n".join(a["title"] for a in alerts[:3])
        more = f"\n…and {len(alerts) - 3} more in Dealer" if len(alerts) > 3 else ""
        head = f"{len(alerts)} deal{'s' if len(alerts) != 1 else ''} during quiet hours" if held_back \
            else f"{len(alerts)} new deals"
        self.send_safely(f"Dealer: {head}", lines + more, alerts[0]["link"] if len(alerts) == 1 else None)

    def send_safely(self, title: str, body: str, link: str | None) -> bool:
        if not self.send:
            return False
        try:
            self.send(title, body, link)
            self.last_error = None
            return True
        except Exception as e:  # noqa: BLE001 - a failed toast must never break a scan
            detail = getattr(e, "stderr", None)
            detail = detail.decode("utf-8", "replace").strip().splitlines()[-1:] if isinstance(detail, bytes) else []
            self.last_error = (f"{e.__class__.__name__}: {e}" + (f" ({detail[0]})" if detail else ""))[:300]
            return False
