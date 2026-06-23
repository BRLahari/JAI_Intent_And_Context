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


def test_non_connection_input_with_type_value_payload_is_preserved() -> None:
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

    assert result == {
        "some_str": {
            "_input_type": "StrInput",
            "type": "str",
            "value": "abc",
            "connection": {"connection_id": "mconn_should_not_be_preserved"},
        }
    }


def test_literal_connect_type_payload_without_connection_input_marker_is_preserved() -> None:
    payload = {"type": "connect", "value": {"foo": "bar"}, "name": "literal"}

    result = get_params({"body": payload})

    assert result == {"body": payload}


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


def test_connection_input_with_sibling_connection_sanitizes_composite_value() -> None:
    result = get_params(
        {
            "connection_slot": {
                "_input_type": "ConnectionInput",
                "type": "connect",
                "value": {
                    "value": "default",
                    "connection": {"access_token": "secret-value-token"},
                },
                "connection": {
                    "connection_slot": "default",
                    "connection_id": "mconn_sibling_safe",
                    "status": "active",
                },
            }
        }
    )

    assert result == {
        "connection_slot": {
            "value": "default",
            "connection": {
                "connection_slot": "default",
                "connection_id": "mconn_sibling_safe",
                "status": "active",
            },
        }
    }
    assert "secret-value-token" not in repr(result)


def test_connection_input_composite_value_is_sanitized_without_sibling_connection() -> None:
    result = get_params(
        {
            "connection_slot": {
                "_input_type": "ConnectionInput",
                "type": "connect",
                "value": {
                    "value": "default",
                    "connection": {
                        "connection_slot": "default",
                        "connection_id": "mconn_composite_safe",
                        "status": "active",
                        "access_token": "secret-access",
                        "headers": {"Authorization": "Bearer super-secret"},
                    },
                },
            }
        }
    )

    assert result == {
        "connection_slot": {
            "value": "default",
            "connection": {
                "connection_slot": "default",
                "connection_id": "mconn_composite_safe",
                "status": "active",
            },
        }
    }
    assert "secret-access" not in repr(result)
    assert "Bearer super-secret" not in repr(result)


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
