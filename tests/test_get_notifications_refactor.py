import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from alexapy_secure.alexaapi import AlexaAPI
from alexapy_secure.const import ALEXA_API_BASE, API_USER_AGENT, DEFAULT_ACCEPT_LANGUAGE
from alexapy_secure.errors import AlexapyConnectionError, AlexapyLoginError


class FakeResponse:
    def __init__(
        self,
        *,
        status=200,
        body="",
        reason="OK",
        content_type="application/json",
    ):
        self.status = status
        self.reason = reason
        self.content_type = content_type
        self._body = body

    async def text(self):
        return self._body


def make_login(*, url="amazon.ca", headers=None, session_closed=False):
    session = SimpleNamespace(
        closed=session_closed,
        get=AsyncMock(),
    )
    return SimpleNamespace(
        email="user@example.com",
        url=url,  # used by _get_alexa_api_base fallback + endpoints URL
        session=session,
        _headers=headers or {},
        _ssl=None,
        status={"login_successful": True},
    )


@pytest.fixture(autouse=True)
def reset_class_state():
    # Ensure class-level cooldown state doesn't bleed between tests
    if hasattr(AlexaAPI, "_notif_last_call"):
        delattr(AlexaAPI, "_notif_last_call")


@pytest.mark.asyncio
async def test_get_alexa_api_base_returns_cached():
    login = make_login()
    login._alexa_api_url = "https://cached.example"
    got = await AlexaAPI._get_alexa_api_base(login)
    assert got == "https://cached.example"
    login.session.get.assert_not_called()


@pytest.mark.asyncio
async def test_get_alexa_api_base_raises_if_session_closed():
    login = make_login(session_closed=True)
    with pytest.raises(AlexapyLoginError):
        await AlexaAPI._get_alexa_api_base(login)


@pytest.mark.asyncio
async def test_get_alexa_api_base_discovers_from_api_endpoints():
    login = make_login(url="amazon.ca")
    # MR expects JSON like {"endpoints": {"alexaApiUrl": "https://na-api-alexa.amazon.com/"}}
    body = json.dumps({"endpoints": {"alexaApiUrl": "https://na-api-alexa.amazon.com/"}})
    login.session.get.return_value = FakeResponse(status=200, body=body)

    got = await AlexaAPI._get_alexa_api_base(login)
    assert got == "https://na-api-alexa.amazon.com"  # trailing slash stripped
    assert login._alexa_api_url == "https://na-api-alexa.amazon.com"


@pytest.mark.asyncio
async def test_get_alexa_api_base_falls_back_to_region_map_on_bad_json():
    login = make_login(url="amazon.ca")
    login.session.get.return_value = FakeResponse(status=200, body="{not json")

    got = await AlexaAPI._get_alexa_api_base(login)
    assert got == ALEXA_API_BASE[".ca"]
    assert login._alexa_api_url == ALEXA_API_BASE[".ca"]


@pytest.mark.asyncio
async def test_get_alexa_api_base_falls_back_to_web_host_if_suffix_unknown():
    login = make_login(url="amazon.unknown")
    login.session.get.return_value = FakeResponse(status=500, body="nope")

    got = await AlexaAPI._get_alexa_api_base(login)
    assert got == "https://alexa.amazon.unknown"
    assert login._alexa_api_url == "https://alexa.amazon.unknown"


@pytest.mark.asyncio
async def test_get_notifications_applies_cooldown_and_skips_second_call(monkeypatch):
    login = make_login()
    monkeypatch.setattr(AlexaAPI, "_get_alexa_api_base", AsyncMock(return_value="https://na-api-alexa.amazon.com"))

    t0 = 1000.0
    monkeypatch.setattr(time, "time", lambda: t0)

    login.session.get.return_value = FakeResponse(
        status=200,
        body=json.dumps({"notifications": [{"id": "1"}]}),
    )
    got1 = await AlexaAPI.get_notifications(login)
    assert got1 == [{"id": "1"}]

    # within 10 seconds -> should return None and not call session.get again
    monkeypatch.setattr(time, "time", lambda: t0 + 1.0)
    got2 = await AlexaAPI.get_notifications(login)
    assert got2 is None
    assert login.session.get.await_count == 1


@pytest.mark.asyncio
async def test_get_notifications_builds_headers_cookie_csrf_and_referer(monkeypatch):
    login = make_login(
        headers={
            "Cookie": "foo=bar",
            "anti-csrftoken-a2z": "TOKEN123",
            "Referer": "https://alexa.amazon.ca/spa/index.html",
        }
    )
    monkeypatch.setattr(AlexaAPI, "_get_alexa_api_base", AsyncMock(return_value="https://na-api-alexa.amazon.com"))

    login.session.get.return_value = FakeResponse(
        status=200,
        body=json.dumps({"notifications": []}),
    )

    got = await AlexaAPI.get_notifications(login)
    assert got == []

    # Validate the actual headers passed to session.get
    _, kwargs = login.session.get.call_args
    headers = kwargs["headers"]

    assert headers["Cookie"] == "foo=bar"
    assert headers["anti-csrftoken-a2z"] == "TOKEN123"
    assert headers["User-Agent"] == API_USER_AGENT
    assert headers["Accept"] == "application/json"
    assert headers["Connection"] == "keep-alive"
    assert headers["Referer"] == "https://alexa.amazon.ca/spa/index.html"
    # MR currently hardcodes Accept-Language to en-CA
    assert headers["Accept-Language"] == DEFAULT_ACCEPT_LANGUAGE


@pytest.mark.asyncio
async def test_get_notifications_uses_csrf_header_name_when_no_anti_csrf(monkeypatch):
    login = make_login(
        headers={
            "cookie": "foo=bar",
            "csrf": "CSRF1",
        }
    )
    monkeypatch.setattr(AlexaAPI, "_get_alexa_api_base", AsyncMock(return_value="https://na-api-alexa.amazon.com"))

    login.session.get.return_value = FakeResponse(
        status=200,
        body=json.dumps({"notifications": []}),
    )

    await AlexaAPI.get_notifications(login)

    _, kwargs = login.session.get.call_args
    headers = kwargs["headers"]
    assert headers["Cookie"] == "foo=bar"
    assert headers["csrf"] == "CSRF1"
    assert "anti-csrftoken-a2z" not in headers


@pytest.mark.asyncio
async def test_get_notifications_returns_none_on_rate_exceeded_400(monkeypatch):
    login = make_login()
    monkeypatch.setattr(AlexaAPI, "_get_alexa_api_base", AsyncMock(return_value="https://na-api-alexa.amazon.com"))
    login.session.get.return_value = FakeResponse(status=400, body="Rate exceeded")

    got = await AlexaAPI.get_notifications(login)
    assert got is None


@pytest.mark.asyncio
async def test_get_notifications_sets_login_unsuccessful_and_raises_on_401(monkeypatch):
    login = make_login()
    monkeypatch.setattr(AlexaAPI, "_get_alexa_api_base", AsyncMock(return_value="https://na-api-alexa.amazon.com"))
    login.session.get.return_value = FakeResponse(status=401, body="nope", reason="Unauthorized")

    with pytest.raises(AlexapyLoginError):
        await AlexaAPI.get_notifications(login)

    assert login.status["login_successful"] is False


@pytest.mark.asyncio
async def test_get_notifications_returns_none_on_invalid_json(monkeypatch):
    login = make_login()
    monkeypatch.setattr(AlexaAPI, "_get_alexa_api_base", AsyncMock(return_value="https://na-api-alexa.amazon.com"))
    login.session.get.return_value = FakeResponse(status=200, body="{nope")

    got = await AlexaAPI.get_notifications(login)
    assert got is None


@pytest.mark.asyncio
async def test_get_notifications_raises_connection_error(monkeypatch):
    login = make_login()
    monkeypatch.setattr(AlexaAPI, "_get_alexa_api_base", AsyncMock(return_value="https://na-api-alexa.amazon.com"))
    login.session.get.side_effect = Exception("boom")  # not aiohttp ClientConnectionError

    # The MR only wraps aiohttp ClientConnectionError -> AlexapyConnectionError.
    # If you want to enforce only that behavior, keep this as a generic exception.
    with pytest.raises(Exception):
        await AlexaAPI.get_notifications(login)
