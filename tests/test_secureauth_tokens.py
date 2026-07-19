"""Tests for secureauth token lifecycle (mocked HTTP)."""

import json
import time

import aiohttp
import pytest
from aresponses import ResponsesMockServer

from alexapy.secureauth import (
    AuthTerminalError,
    AuthTransientError,
    DeviceCredentials,
    TokenManager,
)

CREDS = DeviceCredentials(
    refresh_token="Atnr|refresh",
    mac_dms={"adp_token": "t"},
    serial="SERIAL",
    customer_id="amzn1.account.TESTUSER",
    domain="amazon.com",
)


def _json_response(body, status=200):
    return ResponsesMockServer.Response(
        status=status,
        headers={"Content-Type": "application/json"},
        text=json.dumps(body),
    )


async def test_refresh_returns_access_token_and_expiry():
    captured = {}

    async def handler(request):
        captured["form"] = await request.post()
        return _json_response({"access_token": "Atna|fresh", "expires_in": "3600"})

    async with ResponsesMockServer() as ars:
        ars.add("api.amazon.com", "/auth/token", "POST", handler)
        async with aiohttp.ClientSession() as session:
            manager = TokenManager(CREDS)
            token = await manager.async_refresh_access_token(session)

    assert token == "Atna|fresh"
    assert manager.access_token == "Atna|fresh"
    assert manager.expires_at > time.time() + 3000
    form = captured["form"]
    assert form["source_token"] == "Atnr|refresh"
    assert form["source_token_type"] == "refresh_token"
    assert form["requested_token_type"] == "access_token"


async def test_refresh_invalid_grant_is_terminal():
    async with ResponsesMockServer() as ars:
        ars.add(
            "api.amazon.com",
            "/auth/token",
            "POST",
            _json_response(
                {"error": "invalid_grant", "error_description": "revoked"}, status=400
            ),
        )
        async with aiohttp.ClientSession() as session:
            with pytest.raises(AuthTerminalError, match="invalid_grant"):
                await TokenManager(CREDS).async_refresh_access_token(session)


async def test_refresh_server_error_is_transient():
    async with ResponsesMockServer() as ars:
        ars.add(
            "api.amazon.com",
            "/auth/token",
            "POST",
            ResponsesMockServer.Response(status=503, text="unavailable"),
        )
        async with aiohttp.ClientSession() as session:
            with pytest.raises(AuthTransientError, match="503"):
                await TokenManager(CREDS).async_refresh_access_token(session)


async def test_refresh_rate_limit_is_transient():
    async with ResponsesMockServer() as ars:
        ars.add(
            "api.amazon.com",
            "/auth/token",
            "POST",
            ResponsesMockServer.Response(status=429, text="slow down"),
        )
        async with aiohttp.ClientSession() as session:
            with pytest.raises(AuthTransientError, match="429"):
                await TokenManager(CREDS).async_refresh_access_token(session)


async def test_refresh_network_failure_is_transient():
    connector = aiohttp.TCPConnector(force_close=True)
    async with aiohttp.ClientSession(connector=connector) as session:
        manager = TokenManager(
            DeviceCredentials(
                refresh_token="r", serial="S", domain="invalid.localdomain"
            )
        )
        with pytest.raises(AuthTransientError):
            await manager.async_refresh_access_token(session)


async def test_exchange_cookies_parses_domains():
    body = {
        "response": {
            "tokens": {
                "cookies": {
                    ".amazon.com": [
                        {
                            "Name": "at-main",
                            "Value": '"quoted-token"',
                            "Path": "/",
                            "Secure": True,
                            "Expires": "01 Jan 2027 00:00:00 GMT",
                        },
                        {
                            "Name": "sess-id",
                            "Value": "plain",
                            "Path": "/",
                            "Secure": False,
                            "Expires": "01 Jan 2027 00:00:00 GMT",
                        },
                    ]
                }
            }
        }
    }
    async with ResponsesMockServer() as ars:
        ars.add(
            "www.amazon.com", "/ap/exchangetoken/cookies", "POST", _json_response(body)
        )
        async with aiohttp.ClientSession() as session:
            cookies = await TokenManager(CREDS).async_exchange_cookies(session)

    assert cookies[".amazon.com"]["at-main"] == "quoted-token"
    assert cookies[".amazon.com"]["sess-id"] == "plain"


async def test_exchange_cookies_empty_jar_is_transient():
    body = {"response": {"tokens": {"cookies": {}}}}
    async with ResponsesMockServer() as ars:
        ars.add(
            "www.amazon.com", "/ap/exchangetoken/cookies", "POST", _json_response(body)
        )
        async with aiohttp.ClientSession() as session:
            with pytest.raises(AuthTransientError):
                await TokenManager(CREDS).async_exchange_cookies(session)


@pytest.mark.parametrize(
    "body",
    [
        {"response": None},
        [],
        {"response": {"tokens": None}},
        {"response": {"tokens": {"cookies": {".amazon.com": [{"Name": "x"}]}}}},
        {
            "response": {
                "tokens": {"cookies": {".amazon.com": [{"Name": 1, "Value": 2}]}}
            }
        },
    ],
)
async def test_exchange_cookies_malformed_structure_is_transient(body):
    async with ResponsesMockServer() as ars:
        ars.add(
            "www.amazon.com", "/ap/exchangetoken/cookies", "POST", _json_response(body)
        )
        async with aiohttp.ClientSession() as session:
            with pytest.raises(AuthTransientError):
                await TokenManager(CREDS).async_exchange_cookies(session)


async def test_deregister_success_returns_true():
    async with ResponsesMockServer() as ars:
        ars.add(
            "api.amazon.com",
            "/auth/deregister",
            "POST",
            _json_response({"response": {"success": {}}}),
        )
        async with aiohttp.ClientSession() as session:
            manager = TokenManager(CREDS)
            manager.access_token = "Atna|token"
            assert await manager.async_deregister(session) is True


async def test_deregister_failure_never_raises():
    async with ResponsesMockServer() as ars:
        ars.add(
            "api.amazon.com",
            "/auth/deregister",
            "POST",
            ResponsesMockServer.Response(status=401, text="denied"),
        )
        async with aiohttp.ClientSession() as session:
            manager = TokenManager(CREDS)
            manager.access_token = "Atna|token"
            assert await manager.async_deregister(session) is False
