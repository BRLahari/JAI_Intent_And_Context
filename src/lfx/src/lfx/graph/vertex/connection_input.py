"""ConnectionInput runtime payload helpers for vertex parameter extraction."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

_CONNECTION_INPUT_SECRET_KEYS = {
    "access_token",
    "refresh_token",
    "encrypted_refresh_token",
    "client_secret",
    "authorization_code",
    "auth_code",
    "code",
    "connector_api_key",
    "api_key",
    "password",
    "secret",
    "token",
    "headers",
    "authorization",
}
_CONNECTION_INPUT_SAFE_FIELDS = {
    "connection_slot",
    "connection_id",
    "resolved_connection_id",
    "id",
    "tenant_id",
    "status",
    "email",
    "user_principal_name",
    "granted_scopes",
    "authorized_applications",
    "expires_at",
    "admin_consent",
}


def is_connection_input_template(field: Any) -> bool:
    return isinstance(field, Mapping) and (
        field.get("_input_type") == "ConnectionInput" or field.get("type") == "connect"
    )


def _contains_bearer_token(value: Any) -> bool:
    return isinstance(value, str) and ("Bearer " in value or "bearer " in value)


def sanitize_connection_input_runtime_connection(connection: Mapping[str, Any]) -> dict[str, Any]:
    """Return a JSON-safe runtime connection payload with secret-like fields removed."""
    sanitized: dict[str, Any] = {}
    for key, value in connection.items():
        key_text = str(key)
        if key_text.lower() in _CONNECTION_INPUT_SECRET_KEYS:
            continue
        if key_text not in _CONNECTION_INPUT_SAFE_FIELDS:
            continue
        if _contains_bearer_token(value):
            continue
        sanitized[key_text] = value
    return sanitized


def build_connection_input_runtime_value(field: Mapping[str, Any]) -> Any:
    """Extract the runtime value for a ConnectionInput template field.

    Supports both frontend shapes:
    - sibling connection: {"value": "default", "connection": {...}}
    - composite value: {"value": {"value": "default", "connection": {...}}}
    """
    value = field.get("value")
    connection = field.get("connection")
    if isinstance(connection, Mapping):
        return {"value": value, "connection": sanitize_connection_input_runtime_connection(connection)}
    if isinstance(value, Mapping) and isinstance(value.get("connection"), Mapping):
        return {
            "value": value.get("value"),
            "connection": sanitize_connection_input_runtime_connection(value["connection"]),
        }
    return value
