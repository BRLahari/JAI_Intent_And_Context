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
_VALUE_METADATA_KEYS = {"name", "display_name", "info", "title", "placeholder", "field_type", "type"}


def sanitize_for_cross_user_read(value: Any) -> Any:
    """Return a deep-copied value with secrets masked for cross-user reads."""
    return _sanitize(value, replacement=SENSITIVE_MASK)


def sanitize_for_distribution_copy(value: Any) -> Any:
    """Return a deep-copied value with secrets removed for distributed workflow copies."""
    return _sanitize(value, replacement=None)


def _sanitize(value: Any, *, replacement: Any) -> Any:
    if isinstance(value, dict):
        if _should_replace_value_field(value):
            return {
                copy.deepcopy(key): copy.deepcopy(replacement)
                if key == "value"
                else _sanitize(item, replacement=replacement)
                for key, item in value.items()
            }

        return {
            copy.deepcopy(key): _sanitize_sensitive_item(key, item, replacement=replacement)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_sanitize(item, replacement=replacement) for item in value]
    if isinstance(value, tuple):
        return tuple(_sanitize(item, replacement=replacement) for item in value)
    return copy.deepcopy(value)


def _sanitize_sensitive_item(key: Any, item: Any, *, replacement: Any) -> Any:
    if not _is_sensitive_key(key):
        return _sanitize(item, replacement=replacement)

    if isinstance(item, dict) and "value" in item:
        return {
            copy.deepcopy(item_key): copy.deepcopy(replacement)
            if item_key == "value"
            else _sanitize(item_value, replacement=replacement)
            for item_key, item_value in item.items()
        }

    return copy.deepcopy(replacement)


def _should_replace_value_field(value: dict[Any, Any]) -> bool:
    return "value" in value and (bool(value.get("password")) or _has_sensitive_value_metadata(value))


def _has_sensitive_value_metadata(value: dict[Any, Any]) -> bool:
    return any(
        _contains_sensitive_token(metadata_value)
        for key, metadata_value in value.items()
        if key in _VALUE_METADATA_KEYS
    )


def _contains_sensitive_token(value: Any) -> bool:
    if not isinstance(value, str):
        return False

    normalized_value = value.strip().lower()
    return any(sensitive_key in normalized_value for sensitive_key in _SENSITIVE_KEYS) or normalized_value.endswith(
        _SENSITIVE_SUFFIXES
    )


def _is_sensitive_key(key: Any) -> bool:
    if not isinstance(key, str):
        return False

    normalized_key = key.strip().lower()
    return normalized_key in _SENSITIVE_KEYS or normalized_key.endswith(_SENSITIVE_SUFFIXES)
