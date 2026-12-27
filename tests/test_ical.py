import datetime
from types import SimpleNamespace

import icalendar
import pytest
from fastapi.testclient import TestClient
from gcsa.attendee import Attendee
from gcsa.reminders import EmailReminder, PopupReminder
from gcsa.serializers.reminder_serializer import ReminderSerializer

from jcalapi import app as app_module
from jcalapi.auth import feed_key
from jcalapi.backend.google import popup_reminders

TZ = datetime.timezone(datetime.timedelta(hours=1))


def event(**kwargs):
    return {
        "uid": "series",
        "backend": "google",
        "calendar": "Work",
        "summary": "Review; part 1, ü",
        "description": "Agenda:\nstorage",
        "location": "Room 4.12",
        "conference_url": None,
        "start": datetime.datetime(2026, 12, 22, 13, 0, tzinfo=TZ),
        "end": datetime.datetime(2026, 12, 22, 14, 0, tzinfo=TZ),
        "whole_day": False,
        "status": "confirmed",
        "extra": {"link": "https://calendar.example.com/1"},
    } | kwargs


@pytest.fixture
def web(monkeypatch):
    monkeypatch.delenv("JCALAPI_SECRET", raising=False)
    app_module.CACHE.clear()

    def load(*events):
        monkeypatch.setitem(app_module.CALENDAR_DATA, "google", list(events))
        monkeypatch.setattr(
            app_module, "LOADED_AT", {"google": datetime.datetime.now()}
        )
        return TestClient(app_module.app)

    return load


def parse(response):
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/calendar")
    return icalendar.Calendar.from_ical(response.content).walk("VEVENT")


def test_event(web):
    client = web(event(color="#16a765", reminders=[10, 60]))
    (res,) = parse(client.get("/calendar.ics"))
    assert str(res["summary"]) == "Review; part 1, ü"
    assert str(res["location"]) == "Room 4.12"
    assert res.decoded("dtstart") == datetime.datetime(
        2026, 12, 22, 12, 0, tzinfo=datetime.timezone.utc
    )
    assert str(res["url"]) == "https://calendar.example.com/1"
    assert str(res["x-apple-calendar-color"]) == "#16a765"
    assert [x.decoded("trigger") for x in res.walk("VALARM")] == [
        datetime.timedelta(minutes=-10),
        datetime.timedelta(minutes=-60),
    ]


def test_meeting_link_wins(web):
    link = "https://teams.microsoft.com/l/meetup-join/1"
    (res,) = parse(web(event(conference_url=link)).get("/calendar.ics"))
    assert str(res["url"]) == link


@pytest.mark.parametrize("last", ["23:59:59.999999", "23:59:59"])
def test_whole_days_end_on_the_next_day(web, last):
    client = web(
        event(
            whole_day=True,
            start=datetime.datetime(2026, 12, 24, tzinfo=TZ),
            end=datetime.datetime.fromisoformat(f"2026-12-26T{last}+01:00"),
        )
    )
    (res,) = parse(client.get("/calendar.ics"))
    assert res.decoded("dtstart") == datetime.date(2026, 12, 24)
    assert res.decoded("dtend") == datetime.date(2026, 12, 27)


def test_a_series_has_different_uids(web):
    later = datetime.timedelta(days=7)
    first = event()
    second = event(start=first["start"] + later, end=first["end"] + later)
    client = web(first, second)
    uids = {str(x["uid"]) for x in parse(client.get("/calendar.ics"))}
    assert len(uids) == 2
    assert uids == {str(x["uid"]) for x in parse(client.get("/calendar.ics"))}


def test_ignore_calendars(web):
    client = web(event(), event(calendar="Family"))
    res = parse(client.get("/calendar.ics?ignore_calendars=Work"))
    assert len(res) == 1


def test_only_selected(web):
    client = web(
        event(calendar="A", selected=True), event(calendar="B", selected=False)
    )
    assert len(parse(client.get("/calendar.ics"))) == 2
    (res,) = parse(client.get("/calendar.ics?only_selected=true"))
    assert "A" in str(res["categories"].to_ical())


def test_missing_values(web):
    client = web(
        event(summary=None, description=None, location=None, extra=None)
    )
    assert len(parse(client.get("/calendar.ics"))) == 1


def test_the_key_opens_only_the_feed(web, monkeypatch):
    client = web(event())
    monkeypatch.setenv("JCALAPI_SECRET", "secret")
    key = feed_key("secret")
    assert "secret" not in key
    assert len(parse(client.get(f"/calendar.ics?key={key}"))) == 1
    assert len(parse(client.get("/calendar.ics", auth=("", "secret")))) == 1
    for path in (
        "/calendar.ics",
        "/calendar.ics?key=",
        "/calendar.ics?key=secret",
        f"/calendar.ics?key={feed_key('other')}",
        f"/events?key={key}",
        f"/settings.json?key={key}",
    ):
        assert client.get(path).status_code == 401
    settings = client.get("/settings.json", auth=("", "secret")).json()
    assert settings["feeds"][0]["path"] == f"/calendar.ics?key={key}"


def test_google_reminders():
    calendar = SimpleNamespace(default_reminders=[PopupReminder(30)])

    def reminders(whole_day=False, attendees=(), default=False, own=()):
        ev = SimpleNamespace(
            attendees=attendees, default_reminders=default, reminders=own
        )
        return popup_reminders(ev, calendar, whole_day)

    at_start = ReminderSerializer.to_object({"method": "popup", "minutes": 0})
    assert reminders(default=True) == [30]
    assert reminders(default=True, whole_day=True) == []
    assert reminders(own=[EmailReminder(5), at_start]) == [0]
    assert reminders() == []
    me = Attendee("me@example.com", _is_self=True, _response_status="declined")
    assert reminders(default=True, attendees=[me]) == []


NAMES = ["Work", "Müller & Söhne / Team?", "a.ics", "🎉 50%"]


@pytest.mark.parametrize("secret", [None, "secret"])
def test_one_feed_per_calendar(web, monkeypatch, secret):
    client = web(*[event(calendar=x, summary=x) for x in NAMES])
    auth = None
    if secret:
        monkeypatch.setenv("JCALAPI_SECRET", secret)
        auth = ("", secret)
    merged, *single = client.get("/settings.json", auth=auth).json()["feeds"]
    assert len(parse(client.get(merged["path"]))) == len(NAMES)
    assert {x["name"] for x in single} == set(NAMES)
    for feed in single:
        (res,) = parse(client.get(feed["path"]))
        assert str(res["summary"]) == feed["name"]


def test_a_calendar_key_opens_only_that_calendar(web, monkeypatch):
    client = web(event(), event(calendar="Family"))
    monkeypatch.setenv("JCALAPI_SECRET", "secret")
    key = feed_key("secret", "/calendars/google/Family.ics")
    assert (
        client.get(f"/calendars/google/Family.ics?key={key}").status_code
        == 200
    )
    for path in ("/calendars/google/Work.ics", "/calendar.ics", "/events"):
        assert client.get(f"{path}?key={key}").status_code == 401


def test_unknown_calendars(web):
    client = web(event())
    assert parse(client.get("/calendars/google/Other.ics")) == []
    assert client.get("/calendars/other/Work.ics").status_code == 404


def test_not_ready_before_the_first_load(web, monkeypatch):
    client = web()
    assert parse(client.get("/calendar.ics")) == []
    monkeypatch.setattr(app_module, "LOADED_AT", {})
    for path in ("/calendar.ics", "/calendars/google/Work.ics"):
        assert client.get(path).status_code == 503
