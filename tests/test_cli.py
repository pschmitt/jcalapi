import asyncio
import datetime
import io
import json

import httpx
import pytest
from rich.console import Console

from jcalapi import cli, client
from jcalapi.client import Client, Event, JcalError

UTC = datetime.timezone.utc
TODAY = datetime.date(2026, 12, 29)  # a Tuesday
NOON = datetime.datetime(2026, 12, 29, 12, 0).astimezone()


def raw(uid="1", start=NOON, hours=1, **kwargs):
    return {
        "uid": uid,
        "backend": "google",
        "calendar": "Work",
        "summary": f"Event {uid}",
        "start": start.isoformat(),
        "end": (start + datetime.timedelta(hours=hours)).isoformat(),
        "whole_day": False,
        **kwargs,
    }


def whole_day(first, last, **kwargs):
    # Google sends microseconds
    return raw(
        start=datetime.datetime.fromisoformat(f"{first}T00:00:00+01:00"),
        **{
            "end": f"{last}T23:59:59.999999+01:00",
            "whole_day": True,
            **kwargs,
        },
    )


def fake(events, status=200, seen=None):
    def answer(request):
        if seen is not None:
            seen.append(request)
        if request.url.path.startswith("/reload"):
            return httpx.Response(
                200,
                json={
                    "google": {"events": 3},
                    "exchange": {"events": None, "error": "Timeout"},
                    "confluence": {"events": None},
                },
            )
        return httpx.Response(status, json=events)

    return httpx.MockTransport(answer)


@pytest.fixture
def jcal(monkeypatch, capsys):
    """Run jcal at noon with these events."""
    monkeypatch.delenv("JCALAPI_SECRET", raising=False)
    monkeypatch.setattr(cli, "now", lambda: NOON)

    def run(events, *argv, **kwargs):
        monkeypatch.setattr(
            cli,
            "Client",
            lambda url, secret: Client(url, secret, fake(events, **kwargs)),
        )
        code = cli.main(list(argv))
        out = capsys.readouterr()
        return code, out.out, out.err

    return run


@pytest.mark.parametrize(
    "word, first, last",
    [
        ("today", 0, 0),
        ("tom", 1, 1),
        ("yesterday", -1, -1),
        ("+3", 3, 3),
        ("-2", -2, -2),
        ("wed", 1, 1),
        ("monday", 6, 6),
        ("tuesday", 7, 7),
        ("week", -1, 5),
        ("next-week", 6, 12),
        ("2026-12-31", 2, 2),
    ],
)
def test_when(word, first, last):
    day = datetime.timedelta(days=1)
    assert client.parse_when(word, TODAY) == (
        TODAY + first * day,
        TODAY + last * day,
    )


def test_a_typo_is_not_today():
    with pytest.raises(JcalError, match="Did you mean reload"):
        client.parse_when("reloasd", TODAY, ["reload"])
    with pytest.raises(JcalError, match="no such day"):
        client.parse_when("2026-02-30", TODAY)


def test_days_of_an_event():
    trip = Event.parse(whole_day("2026-12-22", "2026-12-31"))
    assert trip.on(TODAY)
    assert not trip.on(datetime.date(2027, 1, 1))
    midnight = NOON.replace(hour=0)
    late = Event.parse(raw(start=midnight - 2 * client.ONE_DAY / 24, hours=2))
    assert not late.on(TODAY)
    assert late.on(TODAY - client.ONE_DAY)


def test_control_characters_and_links():
    event = Event.parse(
        raw(
            summary="a\x1b]0;title\x07b\nc\u202e",
            location="javascript:alert(1)",
            conference_url="https://x.example/\x1b[31m",
        )
    )
    assert event.summary == "a]0;titleb c"
    assert event.join_url is None
    assert cli.link_name("https://acme.zoom.us/j/1") == "Zoom"
    assert cli.link_name("https://notzoom.us/j/1") == "notzoom.us"


def test_meeting_to_join():
    hour = datetime.timedelta(hours=1)
    url = "https://acme.zoom.us/j/1"

    def event(uid, start, **kwargs):
        return Event.parse(
            raw(uid, start, 2, **{"conference_url": url, **kwargs})
        )

    long = event("long", NOON - hour)
    late = event("late", NOON - hour / 2)
    soon = event("soon", NOON + hour / 6)
    assert client.to_join([long, late], NOON) == late
    assert client.to_join([long, late, soon], NOON) == soon
    assert client.to_join([event("x", NOON + hour)], NOON) is None
    assert client.to_join([event("x", NOON, status="cancelled")], NOON) is None


def test_plain_output(jcal):
    hour = datetime.timedelta(hours=1)
    events = [
        raw("later", NOON + hour, location="Room 1"),
        raw("over", NOON - 3 * hour),
        raw("later", NOON + hour, location="Room 1"),
        raw("other", NOON + 26 * hour),
    ]
    code, out, _ = jcal(events)
    assert (code, out) == (0, "13:00 - 14:00\tEvent later\tRoom 1\n")
    assert len(jcal(events, "--all")[1].splitlines()) == 2
    assert "Wed 30.12. 14:00" in jcal(events, "week")[1]
    assert "Event other" in jcal(events, "today", "-n", "2")[1]
    assert jcal(events, "-i", "Work")[1:] == ("", "No events\n")
    assert jcal(events, "-s", "ROOM later")[1] == out
    assert "Event later" in jcal(events, "next")[1]
    assert jcal(events, "calendars")[1] == "google\tWork\n"


def test_json(jcal):
    event = raw(conference_url="https://meet.google.com/x")
    assert json.loads(jcal([event], "now", "--raw")[1]) == [event]
    short = json.loads(jcal([event], "-j")[1])[0]
    assert short["time"] == "Tue 29.12. 12:00 - 13:00"
    assert short["join_url"] == "https://meet.google.com/x"
    assert json.loads(jcal([], "-j")[1]) == []


def test_join_opens_the_browser(jcal, monkeypatch):
    opened = []
    monkeypatch.setattr(
        cli.webbrowser, "open", lambda x: opened.append(x) or True
    )
    url = "https://acme.zoom.us/j/1"
    assert jcal([raw(conference_url=url)], "join", "-p")[1] == f"{url}\n"
    assert opened == []
    assert jcal([raw(conference_url=url)], "join")[0] == 0
    assert opened == [url]
    code, _, err = jcal(
        [raw(start=NOON + client.ONE_DAY, conference_url=url)], "join"
    )
    assert code == 1
    assert "The next one is Event 1" in err


def test_reload(jcal):
    seen = []
    code, out, _ = jcal([], "reload", seen=seen)
    assert seen[0].method == "POST"
    assert code == 1
    assert "google: 3 events" in out
    assert "exchange: failed (Timeout)" in out
    assert "confluence: not configured" in out


def test_errors(jcal, monkeypatch):
    seen = []
    code, _, err = jcal([], status=401, seen=seen)
    assert code == 1
    assert "JCALAPI_SECRET" in err
    assert "authorization" not in seen[0].headers
    monkeypatch.setenv("JCALAPI_SECRET", "example")
    jcal([], seen=seen)
    assert seen[1].headers["authorization"].startswith("Basic ")
    assert jcal([], "tomorow", seen=seen)[0] == 1
    assert len(seen) == 2


@pytest.mark.parametrize("wide", [False, True])
def test_table(wide):
    events = [
        raw("1", summary="[red]Review[/]", location="Room 1"),
        whole_day("2026-12-22", "2026-12-31", summary="Vacation"),
    ]
    out = io.StringIO()
    console = Console(file=out, force_terminal=True, width=160)
    cli.show_events(
        console, [Event.parse(x) for x in events], NOON, TODAY, wide
    )
    text = out.getvalue()
    # Names are not markup
    assert "[red]Review[/]" in text
    assert "1h left" in text
    assert "Vacation" in text


def test_tui(monkeypatch):
    from jcalapi import tui

    monkeypatch.setattr(tui, "now", lambda: NOON)
    url = "https://acme.zoom.us/j/1"
    events = [
        raw("standup", conference_url=url, description="[b]Hello"),
        raw("review", NOON + datetime.timedelta(hours=2)),
        raw("party", NOON + client.ONE_DAY),
    ]
    seen = []
    app = tui.JcalApp(Client(transport=fake(events, seen=seen)))
    opened = []
    monkeypatch.setattr(app, "open_url", opened.append)

    def names():
        return [x.raw["uid"] for x in app.shown]

    async def scenario():
        async with app.run_test(size=(120, 30)) as pilot:
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert names() == ["standup", "review", "party"]
            assert app.current.raw["uid"] == "standup"
            for name in ("#events", "#detail", "#hours"):
                styles = app.query_one(name).styles
                assert styles.scrollbar_size_vertical == 1
            # The keys work right away, not only after a search
            await pilot.press("w")
            assert (app.view, app.search) == ("week", "")
            await pilot.press("a")
            # Only o joins, and only then is a missing link worth a warning
            await pilot.press("enter")
            assert opened == []
            await pilot.press("o")
            assert opened == [url]
            await pilot.press("j")
            assert app.current.raw["uid"] == "review"
            assert not app._notifications
            await pilot.press("o")
            assert opened == [url]
            assert len(app._notifications) == 1

            await pilot.press("w")
            assert names() == ["standup", "review", "party"]
            assert app.current.raw["uid"] == "review"
            await pilot.press("right")
            assert app.current.raw["uid"] == "party"
            await pilot.press("m", "enter")
            assert (app.view, names()) == ("day", ["party"])
            await pilot.press("right")
            assert app.current is None
            await pilot.press("m", "pagedown")
            assert app.day == datetime.date(2027, 1, 31)
            await pilot.press("pagedown")
            assert app.day == datetime.date(2027, 2, 28)
            await pilot.press("up")
            assert app.day == datetime.date(2027, 2, 21)
            await pilot.press("t")
            assert app.day == TODAY
            await pilot.press("tab")
            assert app.current.raw["uid"] == "review"

            # A click on an event selects it
            await pilot.press("d")
            await pilot.pause()
            grid = app.query_one("#grid")
            hit = [x for x in grid.hits if x.event][0]
            top = app.query_one("#hours").scroll_offset.y
            await pilot.click("#hours", offset=(hit.left + 1, hit.y - top))
            await pilot.pause()
            assert app.current.raw["uid"] == "standup"
            assert opened == [url]
            await pilot.press("a")
            await pilot.press("slash", *"part")
            await pilot.pause()
            assert names() == ["party"]
            await pilot.press("escape")
            await pilot.pause()
            assert len(names()) == 3
            await pilot.press("r")
            await app.workers.wait_for_complete()
            assert "POST" in [x.method for x in seen]
            await pilot.press("q")

    asyncio.run(scenario())
