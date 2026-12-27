"""The loaded events over CalDAV (RFC 4791), read-only.

    /dav/                            the user, and where the calendars are
    /dav/calendars/                  one collection per calendar
    /dav/calendars/{id}/             its events
    /dav/calendars/{id}/{event}.ics  one event

Repeating events are already expanded, so every occurrence is an event.
"""

import datetime
import hashlib
from collections import Counter
from dataclasses import dataclass, field
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET

from starlette.responses import Response

from jcalapi import ical

ROOT = "/dav/"
HOME = f"{ROOT}calendars/"
HEADERS = {"DAV": "1, 3, calendar-access"}
READ = ["OPTIONS", "GET", "HEAD", "PROPFIND", "REPORT"]
WRITE = [
    "PUT",
    "POST",
    "DELETE",
    "PROPPATCH",
    "MKCALENDAR",
    "MKCOL",
    "MOVE",
    "COPY",
]
MAX_BODY = 1024 * 1024

D = "{DAV:}"
C = "{urn:ietf:params:xml:ns:caldav}"
CS = "{http://calendarserver.org/ns/}"
APPLE = "{http://apple.com/ns/ical/}"
for prefix, namespace in (("d", D), ("c", C), ("cs", CS), ("a", APPLE)):
    ET.register_namespace(prefix, namespace[1:-1])


class DavError(Exception):
    def __init__(self, status, condition=None):
        super().__init__(status)
        self.status = status
        self.condition = condition


@dataclass
class Item:
    data: bytes
    start: datetime.datetime
    end: datetime.datetime

    @property
    def etag(self):
        return f'"{hashlib.sha256(self.data).hexdigest()[:32]}"'


@dataclass
class Collection:
    name: str
    color: str | None = None
    items: dict[str, Item] = field(default_factory=dict)

    @property
    def tag(self):
        parts = sorted(f"{k}{v.etag}" for k, v in self.items.items())
        return hashlib.sha256("".join(parts).encode()).hexdigest()[:32]


def collection_id(backend, name):
    return f"{backend}-{hashlib.sha256(name.encode()).hexdigest()[:12]}"


def collections(backend, events):
    """Group the events of a backend by calendar."""
    groups = {}
    for event in events:
        if event.get("calendar"):
            groups.setdefault(event["calendar"], []).append(event)
    res = {}
    for name, members in groups.items():
        colors = Counter(x["color"] for x in members if x.get("color"))
        # Most events have the color of their calendar
        color = colors.most_common(1)[0][0] if colors else None
        res[collection_id(backend, name)] = Collection(
            name, color, dict(_item(x) for x in members)
        )
    return res


def _item(event):
    start, end = ical.moment(event["start"]), ical.moment(event["end"])
    # A fixed stamp: the same event must give the same bytes every time
    data = ical.feed([event], None, stamp=start.astimezone(ical.UTC))
    return f"{ical.uid(event).partition('@')[0]}.ics", Item(data, start, end)


def _element(tag, *children, text=None):
    res = ET.Element(tag)
    res.text = text
    res.extend(children)
    return res


def _href(path):
    return _element(f"{D}href", text=path)


def _properties(kind, collection=None, item=None):
    res = {
        f"{D}current-user-principal": [_href(ROOT)],
        f"{D}owner": [_href(ROOT)],
        f"{D}current-user-privilege-set": [
            _element(f"{D}privilege", _element(f"{D}read"))
        ],
    }
    if kind == "item":
        res[f"{D}resourcetype"] = []
        res[f"{D}getetag"] = item.etag
        res[f"{D}getcontenttype"] = f"{ical.MEDIA_TYPE}; component=VEVENT"
        res[f"{D}getcontentlength"] = str(len(item.data))
        res[f"{C}calendar-data"] = item.data.decode("utf-8")
        return res
    types = [_element(f"{D}collection")]
    if kind == "root":
        types.append(_element(f"{D}principal"))
        res[f"{D}displayname"] = "jcalapi"
        res[f"{D}principal-URL"] = [_href(ROOT)]
        res[f"{C}calendar-home-set"] = [_href(HOME)]
    elif kind == "home":
        res[f"{D}displayname"] = "Calendars"
    else:
        types.append(_element(f"{C}calendar"))
        res[f"{D}displayname"] = collection.name
        res[f"{D}supported-report-set"] = [
            _element(
                f"{D}supported-report",
                _element(f"{D}report", _element(f"{C}{x}")),
            )
            for x in ("calendar-query", "calendar-multiget")
        ]
        vevent = _element(f"{C}comp")
        vevent.set("name", "VEVENT")
        res[f"{C}supported-calendar-component-set"] = [vevent]
        res[f"{D}getetag"] = f'"{collection.tag}"'
        res[f"{CS}getctag"] = collection.tag
        if collection.color:
            res[f"{APPLE}calendar-color"] = collection.color
    res[f"{D}resourcetype"] = types
    return res


def _propstat(found, status):
    return _element(
        f"{D}propstat",
        _element(f"{D}prop", *found),
        _element(f"{D}status", text=f"HTTP/1.1 {status}"),
    )


def _response(path, properties, request):
    """Answer the properties that were asked for."""
    prop = request.find(f"{D}prop") if request is not None else None
    if prop is not None:
        names = [x.tag for x in prop]
    else:  # allprop or propname
        names = [x for x in properties if x != f"{C}calendar-data"]
    only_names = request is not None and (
        request.find(f"{D}propname") is not None
    )
    found, missing = [], []
    for name in names:
        value = properties.get(name)
        if name not in properties:
            missing.append(_element(name))
        elif only_names:
            found.append(_element(name))
        elif isinstance(value, str):
            found.append(_element(name, text=value))
        else:
            found.append(_element(name, *value))
    stats = [_propstat(found, "200 OK")] if found or not missing else []
    if missing:
        stats.append(_propstat(missing, "404 Not Found"))
    return _element(f"{D}response", _href(path), *stats)


def _xml(element, status):
    return Response(
        ET.tostring(element, encoding="utf-8", xml_declaration=True),
        status_code=status,
        media_type="application/xml; charset=utf-8",
        headers=HEADERS,
    )


def _parse(body):
    if not body.strip():
        return None
    if len(body) > MAX_BODY or b"<!DOCTYPE" in body:
        raise DavError(400)
    try:
        return ET.fromstring(body)
    except ET.ParseError as e:
        raise DavError(400) from e


def _time(value):
    if value is None:
        return None
    try:
        time = datetime.datetime.strptime(value, "%Y%m%dT%H%M%SZ")
    except ValueError as e:
        raise DavError(400) from e
    return time.replace(tzinfo=ical.UTC)


def _query(collection, request):
    """The events that match the filter of a calendar-query."""
    condition = request.find(f"{C}filter")
    if condition is None:
        return collection.items
    supported = {f"{C}{x}" for x in ("filter", "comp-filter", "time-range")}
    if any(x.tag not in supported for x in condition.iter()):
        raise DavError(403, f"{C}supported-filter")
    names = {x.get("name") for x in condition.iter(f"{C}comp-filter")}
    if not names <= {"VCALENDAR", "VEVENT"}:
        return {}
    res = collection.items
    for limits in condition.iter(f"{C}time-range"):
        first, last = _time(limits.get("start")), _time(limits.get("end"))
        res = {
            name: x
            for name, x in res.items()
            if (last is None or x.start < last)
            and (first is None or x.end > first or x.start >= first)
        }
    return res


def _report(path, collection, request):
    if request is None:
        raise DavError(400)
    missing = []
    if request.tag == f"{C}calendar-query":
        items = _query(collection, request)
    elif request.tag == f"{C}calendar-multiget":
        items = {}
        for href in request.findall(f"{D}href"):
            wanted = unquote(urlsplit((href.text or "").strip()).path)
            name = wanted.removeprefix(path)
            if wanted.startswith(path) and name in collection.items:
                items[name] = collection.items[name]
            else:
                missing.append(href.text)
    else:
        raise DavError(403, f"{D}supported-report")
    return [
        _response(path + name, _properties("item", item=item), request)
        for name, item in items.items()
    ] + [
        _element(
            f"{D}response",
            _href(x),
            _element(f"{D}status", text="HTTP/1.1 404 Not Found"),
        )
        for x in missing
    ]


def _propfind(path, calendars, collection, name, request, depth):
    def one(path, *args, **kwargs):
        return _response(path, _properties(*args, **kwargs), request)

    if name:
        return [one(path, "item", item=collection.items[name])]
    if collection:
        res = [one(path, "calendar", collection)]
        children = collection.items.items() if depth else ()
        return res + [one(path + k, "item", item=v) for k, v in children]
    home = [one(HOME, "home")]
    if path == HOME:
        children = calendars.items() if depth else ()
        return home + [one(f"{HOME}{k}/", "calendar", v) for k, v in children]
    return [one(path, "root")] + (home if depth and path == ROOT else [])


def _locate(path, calendars):
    """The collection and the name of the event that a path points to."""
    if path in ("/", ROOT, HOME):
        return None, None
    key, _, name = path.removeprefix(HOME).partition("/")
    if not path.startswith(HOME) or key not in calendars:
        raise DavError(404)
    if name and name not in calendars[key].items:
        raise DavError(404)
    return calendars[key], name


def handle(method, path, headers, body, calendars):
    """Answer a request.

    calendars maps ids to collections, or is None if nothing is loaded yet.
    """
    try:
        if method == "OPTIONS":
            allow = {"Allow": ", ".join(READ)}
            return Response(status_code=200, headers=HEADERS | allow)
        if method in WRITE:
            raise DavError(403, f"{D}need-privileges")
        if path in (ROOT[:-1], HOME[:-1]):
            path += "/"
        if calendars is None and path not in ("/", ROOT):
            # Apps then keep their events, an empty answer would clear them
            raise DavError(503)
        calendars = calendars or {}
        key = path.removeprefix(HOME)
        if key in calendars:  # without the slash at the end
            path += "/"
        collection, name = _locate(path, calendars)
        if method in ("GET", "HEAD"):
            if not name:
                raise DavError(405)
            item = collection.items[name]
            tag = {"ETag": item.etag}
            return Response(
                item.data, media_type=ical.MEDIA_TYPE, headers=HEADERS | tag
            )
        request = _parse(body)
        if method == "REPORT":
            if not collection or name:
                raise DavError(403, f"{D}supported-report")
            answers = _report(path, collection, request)
        else:
            depth = headers.get("depth", "1") != "0"
            answers = _propfind(
                path, calendars, collection, name, request, depth
            )
        return _xml(_element(f"{D}multistatus", *answers), 207)
    except DavError as e:
        if e.condition:
            error = _element(f"{D}error", _element(e.condition))
            return _xml(error, e.status)
        return Response(status_code=e.status, headers=HEADERS)
