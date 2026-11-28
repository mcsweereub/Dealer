"""Fare sources. Pick one from the environment: Travelpayouts when its token is set, else demo."""

from __future__ import annotations

from .. import settings
from .base import Fare, FareProvider, FareQuery, LiveOffer, LivePricer, ProviderError
from .demo import DemoProvider
from .duffel import DuffelPricer
from .travelpayouts import TravelpayoutsProvider

__all__ = ["Fare", "FareProvider", "FareQuery", "LiveOffer", "LivePricer", "ProviderError",
           "DemoProvider", "DuffelPricer", "TravelpayoutsProvider", "from_env", "live_pricer_from_env"]


def from_env() -> FareProvider:
    choice = settings.provider_choice()
    token = settings.travelpayouts_token()
    if choice == "demo" or (choice == "auto" and not token):
        return DemoProvider()
    if not token:
        raise SystemExit("DEALER_PROVIDER=travelpayouts but TRAVELPAYOUTS_TOKEN is not set")
    return TravelpayoutsProvider(token, market=settings.travelpayouts_market())


def live_pricer_from_env() -> LivePricer | None:
    token = settings.duffel_token()
    return DuffelPricer(token) if token else None
