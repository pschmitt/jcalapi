import datetime
from xml.etree import ElementTree as ET

import icalendar
import pytest
from fastapi.testclient import TestClient

from jcalapi import app as app_module
from jcalapi.dav import APPLE, HOME, ROOT, C, D

TZ = datetime.timezone(datetime.timedelta(hours=1))


def event(day=22, **kwargs):
    return {
        "uid": f"event{day}",
        "backend": "google",
        "calendar": "Work",
        "summary": "Review & <plan>",
        "start": datetime.datetime(2026, 12, day, 13, 0, tzinfo=TZ),
        "end": datetime.datetime(2026, 12, day, 14, 0, tzinfo=TZ),
        "whole_day": False,
        "color": "#16a765",
    } | kwargs


EVENTS = [event(22), event(24), event(23, calendar="Müller / Söhne")]


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("JCALAPI_SECRET", raising=False)
    app_module.CACHE.clear()
    monkeypatch.setattr(app_module, "DAV_CALENDARS", {})
    monkeypatch.setitem(app_module.CALENDAR_DATA, "google", EVENTS)
    monkeypatch.setattr(
        app_module, "LOADED_AT", {"google": datetime.datetime.now()}
    )
    return TestClient(app_module.app)


def props(*names):
    return "<d:prop>" + "".join(f"<{x}/>" for x in names) + "</d:prop>"


def ask(client, method, path, body="", depth="1", status=207, **kwargs):
    namespaces = 'xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"'
    res = client.request(
        method,
        path,
        content=body.replace(">", f" {namespaces}>", 1),
        headers={"Depth": depth},
        **kwargs,
    )
    assert res.status_code == status
    if status != 207:
        return res
    return {
        x.findtext(f"{D}href"): x
        for x in ET.fromstring(res.content).findall(f"{D}response")
    }


def calendars(client):
    res = ask(client, "PROPFIND", HOME)
    return {
        x.findtext(f".//{D}displayname"): path
        for path, x in res.items()
        if x.find(f".//{D}resourcetype/{C}calendar") is not None
    }


def query(start, end, component="VEVENT", more=""):
    return (
        f"<c:calendar-query>{props('d:getetag', 'c:calendar-data')}"
        '<c:filter><c:comp-filter name="VCALENDAR">'
        f'<c:comp-filter name="{component}">'
        f'<c:time-range start="{start}" end="{end}"/>{more}'
        "</c:comp-filter></c:comp-filter></c:filter></c:calendar-query>"
    )


def test_discovery(client):
    for path in ("/", ROOT, "/dav", "/.well-known/caldav"):
        body = f"<d:propfind>{props('d:current-user-principal')}</d:propfind>"
        (res,) = ask(client, "PROPFIND", path, body, depth="0").values()
        principal = f".//{D}current-user-principal/{D}href"
        assert res.findtext(principal) == ROOT
    (res,) = ask(client, "PROPFIND", ROOT, depth="0").values()
    assert res.findtext(f".//{C}calendar-home-set/{D}href") == HOME
    options = client.options(ROOT)
    assert "calendar-access" in options.headers["dav"]


def test_calendars(client):
    assert set(calendars(client)) == {"Work", "Müller / Söhne"}
    path = calendars(client)["Work"]
    res = ask(client, "PROPFIND", path)
    assert res[path].findtext(f".//{APPLE}calendar-color") == "#16a765"
    assert len(res) == 3
    assert list(ask(client, "PROPFIND", path, depth="0")) == [path]


def test_unknown_properties(client):
    body = f"<d:propfind>{props('d:displayname', 'd:quota')}</d:propfind>"
    (res,) = ask(client, "PROPFIND", HOME, body, depth="0").values()
    status = [x.text for x in res.iter(f"{D}status")]
    assert status == ["HTTP/1.1 200 OK", "HTTP/1.1 404 Not Found"]


def test_time_range(client):
    path = calendars(client)["Work"]
    res = ask(
        client, "REPORT", path, query("20261224T000000Z", "20261225T000000Z")
    )
    (found,) = res.values()
    data = found.findtext(f".//{C}calendar-data")
    (vevent,) = icalendar.Calendar.from_ical(data).walk("VEVENT")
    assert vevent.decoded("dtstart").day == 24
    assert str(vevent["summary"]) == "Review & <plan>"
    none = query("20261224T000000Z", "20261225T000000Z", "VTODO")
    assert ask(client, "REPORT", path, none) == {}


def test_unsupported_filter(client):
    path = calendars(client)["Work"]
    more = '<c:prop-filter name="UID"/>'
    body = query("20261224T000000Z", "20261225T000000Z", more=more)
    res = ask(client, "REPORT", path, body, status=403)
    assert b"supported-filter" in res.content


def test_multiget_and_get(client):
    path = calendars(client)["Work"]
    name = next(x for x in ask(client, "PROPFIND", path) if x != path)
    hrefs = "".join(
        f"<d:href>{x}</d:href>"
        for x in (name, f"http://testserver{name}", f"{path}no.ics")
    )
    body = (
        f"<c:calendar-multiget>{props('d:getetag', 'c:calendar-data')}"
        f"{hrefs}</c:calendar-multiget>"
    )
    res = ask(client, "REPORT", path, body)
    assert set(res) == {name, f"{path}no.ics"}
    assert "404" in res[f"{path}no.ics"].findtext(f"{D}status")
    item = client.get(name)
    assert item.headers["etag"] == res[name].findtext(f".//{D}getetag")
    text = res[name].findtext(f".//{C}calendar-data")
    assert item.text.split() == text.split()


def test_tags_change_with_the_events(client, monkeypatch):
    path = calendars(client)["Work"]
    first = client.get(
        next(x for x in ask(client, "PROPFIND", path) if x != path)
    )

    def reload(events):
        monkeypatch.setitem(app_module.CALENDAR_DATA, "google", events)
        app_module.LOADED_AT["google"] = datetime.datetime.now()
        res = ask(client, "PROPFIND", path, depth="0")[path]
        return res.findtext(f".//{D}getetag")

    before = reload(EVENTS)
    assert client.get(first.url.path).headers["etag"] == first.headers["etag"]
    assert reload(list(EVENTS)) == before
    assert reload([event(22, summary="Moved")] + EVENTS[1:]) != before


def test_read_only(client):
    path = calendars(client)["Work"]
    for method in ("PUT", "DELETE", "MKCALENDAR", "PROPPATCH"):
        assert client.request(method, f"{path}x.ics").status_code == 403


def test_bad_requests(client):
    path = calendars(client)["Work"]
    for body in ("<a", '<!DOCTYPE a [<!ENTITY b "c">]><a>&b;</a>'):
        ask(client, "PROPFIND", path, body, status=400)
    ask(client, "REPORT", path, status=400)
    ask(client, "REPORT", path, query("now", "later"), status=400)
    ask(client, "PROPFIND", f"{HOME}google-other/", status=404)
    ask(client, "PROPFIND", f"{path}other.ics", status=404)
    ask(client, "PROPFIND", "/davx", status=404)


def test_not_ready_before_the_first_load(client, monkeypatch):
    monkeypatch.setattr(app_module, "LOADED_AT", {})
    ask(client, "PROPFIND", HOME, status=503)


def test_password(client, monkeypatch):
    monkeypatch.setenv("JCALAPI_SECRET", "secret")
    for path in ("/", ROOT, HOME, "/.well-known/caldav"):
        ask(client, "PROPFIND", path, status=401)
    ask(client, "PROPFIND", HOME, auth=("me", "secret"))
