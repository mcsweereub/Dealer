from __future__ import annotations

import pytest

from dealer.store import SETTINGS_DEFAULTS


@pytest.fixture(autouse=True)
def _no_quiet_hours_by_default(monkeypatch):
    """Alert tests must not depend on the time of day; quiet-hours tests turn it on explicitly."""
    monkeypatch.setitem(SETTINGS_DEFAULTS, "quiet_enabled", False)
