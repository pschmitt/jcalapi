import asyncio
import datetime
import hashlib
import logging
import os
import re
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import List, Optional

import tzlocal
import xdg
from dateutil.parser import parse as dparse
from diskcache import Cache
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

import jcalapi.utils as utils
from jcalapi import dav, ical, settings
from jcalapi.auth import (
    CALENDAR_FEEDS,
    FEED_PATH,
    SecretMiddleware,
    feed_address,
)
from jcalapi.backend import google_auth
from jcalapi.backend.confluence import get_confluence_events
from jcalapi.backend.exchange import get_exchange_events
from jcalapi.backend.google import get_google_events


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(_refresh_loop())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(lifespan=lifespan)
app.add_middleware(SecretMiddleware)

CALENDAR_DATA = {"confluence": [], "exchange": [], "google": []}
# When the local copy in CALENDAR_DATA was last updated, per backend
LOADED_AT = {}
# The same events for CalDAV, with the LOADED_AT they were made from
DAV_CALENDARS = {}
CACHE = Cache(os.path.join(xdg.xdg_cache_home(), "jcalapi"))
CACHE_KEY_META_SUFFIX = "-metadata"
CACHE_EXPIRY = 60 * 10  # 10 minutes
CACHE_KEY_ERROR_SUFFIX = "-error"
CACHE_KEY_GOOGLE_STATE = "google-login-state"
CACHE_RESTORED = ContextVar("CACHE_RESTORED", default=False)

PAST_DAYS_IMPORT = int(os.environ.get("PAST_DAYS_IMPORT", 0))
FUTURE_DAYS_IMPORT = int(os.environ.get("FUTURE_DAYS_IMPORT", 14))
LOGGER = logging.getLogger(__name__)


def import_range():
    """The first and last day to load, as of now.

    Without PAST_DAYS_IMPORT there is no start, and the backends begin with
    Monday of this week.
    """
    midnight = datetime.datetime.now(tz=tzlocal.get_localzone()).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    start = (
        midnight - datetime.timedelta(days=PAST_DAYS_IMPORT)
        if PAST_DAYS_IMPORT > 0
        else None
    )
    return start, midnight + datetime.timedelta(days=FUTURE_DAYS_IMPORT)


WEB_DIR = os.path.join(os.path.dirname(__file__), "web")


def web_version():
    """Changes with every change to the web files."""
    digest = hashlib.sha256()
    for name in sorted(os.listdir(WEB_DIR)):
        with open(os.path.join(WEB_DIR, name), "rb") as f:
            digest.update(f.read())
    return digest.hexdigest()[:12]


WEB_VERSION = web_version()
OAUTH_COOKIE = "jcalapi_oauth_state"
OAUTH_EXPIRY = 60 * 10  # 10 minutes

app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


def events_merged(ignore_calendars: Optional[List[str]] = None):
    merged = []
    for vals in CALENDAR_DATA.values():
        values = (
            [x for x in vals if x.get("calendar") not in ignore_calendars]
            if ignore_calendars
            else vals
        )
        merged += values
    return merged


def cache_events(key):
    res_data = CACHE.set(key, CALENDAR_DATA[key], expire=CACHE_EXPIRY)
    # Save metadata
    meta = {
        "last-update": datetime.datetime.now(),
        "entries": len(CALENDAR_DATA[key]),
    }
    res_meta = CACHE.set(f"{key}{CACHE_KEY_META_SUFFIX}", meta)
    LOADED_AT[key] = meta["last-update"]
    return res_data, res_meta


def sync_from_cache():
    """Pick up events that another worker process has fetched since."""
    for key in CALENDAR_DATA:
        meta = CACHE.get(f"{key}{CACHE_KEY_META_SUFFIX}")
        if not meta or meta["last-update"] <= LOADED_AT.get(
            key, datetime.datetime.min
        ):
            continue
        cached_data = CACHE.get(key)
        if cached_data is not None:
            CALENDAR_DATA[key] = cached_data
            LOADED_AT[key] = meta["last-update"]


async def isolated(backend, request):
    """Await a backend's reload; its failure must not stop the others."""
    try:
        res = await request
    except Exception as e:
        LOGGER.error(f"Reloading {backend} failed: {type(e).__name__}: {e}")
        CACHE.set(f"{backend}{CACHE_KEY_ERROR_SUFFIX}", type(e).__name__)
        return {"events": None, "error": type(e).__name__}
    CACHE.delete(f"{backend}{CACHE_KEY_ERROR_SUFFIX}")
    return res


async def cache_restore():
    # Load data from cache
    # NOTE: This requires CALENDAR_DATA to be properly initialized (with all
    # the backends as keys)
    for key in CALENDAR_DATA.keys():
        cached_data = CACHE.get(key)
        if cached_data:
            CALENDAR_DATA[key] = cached_data
            LOGGER.info(f"Loaded {key} data from cache")
        else:
            LOGGER.warning(f"Cache for {key} is empty. Requesting refresh")
            if key == "exchange":
                await isolated(key, reload_exchange())
            elif key == "confluence":
                await isolated(key, reload_confluence())
            elif key == "google":
                await isolated(key, reload_google())

    LOGGER.info("Cached values have been restored")
    CACHE_RESTORED.set(True)


async def _refresh_loop():
    while True:
        cache_restored = CACHE_RESTORED.get(False)
        LOGGER.info(f"Refresh tick -> CACHE_RESTORED={cache_restored}")
        if not cache_restored:
            await cache_restore()
        else:
            LOGGER.info("Refreshing events data")
            await reload()
        await asyncio.sleep(60 * settings.REFRESH_MINUTES)


@app.post("/reload")
async def reload(
    confluence_url: Optional[str] = None,
    confluence_username: Optional[str] = None,
    confluence_password: Optional[str] = None,
    exchange_username: Optional[str] = None,
    exchange_password: Optional[str] = None,
    exchange_email: Optional[str] = None,
    exchange_shared_inboxes: Optional[List[str]] = None,
    google_credentials: Optional[str] = None,
    google_calendar_regex: Optional[str] = None,
):
    if exchange_shared_inboxes is None:
        exchange_shared_inboxes = []
    res_google = await isolated(
        "google",
        reload_google(
            credentials=google_credentials,
            calendar_regex=google_calendar_regex,
        ),
    )
    res_confluence = await isolated(
        "confluence",
        reload_confluence(
            url=confluence_url,
            username=confluence_username,
            password=confluence_password,
        ),
    )
    res_exchange = await isolated(
        "exchange",
        reload_exchange(
            username=exchange_username,
            password=exchange_password,
            email=exchange_email,
            shared_inboxes=exchange_shared_inboxes,
        ),
    )
    return {
        "exchange": res_exchange,
        "confluence": res_confluence,
        "google": res_google,
    }


@app.post("/reload/confluence")
async def reload_confluence(
    url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
    convert_email: Optional[bool] = False,
):
    confluence_url = url if url else os.environ.get("CONFLUENCE_URL")
    confluence_username = (
        username if username else os.environ.get("CONFLUENCE_USERNAME")
    )
    confluence_password = (
        password if password else os.environ.get("CONFLUENCE_PASSWORD")
    )
    convert_email = (
        convert_email
        if convert_email
        else os.environ.get("CONFLUENCE_CONVERT_EMAIL", "false")
        in ["true", "yes", "1"]
    )
    backend = "confluence"

    if (
        not confluence_url
        or not confluence_username
        or not confluence_password
    ):
        LOGGER.warning(
            "Confluence URL, username and password are "
            "required to fetch events"
        )
        return {"events": None}

    if confluence_url:
        LOGGER.info(f"Fetch calendar events from Confluence: {confluence_url}")
        start, end = import_range()
        LOGGER.info(f"Collecting events - Start={start}, End={end}")
        CALENDAR_DATA[backend] = await get_confluence_events(
            url=confluence_url,
            username=confluence_username,
            password=confluence_password,
            convert_email=convert_email,
            start=start,
            end=end,
        )
        cache_events(backend)

    return {"events": len(CALENDAR_DATA.get(backend, []))}


@app.post("/reload/exchange")
async def reload_exchange(
    email: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
    shared_inboxes: Optional[List[str]] = None,
    autodiscovery: Optional[bool] = None,
    service_endpoint: Optional[str] = None,
    auth_type: Optional[str] = None,
    version: Optional[str] = None,
):
    if shared_inboxes is None:
        shared_inboxes = []
    exchange_email = email if email else os.environ.get("EXCHANGE_EMAIL")
    exchange_username = (
        username if username else os.environ.get("EXCHANGE_USERNAME")
    )
    exchange_password = (
        password if password else os.environ.get("EXCHANGE_PASSWORD")
    )
    exchange_autodiscovery = (
        autodiscovery
        if autodiscovery is not None
        else os.environ.get("EXCHANGE_AUTODISCOVERY", "true").lower()
        in ["true", "yes", "1", "enable"]
    )
    exchange_service_endpoint = (
        service_endpoint
        if service_endpoint
        else os.environ.get("EXCHANGE_SERVICE_ENDPOINT")
    )
    exchange_auth_type = (
        auth_type if auth_type else os.environ.get("EXCHANGE_AUTH_TYPE")
    )
    exchange_version = (
        version if version else os.environ.get("EXCHANGE_VERSION")
    )
    exchange_shared_inboxes = (
        shared_inboxes
        if shared_inboxes
        else [
            x.strip()
            for x in os.environ.get("EXCHANGE_SHARED_INBOXES", "").split(",")
        ]
    )

    backend = "exchange"

    if not exchange_username or not exchange_password:
        LOGGER.warning(
            "Exchange username and password are required to fetch events"
        )
        return {"events": None}

    LOGGER.info(
        f"Fetch calendar events from Exchange for user {exchange_username}"
    )
    start, end = import_range()
    LOGGER.info(f"Collecting events - Start={start}, End={end}")

    CALENDAR_DATA[backend] = await get_exchange_events(
        username=exchange_username,
        email=exchange_email,
        password=exchange_password,
        shared_inboxes=exchange_shared_inboxes,
        autodiscovery=exchange_autodiscovery,
        service_endpoint=exchange_service_endpoint,
        version=exchange_version,
        auth_type=exchange_auth_type,
        start=start,
        end=end,
    )

    cache_events(backend)

    return {"events": len(CALENDAR_DATA.get(backend, []))}


@app.post("/reload/google")
async def reload_google(
    credentials: Optional[str] = None,
    calendar_regex: Optional[str] = None,
):
    google_credentials = (
        credentials if credentials else os.environ.get("GOOGLE_CREDENTIALS")
    )
    google_calendar_regex = (
        calendar_regex
        if calendar_regex is not None
        else os.environ.get("GOOGLE_CALENDAR_REGEX", "")
    )

    backend = "google"

    if not google_credentials:
        LOGGER.warning("Google credentials are required to fetch events")
        return {"events": None}

    LOGGER.info("Fetching calendar events from google")
    start, end = import_range()
    LOGGER.info(f"Collecting events - Start={start}, End={end}")
    try:
        CALENDAR_DATA[backend] = await get_google_events(
            credentials=google_credentials,
            calendar_regex=google_calendar_regex,
            start=start,
            end=end,
        )
    except google_auth.SignInRequired:
        CACHE.set(CACHE_KEY_GOOGLE_STATE, "sign_in_required")
        raise
    except Exception:
        CACHE.set(CACHE_KEY_GOOGLE_STATE, "error")
        raise
    CACHE.set(CACHE_KEY_GOOGLE_STATE, "ok")
    cache_events(backend)

    return {"events": len(CALENDAR_DATA.get(backend, []))}


def web_file(name):
    with open(os.path.join(WEB_DIR, name), encoding="utf-8") as f:
        page = f.read()
    # Files in the Nix store are dated 1970, so browsers would keep using
    # their old copies for years. A new version gets new addresses instead.
    page = re.sub(r'"(/static/[^"?]+)"', rf'"\1?v={WEB_VERSION}"', page)
    return HTMLResponse(
        page,
        headers={
            "Cache-Control": "no-cache",
            "Content-Security-Policy": (
                "default-src 'none'; script-src 'self'; style-src 'self'; "
                "img-src 'self'; connect-src 'self'; base-uri 'none'; "
                "form-action 'none'; frame-ancestors 'none'"
            ),
            "Referrer-Policy": "no-referrer",
        },
    )


@app.get("/", include_in_schema=False)
async def web_calendar():
    return web_file("index.html")


@app.get("/settings", include_in_schema=False)
@app.get("/settings/", include_in_schema=False)
async def web_settings():
    return web_file("settings.html")


@app.get("/api", include_in_schema=False)
@app.get("/api/", include_in_schema=False)
async def web_api():
    return web_file("api.html")


@app.get("/settings.json")
async def get_settings():
    """The current settings. Secrets are only reported as set or not."""
    res = settings.describe()
    res["feeds"] = feeds()
    for backend in res["backends"]:
        backend["error"] = CACHE.get(
            f"{backend['id']}{CACHE_KEY_ERROR_SUFFIX}"
        )
        if backend["id"] == "google":
            backend["can_sign_in"] = google_auth.client_config() is not None
    return res


@app.get("/auth/google/status")
async def google_status():
    if not os.environ.get("GOOGLE_CREDENTIALS"):
        return {"state": "not_configured", "can_sign_in": False}
    return {
        "state": CACHE.get(CACHE_KEY_GOOGLE_STATE, "unknown"),
        "can_sign_in": google_auth.client_config() is not None,
    }


@app.get("/auth/google/login", include_in_schema=False)
async def google_login(request: Request):
    if (
        not os.environ.get("GOOGLE_CREDENTIALS")
        or google_auth.client_config() is None
    ):
        raise HTTPException(
            status_code=404, detail="No Google OAuth client is configured"
        )
    redirect_uri = os.environ.get("GOOGLE_REDIRECT_URL") or str(
        request.url_for("google_callback")
    )
    url, state, verifier = google_auth.start_flow(redirect_uri)
    # The callback may reach another worker process
    CACHE.set(
        f"google-oauth-{state}", (redirect_uri, verifier), expire=OAUTH_EXPIRY
    )
    response = RedirectResponse(url, status_code=303)
    response.set_cookie(
        OAUTH_COOKIE,
        state,
        max_age=OAUTH_EXPIRY,
        httponly=True,
        samesite="lax",
    )
    return response


@app.get("/auth/google/callback", include_in_schema=False)
async def google_callback(
    request: Request,
    state: str = "",
    code: Optional[str] = None,
    error: Optional[str] = None,
):
    pending = None
    if state and request.cookies.get(OAUTH_COOKIE) == state:
        pending = CACHE.pop(f"google-oauth-{state}")
    if not pending:
        raise HTTPException(
            status_code=400, detail="This sign-in has expired, start again"
        )

    if error or not code:
        result = "denied" if error == "access_denied" else "failed"
    else:
        try:
            await run_in_threadpool(google_auth.finish_flow, code, *pending)
            result = "ok"
        except Exception as e:
            LOGGER.error(f"Google sign-in failed: {type(e).__name__}")
            result = "failed"
    if result == "ok":
        await isolated("google", reload_google())

    response = RedirectResponse(f"/?google={result}", status_code=303)
    response.delete_cookie(OAUTH_COOKIE)
    return response


@app.get("/events")
@app.get("/events/{backend}")
@app.get("/events/{backend}/{calendar}")
async def events(
    backend: Optional[str] = "all", calendar: Optional[str] = "all"
):
    if backend and backend != "all" and backend not in CALENDAR_DATA.keys():
        raise HTTPException(
            status_code=404, detail=f"Unknown backend: {backend}"
        )

    sync_from_cache()
    res = (
        CALENDAR_DATA.get(backend, [])
        if (backend and backend != "all")
        else events_merged()
    )
    if calendar and calendar != "all":
        LOGGER.info(f"Filtering events by calendar name: {calendar}")
        res = [x for x in res if x.get("calendar") == calendar]
    return res


def feeds():
    """The addresses to subscribe to: everything, then each calendar."""
    sync_from_cache()
    calendars = {
        (x["calendar"], backend)
        for backend, events in CALENDAR_DATA.items()
        for x in events
        if x.get("calendar")
    }
    return [{"name": None, "backend": None, "path": feed_address()}] + [
        {
            "name": name,
            "backend": backend,
            "path": feed_address(f"{CALENDAR_FEEDS}{backend}/{name}.ics"),
        }
        for name, backend in sorted(calendars)
    ]


def feed_response(events, name, loaded):
    if not loaded:
        # Calendar apps then keep their events, an empty feed would clear them
        raise HTTPException(status_code=503, detail="No events are loaded yet")
    return Response(
        ical.feed(events, name),
        media_type=ical.MEDIA_TYPE,
        headers={"Cache-Control": "no-cache"},
    )


@app.get(FEED_PATH, response_class=Response)
def merged_feed(
    ignore_calendars: Optional[List[str]] = Query(None),
    only_selected: bool = False,
):
    """All calendars in one iCalendar feed, to subscribe to.

    only_selected leaves out calendars that are not ticked in Google Calendar.
    """
    sync_from_cache()
    events = events_merged(ignore_calendars)
    if only_selected:
        events = [x for x in events if x.get("selected", True)]
    return feed_response(events, "jcalapi", bool(LOADED_AT))


@app.get(CALENDAR_FEEDS + "{backend}/{name:path}.ics", response_class=Response)
def calendar_feed(backend: str, name: str):
    """One calendar as an iCalendar feed, to subscribe to.

    It is empty if the calendar has no events or does not exist.
    """
    sync_from_cache()
    if backend not in CALENDAR_DATA:
        raise HTTPException(status_code=404, detail="Unknown backend")
    events = [x for x in CALENDAR_DATA[backend] if x.get("calendar") == name]
    return feed_response(events, name, backend in LOADED_AT)


def dav_calendars():
    """All calendars for CalDAV, or None if nothing is loaded yet."""
    sync_from_cache()
    res = {}
    for backend, loaded_at in list(LOADED_AT.items()):
        if DAV_CALENDARS.get(backend, (None,))[0] != loaded_at:
            calendars = dav.collections(backend, CALENDAR_DATA[backend])
            DAV_CALENDARS[backend] = (loaded_at, calendars)
        res |= DAV_CALENDARS[backend][1]
    return res if LOADED_AT else None


@app.api_route(
    "/.well-known/caldav",
    methods=["GET", "PROPFIND"],
    include_in_schema=False,
)
async def caldav_discovery():
    return RedirectResponse(dav.ROOT, status_code=301)


@app.api_route("/", methods=["OPTIONS", "PROPFIND"], include_in_schema=False)
@app.api_route(
    "/dav{path:path}",
    methods=dav.READ + dav.WRITE,
    include_in_schema=False,
)
async def caldav(request: Request):
    body = await request.body()

    def answer():
        return dav.handle(
            request.method,
            request.scope["path"],
            request.headers,
            body,
            dav_calendars(),
        )

    return await run_in_threadpool(answer)


@app.get("/meta")
@app.get("/meta/{backend}")
async def get_metadata(backend: Optional[str] = "all"):
    # Single backend
    if backend and backend != "all":
        return CACHE.get(f"{backend}{CACHE_KEY_META_SUFFIX}")
    # All backends
    meta = {}
    for key in CALENDAR_DATA.keys():
        meta[key] = CACHE.get(f"{key}{CACHE_KEY_META_SUFFIX}")
    return meta


@app.get("/now")
async def get_current_events(
    ignore_calendars: Optional[List[str]] = Query(None),
):
    agenda = await get_events_at_date(
        "today", ignore_calendars=ignore_calendars
    )
    now = datetime.datetime.now(tz=tzlocal.get_localzone())
    current_events = []
    for ev in agenda:
        ev_start = ev.get("start")
        ev_end = ev.get("end")
        if isinstance(ev_start, str):
            ev_start = dparse(ev_start)
        if isinstance(ev_end, str):
            ev_end = dparse(ev_end)
        if ev_start < now < ev_end:
            LOGGER.info(f"Event {ev} is happening NOW")
            current_events.append(ev)
    return current_events


@app.get("/today")
@app.get("/today/{hours_prior}")
async def get_todays_agenda(
    ignore_calendars: Optional[List[str]] = Query(None), hours_prior: int = 0
):
    agenda = await get_events_at_date(
        "today", ignore_calendars=ignore_calendars
    )
    now = datetime.datetime.now(tz=tzlocal.get_localzone())
    # now = datetime.datetime.now()
    target_date = now + datetime.timedelta(hours=hours_prior)
    LOGGER.info(f"Get agenda for today's events - {hours_prior} hour")
    current_agenda = []
    for event in agenda:
        ev_end = event.get("end")
        if isinstance(ev_end, str):
            ev_end = dparse(ev_end)
        # Whole day events
        if not isinstance(ev_end, datetime.datetime):
            current_agenda.append(event)
        else:
            if not ev_end.tzinfo:
                ev_end = ev_end.replace(tzinfo=tzlocal.get_localzone())
            if ev_end >= target_date:
                current_agenda.append(event)
    return current_agenda


@app.get("/tom")
@app.get("/tomorrow")
async def get_tomorrows_agenda(
    ignore_calendars: Optional[List[str]] = Query(None),
):
    return await get_events_at_date(
        when="tomorrow", ignore_calendars=ignore_calendars
    )


@app.get("/agenda/{when}")
async def get_events_at_date(
    when: Optional[str] = "today",
    ignore_calendars: Optional[List[str]] = Query(None),
):
    now = datetime.datetime.now(tz=tzlocal.get_localzone())
    target_date = now  # default to today ie now

    if when in ["tomorrow", "tom"]:
        target_date = now + datetime.timedelta(days=1)
    elif when in ["yesterday", "yest"]:
        target_date = now - datetime.timedelta(days=1)
    elif when in ["monday", "mon"]:
        target_date = utils.next_monday()
    elif match := re.match(r"^([+-]?\d+)$", when):
        target_date = now + datetime.timedelta(days=int(match.group(1)))

    LOGGER.info(f"Grabbing agenda for {target_date}")

    sync_from_cache()
    agenda = []

    for ev in events_merged(ignore_calendars):
        LOGGER.debug(
            f"ITEM DATES {ev.get('summary')}: {ev.get('start')} ({type(ev.get('start'))}) -> {ev.get('end')} ({type(ev.get('end'))})"  # noqa: E501
        )
        ev_start = ev.get("start")
        ev_end = ev.get("end")
        if isinstance(ev_start, str):
            ev_start = dparse(ev_start)
        if isinstance(ev_end, str):
            ev_end = dparse(ev_end)
        ev_start_date = (
            ev_start.date()
            if isinstance(ev_start, datetime.datetime)
            else ev_start
        )
        ev_end_date = (
            ev_end.date() if isinstance(ev_end, datetime.datetime) else ev_end
        )
        LOGGER.debug(f"compare: {ev_start}/{ev_end} with {target_date}")
        LOGGER.debug(f"{ev_start_date} vs {target_date.date()}")
        if (
            ev_start_date == target_date.date()
            or ev_end_date == target_date.date()
        ):
            # FIXME Won't this prevent events that occur multiple times
            # in a day from being included more than once?
            if ev.get("uid") in [x.get("uid") for x in agenda]:
                LOGGER.warning(f"Duplicate event skipped: {ev}")
                continue
            agenda.append(ev)

    # remove duplicate entries from agenda
    # agenda = [dict(t) for t in {tuple(d.items()) for d in agenda}]

    # Sort by start time
    return agenda
    # return sorted(
    #     agenda,
    #     key=lambda d: d["start"]
    #     if isinstance(d["start"], datetime.date)
    #     else dparse(d["start"]),
    # )
