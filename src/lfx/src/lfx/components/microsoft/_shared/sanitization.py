"""Sanitization helpers for Microsoft application component payloads."""

from __future__ import annotations

from typing import Any

_SECRET_NAME_FRAGMENTS = ("token", "secret", "password", "authorization", "api_key", "bearer")


def sanitize_secret_fields(value: Any) -> Any:
    """Return ``value`` with secret-bearing mapping keys removed recursively."""
    if isinstance(value, dict):
        return {
            key: sanitize_secret_fields(inner)
            for key, inner in value.items()
            if not any(fragment in key.lower() for fragment in _SECRET_NAME_FRAGMENTS)
        }
    if isinstance(value, list):
        return [sanitize_secret_fields(item) for item in value]
    return value
