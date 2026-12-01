"""Deal feeds: RSS/Atom from deal sites (Fly4free, Secret Flying...) as a second signal.

Deal sites post error fares and flash sales that cached fare data often misses. We read their
public feeds (one plain request per feed per poll, no scraping), keep posts that mention a
price, work out whether they leave from London (or anywhere in the UK) and where they go, and
store them as "spotted" deals. The posts' prices are whatever the site says: they are shown as
such, with a link to the post.
"""

from __future__ import annotations

import html
import re
import threading
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from .places import PLACES

DEFAULT_FEEDS = ["https://www.fly4free.com/feed/", "https://www.secretflying.com/feed/"]
MAX_BYTES = 3_000_000
USER_AGENT = "Dealer/0.1 (personal deal-feed reader; polls at most hourly)"
HEADERS = {"User-Agent": USER_AGENT,
           "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.5"}
# A feed that refuses us (401/403/404/410) is asked again only after this long.
REFUSED_RETRY = timedelta(hours=24)

_NS = {"atom": "http://www.w3.org/2005/Atom", "content": "http://purl.org/rss/1.0/modules/content/"}

# Posts that are not flight deals.
_NOT_FLIGHTS = re.compile(
    r"\b(hotels?|hostel|cruises?|insurance|car hire|car rental|rental cars?|package holiday|"
    r"travel news|new routes?|/\s?night|per night|esim|lounge pass|vpn)\b", re.I)
_PRICE = re.compile(
    r"(?:(?P<sym>[£€$])\s?(?P<a>\d[\d,]*(?:\.\d{1,2})?))|"
    r"(?:(?P<b>\d[\d,]*(?:\.\d{1,2})?)\s?(?P<sym2>[£€]|GBP|EUR|USD)\b)", re.I)
_CURRENCY = {"£": "GBP", "€": "EUR", "$": "USD", "gbp": "GBP", "eur": "EUR", "usd": "USD"}
_LONDON = re.compile(r"\b(london|heathrow|gatwick|stansted|luton|southend|london city)\b", re.I)
_LONDON_CODES = re.compile(r"\b(LHR|LGW|STN|LTN|LCY|SEN|LON)\b")
_UK = re.compile(r"\b(UK|U\.K\.|united kingdom|great britain|britain)\b", re.I)
_TAGS = re.compile(r"<[^>]+>")

# Place and country names -> code, longest first so "Tenerife South" wins over "Tenerife".
_ALIASES = {"crete": "HER", "new york city": "NYC", "nyc": "NYC", "bali": "DPS", "maldives": "MLE",
            "tenerife": "TFS", "majorca": "PMI", "mallorca": "PMI", "the azores": "PDL", "azores": "PDL",
            "kuala lumpur": "KUL", "saigon": "SGN", "usa": "", "us": ""}
_NAMES: list[tuple[re.Pattern[str], str]] = []


def _build_names() -> None:
    seen: dict[str, str] = {}
    countries: dict[str, str] = {}
    for p in PLACES.values():
        if p.code == "LON":
            continue
        seen.setdefault(p.name.lower(), p.code)
        base = re.sub(r"\s*\(.*\)", "", p.name).lower()
        seen.setdefault(base, p.code)
        countries.setdefault(p.country.lower(), p.code)  # first listed = main city
    names = {**countries, **seen, **_ALIASES}
    for n in sorted(names, key=len, reverse=True):
        if names[n] and n not in ("united kingdom",):
            _NAMES.append((re.compile(rf"\b{re.escape(n)}\b", re.I), names[n]))


_build_names()


@dataclass
class FeedItem:
    guid: str
    feed: str
    title: str
    link: str
    published_at: str | None
    summary: str
    categories: list[str] = field(default_factory=list)
    price: float | None = None
    currency: str | None = None
    origin_match: str = "other"        # london | uk | other
    destination: str | None = None     # place code (city where we know one)
    flight: bool = True


def feed_name(url: str) -> str:
    host = urlparse(url).hostname or url
    host = host.removeprefix("www.")
    return {"fly4free.com": "Fly4free", "secretflying.com": "Secret Flying"}.get(host, host)


def _text(el: ET.Element | None) -> str:
    return (el.text or "").strip() if el is not None else ""


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAGS.sub(" ", s))).strip()


def _date(s: str) -> str | None:
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=UTC)
    return d.astimezone(UTC).isoformat(timespec="seconds")


def find_price(text: str) -> tuple[float, str] | None:
    m = _PRICE.search(text)
    if not m:
        return None
    raw = m.group("a") or m.group("b")
    sym = (m.group("sym") or m.group("sym2")).lower()
    try:
        value = float(raw.replace(",", ""))
    except ValueError:
        return None
    return (value, _CURRENCY[sym]) if value > 0 else None


def _origin_of(text: str) -> str:
    if _LONDON.search(text) or _LONDON_CODES.search(text):
        return "london"
    return "uk" if _UK.search(text) else "other"


def find_origin(title: str, *extra: str, unknown: str = "other") -> str:
    """london | uk | other. The title's "from X to" wins when X is a specific place, so
    "from Brussels to Boa Vista" stays "other" even if a tag mentions London; vague
    departures ("from many European cities", "from the UK") fall back to tags/description.
    `unknown` is returned when nothing names a departure at all (personal alert emails)."""
    rest = _origin_of(" | ".join(extra))
    m = re.search(r"\bfrom (.+?) to\b", title, re.I) or re.match(r"^\W*(.+?) to\b", title, re.I)
    if m:
        seg = m.group(1)
        here = _origin_of(seg)
        if here == "london":
            return "london"
        if here == "uk":
            return "london" if rest == "london" else "uk"
        if _first_place(seg):
            return "other"
    here = _origin_of(title)
    if here == "london" or rest == "london":
        return "london"
    if here == "uk" or rest == "uk":
        return "uk"
    return unknown


def _first_place(text: str) -> str | None:
    hits = [(m.start(), code) for rx, code in _NAMES for m in [rx.search(text)] if m]
    return min(hits)[1] if hits else None


def find_destination(title: str, categories: list[str]) -> str | None:
    # "from Athens to Kuala Lumpur" / "London to Bangkok": the place after the last " to ".
    for m in reversed(list(re.finditer(r"\bto\b", title, re.I))):
        if code := _first_place(title[m.end():]):
            return code
    for c in categories:  # e.g. "cheap flights to Montego Bay", "london to jamaica"
        m = re.search(r"\bto (.+)$", c, re.I)
        if m and (code := _first_place(m.group(1))):
            return code
    return _first_place(title)


def parse_feed(xml: bytes | str, url: str) -> list[FeedItem]:
    """RSS 2.0 or Atom. Unknown/missing fields are left empty rather than failing."""
    root = ET.fromstring(xml)
    name = feed_name(url)
    out: list[FeedItem] = []
    if root.tag.endswith("feed"):  # Atom
        entries = [(e, True) for e in root.findall("atom:entry", _NS)]
    else:
        entries = [(e, False) for e in root.iter("item")]
    for e, atom in entries:
        if atom:
            title = _text(e.find("atom:title", _NS))
            link_el = e.find("atom:link[@rel='alternate']", _NS)
            if link_el is None:  # (Elements without children are falsy: no `or` here)
                link_el = e.find("atom:link", _NS)
            link = link_el.get("href", "") if link_el is not None else ""
            guid = _text(e.find("atom:id", _NS)) or link
            published = _date(_text(e.find("atom:published", _NS)) or _text(e.find("atom:updated", _NS)))
            summary = _text(e.find("atom:summary", _NS)) or _text(e.find("atom:content", _NS))
            cats = [c.get("term", "") for c in e.findall("atom:category", _NS)]
        else:
            title = _text(e.find("title"))
            link = _text(e.find("link"))
            guid = _text(e.find("guid")) or link
            published = _date(_text(e.find("pubDate")))
            summary = _text(e.find("description")) or _text(e.find("content:encoded", _NS))
            cats = [_text(c) for c in e.findall("category")]
        title, summary = _clean(title), _clean(summary)[:500]
        cats = [_clean(c) for c in cats if c]
        link = link.strip()
        if not link.lower().startswith(("http://", "https://")):  # never javascript:, data:, file: ...
            link = ""
        if not title or not (guid or link):
            continue
        item = FeedItem(guid=f"{name}:{guid or link}", feed=name, title=title, link=link,
                        published_at=published, summary=summary, categories=cats)
        item.flight = not (_NOT_FLIGHTS.search(title) or any(_NOT_FLIGHTS.search(c) for c in cats))
        if p := find_price(title) or find_price(summary):
            item.price, item.currency = p
        item.origin_match = find_origin(title, " ; ".join(cats), summary)
        item.destination = find_destination(title, cats)
        out.append(item)
    return out


@dataclass
class FeedRun:
    fetched: int = 0
    new: int = 0
    errors: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


class FeedPoller:
    """Polls the configured feeds when due and stores flight deals with a price."""

    KV_LAST = "feeds_last_poll"

    def __init__(self, store: Any, client: httpx.Client | None = None, now=lambda: datetime.now(UTC),
                 mail: Any = None):
        self.store = store
        self.mail = mail  # mail.MailSource when IMAP is configured
        self.client = client or httpx.Client(timeout=20, follow_redirects=True)
        self.now = now

    def _active(self, cfg: dict[str, Any]) -> bool:
        return bool(cfg["feeds_enabled"] and (cfg["feed_urls"] or self._mail_on(cfg)))

    def _mail_on(self, cfg: dict[str, Any]) -> bool:
        return bool(self.mail and cfg["mail_enabled"] and cfg["mail_senders"])

    def due(self, cfg: dict[str, Any]) -> bool:
        if not self._active(cfg):
            return False
        last = self.store.get_kv(self.KV_LAST)
        if not last:
            return True
        return self.now() - datetime.fromisoformat(last) >= timedelta(minutes=float(cfg["feeds_interval_minutes"]))

    def next_poll(self, cfg: dict[str, Any]) -> str | None:
        if not self._active(cfg):
            return None
        last = self.store.get_kv(self.KV_LAST)
        if not last:
            return self.now().isoformat(timespec="seconds")
        nxt = datetime.fromisoformat(last) + timedelta(minutes=float(cfg["feeds_interval_minutes"]))
        return nxt.isoformat(timespec="seconds")

    def poll(self, cfg: dict[str, Any], *, force: bool = False) -> FeedRun:
        run = FeedRun()
        now = self.now()
        for url in cfg["feed_urls"]:
            state = self.store.get_kv(f"feed_state:{url}") or {}
            if (not force and state.get("refused_at")
                    and now - datetime.fromisoformat(state["refused_at"]) < REFUSED_RETRY):
                run.skipped.append(f"{feed_name(url)}: refused earlier, retrying after 24 h")
                continue
            try:
                items = self._fetch(url)
            except FeedError as e:
                run.errors.append(f"{feed_name(url)}: {e}")
                state.update(error=str(e), error_at=now.isoformat(timespec="seconds"),
                             refused_at=now.isoformat(timespec="seconds") if e.refused else None)
                self.store.put_kv(f"feed_state:{url}", state)
                continue
            keep = [i for i in items if i.flight and i.price is not None]
            run.fetched += len(items)
            run.new += self.store.upsert_feed_items(keep, now.isoformat(timespec="seconds"))
            state.update(ok_at=now.isoformat(timespec="seconds"), error=None, refused_at=None,
                         items=len(items), deals=len(keep))
            self.store.put_kv(f"feed_state:{url}", state)
        if self._mail_on(cfg):
            self._poll_mail(cfg, run, now)
        self.store.put_kv(self.KV_LAST, now.isoformat(timespec="seconds"))
        self.store.prune_feed_items((now - timedelta(days=30)).isoformat(timespec="seconds"))
        return run

    def _poll_mail(self, cfg: dict[str, Any], run: FeedRun, now: datetime) -> None:
        from .mail import SOURCE_NAME, MailError, lookback

        state = self.store.get_kv("feed_state:mail") or {}
        try:
            items = self.mail.fetch(cfg["mail_senders"], lookback(cfg, now.date()), skip=self.store.has_feed_item)
        except MailError as e:
            run.errors.append(f"{SOURCE_NAME}: {e}")
            state.update(error=str(e), error_at=now.isoformat(timespec="seconds"))
            self.store.put_kv("feed_state:mail", state)
            return
        keep = [i for i in items if i.price is not None]
        run.fetched += len(items)
        run.new += self.store.upsert_feed_items(keep, now.isoformat(timespec="seconds"))
        state.update(ok_at=now.isoformat(timespec="seconds"), error=None, items=len(items), deals=len(keep))
        self.store.put_kv("feed_state:mail", state)

    def sources(self, cfg: dict[str, Any]) -> list[dict[str, Any]]:
        out = [{"url": u, "name": feed_name(u), **(self.store.get_kv(f"feed_state:{u}") or {})}
               for u in cfg["feed_urls"]]
        if self.mail:
            out.append({"url": "imap:", "name": "Email alerts" + ("" if cfg["mail_enabled"] else " (off)"),
                        **(self.store.get_kv("feed_state:mail") or {})})
        return out

    def _fetch(self, url: str) -> list[FeedItem]:
        try:
            r = self.client.get(url, headers=HEADERS)
        except httpx.HTTPError as e:
            raise FeedError(f"couldn't fetch the feed ({e.__class__.__name__})") from e
        if r.status_code in (401, 403, 404, 410):
            raise FeedError(f"the site refused the request (HTTP {r.status_code})", refused=True)
        if r.status_code >= 400:
            raise FeedError(f"HTTP {r.status_code}")
        if len(r.content) > MAX_BYTES:
            raise FeedError("feed is too large")
        head = r.content[:600].lstrip().lower()
        if "html" in r.headers.get("content-type", "") or head.startswith((b"<!doctype html", b"<html")):
            # Typically a bot check: treat as a refusal and ask again tomorrow, never work around it.
            raise FeedError("the site sent a web page instead of the feed (it may block automated readers)",
                            refused=True)
        try:
            return parse_feed(r.content, url)
        except ET.ParseError as e:
            raise FeedError(f"not a valid RSS/Atom feed ({e})") from e


class FeedError(Exception):
    def __init__(self, msg: str, refused: bool = False):
        super().__init__(msg)
        self.refused = refused


class FeedJobs:
    """Polls feeds in the background while the backend runs (and on demand), one poll at a time."""

    def __init__(self, poller: FeedPoller, *, auto: bool = True, on_done: Callable[[], Any] | None = None):
        self.poller = poller
        self.on_done = on_done
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.last: FeedRun | None = None
        if auto:
            threading.Thread(target=self._loop, daemon=True, name="dealer-feeds").start()

    def poll(self, force: bool = False) -> FeedRun | None:
        if not self.lock.acquire(blocking=force):
            return None
        try:
            cfg = self.poller.store.get_settings()
            if not force and not self.poller.due(cfg):
                return None
            self.last = self.poller.poll(cfg, force=force)
            if self.on_done and self.last.new:
                try:
                    self.on_done()
                except Exception:  # noqa: BLE001 - alerts must never break polling
                    pass
            return self.last
        finally:
            self.lock.release()

    def _loop(self) -> None:
        if self.stop_event.wait(20):
            return
        while not self.stop_event.is_set():
            try:
                self.poll()
            except Exception:  # noqa: BLE001 - a bad feed must never stop the timer
                pass
            if self.stop_event.wait(60):
                return

    def shutdown(self) -> None:
        self.stop_event.set()
