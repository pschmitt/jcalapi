import pytest
from fastapi.testclient import TestClient

from jcalapi import app as app_module

ADDRESSES = [
    ("GET", "/"),
    ("GET", "/settings/"),
    ("GET", "/api/"),
    ("GET", "/static/app.js"),
    ("GET", "/docs"),
    ("GET", "/openapi.json"),
    ("GET", "/settings.json"),
    ("GET", "/today"),
    ("GET", "/events"),
    ("GET", "/meta"),
    ("GET", "/auth/google/status"),
    ("GET", "/does-not-exist"),
    ("POST", "/reload"),
]


@pytest.fixture
def web(monkeypatch):
    monkeypatch.delenv("JCALAPI_SECRET", raising=False)
    app_module.CACHE.clear()
    return TestClient(app_module.app)


@pytest.mark.parametrize("value", [None, ""])
def test_open_without_a_secret(web, monkeypatch, value):
    if value is not None:
        monkeypatch.setenv("JCALAPI_SECRET", value)
    for path in ("/", "/today", "/settings.json"):
        assert web.get(path).status_code == 200


@pytest.mark.parametrize("method, path", ADDRESSES)
def test_every_address_asks_for_the_secret(web, monkeypatch, method, path):
    monkeypatch.setenv("JCALAPI_SECRET", "sésame:1")
    response = web.request(method, path)
    assert response.status_code == 401
    assert response.headers["www-authenticate"].startswith("Basic ")


@pytest.mark.parametrize("user", ["", "anyone"])
def test_the_secret_opens_pages_and_api(web, monkeypatch, user):
    monkeypatch.setenv("JCALAPI_SECRET", "sésame:1")
    auth = (user.encode(), "sésame:1".encode())
    for path in ("/", "/settings/", "/api/", "/static/app.js", "/today"):
        assert web.get(path, auth=auth).status_code == 200
    assert "sésame" not in web.get("/settings.json", auth=auth).text


@pytest.mark.parametrize(
    "header",
    [
        "Basic",
        "Basic ???",
        "Basic bm9jb2xvbg==",
        "Bearer secret",
        "Basic Ondyb25n",
    ],
)
def test_wrong_credentials(web, monkeypatch, header):
    monkeypatch.setenv("JCALAPI_SECRET", "secret")
    response = web.get("/today", headers={"Authorization": header})
    assert response.status_code == 401
