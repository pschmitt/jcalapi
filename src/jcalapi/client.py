"""Talks to a running jcalapi, for the jcal command."""

import datetime
import difflib
import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import quote

import httpx

DEFAULT_URL = "http://localhost:7042"
BACKENDS = ("google", "exchange", "confluence")
WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)
DAYS = {
    "today": 0,
    "tod": 0,
    "to": 0,
    "t": 0,
    "tomorrow": 1,
    "tom": 1,
    "yesterday": -1,
    "yest": -1,
}
JOIN_EARLY = datetime.timedelta(minutes=15)
ONE_DAY = datetime.timedelta(days=1)


class JcalError(Exception):
    """Something to tell the user, without a traceback."""


def now():
    return datetime.datetime.now().astimezone()


def clean(value, multiline=False):
    """Text that is safe to print.

    Anybody can send an invitation, so control characters must not reach the
    terminal.
    """
    text = str(value or "").replace("\r\n", "\n")
    if not multiline:
        text = " ".join(text.split())
    return "".join(
        x
        for x in text
        if x == "\n" or unicodedata.category(x) not in ("Cc", "Cf", "Cs")
    ).strip()


def web_link(value):
    """The value if it is nothing but a web address, or else None."""
    value = str(value or "").strip()
    if re.fullmatch(r"https?://[^\s\x00-\x1f\x7f-\x9f]+", value):
        return value
    return None


def parse_time(value):
    # Python 3.10 does not know the Z
    res = datetime.datetime.fromisoformat(re.sub(r"[zZ]$", "+00:00", value))
    return res if res.tzinfo else res.astimezone()


@dataclass(frozen=True)
class Event:
    raw: dict
    start: datetime.datetime
    end: datetime.datetime

    @classmethod
    def parse(cls, raw):
        start = parse_time(raw["start"])
        end = parse_time(raw["end"])
        # A whole day is the same date everywhere, so do not convert it
        if not raw.get("whole_day"):
            start, end = start.astimezone(), end.astimezone()
        return cls(raw, start, end)

    @property
    def key(self):
        return (self.raw.get("uid"), self.start)

    @property
    def whole_day(self):
        return bool(self.raw.get("whole_day"))

    @property
    def cancelled(self):
        return self.raw.get("status") == "cancelled"

    @property
    def summary(self):
        return clean(self.raw.get("summary")) or "(no title)"

    @property
    def calendar(self):
        return clean(self.raw.get("calendar"))

    @property
    def organizer(self):
        return clean(self.raw.get("organizer"))

    @property
    def location(self):
        return clean(self.raw.get("location"))

    @property
    def description(self):
        return clean(self.raw.get("description"), multiline=True)

    @property
    def color(self):
        color = str(self.raw.get("color") or "")
        return color if re.fullmatch(r"#[0-9a-fA-F]{6}", color) else None

    @property
    def join_url(self):
        extra = self.raw.get("extra") or {}
        for value in (
            self.raw.get("conference_url"),
            self.raw.get("location"),
            extra.get("meeting_workspace_url"),
            extra.get("net_show_url"),
        ):
            if link := web_link(value):
                return link
        return None

    @property
    def link(self):
        """The event in its own calendar."""
        extra = self.raw.get("extra") or {}
        return web_link(extra.get("link")) or web_link(extra.get("url"))

    def on(self, first, last=None):
        """Whether any part of it is in these days."""
        last = last or first
        if self.whole_day:
            return self.start.date() <= last and self.end.date() >= first
        ends = self.end.date()
        # Until midnight is not the next day
        if self.end > self.start and self.end.time() == datetime.time.min:
            ends -= ONE_DAY
        return self.start.date() <= last and ends >= first

    def running(self, at):
        return self.start <= at < self.end

    def ended(self, at):
        if self.whole_day:
            return self.end.date() < at.date()
        return self.end <= at

    def matches(self, text):
        words = text.casefold().split()
        haystack = " ".join(
            (self.summary, self.calendar, self.organizer, self.location)
        ).casefold()
        return all(x in haystack for x in words)


def parse_when(word, today=None, extra_words=()):
    """The first and last day that a word such as "tom" or "+3" means."""
    today = today or now().date()
    word = word.lower()
    if word in DAYS:
        day = today + ONE_DAY * DAYS[word]
        return day, day
    if word in ("week", "next-week"):
        monday = today - ONE_DAY * today.weekday()
        if word == "next-week":
            monday += 7 * ONE_DAY
        return monday, monday + 6 * ONE_DAY
    if len(word) >= 3:
        for number, name in enumerate(WEEKDAYS):
            if name.startswith(word):
                # The next one, so never today
                ahead = (number - today.weekday() - 1) % 7 + 1
                return (today + ONE_DAY * ahead,) * 2
    try:
        if re.fullmatch(r"[+-]?\d{1,5}", word):
            return (today + ONE_DAY * int(word),) * 2
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", word):
            return (datetime.date.fromisoformat(word),) * 2
    except (ValueError, OverflowError):
        raise JcalError(f"There is no such day: {word}") from None

    known = [*DAYS, *WEEKDAYS, "week", "next-week", *extra_words]
    close = difflib.get_close_matches(word, known, n=1)
    hint = f" Did you mean {close[0]}?" if close else " See jcal --help."
    raise JcalError(f"Unknown command or day: {clean(word)}.{hint}")


def select(
    events, first, last, calendars=(), ignore=(), search="", since=None
):
    """Events of these days in order, each one once.

    With since, events that had ended by then are left out.
    """
    # As jcal calendars prints them
    calendars = [clean(x) for x in calendars]
    ignore = [clean(x) for x in ignore]
    res = {}
    for event in events:
        if (
            event.on(first, last)
            and (not calendars or event.calendar in calendars)
            and event.calendar not in ignore
            and not (since and event.ended(since))
            and event.matches(search)
        ):
            res.setdefault(event.key, event)
    return sorted(
        res.values(),
        key=lambda x: (x.start.date(), not x.whole_day, x.start, x.summary),
    )


def upcoming(events, at):
    """Events with a time that have not started yet, the next one first."""
    return sorted(
        (
            x
            for x in events
            if x.start > at and not x.whole_day and not x.cancelled
        ),
        key=lambda x: x.start,
    )


def to_join(events, at):
    """The meeting to join now: about to start, or else the latest one."""
    meetings = [
        x
        for x in events
        if x.join_url
        and not x.whole_day
        and not x.cancelled
        and x.start - JOIN_EARLY <= at < x.end
    ]
    soon = upcoming(meetings, at)
    if soon:
        return soon[0]
    return max(meetings, key=lambda x: x.start, default=None)


def duration(delta):
    minutes = max(0, int(delta.total_seconds() + 59) // 60)
    days, minutes = divmod(minutes, 24 * 60)
    hours, minutes = divmod(minutes, 60)
    if days:
        return f"{days}d {hours}h" if hours else f"{days}d"
    if hours:
        return f"{hours}h {minutes}m" if minutes else f"{hours}h"
    return f"{minutes}m"


class Client:
    def __init__(self, url=None, secret=None, transport=None):
        self.url = (url or DEFAULT_URL).rstrip("/")
        self.http = httpx.Client(
            auth=("", secret) if secret else None,
            timeout=15,
            transport=transport,
        )

    def request(self, method, path, **kwargs):
        try:
            res = self.http.request(method, self.url + path, **kwargs)
            res.raise_for_status()
            return res.json()
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
            if code == 401:
                raise JcalError(
                    "jcalapi wants a password, set JCALAPI_SECRET"
                ) from None
            raise JcalError(
                f"jcalapi answered {path} with status {code}"
            ) from None
        except httpx.TimeoutException:
            raise JcalError(f"{self.url} took too long to answer") from None
        except (httpx.HTTPError, httpx.InvalidURL) as e:
            raise JcalError(
                f"Cannot reach jcalapi at {self.url}, is it running?"
                f" ({type(e).__name__})"
            ) from None
        except ValueError:
            raise JcalError(f"{self.url} is not a jcalapi") from None

    def events(self):
        data = self.request("GET", "/events")
        try:
            return [Event.parse(x) for x in data]
        except (AttributeError, KeyError, TypeError, ValueError) as e:
            raise JcalError(
                f"Cannot read the events of {self.url} ({type(e).__name__})"
            ) from None

    def meta(self):
        return self.request("GET", "/meta")

    def reload(self, backend=None):
        """Fetch the calendars again, and return what failed."""
        path = f"/reload/{quote(backend, safe='')}" if backend else "/reload"
        # Exchange can take minutes
        res = self.request("POST", path, timeout=300)
        return {backend: res} if backend else res
