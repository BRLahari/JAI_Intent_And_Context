from __future__ import annotations

import json

from lfx.interface.initialize.loading import get_params


def test_connection_input_with_sibling_connection_preserves_runtime_object() -> None:
    result = get_params(
        {
            "connection_slot": {
                "name": "connection_slot",
                "_input_type": "ConnectionInput",
                "type": "connect",
                "value": "default",
                "connection": {
                    "connection_slot": "default",
                    "connection_id": "mconn_param_123",
                    "tenant_id": "tenant-1",
                    "status": "active",
                    "email": "tester@example.com",
                    "granted_scopes": ["offline_access", "User.Read"],
                    "authorized_applications": ["excel"],
                    "expires_at": "2026-01-01T00:00:00Z",
                },
            }
        }
    )

    assert result == {
        "connection_slot": {
            "value": "default",
            "connection": {
                "connection_slot": "default",
                "connection_id": "mconn_param_123",
                "tenant_id": "tenant-1",
                "status": "active",
                "email": "tester@example.com",
                "granted_scopes": ["offline_access", "User.Read"],
                "authorized_applications": ["excel"],
                "expires_at": "2026-01-01T00:00:00Z",
            },
        }
    }


def test_connection_input_without_sibling_connection_preserves_legacy_value() -> None:
    result = get_params({"connection_slot": {"_input_type": "ConnectionInput", "type": "connect", "value": "default"}})

    assert result == {"connection_slot": "default"}


def test_non_connection_input_with_sibling_connection_uses_visible_value_only() -> None:
    result = get_params(
        {
            "some_str": {
                "_input_type": "StrInput",
                "type": "str",
                "value": "abc",
                "connection": {"connection_id": "mconn_should_not_be_preserved"},
            }
        }
    )

    assert result == {"some_str": "abc"}


def test_connection_input_runtime_connection_strips_secret_fields() -> None:
    result = get_params(
        {
            "connection_slot": {
                "_input_type": "ConnectionInput",
                "type": "connect",
                "value": "default",
                "connection": {
                    "connection_slot": "default",
                    "connection_id": "mconn_safe",
                    "access_token": "secret-access",
                    "refresh_token": "secret-refresh",
                    "encrypted_refresh_token": "secret-encrypted-refresh",
                    "client_secret": "secret-client",
                    "authorization_code": "secret-code",
                    "connector_api_key": "secret-key",
                    "headers": {"Authorization": "Bearer super-secret"},
                    "some_nested": {"token": "secret-token"},
                },
            }
        }
    )

    assert result["connection_slot"]["connection"]["connection_id"] == "mconn_safe"
    serialized = repr(result)
    for forbidden in [
        "secret-access",
        "secret-refresh",
        "secret-encrypted-refresh",
        "secret-client",
        "secret-code",
        "secret-key",
        "Bearer super-secret",
        "secret-token",
    ]:
        assert forbidden not in serialized


def test_connection_input_runtime_connection_is_json_serializable() -> None:
    result = get_params(
        {
            "connection_slot": {
                "_input_type": "ConnectionInput",
                "type": "connect",
                "value": "default",
                "connection": {"connection_slot": "default", "connection_id": "mconn_safe", "status": "active"},
            }
        }
    )

    json.dumps(result)
    assert type(result["connection_slot"]) is dict
    assert type(result["connection_slot"]["connection"]) is dict
