from __future__ import annotations

import pytest

from dealer.store import SETTINGS_DEFAULTS

TOKEN = "test-token-0123456789"  # the hub contract requires at least 16 characters
AUTH = {"X-Hub-Token": TOKEN}


@pytest.fixture(autouse=True)
def _no_quiet_hours_by_default(monkeypatch):
    """Alert tests must not depend on the time of day; quiet-hours tests turn it on explicitly."""
    monkeypatch.setitem(SETTINGS_DEFAULTS, "quiet_enabled", False)
