import re

import pytest
from fastapi.testclient import TestClient

from jcalapi import app as app_module


@pytest.fixture
def web(monkeypatch):
    app_module.CACHE.clear()
    for name in ("USERNAME", "PASSWORD", "AUTODISCOVERY"):
        monkeypatch.delenv(f"EXCHANGE_{name}", raising=False)
    return TestClient(app_module.app)


def backend(web, name):
    backends = web.get("/settings.json").json()["backends"]
    return next(x for x in backends if x["id"] == name)


def test_pages(web):
    for path in ("/settings", "/api"):
        assert web.get(path).status_code == 200
    for asset in ("common.js", "settings.js", "api.js"):
        assert web.get(f"/static/{asset}").status_code == 200


def test_browsers_load_the_current_files(web):
    for path in ("/", "/settings", "/settings/", "/api", "/api/"):
        page = web.get(path, follow_redirects=False)
        assert page.status_code == 200
        assert page.headers["cache-control"] == "no-cache"
        assert " - jcalapi</title>" in page.text
        assert "last-modified" not in page.headers
        assets = re.findall(r'"(/static/[^"]+)"', page.text)
        assert len(assets) >= 4
        for asset in assets:
            assert asset.endswith(f"?v={app_module.WEB_VERSION}")
            assert web.get(asset).status_code == 200


def test_missing_settings_are_listed(web, monkeypatch):
    monkeypatch.setenv("EXCHANGE_USERNAME", "user")
    exchange = backend(web, "exchange")
    assert exchange["enabled"] is False
    assert exchange["missing"] == ["EXCHANGE_PASSWORD"]


def test_secrets_are_not_shown(web, monkeypatch):
    monkeypatch.setenv("EXCHANGE_USERNAME", "user")
    monkeypatch.setenv("EXCHANGE_PASSWORD", "do-not-show")
    assert "do-not-show" not in web.get("/settings.json").text
    exchange = backend(web, "exchange")
    assert exchange["enabled"] is True
    password = next(
        x for x in exchange["options"] if x["name"] == "EXCHANGE_PASSWORD"
    )
    assert (password["set"], password["value"]) == (True, None)


@pytest.mark.parametrize("value,expected", [("false", False), (None, True)])
def test_autodiscovery_setting_is_used(web, monkeypatch, value, expected):
    seen = {}

    async def exchange(**kwargs):
        seen.update(kwargs)
        return []

    monkeypatch.setattr(app_module, "get_exchange_events", exchange)
    monkeypatch.setenv("EXCHANGE_USERNAME", "user")
    monkeypatch.setenv("EXCHANGE_PASSWORD", "fake")
    if value:
        monkeypatch.setenv("EXCHANGE_AUTODISCOVERY", value)
    assert web.post("/reload/exchange").json() == {"events": 0}
    assert seen["autodiscovery"] is expected
