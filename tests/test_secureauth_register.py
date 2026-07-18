"""Tests for the secureauth device-registration exchange (mocked HTTP)."""

import json

import aiohttp
import pytest
from aresponses import ResponsesMockServer

from alexapy_secure.secureauth import (
    DeviceCredentials,
    EnrollmentError,
    EnrollmentFlow,
)

SUCCESS_BODY = {
    "response": {
        "success": {
            "extensions": {
                "device_info": {"device_name": "Marcus's Alexa Media Secure"},
                "customer_info": {"account_pool": "Amazon", "user_id": "amzn1.account.TESTUSER"},
            },
            "tokens": {
                "bearer": {
                    "access_token": "Atna|access",
                    "refresh_token": "Atnr|refresh",
                    "expires_in": "3600",
                },
                "mac_dms": {"device_private_key": "k", "adp_token": "t"},
            },
        }
    }
}


async def test_register_returns_device_credentials():
    captured = {}

    async def handler(request):
        captured["json"] = await request.json()
        return ResponsesMockServer.Response(
            status=200,
            headers={"Content-Type": "application/json"},
            text=json.dumps(SUCCESS_BODY),
        )

    async with ResponsesMockServer() as ars:
        ars.add("api.amazon.com", "/auth/register", "POST", handler)
        flow = EnrollmentFlow(domain="amazon.com")
        async with aiohttp.ClientSession() as session:
            creds = await flow.async_register(session, "AUTHCODE123")

    assert isinstance(creds, DeviceCredentials)
    assert creds.refresh_token == "Atnr|refresh"
    assert creds.mac_dms == SUCCESS_BODY["response"]["success"]["tokens"]["mac_dms"]
    assert creds.serial == flow.serial
    assert creds.customer_id == "amzn1.account.TESTUSER"
    assert creds.domain == "amazon.com"

    payload = captured["json"]
    auth_data = payload["auth_data"]
    assert auth_data["authorization_code"] == "AUTHCODE123"
    assert auth_data["code_verifier"] == flow.code_verifier
    assert auth_data["code_algorithm"] == "SHA-256"
    assert auth_data["client_id"] == flow.device_id
    reg = payload["registration_data"]
    assert reg["device_type"] == "A2IVLV5VM2W81"
    assert reg["device_serial"] == flow.serial
    assert "bearer" in payload["requested_token_type"]
    assert "mac_dms" in payload["requested_token_type"]


async def test_register_failure_body_raises_enrollment_error():
    async with ResponsesMockServer() as ars:
        ars.add(
            "api.amazon.com",
            "/auth/register",
            "POST",
            ResponsesMockServer.Response(
                status=200,
                headers={"Content-Type": "application/json"},
                text=json.dumps(
                    {"response": {"error": {"code": "InvalidValue", "message": "nope"}}}
                ),
            ),
        )
        flow = EnrollmentFlow(domain="amazon.com")
        async with aiohttp.ClientSession() as session:
            with pytest.raises(EnrollmentError, match="InvalidValue"):
                await flow.async_register(session, "BADCODE")


async def test_register_http_error_raises_enrollment_error():
    async with ResponsesMockServer() as ars:
        ars.add(
            "api.amazon.com",
            "/auth/register",
            "POST",
            ResponsesMockServer.Response(status=403, text="denied"),
        )
        flow = EnrollmentFlow(domain="amazon.com")
        async with aiohttp.ClientSession() as session:
            with pytest.raises(EnrollmentError, match="403"):
                await flow.async_register(session, "AUTHCODE123")


async def test_credentials_roundtrip_dict():
    creds = DeviceCredentials(
        refresh_token="r",
        mac_dms={"adp_token": "t"},
        serial="S",
        customer_id="c",
        domain="amazon.de",
    )
    assert DeviceCredentials.from_dict(creds.as_dict()) == creds
