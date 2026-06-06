"""Canonical payload hashing for Microsoft connector operation identity."""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Mapping
from dataclasses import asdict, is_dataclass
from datetime import date, datetime, time
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any
from uuid import UUID

_IGNORED_KEYS = {
    "access_token",
    "auth",
    "authentication",
    "authorization",
    "authorization_header",
    "caller",
    "caller_context",
    "current_user",
    "client_secret",
    "cookie",
    "cookies",
    "correlation_id",
    "created_at",
    "encrypted_refresh_token",
    "id_token",
    "internal_caller",
    "password",
    "refresh_token",
    "request_id",
    "secret",
    "secrets",
    "session",
    "session_id",
    "session_metadata",
    "timestamp",
    "token",
    "token_material",
    "trace_id",
    "updated_at",
    "user_context",
    "user_id",
}


def _normalized_key(key: Any) -> str:
    return str(key).strip().lower().replace("-", "_").replace(" ", "_")


_IGNORED_KEY_PARTS = {"password", "secret", "token"}


def _is_ignored_key(key: Any) -> bool:
    normalized = _normalized_key(key)
    return normalized in _IGNORED_KEYS or any(
        normalized == part or normalized.endswith(f"_{part}") for part in _IGNORED_KEY_PARTS
    )


def _sort_key(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def normalize_payload_for_hash(payload: Any) -> Any:
    """Return deterministic JSON-compatible data with non-business context removed."""
    if payload is None or isinstance(payload, (bool, int, float, str)):
        return payload
    if isinstance(payload, Enum):
        return normalize_payload_for_hash(payload.value)
    if isinstance(payload, (datetime, date, time)):
        return payload.isoformat()
    if isinstance(payload, (UUID, Decimal, Path)):
        return str(payload)
    if isinstance(payload, bytes):
        return base64.b64encode(payload).decode("ascii")
    if hasattr(payload, "model_dump"):
        return normalize_payload_for_hash(payload.model_dump(mode="json"))
    if is_dataclass(payload) and not isinstance(payload, type):
        return normalize_payload_for_hash(asdict(payload))
    if isinstance(payload, Mapping):
        normalized: dict[str, Any] = {}
        for key, value in payload.items():
            string_key = str(key)
            if _is_ignored_key(string_key):
                continue
            normalized[string_key] = normalize_payload_for_hash(value)
        return dict(sorted(normalized.items()))
    if isinstance(payload, (list, tuple)):
        return [normalize_payload_for_hash(value) for value in payload]
    if isinstance(payload, (set, frozenset)):
        return sorted((normalize_payload_for_hash(value) for value in payload), key=_sort_key)
    msg = f"Unsupported payload value for deterministic hashing: {type(payload).__name__}"
    raise TypeError(msg)


def compute_payload_hash(payload: Any) -> str:
    """Compute a stable SHA-256 digest over canonical compact JSON."""
    canonical = json.dumps(
        normalize_payload_for_hash(payload),
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
        allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
