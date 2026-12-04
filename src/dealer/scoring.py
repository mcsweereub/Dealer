"""What makes a fare a deal: it is well below what this route usually costs.

History is one row per (route, depart date, return date, day observed), keeping that day's
lowest price, so a fare that sits in the cache for a week doesn't drag the typical price down
by being counted every scan. The baseline is the median over the lookback window, using only
departures in the same month when there are enough of them (seasons differ a lot), else all.

No verdict until the route's history covers `min_history_days` (first to last day observed):
a couple of scans on the same day or two say little about what a route usually costs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from statistics import median
from typing import Any

DEFAULTS: dict[str, Any] = {
    "good_discount": 0.25,   # >= 25% under typical -> "good"
    "great_discount": 0.40,  # >= 40% under typical -> "great"
    "min_samples": 6,        # fewer observations than this -> no verdict yet
    "lookback_days": 60,
    "min_history_days": 7,   # history must span this many days before anything is called a deal
}


@dataclass(frozen=True)
class Score:
    baseline: float | None
    discount: float | None   # 0.3 = 30% below baseline; negative = above
    samples: int
    grade: str | None        # "great" | "good" | None
    new_low: bool
    history_days: int = 0    # days between the first and last observation of this route (inclusive)


HistoryRow = tuple[date, date, float]  # (depart_date, observed_on, price)


def score_price(price: float, depart: date, history: list[HistoryRow], today: date,
                cfg: dict[str, Any] | None = None) -> Score:
    c = {**DEFAULTS, **(cfg or {})}
    min_n = int(c["min_samples"])
    seen_days = [seen for _, seen, _ in history]
    span = (max(seen_days) - min(seen_days)).days + 1 if seen_days else 0
    settled = span >= int(c["min_history_days"])
    same_month = [p for d, _, p in history if (d.year, d.month) == (depart.year, depart.month)]
    pool = same_month if len(same_month) >= min_n else [p for _, _, p in history]
    if len(pool) < min_n:
        return Score(None, None, len(pool), None, False, span)
    baseline = float(median(pool))
    discount = 1 - price / baseline if baseline > 0 else None
    grade = None
    if discount is not None and settled:
        if discount >= c["great_discount"]:
            grade = "great"
        elif discount >= c["good_discount"]:
            grade = "good"
    earlier = [p for _, seen, p in history if seen < today]
    new_low = settled and len(earlier) >= min_n and price < min(earlier)
    return Score(round(baseline, 2), None if discount is None else round(discount, 4), len(pool), grade, new_low,
                 span)
