from unittest.mock import AsyncMock, MagicMock, Mock, patch  # noqa: D100

import pytest

from alexapy_secure import AlexaAPI


def make_dummy_device():
    """Return a dummy Alexa device mock."""
    device = Mock()
    device.serial_number = "dummy-serial"
    device.amazon_id = "dummy-amazon-id"
    return device


def make_dummy_login():
    """Return a dummy login mock."""
    login = Mock()
    login.url = "amazon.com"
    login._headers = {}
    login.oauth = {"access_token": "dummy-token"}
    login.expires_in = 9999999999
    login.email = "dummy@example.com"

    async_cm = AsyncMock()
    async_cm.__aenter__.return_value = None
    async_cm.__aexit__.return_value = None
    login._oauth_lock = async_cm

    login._get_cookies_from_session = Mock(
        return_value={"csrf": Mock(value="dummy-csrf")}
    )
    login.session = Mock()
    return login


def make_error_response():
    """Return a mocked TOO_MANY_REQUESTS response."""
    resp = MagicMock()
    resp.json = AsyncMock(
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
    resp.status = 200
    return resp


async def run_test(response_value):
    """Run get_devices_gql with mocked response and check it returns None."""
    login = make_dummy_login()
    device = make_dummy_device()
    api = AlexaAPI(device=device, login=login)

    with patch(
        "alexapy_secure.alexaapi.AlexaAPI._static_request", new_callable=AsyncMock
    ) as mock_request:
        mock_request.return_value = response_value
        result = await api.get_devices_gql(login=login)
        assert result is None


@pytest.mark.asyncio
async def test_get_devices_gql():
    """Test get_devices_gql returns None on TOO_MANY_REQUESTS error."""
    await run_test(make_error_response())
