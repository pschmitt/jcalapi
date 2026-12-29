import datetime

import pytest
from rich.cells import cell_len
from test_cli import NOON, TODAY, raw, whole_day
from textual.color import Color

from jcalapi import views
from jcalapi.client import ONE_DAY, Event

HOUR = ONE_DAY / 24
BLACK = Color(0, 0, 0)


def event(uid, start=NOON, hours=1, **kwargs):
    return Event.parse(raw(uid, start, hours, **kwargs))


def text(lines):
    return "\n".join(x.plain for x in lines)


def test_overlapping_events_share_the_day():
    events = [
        event("long", NOON, 3),
        event("a", NOON + HOUR),
        event("b", NOON + 2 * HOUR),
        event("alone", NOON + 4 * HOUR),
    ]
    assert [
        (x.raw["uid"], lane, n) for x, lane, n in views.lanes(events, TODAY)
    ] == [
        ("long", 0, 2),
        ("a", 1, 2),
        ("b", 1, 2),
        ("alone", 0, 1),
    ]


def test_an_event_over_midnight():
    late = event("late", NOON + 11 * HOUR, 2)
    assert views.rows_of(late, TODAY) == (46, 48)
    assert views.rows_of(late, TODAY + ONE_DAY) == (0, 2)
    empty = event("empty", NOON, 0)
    assert views.rows_of(empty, TODAY) == (24, 25)


@pytest.mark.parametrize("width", [20, 71, 120])
def test_week(width):
    monday = TODAY - ONE_DAY
    days = [monday + i * ONE_DAY for i in range(7)]
    lunch = event("1", summary="🏝️ 会议会议会议会议会议会议会议")
    trip = Event.parse(whole_day("2026-12-22", "2026-12-30", summary="Trip"))
    view = views.time_grid(
        [trip, lunch], days, width, NOON, TODAY, lunch, BLACK
    )
    assert len(view.body) == 48
    assert {cell_len(x.plain) for x in view.head + view.body} == {width}
    assert "Tr" in text(view.head)
    assert view.focus == (24, 26)
    hit = next(x for x in view.hits if x.event == lunch)
    assert hit.day == TODAY
    assert views.hit_at(view.hits, hit.left, hit.y) == hit
    assert views.hit_at(view.hits, hit.left, 0).event is None
    bars = [x.day for x in view.head_hits if x.event == trip]
    assert bars == days[:3]


@pytest.mark.parametrize("width, height", [(20, 5), (71, 24), (140, 50)])
def test_month(width, height):
    events = [event(str(i), NOON + i * HOUR / 4) for i in range(12)]
    view = views.month_grid(
        events, TODAY, width, height, NOON, events[0], BLACK
    )
    assert {cell_len(x.plain) for x in view.head + view.body} == {width}
    if height >= 10:
        assert "+" in text(view.body)
        assert len(view.body) <= height
        assert "Event" in text(view.body)


def test_days_of_a_month():
    days = views.month_days(datetime.date(2026, 2, 10))
    assert days[0] == datetime.date(2026, 1, 26)
    assert days[-1] == datetime.date(2026, 3, 1)
