"""NYSE trading calendar: sessions, freshness windows and the latest completed session."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from functools import lru_cache
from typing import Optional
from zoneinfo import ZoneInfo

import pandas as pd

ET = ZoneInfo("America/New_York")
CLOSE_BUFFER = time(16, 15)       # data for the session is treated as final after this (ET)


@lru_cache(maxsize=8)
def _sessions(year: int) -> tuple[date, ...]:
    import pandas_market_calendars as mcal

    sched = mcal.get_calendar("NYSE").schedule(start_date=f"{year - 1}-01-01", end_date=f"{year + 1}-12-31")
    return tuple(pd.DatetimeIndex(sched.index).date)


def sessions_between(start: date, end: date) -> list[date]:
    days = set(_sessions(start.year)) | set(_sessions(end.year))
    return sorted(d for d in days if start <= d <= end)


def is_session(d: date) -> bool:
    return d in set(_sessions(d.year))


def previous_session(d: date) -> date:
    prior = [s for s in sessions_between(d - timedelta(days=14), d - timedelta(days=1))]
    return prior[-1]


def latest_completed_session(now: Optional[datetime] = None) -> date:
    now_et = (now or datetime.now(tz=ET)).astimezone(ET)
    today = now_et.date()
    if is_session(today) and now_et.time() >= CLOSE_BUFFER:
        return today
    return previous_session(today)


def session_close_utc(d: date) -> datetime:
    """16:00 ET on session `d`, in UTC: news after this cannot explain that session's move."""
    return datetime.combine(d, time(16, 0), tzinfo=ET).astimezone(ZoneInfo("UTC"))


def market_live(now: Optional[datetime] = None) -> bool:
    """True between the open and the close buffer on a session day: live screens show today, not the last close."""
    now_et = (now or datetime.now(tz=ET)).astimezone(ET)
    return is_session(now_et.date()) and time(9, 30) <= now_et.time() < CLOSE_BUFFER


def trading_days_old(published: date, as_of: date) -> int:
    """Sessions after `published` up to and including `as_of` (0 = published on as_of)."""
    if published >= as_of:
        return 0
    return len([s for s in sessions_between(published + timedelta(days=1), as_of)])


def add_sessions(d: date, n: int) -> Optional[date]:
    ahead = sessions_between(d + timedelta(days=1), d + timedelta(days=n * 2 + 14))
    return ahead[n - 1] if len(ahead) >= n else None
