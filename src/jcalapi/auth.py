"""Optional password for the API and the web pages (HTTP basic auth)."""

import base64
import binascii
import hashlib
import hmac
import os
import secrets
from urllib.parse import quote

from starlette.datastructures import Headers, QueryParams
from starlette.responses import JSONResponse

SECRET_VARIABLE = "JCALAPI_SECRET"
FEED_PATH = "/calendar.ics"
CALENDAR_FEEDS = "/calendars/"


def authorized(header, secret):
    """Check an Authorization header. Any username is accepted."""
    scheme, _, value = (header or "").partition(" ")
    if scheme.lower() != "basic":
        return False
    try:
        credentials = base64.b64decode(value.strip(), validate=True)
    except (binascii.Error, ValueError):
        return False
    _, separator, password = credentials.partition(b":")
    return bool(separator) and secrets.compare_digest(
        password, secret.encode("utf-8")
    )


def is_feed(path):
    return path == FEED_PATH or (
        path.startswith(CALENDAR_FEEDS) and path.endswith(".ics")
    )


def feed_key(secret, path=FEED_PATH):
    """Opens one feed only, for calendar apps that cannot send a password.

    The secret cannot be derived from it.
    """
    return hmac.new(
        secret.encode("utf-8"), path.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def feed_address(path=FEED_PATH):
    """The path to subscribe to, with the key if a secret is set."""
    secret = os.environ.get(SECRET_VARIABLE)
    return quote(path) + (f"?key={feed_key(secret, path)}" if secret else "")


def feed_authorized(scope, secret):
    path = scope["path"]
    if not is_feed(path) or scope["method"] not in ("GET", "HEAD"):
        return False
    key = QueryParams(scope.get("query_string", b"")).get("key", "")
    return secrets.compare_digest(
        key.encode("utf-8"), feed_key(secret, path).encode("utf-8")
    )


class SecretMiddleware:
    """Ask for the secret on every address, if one is set."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        secret = os.environ.get(SECRET_VARIABLE)
        if (
            not secret
            or scope["type"] != "http"
            or authorized(Headers(scope=scope).get("authorization"), secret)
            or feed_authorized(scope, secret)
        ):
            await self.app(scope, receive, send)
            return
        response = JSONResponse(
            {"detail": "Wrong or missing password"},
            status_code=401,
            headers={
                "WWW-Authenticate": 'Basic realm="jcalapi", charset="UTF-8"',
                "Cache-Control": "no-store",
            },
        )
        await response(scope, receive, send)
