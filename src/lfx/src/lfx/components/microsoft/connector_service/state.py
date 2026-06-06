"""Signed OAuth state helpers for Microsoft connector live-mode callbacks."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, NoReturn

from pydantic import SecretStr

from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode

if TYPE_CHECKING:
    from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings

_STATE_SEPARATOR = "."
_NONCE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{32,256}$")
_REQUIRED_FIELDS = frozenset(
    {
        "user_id",
        "connection_id",
        "requested_scopes",
        "tenant_id",
        "redirect_uri",
        "created_at",
        "nonce",
    }
)


@dataclass(frozen=True, slots=True)
class MicrosoftOAuthStatePayload:
    """Bound values carried in the Microsoft OAuth ``state`` parameter."""

    user_id: str
    connection_id: str
    requested_scopes: tuple[str, ...]
    tenant_id: str
    redirect_uri: str
    created_at: datetime
    nonce: str

    def to_dict(self) -> dict[str, Any]:
        """Return a stable JSON-serializable payload."""
        return {
            "user_id": self.user_id,
            "connection_id": self.connection_id,
            "requested_scopes": list(self.requested_scopes),
            "tenant_id": self.tenant_id,
            "redirect_uri": self.redirect_uri,
            "created_at": self.created_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "nonce": self.nonce,
        }


class InvalidMicrosoftOAuthStateError(MicrosoftConnectorError):
    """Controlled exception raised when OAuth state fails integrity or binding validation."""

    def __init__(
        self, message: str = "Microsoft OAuth state is invalid.", details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(code=MicrosoftErrorCode.INVALID_OAUTH_STATE, message=message, details=details)


class ExpiredMicrosoftOAuthStateError(MicrosoftConnectorError):
    """Controlled exception raised when OAuth state is older than the allowed callback window."""

    def __init__(
        self, message: str = "Microsoft OAuth state has expired.", details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(code=MicrosoftErrorCode.EXPIRED_OAUTH_STATE, message=message, details=details)


def build_oauth_state_payload(
    *,
    user_id: str,
    connection_id: str,
    requested_scopes: Sequence[str],
    tenant_id: str,
    redirect_uri: str,
    nonce: str,
    created_at: datetime | None = None,
) -> MicrosoftOAuthStatePayload:
    """Build and validate a Microsoft OAuth state payload before signing."""
    payload = MicrosoftOAuthStatePayload(
        user_id=_require_non_blank("user_id", user_id),
        connection_id=_require_non_blank("connection_id", connection_id),
        requested_scopes=tuple(_normalize_scopes(requested_scopes)),
        tenant_id=_require_non_blank("tenant_id", tenant_id),
        redirect_uri=_require_non_blank("redirect_uri", redirect_uri),
        created_at=_coerce_datetime(created_at or datetime.now(UTC), field_name="created_at"),
        nonce=_require_nonce(nonce),
    )
    if not payload.requested_scopes:
        _raise_invalid("Microsoft OAuth state requested scopes are required.")
    return payload


def sign_oauth_state(payload: MicrosoftOAuthStatePayload, settings: MicrosoftConnectorSettings) -> str:
    """Serialize and sign a Microsoft OAuth state payload."""
    payload_json = json.dumps(payload.to_dict(), separators=(",", ":"), sort_keys=True).encode()
    encoded_payload = _base64url_encode(payload_json)
    signature = hmac.new(_state_secret(settings), encoded_payload.encode(), hashlib.sha256).digest()
    return f"{encoded_payload}{_STATE_SEPARATOR}{_base64url_encode(signature)}"


def verify_oauth_state(
    state: str,
    settings: MicrosoftConnectorSettings,
    *,
    now: datetime | None = None,
) -> MicrosoftOAuthStatePayload:
    """Verify state signature, shape, required fields, timestamp window, and nonce shape."""
    if not str(state).strip():
        _raise_invalid("Microsoft OAuth state is required.")
    try:
        encoded_payload, encoded_signature = state.split(_STATE_SEPARATOR, 1)
    except ValueError as exc:
        _raise_invalid_from("Microsoft OAuth state format is invalid.", exc)
    if not encoded_payload or not encoded_signature:
        _raise_invalid("Microsoft OAuth state format is invalid.")

    expected_signature = _base64url_encode(
        hmac.new(_state_secret(settings), encoded_payload.encode(), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(encoded_signature, expected_signature):
        _raise_invalid("Microsoft OAuth state signature is invalid.")

    try:
        raw_payload = json.loads(_base64url_decode(encoded_payload))
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
        _raise_invalid_from("Microsoft OAuth state payload is invalid.", exc)
    if not isinstance(raw_payload, Mapping):
        _raise_invalid("Microsoft OAuth state payload is invalid.")
    missing_fields = _REQUIRED_FIELDS - raw_payload.keys()
    if missing_fields:
        _raise_invalid(
            "Microsoft OAuth state payload is incomplete.", details={"missing_fields": sorted(missing_fields)}
        )

    payload = MicrosoftOAuthStatePayload(
        user_id=_require_non_blank("user_id", raw_payload.get("user_id")),
        connection_id=_require_non_blank("connection_id", raw_payload.get("connection_id")),
        requested_scopes=tuple(_normalize_scopes(raw_payload.get("requested_scopes"))),
        tenant_id=_require_non_blank("tenant_id", raw_payload.get("tenant_id")),
        redirect_uri=_require_non_blank("redirect_uri", raw_payload.get("redirect_uri")),
        created_at=_coerce_datetime(raw_payload.get("created_at"), field_name="created_at"),
        nonce=_require_nonce(raw_payload.get("nonce")),
    )
    if not payload.requested_scopes:
        _raise_invalid("Microsoft OAuth state requested scopes are required.")
    _validate_not_expired(payload.created_at, settings, now=now)
    return payload


def hash_state_value(value: str) -> str:
    """Hash a state-adjacent value before storing it in connection metadata."""
    return hashlib.sha256(value.encode()).hexdigest()


def _raise_invalid(message: str, *, details: dict[str, Any] | None = None) -> NoReturn:
    raise InvalidMicrosoftOAuthStateError(message, details=details)


def _raise_invalid_from(message: str, exc: Exception) -> NoReturn:
    raise InvalidMicrosoftOAuthStateError(message) from exc


def _validate_not_expired(created_at: datetime, settings: MicrosoftConnectorSettings, *, now: datetime | None) -> None:
    current_time = now or datetime.now(UTC)
    ttl = timedelta(seconds=settings.oauth_state_ttl_seconds)
    if created_at > current_time + timedelta(seconds=30):
        _raise_invalid("Microsoft OAuth state timestamp is invalid.")
    if created_at + ttl <= current_time:
        raise ExpiredMicrosoftOAuthStateError


def _state_secret(settings: MicrosoftConnectorSettings) -> bytes:
    secret = settings.oauth_state_secret or settings.connector_internal_api_key or settings.client_secret
    value = secret.get_secret_value() if isinstance(secret, SecretStr) else str(secret or "")
    if not value:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.INVALID_INPUT,
            message="Microsoft OAuth state signing secret is not configured.",
        )
    return value.encode()


def _require_non_blank(field_name: str, value: Any) -> str:
    if value is None or not str(value).strip():
        _raise_invalid(f"Microsoft OAuth state {field_name} is required.")
    return str(value).strip()


def _require_nonce(value: Any) -> str:
    nonce = _require_non_blank("nonce", value)
    if not _NONCE_PATTERN.fullmatch(nonce):
        _raise_invalid("Microsoft OAuth state nonce is invalid.")
    return nonce


def _normalize_scopes(scopes: Any) -> list[str]:
    if scopes is None:
        return []
    candidates = scopes.split() if isinstance(scopes, str) else [str(scope) for scope in scopes]
    normalized: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        scope = candidate.strip()
        if scope and scope not in seen:
            normalized.append(scope)
            seen.add(scope)
    return normalized


def _coerce_datetime(value: Any, *, field_name: str) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            _raise_invalid_from(f"Microsoft OAuth state {field_name} is invalid.", exc)
    else:
        _raise_invalid(f"Microsoft OAuth state {field_name} is invalid.")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _base64url_encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def _base64url_decode(value: str) -> str:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(f"{value}{padding}").decode()


__all__ = [
    "ExpiredMicrosoftOAuthStateError",
    "InvalidMicrosoftOAuthStateError",
    "MicrosoftOAuthStatePayload",
    "build_oauth_state_payload",
    "hash_state_value",
    "sign_oauth_state",
    "verify_oauth_state",
]
