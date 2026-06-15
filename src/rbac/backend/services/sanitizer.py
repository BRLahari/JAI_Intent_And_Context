"""Recursive sanitization helpers for RBAC workflow sharing."""

from __future__ import annotations

import copy
from typing import Any

SENSITIVE_MASK = "******"

_SENSITIVE_KEYS = {
    "api_key",
    "api-key",
    "apikey",
    "password",
    "passwd",
    "secret",
    "token",
    "auth_token",
    "access_token",
    "api_token",
    "bearer_token",
    "credential",
    "credentials",
    "auth",
    "authorization",
    "bearer",
    "private_key",
    "private-key",
    "access_key",
    "access-key",
    "openai_api_key",
    "anthropic_api_key",
}
_SENSITIVE_SUFFIXES = ("_api_key", "-api-key", "_token", "_secret")
_SENSITIVE_INPUT_IDENTIFIER_KEYS = ("name", "field_name", "key", "id", "display_name")
_DISTRIBUTION_SECRET_REFERENCE_KEYS = {"variables", "variable_reference"}


def sanitize_for_cross_user_read(value: Any) -> Any:
    """Return a deep-copied value with secrets masked for cross-user reads."""
    return _sanitize(value, replacement=SENSITIVE_MASK, remove_variable_bindings=False)


def sanitize_for_distribution_copy(value: Any) -> Any:
    """Return a deep-copied value with secrets removed for distributed workflow copies."""
    return _sanitize(value, replacement=None, remove_variable_bindings=True)


def _sanitize(value: Any, *, replacement: Any, remove_variable_bindings: bool) -> Any:
    if isinstance(value, dict):
        if _is_sensitive_input_object(value):
            return {
                copy.deepcopy(key): copy.deepcopy(replacement)
                if key == "value"
                else _sanitize(
                    item,
                    replacement=replacement,
                    remove_variable_bindings=remove_variable_bindings,
                )
                for key, item in value.items()
                if not (remove_variable_bindings and key in _DISTRIBUTION_SECRET_REFERENCE_KEYS)
            }

        return {
            copy.deepcopy(key): _sanitize_sensitive_item(
                key,
                item,
                replacement=replacement,
                remove_variable_bindings=remove_variable_bindings,
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [
            _sanitize(
                item,
                replacement=replacement,
                remove_variable_bindings=remove_variable_bindings,
            )
            for item in value
        ]
    if isinstance(value, tuple):
        return tuple(
            _sanitize(
                item,
                replacement=replacement,
                remove_variable_bindings=remove_variable_bindings,
            )
            for item in value
        )
    return copy.deepcopy(value)


def _sanitize_sensitive_item(
    key: Any, item: Any, *, replacement: Any, remove_variable_bindings: bool
) -> Any:
    if not _is_sensitive_key(key):
        return _sanitize(
            item,
            replacement=replacement,
            remove_variable_bindings=remove_variable_bindings,
        )

    if _is_langflow_password_metadata(key, item):
        return copy.deepcopy(item)

    if isinstance(item, dict) and "value" in item:
        return {
            copy.deepcopy(item_key): copy.deepcopy(replacement)
            if item_key == "value"
            else _sanitize(
                item_value,
                replacement=replacement,
                remove_variable_bindings=remove_variable_bindings,
            )
            for item_key, item_value in item.items()
            if not (remove_variable_bindings and item_key in _DISTRIBUTION_SECRET_REFERENCE_KEYS)
        }

    return copy.deepcopy(replacement)


def _is_langflow_password_metadata(key: Any, item: Any) -> bool:
    """Return whether the item is a Langflow template password flag, not a secret value."""
    return isinstance(key, str) and key.strip().lower() == "password" and isinstance(item, bool)


def _is_sensitive_input_object(value: dict[Any, Any]) -> bool:
    if "value" not in value:
        return False

    # Workflow templates store secrets in objects like {name, value, password};
    # key-name-only redaction would miss secret values under the generic "value" key.
    if value.get("password") is True:
        return True

    if str(value.get("type")).lower() == "password":
        return True

    return any(
        _is_sensitive_key(value.get(identifier_key))
        for identifier_key in _SENSITIVE_INPUT_IDENTIFIER_KEYS
    )


def _is_sensitive_key(key: Any) -> bool:
    if not isinstance(key, str):
        return False

    normalized_key = key.strip().lower()
    return normalized_key in _SENSITIVE_KEYS or normalized_key.endswith(_SENSITIVE_SUFFIXES)
