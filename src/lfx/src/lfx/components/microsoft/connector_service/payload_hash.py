"""Canonical payload hashing for Microsoft connector invocation identity."""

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


def normalize_payload_for_hash(payload: Any) -> Any:
    """Return deterministic JSON-compatible data for operation params/body hashing."""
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
        return {
            str(key): normalize_payload_for_hash(value)
            for key, value in sorted(payload.items(), key=lambda item: str(item[0]))
        }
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


def compute_invoke_payload_hash(
    *, params: Mapping[str, Any] | None = None, body: Mapping[str, Any] | None = None
) -> str:
    """Compute the invocation hash from params and body only, excluding caller context."""
    return compute_payload_hash({"params": dict(params or {}), "body": dict(body or {})})


def _sort_key(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
