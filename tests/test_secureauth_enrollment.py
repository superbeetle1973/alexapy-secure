"""Tests for the secureauth enrollment flow (pure, no network)."""

import base64
import hashlib

import pytest
from yarl import URL

from alexapy.secureauth import EnrollmentError, EnrollmentFlow


def test_code_challenge_is_s256_of_verifier():
    flow = EnrollmentFlow()
    expected = (
        base64.urlsafe_b64encode(hashlib.sha256(flow.code_verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    assert flow.code_challenge == expected


def test_flows_generate_unique_verifiers_and_serials():
    a, b = EnrollmentFlow(), EnrollmentFlow()
    assert a.code_verifier != b.code_verifier
    assert a.serial != b.serial


def test_device_id_derived_from_serial():
    flow = EnrollmentFlow()
    assert (
        flow.device_id == (flow.serial.encode() + b"23413249564c5635564d32573831").hex()
    )


def test_oauth_url_targets_selected_domain():
    flow = EnrollmentFlow(domain="amazon.de")
    url = URL(flow.oauth_url)
    assert url.host == "www.amazon.de"
    assert url.path == "/ap/register"
    q = url.query
    assert q["openid.return_to"] == "https://www.amazon.de/ap/maplanding"
    assert q["openid.oa2.code_challenge_method"] == "S256"
    assert q["openid.oa2.code_challenge"] == flow.code_challenge
    assert q["openid.oa2.client_id"] == f"device:{flow.device_id}"
    assert q["openid.oa2.scope"] == "device_auth_access offline_access"
    assert q["openid.oa2.response_type"] == "code"


def test_parse_redirect_url_extracts_authorization_code():
    flow = EnrollmentFlow(domain="amazon.com")
    pasted = (
        "https://www.amazon.com/ap/maplanding?aToken=x"
        "&openid.oa2.authorization_code=ANhXCYSNrTIzcMTKwOEC"
        "&openid.assoc_handle=amzn_dp_project_dee_ios"
    )
    assert flow.parse_redirect_url(pasted) == "ANhXCYSNrTIzcMTKwOEC"


def test_parse_redirect_url_rejects_missing_code():
    flow = EnrollmentFlow(domain="amazon.com")
    with pytest.raises(EnrollmentError, match="authorization code"):
        flow.parse_redirect_url("https://www.amazon.com/ap/maplanding?aToken=x")


def test_parse_redirect_url_rejects_wrong_domain():
    flow = EnrollmentFlow(domain="amazon.de")
    with pytest.raises(EnrollmentError, match="domain"):
        flow.parse_redirect_url(
            "https://www.amazon.com/ap/maplanding?openid.oa2.authorization_code=abc"
        )


def test_parse_redirect_url_rejects_garbage():
    flow = EnrollmentFlow(domain="amazon.com")
    with pytest.raises(EnrollmentError):
        flow.parse_redirect_url("not a url at all")


def test_parse_redirect_url_requires_https():
    flow = EnrollmentFlow(domain="amazon.com")
    with pytest.raises(EnrollmentError):
        flow.parse_redirect_url(
            "http://www.amazon.com/ap/maplanding?openid.oa2.authorization_code=abc"
        )


def test_parse_redirect_url_requires_exact_path():
    flow = EnrollmentFlow(domain="amazon.com")
    with pytest.raises(EnrollmentError):
        flow.parse_redirect_url(
            "https://www.amazon.com/evil/ap/maplanding-extra"
            "?openid.oa2.authorization_code=abc"
        )


def test_unsupported_domain_rejected():
    with pytest.raises(EnrollmentError):
        EnrollmentFlow(domain="evil.example")


def test_from_state_rejects_unsupported_domain():
    with pytest.raises(EnrollmentError):
        EnrollmentFlow.from_state(
            {"domain": "evil.example", "serial": "S", "code_verifier": "v"}
        )
