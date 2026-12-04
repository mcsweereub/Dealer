"""SQLite storage: watches, price history, current offers, scans and settings.

One connection guarded by a lock (the API, the scheduler and a scan thread share it).
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .costs import DEFAULT_BAG_FEES
from .mail import DEFAULT_SENDERS, OLD_DEFAULT_SENDERS
from .providers.base import Fare
from .scoring import DEFAULTS as SCORING_DEFAULTS
from .scoring import HistoryRow, Score

SETTINGS_DEFAULTS: dict[str, Any] = {
    "origins": ["LON"],
    "discover_months": 6,
    "discover_trip": "return",       # "return" | "oneway"
    "discover_min_nights": 2,
    "discover_max_nights": 14,
    "discover_max_price": None,
    "discover_direct_only": False,
    "scan_interval_hours": 48,      # every 2 days builds a price record without wasting searches
    "auto_scan": True,
    **SCORING_DEFAULTS,
    "watch_drop_alert": 0.15,       # a trip fare this much below its first-seen price counts as a deal
    # Google Flights via SerpApi (only used when SERPAPI_KEY is set)
    "google_enabled": True,
    "google_monthly_budget": 200,   # automatic checks stop here; the free plan has 250
    "google_check_hours": 24,       # re-check each trip at most this often
    "google_insights": True,        # 1 extra search per trip for Google's typical price range
    # Deal feeds (RSS from deal sites): a second signal next to our own scans
    "feeds_enabled": True,
    "feed_urls": ["https://www.fly4free.com/feed/", "https://www.secretflying.com/feed/"],
    "feeds_interval_minutes": 60,
    "feeds_include_uk": True,       # also show "from the UK" posts that don't name London
    # Positioning: long-haul from nearby hubs + a separate London<->hub ticket
    "positioning_enabled": True,
    "positioning_hubs": ["DUB", "AMS"],
    "positioning_months": 4,
    # Bank holidays: trips around each England & Wales bank-holiday break in the discovery window
    "holidays_enabled": True,
    "leave_count_travel_days": True,  # a trip's first and last day need leave if they're workdays
    "holidays_stretch_leave": 4,      # also search each break stretched by this many days' leave (0 = off)
    # What getting to each London airport and back costs you (GBP per person), e.g. {"STN": 20}
    "airport_costs": {},
    # Bags you travel with ("none" = the free under-seat bag), and rough fees per bag per flight by airline
    "bags": "none",
    "bag_fees": DEFAULT_BAG_FEES,
    # Ryanair fare finder (unofficial endpoint, opt-in): live fares from these airports
    "ryanair_enabled": False,
    "ryanair_airports": ["STN", "LTN", "LGW"],
    # Price-alert emails over IMAP (only used when ALERTS_IMAP_USER/PASSWORD are set)
    "mail_enabled": True,
    "mail_senders": DEFAULT_SENDERS,
    "mail_lookback_days": 14,
    # Alerts (Windows toast + /api/notifications for the hub)
    "notify_enabled": True,
    "notify_toast": True,
    "notify_email": False,          # needs a mail account in .env (ALERTS_IMAP_* or ALERTS_SMTP_*)
    "notify_email_to": "",          # empty = the sending account itself
    "quiet_enabled": True,          # hold toasts/emails during these hours; send a summary afterwards
    "quiet_start": "22:00",
    "quiet_end": "07:00",
    "notify_watch": True,           # new deals on your trips
    "notify_discover_great": True,  # great deals from the discovery sweep
    "notify_spotted": "trips",      # trips | london | off: spotted posts matching a trip / any London post
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS watches (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, origins TEXT NOT NULL, destinations TEXT NOT NULL,
  depart_from TEXT NOT NULL, depart_to TEXT NOT NULL, return_by TEXT, trip TEXT NOT NULL,
  min_nights INTEGER, max_nights INTEGER, max_price REAL, direct_only INTEGER NOT NULL DEFAULT 0,
  enabled INTEGER NOT NULL DEFAULT 1, notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS observations (
  route TEXT NOT NULL, depart_date TEXT NOT NULL, return_date TEXT NOT NULL, observed_on TEXT NOT NULL,
  price REAL NOT NULL, PRIMARY KEY (route, depart_date, return_date, observed_on));
CREATE INDEX IF NOT EXISTS obs_route ON observations (route, observed_on);
CREATE TABLE IF NOT EXISTS offers (
  id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, scope TEXT NOT NULL, watch_id INTEGER,
  route TEXT NOT NULL, origin TEXT NOT NULL, destination TEXT NOT NULL,
  origin_airport TEXT NOT NULL, destination_airport TEXT NOT NULL,
  depart_date TEXT NOT NULL, return_date TEXT, nights INTEGER,
  price REAL NOT NULL, prev_price REAL, low_price REAL, currency TEXT NOT NULL,
  airline TEXT, flight_number TEXT, transfers INTEGER, return_transfers INTEGER, duration_min INTEGER,
  link TEXT, source TEXT,
  baseline REAL, discount REAL, samples INTEGER, grade TEXT, new_low INTEGER NOT NULL DEFAULT 0,
  under_budget INTEGER NOT NULL DEFAULT 0, interesting INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'new', active INTEGER NOT NULL DEFAULT 1,
  first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
  live_price REAL, live_currency TEXT, live_summary TEXT, live_checked_at TEXT,
  google_level TEXT, google_low REAL, google_high REAL, google_checked_at TEXT,
  notified INTEGER NOT NULL DEFAULT 0, first_price REAL, history_days INTEGER);
CREATE TABLE IF NOT EXISTS api_usage (
  day TEXT NOT NULL, provider TEXT NOT NULL, searches INTEGER NOT NULL, PRIMARY KEY (day, provider));
CREATE TABLE IF NOT EXISTS feed_items (
  id INTEGER PRIMARY KEY, guid TEXT NOT NULL UNIQUE, feed TEXT NOT NULL, title TEXT NOT NULL, link TEXT,
  published_at TEXT, summary TEXT, categories TEXT NOT NULL DEFAULT '[]', price REAL, currency TEXT,
  origin_match TEXT NOT NULL, destination TEXT, status TEXT NOT NULL DEFAULT 'new',
  first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, notified INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS notifications (
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, ref TEXT, title TEXT NOT NULL, body TEXT NOT NULL,
  link TEXT, created_at TEXT NOT NULL, read INTEGER NOT NULL DEFAULT 0, delivered INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS offers_scope ON offers (scope, active);
CREATE TABLE IF NOT EXISTS scans (
  id INTEGER PRIMARY KEY, scope TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT,
  status TEXT NOT NULL, queries INTEGER DEFAULT 0, fares INTEGER DEFAULT 0, deals INTEGER DEFAULT 0,
  errors INTEGER DEFAULT 0, message TEXT);
"""

WATCH_FIELDS = ("name", "origins", "destinations", "depart_from", "depart_to", "return_by", "trip",
                "min_nights", "max_nights", "max_price", "direct_only", "enabled", "notes")


def route_key(origin: str, destination: str, one_way: bool) -> str:
    return f"{origin}-{destination}-{'ow' if one_way else 'rt'}"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path | str):
        self.path = str(path)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self.lock:
            if self.path != ":memory:":
                self.db.execute("PRAGMA journal_mode=WAL")
            self.db.executescript(SCHEMA)
            cols = {r[1] for r in self.db.execute("PRAGMA table_info(offers)")}
            for col, kind in (("google_level", "TEXT"), ("google_low", "REAL"), ("google_high", "REAL"),
                              ("google_checked_at", "TEXT")):
                if col not in cols:  # databases made before Google support
                    self.db.execute(f"ALTER TABLE offers ADD COLUMN {col} {kind}")
            if "history_days" not in cols:  # databases made before the history-length check
                self.db.execute("ALTER TABLE offers ADD COLUMN history_days INTEGER")
            if "first_price" not in cols:  # databases made before price-drop tracking
                self.db.execute("ALTER TABLE offers ADD COLUMN first_price REAL")
                self.db.execute("UPDATE offers SET first_price=COALESCE(prev_price, price)")
            self._migrate_settings()
            if "delivered" not in {r[1] for r in self.db.execute("PRAGMA table_info(notifications)")}:
                self.db.execute("ALTER TABLE notifications ADD COLUMN delivered INTEGER NOT NULL DEFAULT 1")
            if "demo" not in {r[1] for r in self.db.execute("PRAGMA table_info(observations)")}:
                # Databases made before demo history was flagged: history matching a demo fare is demo.
                self.db.execute("ALTER TABLE observations ADD COLUMN demo INTEGER NOT NULL DEFAULT 0")
                self.db.execute("UPDATE observations SET demo=1 WHERE EXISTS (SELECT 1 FROM offers o "
                                "WHERE o.source='demo' AND o.route=observations.route "
                                "AND o.depart_date=observations.depart_date "
                                "AND COALESCE(o.return_date, '')=observations.return_date)")
            for table in ("offers", "feed_items"):  # databases made before alerts
                if "notified" not in {r[1] for r in self.db.execute(f"PRAGMA table_info({table})")}:
                    self.db.execute(f"ALTER TABLE {table} ADD COLUMN notified INTEGER NOT NULL DEFAULT 0")
            self.db.commit()

    def close(self) -> None:
        with self.lock:
            self.db.close()

    def _rows(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, tuple(args)).fetchall()]

    # --- settings ---------------------------------------------------------------------------

    def _migrate_settings(self) -> None:
        """Saved settings keep every value, so new defaults only reach lists nobody has edited."""
        rows = self.db.execute("SELECT value FROM kv WHERE key='settings'").fetchall()
        if not rows:
            return
        saved = json.loads(rows[0][0])
        if saved.get("mail_senders") == OLD_DEFAULT_SENDERS:  # untouched: add the airline sale senders
            saved["mail_senders"] = DEFAULT_SENDERS
            self.db.execute("UPDATE kv SET value=? WHERE key='settings'", (json.dumps(saved),))

    def get_settings(self) -> dict[str, Any]:
        rows = self._rows("SELECT value FROM kv WHERE key='settings'")
        saved = json.loads(rows[0]["value"]) if rows else {}
        return {**SETTINGS_DEFAULTS, **{k: v for k, v in saved.items() if k in SETTINGS_DEFAULTS}}

    def put_settings(self, changes: dict[str, Any]) -> dict[str, Any]:
        merged = {**self.get_settings(), **{k: v for k, v in changes.items() if k in SETTINGS_DEFAULTS}}
        with self.lock:
            self.db.execute("INSERT INTO kv(key, value) VALUES('settings', ?) "
                            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(merged),))
            self.db.commit()
        return merged

    # --- watches ----------------------------------------------------------------------------

    @staticmethod
    def _watch(row: dict[str, Any]) -> dict[str, Any]:
        row["origins"] = json.loads(row["origins"])
        row["destinations"] = json.loads(row["destinations"])
        row["direct_only"] = bool(row["direct_only"])
        row["enabled"] = bool(row["enabled"])
        return row

    def watches(self) -> list[dict[str, Any]]:
        return [self._watch(r) for r in self._rows("SELECT * FROM watches ORDER BY depart_from, id")]

    def watch(self, wid: int) -> dict[str, Any] | None:
        rows = self._rows("SELECT * FROM watches WHERE id=?", (wid,))
        return self._watch(rows[0]) if rows else None

    def _watch_values(self, w: dict[str, Any]) -> list[Any]:
        vals = []
        for f in WATCH_FIELDS:
            v = w.get(f)
            if f in ("origins", "destinations"):
                v = json.dumps([c.upper() for c in (v or [])])
            elif f in ("direct_only", "enabled"):
                v = int(bool(v))
            elif f == "notes":
                v = v or ""
            vals.append(v)
        return vals

    def create_watch(self, w: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            cur = self.db.execute(
                f"INSERT INTO watches ({', '.join(WATCH_FIELDS)}, created_at) "
                f"VALUES ({', '.join('?' * len(WATCH_FIELDS))}, ?)", [*self._watch_values(w), _now()])
            self.db.commit()
            return self.watch(cur.lastrowid)  # type: ignore[arg-type,return-value]

    def update_watch(self, wid: int, w: dict[str, Any]) -> dict[str, Any] | None:
        with self.lock:
            self.db.execute(f"UPDATE watches SET {', '.join(f'{f}=?' for f in WATCH_FIELDS)} WHERE id=?",
                            [*self._watch_values(w), wid])
            # Criteria changed: old offers may no longer fit; the next scan rebuilds them.
            self.db.execute("DELETE FROM offers WHERE watch_id=?", (wid,))
            self.db.commit()
        return self.watch(wid)

    def delete_watch(self, wid: int) -> bool:
        with self.lock:
            n = self.db.execute("DELETE FROM watches WHERE id=?", (wid,)).rowcount
            self.db.execute("DELETE FROM offers WHERE watch_id=?", (wid,))
            self.db.commit()
        return n > 0

    # --- price history ----------------------------------------------------------------------

    def record_observations(self, fares: Iterable[Fare], observed_on: date) -> None:
        rows = [(route_key(f.origin, f.destination, f.one_way), f.depart_date.isoformat(),
                 f.return_date.isoformat() if f.return_date else "", observed_on.isoformat(), f.price,
                 int(f.source == "demo"))
                for f in fares]
        with self.lock:
            self.db.executemany(
                "INSERT INTO observations (route, depart_date, return_date, observed_on, price, demo) "
                "VALUES (?,?,?,?,?,?) ON CONFLICT(route, depart_date, return_date, observed_on) "
                "DO UPDATE SET price=MIN(price, excluded.price), demo=(demo AND excluded.demo)", rows)
            self.db.commit()

    def purge_demo(self) -> int:
        """Delete demo fares, their price history and their alerts (once real data is in use).
        Returns how many demo fares were removed."""
        with self.lock:
            self.db.execute("DELETE FROM notifications WHERE ref IN "
                            "(SELECT 'offer:' || id FROM offers WHERE source='demo')")
            n = self.db.execute("DELETE FROM offers WHERE source='demo'").rowcount
            self.db.execute("DELETE FROM observations WHERE demo=1")
            self.db.commit()
        return n

    def history(self, route: str, since: date) -> list[HistoryRow]:
        rows = self._rows("SELECT depart_date, observed_on, price FROM observations WHERE route=? AND observed_on>=?",
                          (route, since.isoformat()))
        return [(date.fromisoformat(r["depart_date"]), date.fromisoformat(r["observed_on"]), r["price"]) for r in rows]

    def history_since(self) -> str | None:
        """First day any (real) price was recorded: deal ratings start min_history_days after it."""
        return self._rows("SELECT MIN(observed_on) AS d FROM observations WHERE demo=0")[0]["d"]

    def history_daily(self, route: str, since: date) -> list[dict[str, Any]]:
        """Cheapest price seen per day of observation (for a trend line)."""
        return self._rows("SELECT observed_on AS day, MIN(price) AS price, COUNT(*) AS n FROM observations "
                          "WHERE route=? AND observed_on>=? GROUP BY observed_on ORDER BY observed_on",
                          (route, since.isoformat()))

    # --- offers -----------------------------------------------------------------------------

    def upsert_offer(self, scope: str, watch_id: int | None, f: Fare, s: Score, under_budget: bool,
                     now: str, drop_alert: float | None = None) -> None:
        key = (f"{scope}:{f.origin_airport}:{f.destination_airport}:{f.depart_date}:"
               f"{f.return_date or ''}")
        route = route_key(f.origin, f.destination, f.one_way)
        with self.lock:
            old = self.db.execute("SELECT price, low_price, status, interesting, first_price FROM offers WHERE key=?",
                                  (key,)).fetchone()
            first = (old["first_price"] or old["price"]) if old else f.price
            # On a trip, a fare well below what it cost when we first saw it is worth knowing about.
            dropped = bool(watch_id is not None and drop_alert and first and f.price <= first * (1 - drop_alert))
            interesting = bool(s.grade or under_budget or dropped)
            if scope.startswith("position:") or scope == "holiday":  # shown in their own Explore tabs
                interesting = False
            fresh = False  # became "new" in this upsert: alert about it again
            if old is None:
                status, prev, low = ("new" if interesting else "seen"), None, f.price
                fresh = interesting
            else:
                status = old["status"]
                prev = old["price"] if old["price"] != f.price else None
                low = min(old["low_price"] or f.price, f.price)
                if status != "dismissed" and interesting and (not old["interesting"] or f.price < old["price"] * 0.95):
                    status, fresh = "new", True
            values = dict(
                key=key, scope=scope, watch_id=watch_id, route=route, origin=f.origin, destination=f.destination,
                origin_airport=f.origin_airport, destination_airport=f.destination_airport,
                depart_date=f.depart_date.isoformat(), return_date=f.return_date.isoformat() if f.return_date else None,
                nights=f.nights, price=f.price, prev_price=prev, low_price=low, currency=f.currency,
                airline=f.airline, flight_number=f.flight_number, transfers=f.transfers,
                return_transfers=f.return_transfers, duration_min=f.duration_min, link=f.link, source=f.source,
                baseline=s.baseline, discount=s.discount, samples=s.samples, grade=s.grade, new_low=int(s.new_low),
                history_days=s.history_days,
                under_budget=int(under_budget), interesting=int(interesting), status=status, active=1,
                first_seen=now, last_seen=now, first_price=first)
            if fresh:
                values["notified"] = 0
            if "google_level" in f.extra or "google_low" in f.extra:
                values.update(google_level=f.extra.get("google_level"), google_low=f.extra.get("google_low"),
                              google_high=f.extra.get("google_high"), google_checked_at=now)
            cols = list(values)
            update = ", ".join(f"{c}=excluded.{c}" for c in cols if c not in ("key", "first_seen"))
            self.db.execute(f"INSERT INTO offers ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))}) "
                            f"ON CONFLICT(key) DO UPDATE SET {update}", list(values.values()))

    def commit(self) -> None:
        with self.lock:
            self.db.commit()

    def deactivate_stale(self, scope_like: str, before: str) -> None:
        with self.lock:
            self.db.execute("UPDATE offers SET active=0 WHERE scope LIKE ? AND last_seen < ?", (scope_like, before))
            self.db.commit()

    def prune(self, today: date) -> None:
        with self.lock:
            self.db.execute("DELETE FROM offers WHERE (active=0 AND last_seen < ?) OR depart_date < ?",
                            ((today - timedelta(days=30)).isoformat(), today.isoformat()))
            self.db.execute("DELETE FROM observations WHERE observed_on < ?",
                            ((today - timedelta(days=400)).isoformat(),))
            self.db.commit()

    def offer(self, oid: int) -> dict[str, Any] | None:
        rows = self._rows("SELECT * FROM offers WHERE id=?", (oid,))
        return rows[0] if rows else None

    def offers(self, *, scope: str | None = None, scope_like: str | None = None, watch_id: int | None = None,
               watches_only: bool = False, interesting: bool | None = None, no_positioning: bool = False,
               include_dismissed: bool = False, route: str | None = None, month: str | None = None,
               max_price: float | None = None, order: str = "price", limit: int = 500) -> list[dict[str, Any]]:
        where, args = ["active=1"], []
        if watch_id is not None:
            where.append("watch_id=?")
            args.append(watch_id)
        if watches_only:
            where.append("watch_id IS NOT NULL")
        if no_positioning:
            where.append("scope NOT LIKE 'position:%' AND scope!='holiday'")
        if scope:
            where.append("scope=?")
            args.append(scope)
        if scope_like:
            where.append("scope LIKE ?")
            args.append(scope_like)
        if interesting is not None:
            where.append("interesting=?")
            args.append(int(interesting))
        if not include_dismissed:
            where.append("status!='dismissed'")
        if route:
            where.append("route=?")
            args.append(route)
        if month:
            where.append("substr(depart_date, 1, 7)=?")
            args.append(month)
        if max_price is not None:
            where.append("price<=?")
            args.append(max_price)
        orders = {"price": "price ASC", "date": "depart_date ASC, price ASC",
                  "score": "COALESCE(discount, -1) DESC, price ASC", "recent": "first_seen DESC, price ASC"}
        sql = (f"SELECT * FROM offers WHERE {' AND '.join(where)} ORDER BY {orders.get(order, orders['price'])} "
               f"LIMIT ?")
        return self._rows(sql, [*args, limit])

    def cheapest_per_destination(self, scope: str, month: str | None = None, max_price: float | None = None,
                                 min_nights: int | None = None, max_nights: int | None = None,
                                 extra: Callable[[dict[str, Any]], float] | None = None, *,
                                 direct_only: bool = False, source: str | None = None,
                                 origin_airport: str | None = None) -> list[dict[str, Any]]:
        """Cheapest fare per destination. With `extra` (airport + bags, see costs.py), cheapest all in."""
        where, args = ["active=1", "scope=?"], [scope]
        if direct_only:
            where.append("transfers=0 AND COALESCE(return_transfers, 0)=0")
        if source:
            where.append("source=?")
            args.append(source)
        if origin_airport:
            where.append("origin_airport=?")
            args.append(origin_airport)
        if month:
            where.append("substr(depart_date, 1, 7)=?")
            args.append(month)
        if max_price is not None:
            where.append("price<=?")
            args.append(max_price)
        if min_nights is not None:
            where.append("(nights IS NULL OR nights>=?)")
            args.append(min_nights)
        if max_nights is not None:
            where.append("(nights IS NULL OR nights<=?)")
            args.append(max_nights)
        if extra is None:
            sql = (f"SELECT * FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY destination ORDER BY price) AS rn, "
                   f"COUNT(*) OVER (PARTITION BY destination) AS options FROM offers WHERE {' AND '.join(where)}) "
                   f"WHERE rn=1 ORDER BY price")
            return self._rows(sql, args)
        best: dict[str, tuple[float, dict[str, Any]]] = {}
        options: dict[str, int] = {}
        for r in self._rows(f"SELECT * FROM offers WHERE {' AND '.join(where)} ORDER BY price", args):
            dest = r["destination"]
            options[dest] = options.get(dest, 0) + 1
            total = r["price"] + extra(r)
            if dest not in best or total < best[dest][0]:
                best[dest] = (total, r)
        out = [r | {"options": options[d]} for d, (_, r) in best.items()]
        out.sort(key=lambda r: (best[r["destination"]][0], r["price"]))
        return out

    def alternatives(self, ids: Iterable[int]) -> dict[int, list[dict[str, Any]]]:
        """For each offer, the cheapest current price other sources have for the same trip (route and
        dates, any London airport), e.g. a live Ryanair fare next to a cached Travelpayouts one."""
        ids = list(dict.fromkeys(ids))
        out: dict[int, list[dict[str, Any]]] = {}
        for i in range(0, len(ids), 500):  # SQLite caps bound parameters
            chunk = ids[i:i + 500]
            rows = self._rows(
                f"SELECT a.id AS id, b.source AS source, MIN(b.price) AS price, b.currency AS currency, "
                f"MAX(b.last_seen) AS last_seen FROM offers a JOIN offers b ON b.route=a.route "
                f"AND b.depart_date=a.depart_date AND COALESCE(b.return_date, '')=COALESCE(a.return_date, '') "
                f"AND b.source!=a.source AND b.active=1 AND b.currency=a.currency "
                f"WHERE a.id IN ({', '.join('?' * len(chunk))}) GROUP BY a.id, b.source ORDER BY price", chunk)
            for r in rows:
                out.setdefault(r.pop("id"), []).append(r)
        return out

    def set_status(self, oid: int, status: str) -> bool:
        with self.lock:
            n = self.db.execute("UPDATE offers SET status=? WHERE id=?", (status, oid)).rowcount
            self.db.commit()
        return n > 0

    def mark_all_seen(self, kind: str = "all") -> int:
        cond = {"discover": "AND scope='discover'", "watch": "AND watch_id IS NOT NULL"}.get(kind, "")
        with self.lock:
            n = self.db.execute(f"UPDATE offers SET status='seen' WHERE status='new' {cond}").rowcount
            self.db.commit()
        return n

    def set_live(self, oid: int, price: float | None, currency: str | None, summary: str,
                 google: dict[str, Any] | None = None) -> None:
        with self.lock:
            self.db.execute("UPDATE offers SET live_price=?, live_currency=?, live_summary=?, live_checked_at=? "
                            "WHERE id=?", (price, currency, summary, _now(), oid))
            if google:
                self.db.execute("UPDATE offers SET google_level=?, google_low=?, google_high=?, "
                                "google_checked_at=? WHERE id=?",
                                (google.get("level"), google.get("low"), google.get("high"), _now(), oid))
            self.db.commit()

    # --- API usage (SerpApi's monthly allowance) ------------------------------------------

    def add_usage(self, provider: str, searches: int, day: date) -> None:
        if searches <= 0:
            return
        with self.lock:
            self.db.execute("INSERT INTO api_usage VALUES (?,?,?) ON CONFLICT(day, provider) "
                            "DO UPDATE SET searches=searches+excluded.searches", (day.isoformat(), provider, searches))
            self.db.commit()

    def usage(self, provider: str, day: date) -> dict[str, int]:
        rows = self._rows("SELECT COALESCE(SUM(searches), 0) AS month, "
                          "COALESCE(SUM(CASE WHEN day=? THEN searches END), 0) AS today "
                          "FROM api_usage WHERE provider=? AND substr(day, 1, 7)=?",
                          (day.isoformat(), provider, day.isoformat()[:7]))
        return {"month": int(rows[0]["month"]), "today": int(rows[0]["today"])}

    def get_kv(self, key: str) -> Any:
        rows = self._rows("SELECT value FROM kv WHERE key=?", (key,))
        return json.loads(rows[0]["value"]) if rows else None

    def put_kv(self, key: str, value: Any) -> None:
        with self.lock:
            self.db.execute("INSERT INTO kv(key, value) VALUES(?, ?) "
                            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))
            self.db.commit()

    def counts(self) -> dict[str, Any]:
        rows = self._rows("SELECT CASE WHEN scope='discover' THEN 'discover' ELSE 'watch' END AS kind, "
                          "SUM(interesting AND status!='dismissed') AS deals, "
                          "SUM(interesting AND status='new') AS unread, COUNT(*) AS offers "
                          "FROM offers WHERE active=1 AND (scope='discover' OR watch_id IS NOT NULL) GROUP BY kind")
        out = {"discover": {"deals": 0, "unread": 0, "offers": 0}, "watch": {"deals": 0, "unread": 0, "offers": 0}}
        for r in rows:
            out[r["kind"]] = {k: int(r[k] or 0) for k in ("deals", "unread", "offers")}
        return out

    def watch_summaries(self) -> dict[int, dict[str, Any]]:
        rows = self._rows("SELECT watch_id, MIN(price) AS best, COUNT(*) AS offers, SUM(interesting) AS deals, "
                          "SUM(interesting AND status='new') AS unread FROM offers "
                          "WHERE active=1 AND watch_id IS NOT NULL AND status!='dismissed' GROUP BY watch_id")
        return {r["watch_id"]: r for r in rows}

    # --- deal feeds -------------------------------------------------------------------------

    def upsert_feed_items(self, items: Iterable[Any], now: str) -> int:
        """Store feed posts (FeedItem); returns how many were new. Posts that are not about
        London (or the UK) are stored as 'seen' so they never count as unread."""
        new = 0
        with self.lock:
            for i in items:
                exists = self.db.execute("SELECT 1 FROM feed_items WHERE guid=?", (i.guid,)).fetchone()
                status = "new" if i.origin_match in ("london", "uk") else "seen"
                new += exists is None
                self.db.execute(
                    "INSERT INTO feed_items (guid, feed, title, link, published_at, summary, categories, price, "
                    "currency, origin_match, destination, status, first_seen, last_seen) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(guid) DO UPDATE SET title=excluded.title, "
                    "price=excluded.price, currency=excluded.currency, summary=excluded.summary, "
                    "last_seen=excluded.last_seen",
                    (i.guid, i.feed, i.title, i.link, i.published_at, i.summary, json.dumps(i.categories),
                     i.price, i.currency, i.origin_match, i.destination, status, now, now))
            self.db.commit()
        return new

    @staticmethod
    def _origins(include_uk: bool, everything: bool = False) -> tuple[str, ...]:
        return ("london", "uk", "other") if everything else ("london", "uk") if include_uk else ("london",)

    def feed_items(self, *, origins: tuple[str, ...] = ("london", "uk"), include_dismissed: bool = False,
                   limit: int = 200) -> list[dict[str, Any]]:
        where = [f"origin_match IN ({', '.join('?' * len(origins))})"]
        if not include_dismissed:
            where.append("status!='dismissed'")
        rows = self._rows(f"SELECT * FROM feed_items WHERE {' AND '.join(where)} "
                          f"ORDER BY COALESCE(published_at, first_seen) DESC LIMIT ?", [*origins, limit])
        for r in rows:
            r["categories"] = json.loads(r["categories"])
        return rows

    def has_feed_item(self, guid: str) -> bool:
        return bool(self._rows("SELECT 1 FROM feed_items WHERE guid=?", (guid,)))

    def set_feed_status(self, fid: int, status: str) -> bool:
        with self.lock:
            n = self.db.execute("UPDATE feed_items SET status=? WHERE id=?", (status, fid)).rowcount
            self.db.commit()
        return n > 0

    def mark_feed_seen(self) -> int:
        with self.lock:
            n = self.db.execute("UPDATE feed_items SET status='seen' WHERE status='new'").rowcount
            self.db.commit()
        return n

    def feed_unread(self, origins: tuple[str, ...]) -> int:
        rows = self._rows(f"SELECT COUNT(*) AS n FROM feed_items WHERE status='new' "
                          f"AND origin_match IN ({', '.join('?' * len(origins))})", origins)
        return int(rows[0]["n"])

    def prune_feed_items(self, before: str) -> None:
        with self.lock:
            self.db.execute("DELETE FROM feed_items WHERE last_seen < ?", (before,))
            self.db.commit()

    def cheapest_to(self, destinations: Iterable[str]) -> dict[str, dict[str, Any]]:
        """Our own cheapest active fare (any scope) to each destination code."""
        codes = list(dict.fromkeys(destinations))
        if not codes:
            return {}
        rows = self._rows(f"SELECT * FROM (SELECT destination, price, currency, depart_date, return_date, source, "
                          f"ROW_NUMBER() OVER (PARTITION BY destination ORDER BY price) AS rn FROM offers "
                          f"WHERE active=1 AND destination IN ({', '.join('?' * len(codes))})) WHERE rn=1", codes)
        return {r["destination"]: r for r in rows}

    # --- alerts -----------------------------------------------------------------------------

    def unnotified_offers(self) -> list[dict[str, Any]]:
        return self._rows("SELECT * FROM offers WHERE active=1 AND status='new' AND interesting=1 AND notified=0 "
                          "ORDER BY COALESCE(discount, 0) DESC, price")

    def unnotified_feed_items(self) -> list[dict[str, Any]]:
        return self._rows("SELECT * FROM feed_items WHERE status='new' AND notified=0 ORDER BY first_seen")

    def mark_notified(self, offer_ids: list[int], feed_ids: list[int]) -> None:
        with self.lock:
            self.db.executemany("UPDATE offers SET notified=1 WHERE id=?", [(i,) for i in offer_ids])
            self.db.executemany("UPDATE feed_items SET notified=1 WHERE id=?", [(i,) for i in feed_ids])
            self.db.commit()

    def add_notifications(self, items: list[dict[str, Any]], delivered: bool = True) -> None:
        now = _now()
        with self.lock:
            self.db.executemany(
                "INSERT INTO notifications (kind, ref, title, body, link, created_at, delivered) VALUES (?,?,?,?,?,?,?)",
                [(i["kind"], i.get("ref"), i["title"], i["body"], i.get("link"), now, int(delivered)) for i in items])
            self.db.execute("DELETE FROM notifications WHERE id NOT IN "
                            "(SELECT id FROM notifications ORDER BY id DESC LIMIT 500)")
            self.db.commit()

    def notifications(self, *, after: int = 0, unread_only: bool = False, limit: int = 50) -> list[dict[str, Any]]:
        where = "id>?" + (" AND read=0" if unread_only else "")
        return self._rows(f"SELECT * FROM notifications WHERE {where} ORDER BY id DESC LIMIT ?", (after, limit))

    def undelivered_notifications(self) -> list[dict[str, Any]]:
        return self._rows("SELECT * FROM notifications WHERE delivered=0 ORDER BY id")

    def mark_delivered(self, ids: list[int]) -> None:
        with self.lock:
            self.db.executemany("UPDATE notifications SET delivered=1 WHERE id=?", [(i,) for i in ids])
            self.db.commit()

    def notifications_unread(self) -> int:
        return int(self._rows("SELECT COUNT(*) AS n FROM notifications WHERE read=0")[0]["n"])

    def mark_notifications_read(self, up_to: int | None = None) -> int:
        with self.lock:
            n = self.db.execute("UPDATE notifications SET read=1 WHERE read=0 AND id<=?",
                                (up_to if up_to is not None else 2**62,)).rowcount
            self.db.commit()
        return n

    # --- scans ------------------------------------------------------------------------------

    def start_scan(self, scope: str, started_at: str) -> int:
        with self.lock:
            cur = self.db.execute("INSERT INTO scans(scope, started_at, status) VALUES (?,?, 'running')",
                                  (scope, started_at))
            self.db.commit()
            return int(cur.lastrowid)  # type: ignore[arg-type]

    def finish_scan(self, sid: int, status: str, **fields: Any) -> None:
        cols = {"status": status, "finished_at": _now(), **fields}
        with self.lock:
            self.db.execute(f"UPDATE scans SET {', '.join(f'{c}=?' for c in cols)} WHERE id=?", [*cols.values(), sid])
            self.db.commit()

    def scans(self, limit: int = 10) -> list[dict[str, Any]]:
        return self._rows("SELECT * FROM scans ORDER BY id DESC LIMIT ?", (limit,))

    def last_finished_scan(self, scope: str = "all") -> dict[str, Any] | None:
        rows = self._rows("SELECT * FROM scans WHERE scope=? AND status IN ('ok', 'partial') "
                          "ORDER BY id DESC LIMIT 1", (scope,))
        return rows[0] if rows else None
