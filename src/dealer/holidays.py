"""UK (England & Wales) bank holidays, the breaks they make, and how much annual leave a trip uses.

Bank holidays are worked out from the rules (Easter, first/last Mondays, substitute days), so there's
nothing to download. One-off holidays (a coronation, a jubilee) aren't known in advance and are missed.
Scotland and Northern Ireland have different days; this is the England & Wales list.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


def easter(year: int) -> date:
    """Easter Sunday (anonymous Gregorian algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    ll = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ll) // 451
    month, day = divmod(h + ll - 7 * m + 114, 31)
    return date(year, month, day + 1)


def _first_monday(year: int, month: int) -> date:
    d = date(year, month, 1)
    return d + timedelta(days=(7 - d.weekday()) % 7)


def _last_monday(year: int, month: int) -> date:
    d = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
    return d - timedelta(days=d.weekday())


def bank_holidays(year: int) -> dict[date, str]:
    """England & Wales bank holidays for a year: {date: name}. Weekend days move to the next free weekday."""
    e = easter(year)
    fixed = [(date(year, 1, 1), "New Year's Day")]
    moving = [(e - timedelta(days=2), "Good Friday"), (e + timedelta(days=1), "Easter Monday"),
              (_first_monday(year, 5), "Early May bank holiday"), (_last_monday(year, 5), "Spring bank holiday"),
              (_last_monday(year, 8), "Summer bank holiday")]
    xmas = [(date(year, 12, 25), "Christmas Day"), (date(year, 12, 26), "Boxing Day")]
    out: dict[date, str] = dict(moving)
    for d, name in fixed + xmas:
        if d.weekday() < 5:
            out[d] = name
    for d, name in fixed + xmas:  # substitute days, after the weekday ones are placed
        if d.weekday() >= 5:
            s = d
            while s.weekday() >= 5 or s in out:
                s += timedelta(days=1)
            out[s] = f"{name} (substitute day)"
    return dict(sorted(out.items()))


def holidays_between(start: date, end: date) -> dict[date, str]:
    out: dict[date, str] = {}
    for y in range(start.year, end.year + 1):
        out.update({d: n for d, n in bank_holidays(y).items() if start <= d <= end})
    return out


def is_workday(d: date, hols: dict[date, str] | None = None) -> bool:
    hols = hols if hols is not None else bank_holidays(d.year)
    return d.weekday() < 5 and d not in hols


def leave_days(depart: date, ret: date, count_travel_days: bool = True) -> int:
    """Working days off a trip needs. Without count_travel_days, you fly after/before work on those days."""
    hols = holidays_between(depart, ret)
    days = [depart + timedelta(days=i) for i in range((ret - depart).days + 1)]
    if not count_travel_days:
        days = days[1:-1]
    return sum(is_workday(d, hols) for d in days)


@dataclass(frozen=True)
class Break:
    """A run of days off (weekend + bank holidays) that contains at least one bank holiday."""
    name: str
    start: date
    end: date

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def trip_dates(self) -> list[tuple[date, date]]:
        """Depart the day before or the first day; return on the last day or the day after."""
        return [(d, r) for d in (self.start - timedelta(days=1), self.start)
                for r in (self.end, self.end + timedelta(days=1))]

    def stretched(self, leave: int) -> list[tuple[str, date, date]]:
        """Add `leave` working days before or after the break, plus any days off they then run into.
        Returns [(side, first day off, last day off)]; you'd fly on the first and last day."""
        out: list[tuple[str, date, date]] = []
        if leave <= 0:
            return out
        for side, step in (("before", -1), ("after", 1)):
            d, used = (self.start if step < 0 else self.end), 0
            while True:
                nxt = d + timedelta(days=step)
                if is_workday(nxt):
                    if used == leave:
                        break
                    used += 1
                d = nxt
            out.append((side, d, self.end) if step < 0 else (side, self.start, d))
        return out

    def covers(self, depart: date, ret: date) -> bool:
        return self.start - timedelta(days=1) <= depart <= self.start and self.end <= ret <= self.end + timedelta(days=1)


def _name(names: list[str]) -> str:
    joined = " ".join(names)
    for key, label in (("Good Friday", "Easter"), ("Easter Monday", "Easter"), ("Christmas", "Christmas"),
                       ("Boxing", "Christmas"), ("New Year", "New Year"), ("Early May", "Early May"),
                       ("Spring", "Spring bank holiday"), ("Summer", "August bank holiday")):
        if key in joined:
            return label
    return names[0]


def breaks(today: date, until: date) -> list[Break]:
    """Bank-holiday breaks starting after today and no later than `until`."""
    hols = holidays_between(today, until + timedelta(days=10))
    seen: set[date] = set()
    out: list[Break] = []
    for h in hols:
        if h in seen:
            continue
        start = end = h
        while not is_workday(start - timedelta(days=1), hols):
            start -= timedelta(days=1)
        while not is_workday(end + timedelta(days=1), hols):
            end += timedelta(days=1)
        names = [hols[d] for d in hols if start <= d <= end]
        seen.update(d for d in hols if start <= d <= end)
        if today < start <= until:
            out.append(Break(_name(names), start, end))
    return out
