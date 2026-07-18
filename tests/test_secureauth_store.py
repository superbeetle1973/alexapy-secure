"""Tests for the prove-harness credential store."""

import stat

from alexapy_secure.prove import CredentialStore
from alexapy_secure.secureauth import DeviceCredentials


def test_store_roundtrip_with_private_permissions(tmp_path):
    path = tmp_path / "creds.json"
    creds = DeviceCredentials(
        refresh_token="r", mac_dms={"adp_token": "t"}, serial="S", domain="amazon.com"
    )
    store = CredentialStore(path)
    store.save(creds)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert store.load() == creds


def test_store_load_missing_returns_none(tmp_path):
    assert CredentialStore(tmp_path / "absent.json").load() is None
