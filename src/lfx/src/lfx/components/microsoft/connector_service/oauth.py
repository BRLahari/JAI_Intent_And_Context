"""OAuth helpers for Microsoft connector live-mode token workflows.

Raw access and refresh tokens are intentionally kept out of logs, errors, and
API-style response payloads.  The only public helper that returns an access
token is ``refresh_access_token`` because connector runtime callers need a
short-lived bearer token to invoke Microsoft APIs.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
from pydantic import SecretStr

from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft.connector_service import token_crypto
from lfx.components.microsoft.connector_service.repositories import MicrosoftConnectorRepository
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings
from lfx.components.microsoft.connector_service.tenant_policy import validate_tenant_or_raise

_MICROSOFT_LOGIN_BASE_URL = "https://login.microsoftonline.com"
_AUTHORIZE_PATH = "oauth2/v2.0/authorize"
_TOKEN_PATH = "oauth2/v2.0/token"  # noqa: S105
_SCOPE_SEPARATOR = " "

RepositoryFactory = Callable[[], MicrosoftConnectorRepository[Any, Any, Any, Any]]
_repository_factory: ContextVar[RepositoryFactory | None] = ContextVar(
    "microsoft_connector_repository_factory", default=None
)


@dataclass(frozen=True, slots=True)
class NormalizedTokenResponse:
    """Validated Microsoft OAuth token response without token logging helpers."""

    access_token: str
    refresh_token: str | None
    expires_in: int
    scope: list[str]
    token_type: str
    access_token_expires_at: datetime


def configure_repository_factory(factory: RepositoryFactory | None) -> None:
    """Configure the repository factory used by OAuth helpers.

    Backend wiring should inject a factory that returns a repository bound to
    the current request/session context.  ``lfx`` does not import backend models
    or session providers directly.
    """
    # Context-local storage avoids leaking one request's database session into
    # another concurrent OAuth callback/status request.
    _repository_factory.set(factory)


def reset_repository_factory() -> None:
    """Reset the configured repository factory, primarily for tests."""
    configure_repository_factory(None)


def build_authorization_url(
    user_id: str,
    scopes: Sequence[str],
    tenant_id: str | None,
    redirect_uri: str | None,
    state: str,
) -> str:
    """Build a Microsoft OAuth authorization URL for live connector mode."""
    settings = MicrosoftConnectorSettings()
    _require_live_settings(settings)
    tenant = resolve_tenant_path(tenant_id, settings)
    requested_redirect_uri = _resolve_redirect_uri(redirect_uri, settings)
    requested_scopes = _normalize_scopes(scopes)
    if not requested_scopes:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.INVALID_INPUT,
            message="Microsoft OAuth authorization requires at least one scope.",
        )
    if not str(user_id).strip():
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.INVALID_INPUT,
            message="Microsoft OAuth authorization requires a user identifier.",
        )
    if not str(state).strip():
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.INVALID_INPUT,
            message="Microsoft OAuth authorization requires state.",
        )

    query = urlencode(
        {
            "client_id": settings.client_id,
            "response_type": "code",
            "redirect_uri": requested_redirect_uri,
            "response_mode": "query",
            "scope": _scope_string(requested_scopes),
            "state": state,
        }
    )
    return f"{_MICROSOFT_LOGIN_BASE_URL}/{tenant}/{_AUTHORIZE_PATH}?{query}"


async def exchange_code_for_token(code: str, redirect_uri: str | None) -> NormalizedTokenResponse:
    """Exchange an authorization code for normalized Microsoft OAuth tokens."""
    settings = MicrosoftConnectorSettings()
    _require_live_settings(settings)
    if not str(code).strip():
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.INVALID_INPUT,
            message="Microsoft OAuth callback code is required.",
        )

    tenant = resolve_tenant_path(None, settings)
    token_response = await _post_token_request(
        tenant,
        {
            "client_id": settings.client_id,
            "client_secret": _secret_value(settings.client_secret),
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": _resolve_redirect_uri(redirect_uri, settings),
        },
        settings=settings,
    )
    return normalize_token_response(token_response, require_refresh_token=True)


async def refresh_access_token(connection_id: str, *, resource_scope: str | None = None) -> str:
    """Refresh and return a short-lived access token for connector runtime callers.

    ``resource_scope`` selects which Microsoft resource the token is minted for. Entra
    binds an access token to exactly one resource, so Power BI, Fabric and Dataverse each
    need their own audience; see ``_shared.resources``. Omitting it sends no ``scope`` on
    the grant, which returns a token for the resource the connection was consented with
    (Microsoft Graph) -- the behaviour every Graph operation already relies on.
    """
    if not str(connection_id).strip():
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.INVALID_INPUT,
            message="Microsoft connection ID is required.",
        )

    settings = MicrosoftConnectorSettings()
    _require_live_settings(settings)
    repository = get_configured_repository()
    connection = await repository.get_connection(connection_id)
    if connection is None:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.CONNECTION_NOT_FOUND,
            message="Microsoft connection was not found.",
            details={"connection_id": connection_id},
        )
    tenant = resolve_tenant_path(_get_attr(connection, "tenant_id"), settings)

    token_record = await repository.get_token_record(connection_id)
    encrypted_refresh_token = _get_attr(token_record, "encrypted_refresh_token") if token_record is not None else None
    if not encrypted_refresh_token:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.TOKEN_REFRESH_FAILED,
            message="Microsoft refresh token record was not found.",
            details={"connection_id": connection_id},
        )

    try:
        refresh_token = token_crypto.decrypt_refresh_token(str(encrypted_refresh_token))
    except (RuntimeError, TypeError, ValueError) as exc:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.TOKEN_REFRESH_FAILED,
            message="Microsoft refresh token could not be decrypted.",
            details={"connection_id": connection_id},
        ) from exc

    token_response = await _post_token_request(
        tenant,
        {
            "client_id": settings.client_id,
            "client_secret": _secret_value(settings.client_secret),
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            # Omitted entirely when None, by _post_token_request's None filter, so the
            # Graph grant keeps its existing shape rather than gaining a ".default".
            "scope": resource_scope,
        },
        settings=settings,
    )
    normalized = normalize_token_response(token_response, require_refresh_token=False)

    if normalized.refresh_token:
        encrypted_rotated_refresh_token = token_crypto.encrypt_refresh_token(normalized.refresh_token)
        await repository.save_refresh_token(
            connection_id,
            encrypted_refresh_token=encrypted_rotated_refresh_token,
            access_token_expires_at=normalized.access_token_expires_at,
            token_type=normalized.token_type,
            scope_snapshot=normalized.scope,
        )
    else:
        await repository.save_refresh_token(
            connection_id,
            encrypted_refresh_token=str(encrypted_refresh_token),
            access_token_expires_at=normalized.access_token_expires_at,
            token_type=normalized.token_type,
            scope_snapshot=normalized.scope,
        )

    return normalized.access_token


def normalize_token_response(
    token_response: Mapping[str, Any],
    *,
    require_refresh_token: bool = False,
    now: datetime | None = None,
) -> NormalizedTokenResponse:
    """Normalize and validate a Microsoft OAuth token response."""
    if not isinstance(token_response, Mapping):
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.TOKEN_REFRESH_FAILED,
            message="Microsoft token response was malformed.",
        )

    access_token = _required_string(token_response, "access_token")
    refresh_token = _optional_string(token_response, "refresh_token")
    if require_refresh_token and refresh_token is None:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.TOKEN_REFRESH_FAILED,
            message="Microsoft token response did not include a refresh token.",
        )

    token_type = _optional_string(token_response, "token_type") or "Bearer"
    expires_in = _parse_expires_in(token_response.get("expires_in"))
    scope = _normalize_scopes(token_response.get("scope", []))
    access_token_expires_at = (now or datetime.now(UTC)) + timedelta(seconds=expires_in)

    return NormalizedTokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
        scope=scope,
        token_type=token_type,
        access_token_expires_at=access_token_expires_at,
    )


def resolve_tenant_path(tenant_id: str | None, settings: MicrosoftConnectorSettings | None = None) -> str:
    """Resolve the Microsoft OAuth tenant path from a request or settings."""
    settings = settings or MicrosoftConnectorSettings()
    requested_tenant = str(tenant_id).strip() if tenant_id is not None else ""
    if requested_tenant:
        validate_tenant_or_raise(requested_tenant, settings)
        return requested_tenant
    if settings.tenant_mode == "tenant":
        validate_tenant_or_raise(settings.tenant_id, settings)
        return str(settings.tenant_id).strip()
    return settings.tenant_mode


async def _post_token_request(
    tenant: str,
    data: Mapping[str, str | None],
    *,
    settings: MicrosoftConnectorSettings,
) -> Mapping[str, Any]:
    url = f"{_MICROSOFT_LOGIN_BASE_URL}/{tenant}/{_TOKEN_PATH}"
    async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
        try:
            response = await client.post(url, data={key: value for key, value in data.items() if value is not None})
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise MicrosoftConnectorError(
                code=MicrosoftErrorCode.TOKEN_REFRESH_FAILED,
                message="Microsoft token endpoint rejected the OAuth request.",
                details={"status_code": exc.response.status_code},
            ) from exc
        except httpx.HTTPError as exc:
            raise MicrosoftConnectorError(
                code=MicrosoftErrorCode.TOKEN_REFRESH_FAILED,
                message="Microsoft token endpoint could not be reached.",
            ) from exc
    payload = response.json()
    if not isinstance(payload, Mapping):
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.TOKEN_REFRESH_FAILED,
            message="Microsoft token endpoint returned a malformed response.",
        )
    return payload


def get_configured_repository() -> MicrosoftConnectorRepository[Any, Any, Any, Any]:
    repository_factory = _repository_factory.get()
    if repository_factory is None:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.INVALID_INPUT,
            message="Microsoft connector repository is not configured.",
        )
    return repository_factory()


def _require_live_settings(settings: MicrosoftConnectorSettings) -> None:
    if settings.connector_mode != "live":
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.INVALID_INPUT,
            message="Microsoft OAuth token operations require live connector mode.",
        )


def _resolve_redirect_uri(redirect_uri: str | None, settings: MicrosoftConnectorSettings) -> str:
    resolved_redirect_uri = str(redirect_uri or settings.redirect_uri or "").strip()
    if not resolved_redirect_uri:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.INVALID_INPUT,
            message="Microsoft OAuth redirect URI is required.",
        )
    return resolved_redirect_uri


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


def _scope_string(scopes: Sequence[str]) -> str:
    return _SCOPE_SEPARATOR.join(scopes)


def _secret_value(secret: SecretStr | str | None) -> str | None:
    if secret is None:
        return None
    return secret.get_secret_value() if isinstance(secret, SecretStr) else str(secret)


def _required_string(token_response: Mapping[str, Any], field_name: str) -> str:
    value = _optional_string(token_response, field_name)
    if value is None:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.TOKEN_REFRESH_FAILED,
            message=f"Microsoft token response did not include {field_name}.",
        )
    return value


def _optional_string(token_response: Mapping[str, Any], field_name: str) -> str | None:
    value = token_response.get(field_name)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.TOKEN_REFRESH_FAILED,
            message=f"Microsoft token response field {field_name} was malformed.",
        )
    return value


def _parse_expires_in(value: Any) -> int:
    try:
        expires_in = int(value)
    except (TypeError, ValueError) as exc:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.TOKEN_REFRESH_FAILED,
            message="Microsoft token response field expires_in was malformed.",
        ) from exc
    if expires_in <= 0:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.TOKEN_REFRESH_FAILED,
            message="Microsoft token response field expires_in must be positive.",
        )
    return expires_in


def _get_attr(record: Any, attr_name: str) -> Any:
    if record is None:
        return None
    if isinstance(record, Mapping):
        return record.get(attr_name)
    return getattr(record, attr_name, None)


__all__ = [
    "NormalizedTokenResponse",
    "build_authorization_url",
    "configure_repository_factory",
    "exchange_code_for_token",
    "get_configured_repository",
    "normalize_token_response",
    "refresh_access_token",
    "reset_repository_factory",
    "resolve_tenant_path",
]
