from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from alexapy_secure.alexaapi import AlexaAPI


class FakeResponse:
    def __init__(self, *, json_body):
        self._json_body = json_body

    async def json(self, content_type=None):
        return self._json_body


def make_login(*, email="user@example.com"):
    return SimpleNamespace(email=email)


@pytest.fixture(autouse=True)
def reset_class_state():
    # Ensure class-level wake_words cache doesn't bleed between tests
    old = dict(AlexaAPI.wake_words)
    AlexaAPI.wake_words.clear()
    yield
    AlexaAPI.wake_words.clear()
    AlexaAPI.wake_words.update(old)


@pytest.mark.asyncio
async def test_get_wake_words_returns_cached_on_invalid(monkeypatch):
    login = make_login(email="user@example.com")
    cached = [{"deviceSerialNumber": "ABC", "wakeWord": "ALEXA"}]
    AlexaAPI.wake_words[login.email] = cached

    response = FakeResponse(json_body={"foo": "bar"})

    monkeypatch.setattr(AlexaAPI, "_static_request", AsyncMock(return_value=response))
    monkeypatch.setattr("alexapy_secure.alexaapi.get_json_value", AsyncMock(return_value=(None, False)))

    got = await AlexaAPI.get_wake_words(login)

    assert got == cached
    assert AlexaAPI.wake_words[login.email] == cached


@pytest.mark.asyncio
async def test_get_wake_words_returns_empty_list_on_invalid_no_cache(monkeypatch):
    login = make_login(email="new@example.com")
    # No cache pre-set

    response = FakeResponse(json_body={"something": "else"})

    monkeypatch.setattr(AlexaAPI, "_static_request", AsyncMock(return_value=response))
    monkeypatch.setattr("alexapy_secure.alexaapi.get_json_value", AsyncMock(return_value=(None, False)))

    got = await AlexaAPI.get_wake_words(login)

    assert got == []
    assert login.email not in AlexaAPI.wake_words


@pytest.mark.asyncio
async def test_get_wake_words_falls_back_when_valid_but_empty_list(monkeypatch):
    login = make_login(email="user@example.com")
    cached = [{"deviceSerialNumber": "ABC", "wakeWord": "ALEXA"}]
    AlexaAPI.wake_words[login.email] = cached

    response = FakeResponse(json_body={"wakeWords": []})

    monkeypatch.setattr(AlexaAPI, "_static_request", AsyncMock(return_value=response))
    monkeypatch.setattr("alexapy_secure.alexaapi.get_json_value", AsyncMock(return_value=([], True)))

    got = await AlexaAPI.get_wake_words(login)

    assert got == cached
    assert AlexaAPI.wake_words[login.email] == cached


@pytest.mark.asyncio
async def test_get_wake_words_updates_cache_on_valid(monkeypatch):
    login = make_login(email="user@example.com")
    new_value = [{"deviceSerialNumber": "XYZ", "wakeWord": "ECHO"}]

    response = FakeResponse(json_body={"wakeWords": new_value})

    monkeypatch.setattr(AlexaAPI, "_static_request", AsyncMock(return_value=response))
    monkeypatch.setattr("alexapy_secure.alexaapi.get_json_value", AsyncMock(return_value=(new_value, True)))

    got = await AlexaAPI.get_wake_words(login)

    assert got == new_value
    assert AlexaAPI.wake_words[login.email] == new_value


@pytest.mark.asyncio
async def test_get_wake_words_response_none_does_not_crash(monkeypatch):
    """Regression guard: if _static_request returns None, fallback still returns cache/[]."""
    login = make_login(email="user@example.com")
    cached = [{"deviceSerialNumber": "ABC", "wakeWord": "ALEXA"}]
    AlexaAPI.wake_words[login.email] = cached

    monkeypatch.setattr(AlexaAPI, "_static_request", AsyncMock(return_value=None))
    monkeypatch.setattr("alexapy_secure.alexaapi.get_json_value", AsyncMock(return_value=(None, False)))

    got = await AlexaAPI.get_wake_words(login)

    assert got == cached
    assert AlexaAPI.wake_words[login.email] == cached

