from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import pytest
from lfx.components.microsoft._shared.errors import MicrosoftErrorCode
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings
from lfx.components.microsoft.connector_service.state import (
    ExpiredMicrosoftOAuthStateError,
    InvalidMicrosoftOAuthStateError,
    build_oauth_state_payload,
    sign_oauth_state,
    verify_oauth_state,
)


def _settings() -> MicrosoftConnectorSettings:
    return MicrosoftConnectorSettings(
        connector_mode="live",
        client_id="client-id",
        client_secret="client-secret",  # noqa: S106
        redirect_uri="https://example.test/callback",
        tenant_mode="tenant",
        tenant_id="tenant-id",
        oauth_state_secret="state-secret",  # noqa: S106
        oauth_state_ttl_seconds=600,
    )


def _signed_raw_state(payload: dict[str, object], secret: str = "state-secret") -> str:  # noqa: S107
    payload_json = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    encoded_payload = base64.urlsafe_b64encode(payload_json).rstrip(b"=").decode()
    signature = hmac.new(secret.encode(), encoded_payload.encode(), hashlib.sha256).digest()
    encoded_signature = base64.urlsafe_b64encode(signature).rstrip(b"=").decode()
    return f"{encoded_payload}.{encoded_signature}"


def test_oauth_state_round_trips_required_payload_fields() -> None:
    settings = _settings()
    created_at = datetime(2026, 1, 1, tzinfo=UTC)
    payload = build_oauth_state_payload(
        user_id="user-1",
        connection_id="conn-1",
        requested_scopes=["User.Read", "Mail.Read", "User.Read"],
        tenant_id="tenant-id",
        redirect_uri="https://example.test/callback",
        created_at=created_at,
        nonce="nonce_abcdefghijklmnopqrstuvwxyz123456",
    )

    verified = verify_oauth_state(sign_oauth_state(payload, settings), settings, now=created_at + timedelta(minutes=5))

    assert verified.user_id == "user-1"
    assert verified.connection_id == "conn-1"
    assert verified.requested_scopes == ("User.Read", "Mail.Read")
    assert verified.tenant_id == "tenant-id"
    assert verified.redirect_uri == "https://example.test/callback"
    assert verified.created_at == created_at
    assert verified.nonce == "nonce_abcdefghijklmnopqrstuvwxyz123456"


@pytest.mark.parametrize(
    ("state", "expected_code"),
    [
        ("not-signed", MicrosoftErrorCode.INVALID_OAUTH_STATE.value),
        ("payload.bad-signature", MicrosoftErrorCode.INVALID_OAUTH_STATE.value),
    ],
)
def test_verify_oauth_state_rejects_malformed_or_tampered_state(state: str, expected_code: str) -> None:
    with pytest.raises(InvalidMicrosoftOAuthStateError) as exc_info:
        verify_oauth_state(state, _settings())

    assert exc_info.value.code == expected_code


def test_verify_oauth_state_rejects_missing_required_fields() -> None:
    raw_state = _signed_raw_state(
        {
            "user_id": "user-1",
            "connection_id": "conn-1",
            "requested_scopes": ["User.Read"],
            "tenant_id": "tenant-id",
            "created_at": datetime(2026, 1, 1, tzinfo=UTC).isoformat(),
            "nonce": "nonce_abcdefghijklmnopqrstuvwxyz123456",
        }
    )

    with pytest.raises(InvalidMicrosoftOAuthStateError) as exc_info:
        verify_oauth_state(raw_state, _settings(), now=datetime(2026, 1, 1, tzinfo=UTC))

    assert exc_info.value.code == MicrosoftErrorCode.INVALID_OAUTH_STATE.value
    assert exc_info.value.details == {"missing_fields": ["redirect_uri"]}


def test_verify_oauth_state_rejects_expired_timestamp() -> None:
    settings = _settings()
    created_at = datetime(2026, 1, 1, tzinfo=UTC)
    payload = build_oauth_state_payload(
        user_id="user-1",
        connection_id="conn-1",
        requested_scopes=["User.Read"],
        tenant_id="tenant-id",
        redirect_uri="https://example.test/callback",
        created_at=created_at,
        nonce="nonce_abcdefghijklmnopqrstuvwxyz123456",
    )

    with pytest.raises(ExpiredMicrosoftOAuthStateError) as exc_info:
        verify_oauth_state(sign_oauth_state(payload, settings), settings, now=created_at + timedelta(minutes=11))

    assert exc_info.value.code == MicrosoftErrorCode.EXPIRED_OAUTH_STATE.value


def test_verify_oauth_state_rejects_invalid_nonce_shape() -> None:
    raw_state = _signed_raw_state(
        {
            "user_id": "user-1",
            "connection_id": "conn-1",
            "requested_scopes": ["User.Read"],
            "tenant_id": "tenant-id",
            "redirect_uri": "https://example.test/callback",
            "created_at": datetime(2026, 1, 1, tzinfo=UTC).isoformat(),
            "nonce": "short",
        }
    )

    with pytest.raises(InvalidMicrosoftOAuthStateError) as exc_info:
        verify_oauth_state(raw_state, _settings(), now=datetime(2026, 1, 1, tzinfo=UTC))

    assert exc_info.value.code == MicrosoftErrorCode.INVALID_OAUTH_STATE.value
