"""Google sign-in: stored logins and the browser flow of the web page."""

import json
import logging
import os
import pickle
import tempfile

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow

LOGGER = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]


class SignInRequired(Exception):
    """No stored Google login works, somebody has to sign in."""


def _read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def token_path(credentials_path):
    """Where a sign-in through the web page is stored."""
    return os.environ.get("GOOGLE_TOKEN_FILE") or os.path.join(
        os.path.dirname(credentials_path), "google-token.json"
    )


def _stored_logins(credentials_path):
    """Yield the stored logins, the most recent kind first."""
    path = token_path(credentials_path)
    if os.path.exists(path):
        yield path, Credentials.from_authorized_user_info(_read_json(path))

    info = _read_json(credentials_path)
    if info.get("type") == "authorized_user":
        yield credentials_path, Credentials.from_authorized_user_info(info)

    # Written by earlier versions
    path = os.path.join(os.path.dirname(credentials_path), "token.pickle")
    if os.path.exists(path):
        with open(path, "rb") as f:
            yield path, pickle.load(f)


def load_credentials(credentials_path):
    """Return the first stored login that Google still accepts."""
    for path, credentials in _stored_logins(credentials_path):
        if credentials.valid:
            return credentials
        if not credentials.refresh_token:
            continue
        try:
            credentials.refresh(Request())
        except RefreshError as e:
            LOGGER.warning(f"Google rejects the login in {path}: {e.args[0]}")
            continue
        return credentials
    raise SignInRequired("Google sign-in required, open the web page")


def save_credentials(credentials, credentials_path):
    path = token_path(credentials_path)
    # mkstemp creates the file with mode 0600
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(credentials.to_json())
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def client_config():
    """The OAuth client for the browser flow, None if there is none."""
    path = os.environ.get("GOOGLE_CLIENT_FILE") or os.environ.get(
        "GOOGLE_CREDENTIALS"
    )
    if not path:
        return None
    try:
        info = _read_json(path)
    except (OSError, ValueError) as e:
        LOGGER.warning(f"Cannot read the Google OAuth client {path}: {e}")
        return None
    return info if "installed" in info or "web" in info else None


def start_flow(redirect_uri):
    """Return the Google URL to visit, the state and the PKCE verifier."""
    flow = Flow.from_client_config(
        client_config(),
        SCOPES,
        redirect_uri=redirect_uri,
        autogenerate_code_verifier=True,
    )
    url, state = flow.authorization_url(
        access_type="offline", prompt="consent"
    )
    return url, state, flow.code_verifier


def finish_flow(code, redirect_uri, code_verifier):
    flow = Flow.from_client_config(
        client_config(),
        SCOPES,
        redirect_uri=redirect_uri,
        code_verifier=code_verifier,
    )
    flow.fetch_token(code=code)
    save_credentials(flow.credentials, os.environ["GOOGLE_CREDENTIALS"])
