"""Tests for persisting/restoring an EnrollmentFlow across processes."""

from alexapy_secure.secureauth import EnrollmentFlow


def test_flow_state_roundtrip_preserves_identity():
    original = EnrollmentFlow(domain="amazon.de")
    restored = EnrollmentFlow.from_state(original.to_state())

    assert restored.domain == original.domain
    assert restored.serial == original.serial
    assert restored.code_verifier == original.code_verifier
    # Derived values must therefore match, so a code minted for the URL the
    # user opened is redeemable by the restored flow in another process.
    assert restored.code_challenge == original.code_challenge
    assert restored.oauth_url == original.oauth_url
    assert restored.device_id == original.device_id


def test_from_state_ignores_unknown_keys():
    state = EnrollmentFlow(domain="amazon.com").to_state()
    state["future_field"] = "ignored"
    # Should not raise.
    EnrollmentFlow.from_state(state)
