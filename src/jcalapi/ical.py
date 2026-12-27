"""The loaded events as an iCalendar feed, for calendar apps."""

import datetime
import hashlib

import icalendar
from dateutil.parser import parse as dparse

UTC = datetime.timezone.utc
STATUS = {"confirmed", "tentative", "cancelled"}
MEDIA_TYPE = "text/calendar; charset=utf-8"


def moment(value):
    return dparse(value) if isinstance(value, str) else value


def uid(event):
    """Unique per occurrence: the parts of a series can share their uid."""
    parts = [event.get(x) for x in ("backend", "calendar", "uid", "start")]
    digest = hashlib.sha256("\n".join(map(str, parts)).encode("utf-8"))
    return f"{digest.hexdigest()[:32]}@jcalapi"


def _dates(event):
    start, end = moment(event["start"]), moment(event["end"])
    if not event.get("whole_day"):
        return start.astimezone(UTC), end.astimezone(UTC)
    # The end of a whole day is 23:59:59 here, but the next day in iCalendar
    last = (end - datetime.timedelta(microseconds=1)).date()
    first = start.date()
    return first, max(first, last) + datetime.timedelta(days=1)


def _component(event, stamp):
    start, end = _dates(event)
    extra = event.get("extra") or {}
    res = icalendar.Event()
    res.add("uid", uid(event))
    res.add("dtstamp", stamp)
    res.add("dtstart", start)
    res.add("dtend", end)
    res.add("summary", event.get("summary") or "")
    for name in ("description", "location"):
        if event.get(name):
            res.add(name, str(event[name]))
    url = event.get("conference_url") or extra.get("link") or extra.get("url")
    if url:
        res.add("url", str(url))
    if event.get("calendar"):
        res.add("categories", [str(event["calendar"])])
    if event.get("status") in STATUS:
        res.add("status", event["status"].upper())
    if event.get("color"):
        res.add("x-apple-calendar-color", event["color"])
    for minutes in event.get("reminders") or []:
        alarm = icalendar.Alarm()
        alarm.add("action", "DISPLAY")
        alarm.add("description", event.get("summary") or "")
        alarm.add("trigger", -datetime.timedelta(minutes=minutes))
        res.add_component(alarm)
    return res


def feed(events, name, stamp=None):
    calendar = icalendar.Calendar()
    calendar.add("prodid", "-//pschmitt//jcalapi//EN")
    calendar.add("version", "2.0")
    if name:
        calendar.add("x-wr-calname", name)
    stamp = stamp or datetime.datetime.now(tz=UTC)
    for event in events:
        calendar.add_component(_component(event, stamp))
    return calendar.to_ical()
