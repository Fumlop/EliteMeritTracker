"""The Powerplay week: Thursday 08:00 London time to the next Thursday 08:00.

The week a merit was earned in decides which site cycle it belongs to (user,
2026-12-28). No zoneinfo: EDMC's Python on Windows may come without the time zone
database. London is UTC in winter and UTC+1 (BST) from the last Sunday of March
01:00 UTC to the last Sunday of October 01:00 UTC. Tests in emt_tests/test_cycle.py.
"""
from datetime import datetime, timedelta, timezone

THURSDAY = 3
TICK_HOUR_LONDON = 8
BST_SWITCH_HOUR_UTC = 1


def week_start(moment):
    """The latest Thursday 08:00 London at or before `moment`, as a UTC datetime.

    Raises ValueError for a naive datetime: it names no moment.
    """
    if moment.tzinfo is None:
        raise ValueError("week_start needs an aware datetime")

    moment = moment.astimezone(timezone.utc)
    back = (moment.weekday() - THURSDAY) % 7
    tick = _tick_on((moment - timedelta(days=back)).date())
    if tick > moment:
        tick = _tick_on((moment - timedelta(days=back + 7)).date())

    return tick


def week_end(start):
    """The tick after the week that begins at `start`: 7 days, give or take a BST hour."""
    return week_start(start + timedelta(days=7, hours=2))


def _tick_on(day):
    """08:00 London on `day`, in UTC. A BST switch is on a Sunday, never on a Thursday."""
    tick = datetime(day.year, day.month, day.day, TICK_HOUR_LONDON, tzinfo=timezone.utc)
    if _summer(tick):
        tick -= timedelta(hours=1)

    return tick


def _summer(moment):
    """Whether London is on BST at this UTC moment."""
    begins = _last_sunday(moment.year, 3)
    ends = _last_sunday(moment.year, 10)

    return begins <= moment < ends


def _last_sunday(year, month):
    """01:00 UTC on the last Sunday of the month: when BST starts or ends."""
    last = datetime(year, month + 1, 1, BST_SWITCH_HOUR_UTC, tzinfo=timezone.utc)
    last -= timedelta(days=1)

    return last - timedelta(days=(last.weekday() - 6) % 7)
