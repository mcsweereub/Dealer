"""Price-alert emails (Google Flights tracked prices, Jack's Flight Club, Skyscanner...) as spotted deals.

Reads your mailbox over IMAP with an app password from .env, strictly read-only:
the folder is opened with `readonly=True` and bodies are fetched with BODY.PEEK, so nothing is
marked read, moved or deleted. Only messages from the configured alert senders in the last
`mail_lookback_days` are fetched. Each email becomes a FeedItem (title = subject), so it goes
through the same price/route extraction, storage, trip matching and alerts as the RSS feeds.

Google's emails are for routes you track yourself, so these are free Google prices that cost
no SerpApi searches.
"""

from __future__ import annotations

import email
import email.policy
import imaplib
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from email.message import EmailMessage
from email.utils import parsedate_to_datetime
from typing import Any

from .feeds import FeedItem, _clean, find_destination, find_origin, find_price

DEFAULT_SENDERS = ["noreply-travel@google.com", "jacksflightclub.com", "skyscanner", "secretflying.com",
                   "easyjet.com", "wizzair.com", "ryanair.com"]
OLD_DEFAULT_SENDERS = ["noreply-travel@google.com", "jacksflightclub.com", "skyscanner", "secretflying.com"]
MAX_MESSAGES = 60
SOURCE_NAME = "Email alerts"

_LABELS = [("google", "Google Flights alert"), ("jacksflightclub", "Jack's Flight Club"),
           ("skyscanner", "Skyscanner alert"), ("secretflying", "Secret Flying (email)"),
           ("kayak", "Kayak alert"), ("hopper", "Hopper alert"), ("easyjet", "easyJet sale"),
           ("wizzair", "Wizz Air sale"), ("ryanair", "Ryanair sale")]
_URL = re.compile(r"https?://[^\s\"'<>)]+")
_NOT_DEALS = re.compile(r"\b(receipt|booking confirm|your booking|itinerary|password|verify|sign[- ]in|"
                        r"welcome to|unsubscribe confirmation|invoice|payment|check[- ]in|boarding pass|"
                        r"manage (?:your )?booking|flight (?:update|change)|e-?ticket|refund|gate change)\b", re.I)


@dataclass
class MailConfig:
    host: str
    user: str
    password: str
    folder: str = "INBOX"


class MailError(Exception):
    pass


def label_for(sender: str) -> str:
    low = sender.lower()
    for key, label in _LABELS:
        if key in low:
            return label
    m = re.search(r"@([\w.-]+)", low)
    return m.group(1) if m else (sender or "email")


def _text_of(msg: EmailMessage) -> tuple[str, list[str]]:
    """Plain text (or HTML stripped to text) plus the links found in the HTML or text."""
    plain = html = ""
    for part in msg.walk():
        if part.is_multipart() or part.get_content_disposition() == "attachment":
            continue
        ctype = part.get_content_type()
        try:
            content = part.get_content()
        except (LookupError, ValueError):
            continue
        if not isinstance(content, str):
            continue
        if ctype == "text/plain" and not plain:
            plain = content
        elif ctype == "text/html" and not html:
            html = content
    links = re.findall(r"href=[\"'](https?://[^\"']+)", html, re.I) or _URL.findall(plain)
    return (plain if plain.strip() else _clean(html)), links


def _pick_link(links: list[str]) -> str | None:
    for want in ("google.com/travel/flights", "google.com/flights", "jacksflightclub", "skyscanner", "secretflying",
                 "easyjet.com", "wizzair.com", "ryanair.com"):
        for u in links:
            if want in u and "unsubscribe" not in u.lower():
                return u
    return None


def parse_email(raw: bytes) -> FeedItem | None:
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    assert isinstance(msg, EmailMessage)
    subject = _clean(str(msg.get("Subject", "")))
    sender = str(msg.get("From", ""))
    if not subject or _NOT_DEALS.search(subject):
        return None
    body, links = _text_of(msg)
    body = _clean(body)
    mid = str(msg.get("Message-ID", "")).strip() or f"{sender}|{msg.get('Date', '')}|{subject}"
    try:
        published = parsedate_to_datetime(str(msg.get("Date"))).isoformat(timespec="seconds")
    except (TypeError, ValueError):
        published = None
    item = FeedItem(guid=f"mail:{mid}", feed=label_for(sender), title=subject, link=_pick_link(links) or "",
                    published_at=published, summary=body[:500])
    # The subject's lowest price (alerts often say "was £120, now £89"), else the body's first.
    prices = [p for p in (find_price(m.group(0)) for m in re.finditer(r"[£€$]\s?\d[\d,]*(?:\.\d\d)?", subject)) if p]
    if prices:
        item.price, item.currency = min(prices)
    elif p := find_price(body[:2000]):
        item.price, item.currency = p
    # These are alerts you set up for yourself from London, so an email naming no departure is London.
    item.origin_match = find_origin(subject, body[:2000], unknown="london")
    item.destination = find_destination(subject, []) or find_destination(body[:600], [])
    return item


IMAPFactory = Callable[[MailConfig], Any]


def _connect(cfg: MailConfig) -> Any:
    conn = imaplib.IMAP4_SSL(cfg.host, timeout=30)
    conn.login(cfg.user, cfg.password)
    return conn


class MailSource:
    def __init__(self, cfg: MailConfig, connect: IMAPFactory = _connect):
        self.cfg = cfg
        self.connect = connect

    def fetch(self, senders: list[str], since: date, skip: Callable[[str], bool] = lambda _id: False) -> list[FeedItem]:
        try:
            conn = self.connect(self.cfg)
        except (imaplib.IMAP4.error, OSError) as e:
            raise MailError(_safe_error(e, self.cfg)) from e
        try:
            typ, _ = conn.select(self.cfg.folder, readonly=True)
            if typ != "OK":
                raise MailError(f"couldn't open the {self.cfg.folder} folder")
            ids: list[bytes] = []
            for s in senders:
                typ, data = conn.search(None, "SINCE", since.strftime("%d-%b-%Y"), "FROM", _quote(s))
                if typ == "OK" and data and data[0]:
                    ids.extend(data[0].split())
            out: list[FeedItem] = []
            for num in sorted(set(ids), key=int, reverse=True)[:MAX_MESSAGES]:
                typ, hdr = conn.fetch(num, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
                mid = _header_value(hdr)
                if mid and skip(f"mail:{mid}"):
                    continue
                typ, data = conn.fetch(num, "(BODY.PEEK[])")
                raw = next((d[1] for d in data or [] if isinstance(d, tuple)), None)
                if typ == "OK" and raw and (item := parse_email(raw)):
                    out.append(item)
            return out
        except imaplib.IMAP4.error as e:
            raise MailError(_safe_error(e, self.cfg)) from e
        finally:
            try:
                conn.logout()
            except Exception:  # noqa: BLE001 - closing a dead connection
                pass


def _quote(s: str) -> str:
    return '"' + s.replace("\\", "").replace('"', "") + '"'


def _header_value(data: Any) -> str | None:
    for d in data or []:
        if isinstance(d, tuple) and d[1]:
            text = d[1].decode("utf-8", "replace")
            m = re.search(r"message-id:\s*(.+)", text, re.I)
            if m:
                return m.group(1).strip()
    return None


def _safe_error(e: Exception, cfg: MailConfig) -> str:
    msg = str(e).replace(cfg.password, "***") if cfg.password else str(e)
    if "AUTHENTICATIONFAILED" in msg.upper() or "invalid credentials" in msg.lower():
        return "login failed: check ALERTS_IMAP_USER and the app password"
    return f"{e.__class__.__name__}: {msg}"[:200]


def mail_from_env() -> MailSource | None:
    from . import settings

    cfg = settings.imap_config()
    return MailSource(MailConfig(**cfg)) if cfg else None


def lookback(cfg: dict[str, Any], today: date) -> date:
    return today - timedelta(days=int(cfg["mail_lookback_days"]))
