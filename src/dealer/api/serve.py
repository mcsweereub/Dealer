"""`dealer-api`: run the API on 127.0.0.1 (what the hub and the desktop launcher start)."""

from __future__ import annotations

import argparse
from pathlib import Path

import uvicorn

from .. import providers, settings
from ..feeds import FeedPoller
from ..mail import mail_from_env
from ..notify import Notifier, mailer_from_env
from ..store import Store
from .app import create_app


def build(db: Path | None = None, static: Path | None = None, token: str | None = None, auto_scan: bool = True):
    settings.load_env()
    google = providers.google_from_env()
    store = Store(db or settings.default_db_path())
    return create_app(store, providers.from_env(), live=providers.live_pricer_from_env(google), google=google,
                      token=token, static_dir=static or settings.default_static_dir(), auto_scan=auto_scan,
                      feeds=FeedPoller(store, mail=mail_from_env()), notifier=Notifier(store, mailer=mailer_from_env()),
                      extras=[providers.RyanairFares()])


def main() -> None:
    ap = argparse.ArgumentParser(description="Dealer local API (hub backend contract).")
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--db", type=Path, help="SQLite file (default: .dealer_data/dealer.sqlite3)")
    ap.add_argument("--static", type=Path, help="built UI folder to serve (default: ui/dist)")
    ap.add_argument("--no-auto-scan", action="store_true", help="don't scan on a timer (scan from the UI only)")
    args = ap.parse_args()
    app = build(args.db, args.static, auto_scan=not args.no_auto_scan)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="info")


if __name__ == "__main__":
    main()
