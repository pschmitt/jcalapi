"""Optional password for the API and the web pages (HTTP basic auth)."""

import base64
import binascii
import os
import secrets

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

SECRET_VARIABLE = "JCALAPI_SECRET"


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
