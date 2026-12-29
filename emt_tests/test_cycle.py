"""The Powerplay week: Thursday 08:00 London to the next Thursday 08:00 London.

Ways it can go wrong, written before emt_core/cycle.py (user, 2026-12-28):
1. The tick is taken as 08:00 UTC all year: an hour late while London is on BST.
2. The BST switch (last Sunday of March / October, 01:00 UTC) lands in the wrong week.
3. A moment exactly at the tick goes to the old week.
4. 07:59:59 London on a Thursday goes to the new week.
5. A moment early on Thursday (before the tick) or late on Wednesday is put into
   the week that has not begun yet.
6. The next week's start is taken as start + 7 days, an hour off across a BST switch.
7. A naive or non-UTC datetime is read as local time.
"""
from datetime import datetime, timedelta, timezone

import pytest

from emt_core import cycle

UTC = timezone.utc


def at(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


@pytest.mark.parametrize("moment, start", [
    ("2026-12-28T22:00:00Z", "2026-12-24T08:00:00Z"),     # winter: London = UTC
    ("2026-12-24T08:00:00Z", "2026-12-24T08:00:00Z"),     # 3: at the tick
    ("2026-12-24T07:59:59Z", "2026-12-17T08:00:00Z"),     # 4: a second before
    ("2026-12-24T00:30:00Z", "2026-12-17T08:00:00Z"),     # 5: early Thursday
    ("2026-12-23T23:59:59Z", "2026-12-17T08:00:00Z"),     # 5: late Wednesday
    ("2026-07-09T07:00:00Z", "2026-07-09T07:00:00Z"),     # 1: summer, 08:00 BST = 07:00 UTC
    ("2026-07-09T07:30:00Z", "2026-07-09T07:00:00Z"),     # 1: would be old week at 08:00 UTC
    ("2026-07-09T06:59:59Z", "2026-07-02T07:00:00Z"),
    ("2026-03-29T01:00:00Z", "2026-03-26T08:00:00Z"),     # 2: BST starts Sun 29 March
    ("2026-04-02T07:00:00Z", "2026-04-02T07:00:00Z"),     # 2: first Thursday on BST
    ("2026-10-25T01:00:00Z", "2026-10-22T07:00:00Z"),     # 2: BST ends Sun 25 October
    ("2026-10-29T07:30:00Z", "2026-10-22T07:00:00Z"),     # 2: first Thursday on GMT, early
    ("2026-10-29T08:00:00Z", "2026-10-29T08:00:00Z"),
])
def test_week_start(moment, start):
    assert cycle.week_start(at(moment)) == at(start)


@pytest.mark.parametrize("start, following", [
    ("2026-12-24T08:00:00Z", "2026-12-31T08:00:00Z"),
    ("2026-03-26T08:00:00Z", "2026-04-02T07:00:00Z"),     # 6: 7 days less an hour
    ("2026-10-22T07:00:00Z", "2026-10-29T08:00:00Z"),     # 6: 7 days and an hour
])
def test_week_end_is_the_next_tick(start, following):
    assert cycle.week_end(at(start)) == at(following)


def test_an_offset_datetime_is_read_by_its_offset():           # 7
    berlin = datetime(2026, 12, 24, 9, 0, tzinfo=timezone(timedelta(hours=1)))
    assert cycle.week_start(berlin) == at("2026-12-24T08:00:00Z")


def test_a_naive_datetime_is_refused():                          # 7
    with pytest.raises(ValueError):
        cycle.week_start(datetime(2026, 12, 24, 9, 0))


def test_every_tick_of_2026_is_a_thursday_at_eight_in_london():
    """Against the known BST dates of 2026: 29 March and 25 October."""
    moment = at("2026-01-01T12:00:00Z")
    for _ in range(53):
        start = cycle.week_start(moment)
        summer = at("2026-03-29T01:00:00Z") <= start < at("2026-10-25T01:00:00Z")
        london = start + timedelta(hours=1 if summer else 0)
        assert (london.weekday(), london.hour, london.minute) == (3, 8, 0), start
        moment += timedelta(days=7)


@pytest.mark.parametrize("starts_at, week", [
    ("2026-12-24T08:30:00+00:00", ("2026-12-24T08:00:00Z", "2026-12-31T08:00:00Z")),
    ("2026-12-24T07:00:00+00:00", ("2026-12-24T08:00:00Z", "2026-12-31T08:00:00Z")),  # 1 h early
    ("2026-12-24T06:59:59+00:00", ("2026-12-17T08:00:00Z", "2026-12-24T08:00:00Z")),  # past it
])
def test_the_site_week_allows_an_hour_early_switch(starts_at, week):
    from emt_core import site
    assert site.week_of(starts_at) == week
