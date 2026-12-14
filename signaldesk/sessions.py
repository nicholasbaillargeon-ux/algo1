"""NYSE trading days, enough to know which daily bar should already be in the lake.

Rules, not a vendored table, so it never runs out: the ten full-day NYSE holidays with their
weekend-observance rules. Early closes still produce a bar, so they don't matter here. One-off
closures (a national day of mourning) aren't predictable; on such a day the check would expect a
bar that never comes and raise a false alarm, which is the safe direction to be wrong in.
"""
from __future__ import annotations

from functools import lru_cache

import pandas as pd
from pandas.tseries.holiday import (AbstractHolidayCalendar, GoodFriday, Holiday, USLaborDay,
                                    USMartinLutherKingJr, USMemorialDay, USPresidentsDay,
                                    USThanksgivingDay, nearest_workday)


class NYSECalendar(AbstractHolidayCalendar):
    rules = [
        # New Year's Day falling on a Saturday is *not* observed on the Friday before (NYSE rule 7.2).
        Holiday("NewYearsDay", month=1, day=1, observance=lambda d: d + pd.Timedelta(days=1) if d.weekday() == 6 else d),
        USMartinLutherKingJr, USPresidentsDay, GoodFriday, USMemorialDay,
        Holiday("Juneteenth", month=6, day=19, start_date="2022-01-01", observance=nearest_workday),
        Holiday("IndependenceDay", month=7, day=4, observance=nearest_workday),
        USLaborDay, USThanksgivingDay,
        Holiday("Christmas", month=12, day=25, observance=nearest_workday),
    ]


@lru_cache(maxsize=8)
def _holidays(year: int) -> frozenset:
    hs = NYSECalendar().holidays(f"{year - 1}-12-01", f"{year + 1}-01-31")
    return frozenset(d for d in hs if d.weekday() < 5)


def is_session(d) -> bool:
    d = pd.Timestamp(d).normalize()
    return d.weekday() < 5 and d not in _holidays(d.year)


def last_session_before(d) -> pd.Timestamp:
    """The most recent NYSE trading day strictly before date d."""
    d = pd.Timestamp(d).normalize() - pd.Timedelta(days=1)
    while not is_session(d):
        d -= pd.Timedelta(days=1)
    return d


def sessions_between(a, b) -> int:
    """Trading days in (a, b]: how many bars a series ending at a is behind one ending at b."""
    a, b = pd.Timestamp(a).normalize(), pd.Timestamp(b).normalize()
    return sum(is_session(d) for d in pd.date_range(a + pd.Timedelta(days=1), b)) if b > a else 0
