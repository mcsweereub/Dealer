"""Where things are and which keys are set. Everything can be overridden with environment variables.

Keys live in `.env` at the repo root (see .env.example) or in the environment; they are never
returned by the API, only whether they are set.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]


def load_env() -> None:
    load_dotenv(REPO_ROOT / ".env", override=False)


def data_dir() -> Path:
    d = Path(os.environ.get("DEALER_DATA_DIR") or REPO_ROOT / ".dealer_data")
    d.mkdir(parents=True, exist_ok=True)
    return d


def default_db_path() -> Path:
    return data_dir() / "dealer.sqlite3"


def default_static_dir() -> Path:
    return Path(os.environ.get("DEALER_GUI_STATIC") or REPO_ROOT / "ui" / "dist")


def travelpayouts_token() -> str | None:
    return os.environ.get("TRAVELPAYOUTS_TOKEN") or None


def travelpayouts_market() -> str | None:
    return os.environ.get("TRAVELPAYOUTS_MARKET") or None


def serpapi_key() -> str | None:
    return os.environ.get("SERPAPI_KEY") or None


def duffel_token() -> str | None:
    return os.environ.get("DUFFEL_TOKEN") or None


def any_fare_key() -> bool:
    """True when any fare API key is set: then the app shows real data only, never demo fares."""
    return bool(travelpayouts_token() or serpapi_key() or duffel_token())


def imap_config() -> dict[str, str] | None:
    """Mailbox for price-alert emails (e.g. Gmail with an app password); None when not set up."""
    user, password = os.environ.get("ALERTS_IMAP_USER"), os.environ.get("ALERTS_IMAP_PASSWORD")
    if not (user and password):
        return None
    return {"host": os.environ.get("ALERTS_IMAP_HOST") or "imap.gmail.com", "user": user,
            "password": password.replace(" ", ""), "folder": os.environ.get("ALERTS_IMAP_FOLDER") or "INBOX"}


def smtp_config() -> dict | None:
    """Account that sends alert emails. Defaults to the alert-email mailbox (same Gmail app password)."""
    user = os.environ.get("ALERTS_SMTP_USER") or os.environ.get("ALERTS_IMAP_USER")
    password = os.environ.get("ALERTS_SMTP_PASSWORD") or os.environ.get("ALERTS_IMAP_PASSWORD")
    if not (user and password):
        return None
    imap_host = os.environ.get("ALERTS_IMAP_HOST") or "imap.gmail.com"
    default_host = imap_host.replace("imap.", "smtp.", 1) if imap_host.startswith("imap.") else "smtp.gmail.com"
    return {"host": os.environ.get("ALERTS_SMTP_HOST") or default_host,
            "port": int(os.environ.get("ALERTS_SMTP_PORT") or 465), "user": user,
            "password": password.replace(" ", "")}


def provider_choice() -> str:
    """'travelpayouts' | 'demo' | 'auto' (travelpayouts when its token is set; demo only when no key is set)."""
    return (os.environ.get("DEALER_PROVIDER") or "auto").lower()
