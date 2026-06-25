"""Connection orchestration for Microsoft connector OAuth sessions."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import httpx

from lfx.components.microsoft._shared.api_family import ServiceName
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
    from lfx.components.microsoft.connector_service.state import MicrosoftOAuthStatePayload
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings
from lfx.components.microsoft.connector_service.state import (
    ExpiredMicrosoftOAuthStateError,
    InvalidMicrosoftOAuthStateError,
    build_oauth_state_payload,
    hash_state_value,
    sign_oauth_state,
    verify_oauth_state,
)
from lfx.components.microsoft.connector_service.tenant_policy import validate_tenant_or_raise

_STATE_METADATA_KEY = "oauth_state"
_DEFAULT_SCOPES = ("offline_access", "User.Read")
_GRAPH_ME_URL = "https://graph.microsoft.com/v1.0/me?$select=id,userPrincipalName,mail"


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
        existing_connection = await repository.get_connection(connection_id)
        if existing_connection is not None:
            return _connection_response(existing_connection, authorization_url=None)

        connection = await repository.create_connection(
            connection_id=connection_id,
            user_id=user_id,
            tenant_id=tenant,
            microsoft_user_id=f"mock-{user_id}",
            user_principal_name=f"{user_id}@mock.microsoft.local",
            status=ConnectionStatus.ACTIVE,
            granted_scopes=requested_scopes,
            metadata=_connection_metadata(service=service, mock=True, payload=payload),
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
        metadata=_connection_metadata(service=service, mock=False, payload=payload),
    )
    connection_id = str(_get_attr(connection, "connection_id"))
    state_payload = build_oauth_state_payload(
        user_id=user_id,
        connection_id=connection_id,
        requested_scopes=requested_scopes,
        tenant_id=tenant,
        redirect_uri=str(redirect_uri),
        nonce=nonce,
    )
    state = sign_oauth_state(state_payload, settings)
    await _store_connection_metadata(
        repository,
        connection,
        {
            _STATE_METADATA_KEY: {
                "nonce_hash": hash_state_value(nonce),
                "state_hash": hash_state_value(state),
                "expires_at": expires_at.isoformat(),
                "created_at": state_payload.created_at.isoformat(),
                "user_id": user_id,
                "tenant_id": tenant,
                "redirect_uri": str(redirect_uri),
                "requested_scopes": requested_scopes,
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
    state_payload = verify_oauth_state(state, settings)
    connection_id = state_payload.connection_id
    connection = await repository.get_connection(connection_id)
    if connection is None:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.CONNECTION_NOT_FOUND,
            message="Microsoft connection was not found.",
            details={"connection_id": connection_id},
        )
    _validate_pending_state(connection, state_payload, state)
    validate_tenant_or_raise(state_payload.tenant_id, settings)

    token_response = await exchange_code_for_token(code, state_payload.redirect_uri)
    if token_response.refresh_token is None:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.TOKEN_REFRESH_FAILED,
            message="Microsoft token response did not include a refresh token.",
        )
    profile_identity = await _fetch_signed_in_profile_identity(token_response.access_token, settings)
    if profile_identity:
        identity_connection = await repository.update_connection_identity(connection_id, **profile_identity)
        if identity_connection is not None:
            connection = identity_connection

    effective_granted_scopes = _effective_granted_scopes(
        state_payload.requested_scopes,
        token_response.scope,
        refresh_token_issued=token_response.refresh_token is not None,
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
        granted_scopes=effective_granted_scopes,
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


async def _fetch_signed_in_profile_identity(
    access_token: str, settings: MicrosoftConnectorSettings
) -> dict[str, str] | None:
    """Fetch minimal Microsoft Graph identity fields without persisting token/profile payloads."""
    if not access_token.strip():
        return None

    try:
        async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
            response = await client.get(
                _GRAPH_ME_URL,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Accept": "application/json",
                },
            )
            response.raise_for_status()
            profile = response.json()
    except (httpx.HTTPError, ValueError):
        return None

    if not isinstance(profile, Mapping):
        return None

    microsoft_user_id = _displayable_string(profile.get("id"))
    user_principal_name = _displayable_string(profile.get("userPrincipalName")) or _displayable_string(
        profile.get("mail")
    )
    identity: dict[str, str] = {}
    if microsoft_user_id:
        identity["microsoft_user_id"] = microsoft_user_id
    if user_principal_name:
        identity["user_principal_name"] = user_principal_name
    return identity or None


def _displayable_string(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value or None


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
    metadata = _metadata(connection)
    service = metadata.get("service") or ServiceName.GRAPH.value
    if isinstance(service, ServiceName):
        service = service.value
    response = {
        "connection_id": _get_attr(connection, "connection_id"),
        "service": str(service),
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


def _validate_pending_state(connection: Any, state_payload: MicrosoftOAuthStatePayload, raw_state: str) -> None:
    metadata = _metadata(connection)
    stored_state = metadata.get(_STATE_METADATA_KEY) if isinstance(metadata, Mapping) else None
    if not isinstance(stored_state, Mapping):
        _raise_invalid_state("Microsoft OAuth state was not found for the connection.")
    if _status_value(_get_attr(connection, "status")) != ConnectionStatus.PENDING.value:
        _raise_invalid_state("Microsoft OAuth connection is not pending.")
    nonce = state_payload.nonce
    if not hmac.compare_digest(str(stored_state.get("nonce_hash", "")), hash_state_value(nonce)):
        _raise_invalid_state("Microsoft OAuth state nonce is invalid.")
    if not hmac.compare_digest(str(stored_state.get("state_hash", "")), hash_state_value(raw_state)):
        _raise_invalid_state("Microsoft OAuth state storage validation failed.")
    if str(_get_attr(connection, "user_id")) != state_payload.user_id:
        _raise_invalid_state("Microsoft OAuth state user binding is invalid.")
    if str(_get_attr(connection, "tenant_id")) != state_payload.tenant_id:
        _raise_invalid_state("Microsoft OAuth state tenant binding is invalid.")
    expected_scopes = list(_get_attr(connection, "granted_scopes") or [])
    if expected_scopes != list(state_payload.requested_scopes):
        _raise_invalid_state("Microsoft OAuth state scopes are invalid.")
    if str(stored_state.get("tenant_id", "")) != state_payload.tenant_id:
        _raise_invalid_state("Microsoft OAuth state stored tenant binding is invalid.")
    if str(stored_state.get("user_id", "")) != state_payload.user_id:
        _raise_invalid_state("Microsoft OAuth state stored user binding is invalid.")
    if list(stored_state.get("requested_scopes") or []) != list(state_payload.requested_scopes):
        _raise_invalid_state("Microsoft OAuth state stored scopes are invalid.")
    if str(stored_state.get("redirect_uri", "")) != state_payload.redirect_uri:
        _raise_invalid_state("Microsoft OAuth state redirect binding is invalid.")
    expires_at = _coerce_expires_at(stored_state.get("expires_at"))
    if expires_at <= datetime.now(UTC):
        raise ExpiredMicrosoftOAuthStateError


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
    if isinstance(metadata, Mapping):
        return metadata
    metadata = _get_attr(connection, "metadata_")
    return metadata if isinstance(metadata, Mapping) else {}


def _set_metadata(connection: Any, metadata: Mapping[str, Any]) -> None:
    if hasattr(connection, "metadata_"):
        connection.metadata_ = dict(metadata)
    elif hasattr(connection, "metadata"):
        connection.metadata = dict(metadata)


def _connection_metadata(*, service: Any, mock: bool, payload: Any) -> dict[str, Any]:
    metadata = {"service": service, "mock": mock}
    payload_metadata = _payload_value(payload, "metadata")
    if isinstance(payload_metadata, Mapping):
        metadata.update(payload_metadata)
    return metadata


def _requested_scopes(payload: Any) -> list[str]:
    scopes = _payload_value(payload, "requested_scopes")
    if scopes is None:
        scopes = _payload_value(payload, "scopes")
    return _normalize_scopes(scopes)


def _effective_granted_scopes(
    requested_scopes: Sequence[str], token_scopes: Sequence[str], *, refresh_token_issued: bool = True
) -> list[str]:
    """Return effective granted scopes from Microsoft token scopes plus safe base scopes.

    Microsoft token responses are the source of truth for issued API scopes when
    present. Some OAuth responses omit ``scope`` entirely, so fall back to the
    normalized requested scopes rather than losing app permissions. Microsoft v2
    token responses also commonly omit ``offline_access`` even when a refresh
    token was issued; keep that requested base scope so connection metadata
    accurately reflects refresh-token capability without adding secrets.
    """
    requested_scopes = _normalize_scopes(requested_scopes)
    effective_scopes = _normalize_scopes(token_scopes) or requested_scopes.copy()
    if refresh_token_issued and "offline_access" in requested_scopes and "offline_access" not in effective_scopes:
        effective_scopes.append("offline_access")
    return effective_scopes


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


def _raise_invalid_state(message: str) -> None:
    raise InvalidMicrosoftOAuthStateError(message)


__all__ = [
    "_effective_granted_scopes",
    "complete_oauth_callback",
    "configure_repository_factory",
    "create_connection",
    "get_connection_status",
    "reset_repository_factory",
    "revoke_connection",
]
