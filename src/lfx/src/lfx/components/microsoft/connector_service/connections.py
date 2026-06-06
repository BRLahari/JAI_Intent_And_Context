"""Connection orchestration for Microsoft connector OAuth sessions."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from pydantic import SecretStr

from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft._shared.schemas import ConnectionStatus
from lfx.components.microsoft.connector_service import token_crypto
from lfx.components.microsoft.connector_service.oauth import (
    build_authorization_url,
    configure_repository_factory,
    exchange_code_for_token,
    get_configured_repository,
    reset_repository_factory,
    resolve_tenant_path,
)

if TYPE_CHECKING:
    from lfx.components.microsoft.connector_service.repositories import MicrosoftConnectorRepository
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings
from lfx.components.microsoft.connector_service.tenant_policy import validate_tenant_or_raise

_STATE_VERSION = 1
_STATE_OPERATION = "microsoft_oauth"
_STATE_METADATA_KEY = "oauth_state"
_DEFAULT_SCOPES = ("offline_access", "User.Read")


async def create_connection(current_user: Any, payload: Any) -> dict[str, Any]:
    """Create a Microsoft connection session without exposing token material."""
    settings = MicrosoftConnectorSettings()
    repository = _get_repository()
    user_id = _current_user_id(current_user)
    requested_scopes = _requested_scopes(payload) or list(_DEFAULT_SCOPES)
    tenant = resolve_tenant_path(_payload_value(payload, "tenant_id"), settings)
    redirect_uri = _payload_value(payload, "redirect_uri") or settings.redirect_uri
    service = _payload_value(payload, "service") or "microsoft"

    if settings.connector_mode == "mock":
        connection_id = _mock_connection_id(
            user_id=user_id, tenant_id=tenant, scopes=requested_scopes, service=str(service)
        )
        connection = await repository.create_connection(
            connection_id=connection_id,
            user_id=user_id,
            tenant_id=tenant,
            microsoft_user_id=f"mock-{user_id}",
            user_principal_name=f"{user_id}@mock.microsoft.local",
            status=ConnectionStatus.ACTIVE,
            granted_scopes=requested_scopes,
            metadata={"service": service, "mock": True},
        )
        return _connection_response(connection, authorization_url=None)

    nonce = secrets.token_urlsafe(24)
    expires_at = datetime.now(UTC) + timedelta(seconds=settings.confirmation_ttl_seconds)
    connection = await repository.create_connection(
        user_id=user_id,
        tenant_id=tenant,
        microsoft_user_id="pending",
        user_principal_name="pending",
        status=ConnectionStatus.PENDING,
        granted_scopes=requested_scopes,
        expires_at=expires_at,
        metadata={"service": service, "mock": False},
    )
    connection_id = str(_get_attr(connection, "connection_id"))
    state_payload = {
        "v": _STATE_VERSION,
        "op": _STATE_OPERATION,
        "connection_id": connection_id,
        "user_id": user_id,
        "tenant_id": tenant,
        "scopes": requested_scopes,
        "nonce": nonce,
        "exp": int(expires_at.timestamp()),
    }
    state = _sign_state(state_payload, settings)
    await _store_connection_metadata(
        repository,
        connection,
        {
            _STATE_METADATA_KEY: {
                "nonce_hash": _hash_value(nonce),
                "state_hash": _hash_value(state),
                "expires_at": expires_at.isoformat(),
                "user_id": user_id,
                "tenant_id": tenant,
                "scopes": requested_scopes,
            }
        },
    )
    authorization_url = build_authorization_url(user_id, requested_scopes, tenant, redirect_uri, state)
    return _connection_response(connection, authorization_url=authorization_url)


async def complete_oauth_callback(code: str, state: str) -> dict[str, Any]:
    """Complete a Microsoft OAuth callback and activate the pending connection."""
    settings = MicrosoftConnectorSettings()
    _require_live_settings(settings)
    repository = _get_repository()
    state_payload = _verify_state(state, settings)
    connection_id = str(state_payload["connection_id"])
    connection = await repository.get_connection(connection_id)
    if connection is None:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.CONNECTION_NOT_FOUND,
            message="Microsoft connection was not found.",
            details={"connection_id": connection_id},
        )
    _validate_pending_state(connection, state_payload, state)
    validate_tenant_or_raise(str(state_payload["tenant_id"]), settings)

    token_response = await exchange_code_for_token(code, settings.redirect_uri)
    if token_response.refresh_token is None:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.TOKEN_REFRESH_FAILED,
            message="Microsoft token response did not include a refresh token.",
        )
    encrypted_refresh_token = token_crypto.encrypt_refresh_token(token_response.refresh_token)
    await repository.save_refresh_token(
        connection_id,
        encrypted_refresh_token=encrypted_refresh_token,
        access_token_expires_at=token_response.access_token_expires_at,
        token_type=token_response.token_type,
        scope_snapshot=token_response.scope,
    )
    updated_connection = await repository.update_connection_status(
        connection_id,
        ConnectionStatus.ACTIVE,
        expires_at=token_response.access_token_expires_at,
    )
    if updated_connection is None:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.CONNECTION_NOT_FOUND,
            message="Microsoft connection was not found.",
            details={"connection_id": connection_id},
        )
    await _clear_connection_oauth_state(repository, updated_connection)
    return _connection_response(updated_connection, authorization_url=None)


async def get_connection_status(connection_id: str, current_user: Any) -> dict[str, Any]:
    """Return connection status metadata for the owning user only."""
    repository = _get_repository()
    connection = await _get_owned_connection(repository, connection_id, current_user)
    token_record = await repository.get_token_record(connection_id)
    return _connection_response(connection, token_record=token_record, authorization_url=None)


async def revoke_connection(connection_id: str, current_user: Any) -> dict[str, Any]:
    """Revoke a Microsoft connection without reading or exposing stored tokens."""
    repository = _get_repository()
    await _get_owned_connection(repository, connection_id, current_user)
    revoked_connection = await repository.update_connection_status(
        connection_id,
        ConnectionStatus.REVOKED,
        revoked_at=datetime.now(UTC),
    )
    if revoked_connection is None:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.CONNECTION_NOT_FOUND,
            message="Microsoft connection was not found.",
            details={"connection_id": connection_id},
        )
    return _connection_response(revoked_connection, authorization_url=None)


def _get_repository() -> MicrosoftConnectorRepository[Any, Any, Any, Any]:
    return get_configured_repository()


async def _get_owned_connection(
    repository: MicrosoftConnectorRepository[Any, Any, Any, Any], connection_id: str, current_user: Any
) -> Any:
    connection = await repository.get_connection(connection_id)
    if connection is None:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.CONNECTION_NOT_FOUND,
            message="Microsoft connection was not found.",
            details={"connection_id": connection_id},
        )
    expected_user_id = _current_user_id(current_user)
    if str(_get_attr(connection, "user_id")) != expected_user_id:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.OPERATION_NOT_ALLOWED,
            message="Microsoft connection belongs to a different user.",
            details={"connection_id": connection_id},
        )
    return connection


def _connection_response(
    connection: Any, *, token_record: Any | None = None, authorization_url: str | None
) -> dict[str, Any]:
    response = {
        "connection_id": _get_attr(connection, "connection_id"),
        "status": _status_value(_get_attr(connection, "status")),
        "tenant_id": _get_attr(connection, "tenant_id"),
        "granted_scopes": list(_get_attr(connection, "granted_scopes") or []),
        "expires_at": _get_attr(connection, "expires_at"),
        "revoked_at": _get_attr(connection, "revoked_at"),
        "last_refreshed_at": _get_attr(token_record, "updated_at") if token_record is not None else None,
    }
    if authorization_url is not None:
        response["authorization_url"] = authorization_url
    return response


def _validate_pending_state(connection: Any, state_payload: Mapping[str, Any], raw_state: str) -> None:
    metadata = _metadata(connection)
    stored_state = metadata.get(_STATE_METADATA_KEY) if isinstance(metadata, Mapping) else None
    if not isinstance(stored_state, Mapping):
        _raise_invalid_state("Microsoft OAuth state was not found for the connection.")
    if _status_value(_get_attr(connection, "status")) != ConnectionStatus.PENDING.value:
        _raise_invalid_state("Microsoft OAuth connection is not pending.")
    nonce = str(state_payload.get("nonce", ""))
    if not nonce or not hmac.compare_digest(str(stored_state.get("nonce_hash", "")), _hash_value(nonce)):
        _raise_invalid_state("Microsoft OAuth state nonce is invalid.")
    if not hmac.compare_digest(str(stored_state.get("state_hash", "")), _hash_value(raw_state)):
        _raise_invalid_state("Microsoft OAuth state storage validation failed.")
    if str(_get_attr(connection, "user_id")) != str(state_payload.get("user_id")):
        _raise_invalid_state("Microsoft OAuth state user binding is invalid.")
    if str(_get_attr(connection, "tenant_id")) != str(state_payload.get("tenant_id")):
        _raise_invalid_state("Microsoft OAuth state tenant binding is invalid.")
    expected_scopes = list(_get_attr(connection, "granted_scopes") or [])
    if expected_scopes != list(state_payload.get("scopes") or []):
        _raise_invalid_state("Microsoft OAuth state scopes are invalid.")
    expires_at = _coerce_expires_at(stored_state.get("expires_at"))
    if expires_at <= datetime.now(UTC):
        _raise_invalid_state("Microsoft OAuth state has expired.")


def _sign_state(payload: Mapping[str, Any], settings: MicrosoftConnectorSettings) -> str:
    payload_json = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    encoded_payload = _base64url_encode(payload_json)
    signature = hmac.new(_state_secret(settings), encoded_payload.encode(), hashlib.sha256).digest()
    return f"{encoded_payload}.{_base64url_encode(signature)}"


def _verify_state(state: str, settings: MicrosoftConnectorSettings) -> dict[str, Any]:
    try:
        encoded_payload, encoded_signature = state.split(".", 1)
    except ValueError as exc:
        message = "Microsoft OAuth state format is invalid."
        raise _invalid_state_error(message) from exc
    expected_signature = _base64url_encode(
        hmac.new(_state_secret(settings), encoded_payload.encode(), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(encoded_signature, expected_signature):
        _raise_invalid_state("Microsoft OAuth state signature is invalid.")
    try:
        payload = json.loads(_base64url_decode(encoded_payload))
    except (json.JSONDecodeError, ValueError) as exc:
        message = "Microsoft OAuth state payload is invalid."
        raise _invalid_state_error(message) from exc
    if not isinstance(payload, dict):
        _raise_invalid_state("Microsoft OAuth state payload is invalid.")
    required_fields = {"v", "op", "connection_id", "user_id", "tenant_id", "scopes", "nonce", "exp"}
    if required_fields - payload.keys() or payload.get("v") != _STATE_VERSION or payload.get("op") != _STATE_OPERATION:
        _raise_invalid_state("Microsoft OAuth state payload is incomplete.")
    if int(payload["exp"]) <= int(datetime.now(UTC).timestamp()):
        _raise_invalid_state("Microsoft OAuth state has expired.")
    return payload


async def _store_connection_metadata(
    repository: MicrosoftConnectorRepository[Any, Any, Any, Any], connection: Any, updates: Mapping[str, Any]
) -> None:
    metadata = dict(_metadata(connection))
    metadata.update(updates)
    _set_metadata(connection, metadata)
    await repository._commit_refresh(connection)  # noqa: SLF001


async def _clear_connection_oauth_state(
    repository: MicrosoftConnectorRepository[Any, Any, Any, Any], connection: Any
) -> None:
    metadata = dict(_metadata(connection))
    metadata.pop(_STATE_METADATA_KEY, None)
    _set_metadata(connection, metadata)
    await repository._commit_refresh(connection)  # noqa: SLF001


def _metadata(connection: Any) -> Mapping[str, Any]:
    metadata = _get_attr(connection, "metadata")
    if metadata is None:
        metadata = _get_attr(connection, "metadata_")
    return metadata if isinstance(metadata, Mapping) else {}


def _set_metadata(connection: Any, metadata: Mapping[str, Any]) -> None:
    if hasattr(connection, "metadata_"):
        connection.metadata_ = dict(metadata)
    elif hasattr(connection, "metadata"):
        connection.metadata = dict(metadata)


def _requested_scopes(payload: Any) -> list[str]:
    scopes = _payload_value(payload, "requested_scopes")
    if scopes is None:
        scopes = _payload_value(payload, "scopes")
    return _normalize_scopes(scopes)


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


def _payload_value(payload: Any, key: str) -> Any:
    if isinstance(payload, Mapping):
        return payload.get(key)
    return getattr(payload, key, None)


def _current_user_id(current_user: Any) -> str:
    for key in ("id", "user_id"):
        value = _payload_value(current_user, key)
        if value is not None and str(value).strip():
            return str(value).strip()
    if isinstance(current_user, str) and current_user.strip():
        return current_user.strip()
    raise MicrosoftConnectorError(
        code=MicrosoftErrorCode.INVALID_INPUT,
        message="Microsoft connection requires a current user identifier.",
    )


def _mock_connection_id(*, user_id: str, tenant_id: str, scopes: Sequence[str], service: str) -> str:
    digest = hashlib.sha256("|".join((user_id, tenant_id, service, " ".join(scopes))).encode()).hexdigest()[:24]
    return f"mconn_mock_{digest}"


def _state_secret(settings: MicrosoftConnectorSettings) -> bytes:
    secret = settings.connector_internal_api_key or settings.client_secret
    value = secret.get_secret_value() if isinstance(secret, SecretStr) else str(secret or "")
    if not value:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.INVALID_INPUT,
            message="Microsoft OAuth state signing secret is not configured.",
        )
    return value.encode()


def _base64url_encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def _base64url_decode(value: str) -> str:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(f"{value}{padding}").decode()


def _hash_value(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _coerce_expires_at(value: Any) -> datetime:
    if isinstance(value, datetime):
        expires_at = value
    elif isinstance(value, str):
        expires_at = datetime.fromisoformat(value)
    else:
        _raise_invalid_state("Microsoft OAuth state expiry is invalid.")
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return expires_at


def _status_value(status: Any) -> str:
    return status.value if hasattr(status, "value") else str(status)


def _get_attr(record: Any, attr_name: str) -> Any:
    if record is None:
        return None
    if isinstance(record, Mapping):
        return record.get(attr_name)
    return getattr(record, attr_name, None)


def _require_live_settings(settings: MicrosoftConnectorSettings) -> None:
    if settings.connector_mode != "live":
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.INVALID_INPUT,
            message="Microsoft OAuth callback requires live connector mode.",
        )


def _invalid_state_error(message: str) -> MicrosoftConnectorError:
    return MicrosoftConnectorError(code=MicrosoftErrorCode.INVALID_INPUT, message=message)


def _raise_invalid_state(message: str) -> None:
    raise _invalid_state_error(message)


__all__ = [
    "complete_oauth_callback",
    "configure_repository_factory",
    "create_connection",
    "get_connection_status",
    "reset_repository_factory",
    "revoke_connection",
]
