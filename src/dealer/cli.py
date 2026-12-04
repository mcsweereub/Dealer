"""`dealer-scan`: one scan from the command line, e.g. from Windows Task Scheduler, so deals are
found even when the app isn't open."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta
from pathlib import Path

from . import providers, settings
from .feeds import FeedPoller
from .mail import mail_from_env
from .notify import Notifier, mailer_from_env
from .scanner import Scanner
from .store import Store


def scan_main() -> None:
    ap = argparse.ArgumentParser(description="Run one Dealer scan and exit.")
    ap.add_argument("--scope", default="all", help="all | discover | watches | watch:<id>")
    ap.add_argument("--db", type=Path)
    ap.add_argument("-q", "--quiet", action="store_true")
    ap.add_argument("--skip-if-recent", type=float, metavar="HOURS",
                    help="do nothing if a full scan finished within this many hours (e.g. the app already scanned)")
    args = ap.parse_args()
    settings.load_env()
    store = Store(args.db or settings.default_db_path())
    if args.skip_if_recent and (last := store.last_finished_scan("all")):
        age = datetime.now() - datetime.fromisoformat(last["started_at"])
        if age < timedelta(hours=args.skip_if_recent):
            print(f"Skipped: last full scan was {age.total_seconds() / 3600:.0f}h ago")
            raise SystemExit(0)
    provider = providers.from_env()
    if provider.name != "demo" and (n := store.purge_demo()) and not args.quiet:
        print(f"Removed {n} demo fares (real data is in use now)")
    started = datetime.now().isoformat(timespec="seconds")
    sid = store.start_scan(args.scope, started)
    res = Scanner(store, provider, google=providers.google_from_env(), extras=[providers.RyanairFares()]).run(
        args.scope, progress=None if args.quiet else print)
    status = "error" if res.errors and len(res.errors) >= max(res.queries, 1) else "partial" if res.errors else "ok"
    msg = res.summary() + (f"; {len(res.errors)} errors: {res.errors[0]}" if res.errors else "")
    store.finish_scan(sid, status, queries=res.queries, fares=res.fares, deals=res.deals, errors=len(res.errors),
                      message=msg)
    print(f"[{provider.name}] {status}: {msg}")
    if args.scope == "all":
        poller = FeedPoller(store, mail=mail_from_env())
        cfg = store.get_settings()
        if poller.due(cfg):
            run = poller.poll(cfg)
            errs = f"; errors: {'; '.join(run.errors)}" if run.errors else ""
            print(f"[feeds] {run.new} new posts from {len(cfg['feed_urls'])} feeds{errs}")
    alerts = Notifier(store, mailer=mailer_from_env()).collect()  # also sends anything held overnight
    if alerts and not args.quiet:
        print(f"[alerts] {len(alerts)}: " + "; ".join(a["title"] for a in alerts[:5]))
    raise SystemExit(0 if status != "error" else 1)


if __name__ == "__main__":
    scan_main()
