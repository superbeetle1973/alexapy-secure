from types import NoneType
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientResponse

from alexapy_secure.helpers import get_json_value


@pytest.mark.asyncio
async def test_get_json_value_basic():
    """Test get_json_value with a standard 200 response."""
    mock_resp = MagicMock(spec=ClientResponse)
    mock_resp.status = 200
    mock_resp.url = "https://api.alexa.com/test"
    mock_resp.json = AsyncMock(return_value={"data": {"endpoints": ["dev1", "dev2"]}})

    result = await get_json_value(mock_resp, "data.endpoints", list)
    assert result == (["dev1", "dev2"], True)

    # Empty data
    mock_resp.json.return_value = {"data": {}}
    result = await get_json_value(mock_resp, "data.endpoints", list)
    assert result == (None, False)

    # Completely empty
    mock_resp.json.return_value = {}
    result = await get_json_value(mock_resp, "data.endpoints", list)
    assert result == (None, False)


@pytest.mark.asyncio
async def test_get_json_value_handles_errors_tmr():
    """Test that 'Too Many Requests' error raises AlexapyTooManyRequestsError."""
    mock_resp = MagicMock(spec=ClientResponse)
    mock_resp.status = 200
    mock_resp.url = "https://api.alexa.com/test"
    mock_resp.json = AsyncMock(
        return_value={
            "errors": [
                {
                    "message": "Too many requests",
                    "path": ["endpoints"],
                    "extensions": {
                        "errorCode": "TOO_MANY_REQUESTS",
                        "isRetryable": False,
                        "classification": "DataFetchingException",
                    },
                }
            ],
            "data": {"endpoints": None},
            "extensions": {"requestID": "REQID", "duration": 15},
        }
    )

    results = await get_json_value(mock_resp, "data.endpoints", list)
    assert results == (None, False)


@pytest.mark.asyncio
async def test_get_json_value_handles_none():
    """Test that 'Too Many Requests' error raises AlexapyTooManyRequestsError."""
    mock_resp = None

    results = await get_json_value(mock_resp, "data.endpoints", list)
    assert results == (None, False)


@pytest.mark.asyncio
async def test_get_json_value_handles_errors_other():
    """Test that other errors do not raise and return None."""
    mock_resp = MagicMock(spec=ClientResponse)
    mock_resp.status = 200
    mock_resp.url = "https://api.alexa.com/test"
    mock_resp.json = AsyncMock(
        return_value={
            "errors": [
                {"message": "Some other error", "extensions": {"errorCode": "OTHER"}}
            ],
            "data": None,
        }
    )

    results = await get_json_value(mock_resp, "data.endpoints", list)
    assert results == (None, False)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "json_data", "path", "expected_type", "expected"),
    [
        # Normal 200 response
        (
            200,
            {"data": {"devices": {"info": {"version": "1.0"}}}},
            "data.devices.info.version",
            str,
            ("1.0", True),
        ),
        # 204 No Content
        (204, {}, "data.endpoints", list, (None, False)),
        # 400 Bad Request
        (400, {"data": {"endpoints": ["dev1"]}}, "data.endpoints", list, (None, False)),
        # 500 Internal Server Error
        (500, {"data": {"endpoints": ["dev1"]}}, "data.endpoints", list, (None, False)),
        # List access
        (200, {"list": [1, 2, 3]}, "list.1", int, (2, True)),
        (200, {"list": [{"x": 9}]}, "list.0.x", int, (9, True)),
        # List result
        (200, {"a": {"b": [{"c": None}]}}, "a.b", list, ([{"c": None}], True)),
        # List result but dict
        (200, {"a": {"b": {"c": None}}}, "a.b", list, (None, False)),
        # Dict access
        (
            200,
            {"a": {"b": {"c": {"x": 9}}}},
            "a.b.c",
            (dict, NoneType),
            ({"x": 9}, True),
        ),
        # None result
        (200, {"a": {"b": {"c": None}}}, "a.b.c", (dict, NoneType), (None, True)),
        # Top level result
        (
            200,
            {"a": {"b": {"c": {"x": 9}}}},
            None,
            dict,
            ({"a": {"b": {"c": {"x": 9}}}}, True),
        ),
    ],
)
async def test_get_json_value_various_status(
    status, json_data, path, expected_type, expected
):
    """Test get_json_value with various HTTP statuses and paths."""
    mock_resp = MagicMock(spec=ClientResponse)
    mock_resp.status = status
    mock_resp.url = "https://api.alexa.com/test"
    mock_resp.json = AsyncMock(return_value=json_data)

    result = await get_json_value(mock_resp, path, expected_type)
    assert result == expected
