import asyncio
import json
import stat
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from google.auth.exceptions import RefreshError
from google.oauth2.credentials import Credentials

from jcalapi import app as app_module
from jcalapi.backend import google_auth

USER = {
    "type": "authorized_user",
    "client_id": "id",
    "client_secret": "fake",
    "refresh_token": "shared",
}
CLIENT = {
    "installed": {
        "client_id": "id",
        "client_secret": "fake",
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
    }
}


@pytest.fixture
def web():
    app_module.CACHE.clear()
    app_module.LOADED_AT.clear()
    for key in app_module.CALENDAR_DATA:
        app_module.CALENDAR_DATA[key] = []
    # Without "with", the refresh loop does not start
    return TestClient(app_module.app, follow_redirects=False)


@pytest.fixture
def google_client(tmp_path, monkeypatch):
    path = tmp_path / "client.json"
    path.write_text(json.dumps(CLIENT))
    monkeypatch.setenv("GOOGLE_CREDENTIALS", str(path))
    return path


def rejecting(*rejected):
    def refresh(self, _request):
        if self.refresh_token in rejected:
            raise RefreshError("invalid_grant")

    return refresh


def test_page_and_assets(web):
    page = web.get("/")
    assert page.status_code == 200
    assert "script-src 'self'" in page.headers["content-security-policy"]
    for asset in ("app.js", "style.css", "icon.svg"):
        assert web.get(f"/static/{asset}").status_code == 200


def test_authorized_user_needs_no_sign_in(tmp_path, monkeypatch):
    path = tmp_path / "credentials.json"
    path.write_text(json.dumps(USER))
    monkeypatch.setattr(Credentials, "refresh", rejecting())
    assert (
        google_auth.load_credentials(str(path)).refresh_token
        == USER["refresh_token"]
    )


def test_rejected_sign_in_falls_back(tmp_path, monkeypatch):
    path = tmp_path / "credentials.json"
    path.write_text(json.dumps(USER))
    saved = {**USER, "refresh_token": "own"}
    (tmp_path / "google-token.json").write_text(json.dumps(saved))

    monkeypatch.setattr(Credentials, "refresh", rejecting())
    assert google_auth.load_credentials(str(path)).refresh_token == "own"
    monkeypatch.setattr(Credentials, "refresh", rejecting("own"))
    assert google_auth.load_credentials(str(path)).refresh_token == "shared"
    monkeypatch.setattr(Credentials, "refresh", rejecting("own", "shared"))
    with pytest.raises(google_auth.SignInRequired):
        google_auth.load_credentials(str(path))


def test_sign_in(web, google_client, monkeypatch):
    seen = {}

    def fetch_token(self, **kwargs):
        seen.update(kwargs, redirect_uri=self.redirect_uri)
        seen["verifier"] = self.code_verifier

    monkeypatch.setattr(google_auth.Flow, "fetch_token", fetch_token)
    monkeypatch.setattr(
        google_auth.Flow,
        "credentials",
        property(lambda _: Credentials.from_authorized_user_info(USER)),
    )

    async def events(**_kwargs):
        return [{"uid": "1", "calendar": "Work"}]

    monkeypatch.setattr(app_module, "get_google_events", events)

    login = web.get("/auth/google/login")
    assert login.status_code == 303
    query = parse_qs(urlsplit(login.headers["location"]).query)
    assert query["scope"] == google_auth.SCOPES
    assert query["access_type"] == ["offline"]
    assert query["code_challenge_method"] == ["S256"]

    state = query["state"][0]
    url = f"/auth/google/callback?code=abc&state={state}"
    done = web.get(url)
    assert done.headers["location"] == "/?google=ok"
    assert seen["code"] == "abc"
    assert seen["verifier"]
    assert seen["redirect_uri"] == query["redirect_uri"][0]
    token = google_client.parent / "google-token.json"
    assert stat.S_IMODE(token.stat().st_mode) == 0o600
    assert web.get("/auth/google/status").json()["state"] == "ok"
    assert [e["uid"] for e in web.get("/events").json()] == ["1"]
    # A state works once
    assert web.get(url).status_code == 400


def test_callback_needs_the_cookie(web, google_client):
    login = web.get("/auth/google/login")
    state = parse_qs(urlsplit(login.headers["location"]).query)["state"][0]
    web.cookies.clear()
    url = f"/auth/google/callback?code=abc&state={state}"
    assert web.get(url).status_code == 400


def test_login_without_client(web):
    assert web.get("/auth/google/login").status_code == 404
    assert web.get("/auth/google/status").json() == {
        "state": "not_configured",
        "can_sign_in": False,
    }


def test_google_failure_does_not_stop_other_backends(
    web, google_client, monkeypatch
):
    async def google(**_kwargs):
        raise google_auth.SignInRequired("sign in")

    async def exchange(**_kwargs):
        return [{"uid": "2", "calendar": "Exchange"}]

    monkeypatch.setattr(app_module, "get_google_events", google)
    monkeypatch.setattr(app_module, "get_exchange_events", exchange)
    monkeypatch.setenv("EXCHANGE_USERNAME", "user")
    monkeypatch.setenv("EXCHANGE_PASSWORD", "fake")

    result = asyncio.run(app_module.reload())
    assert result["exchange"] == {"events": 1}
    assert result["google"] == {"events": None, "error": "SignInRequired"}
    assert web.get("/auth/google/status").json() == {
        "state": "sign_in_required",
        "can_sign_in": True,
    }


def test_events_from_another_worker(web):
    app_module.CALENDAR_DATA["google"] = [{"uid": "3"}]
    app_module.cache_events("google")
    app_module.CALENDAR_DATA["google"] = []
    app_module.LOADED_AT.clear()
    assert [e["uid"] for e in web.get("/events").json()] == ["3"]
