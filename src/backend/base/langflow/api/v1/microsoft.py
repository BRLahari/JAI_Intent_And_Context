from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from lfx.components.microsoft._shared.confirmation import ConfirmationStatus
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft._shared.risk import RiskLevel
from lfx.components.microsoft._shared.schemas import (
    ConnectionStatus,
    MicrosoftConnectionCreateRequest,
    MicrosoftContractModel,
)
from lfx.components.microsoft.connector_service.connections import (
    complete_oauth_callback,
    configure_repository_factory,
    create_connection,
    get_connection_status,
    reset_repository_factory,
    revoke_connection,
)
from lfx.components.microsoft.connector_service.repositories import (
    MicrosoftConnectorRepository,
    MicrosoftConnectorRepositoryModels,
)
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings
from pydantic import Field, ValidationError

from langflow.api.utils import CurrentActiveUser, DbSession
from langflow.services.auth.microsoft_token_crypto import install_microsoft_refresh_token_crypto
from langflow.services.database.models.microsoft_connector.model import (
    MicrosoftAuditLog,
    MicrosoftConfirmation,
    MicrosoftConnection,
    MicrosoftTokenRecord,
)
from langflow.services.microsoft_connector.connector_service.audit import (
    list_audit_events,
    sanitize_context,
    sanitize_text,
)
from langflow.services.microsoft_connector.connector_service.confirmations import (
    ConfirmationError,
    approve_confirmation,
    create_confirmation,
    get_confirmation,
)

install_microsoft_refresh_token_crypto()

router = APIRouter(prefix="/microsoft", tags=["Microsoft Connector"])

MICROSOFT_REPOSITORY_MODELS = MicrosoftConnectorRepositoryModels(
    connection=MicrosoftConnection,
    token_record=MicrosoftTokenRecord,
    confirmation=MicrosoftConfirmation,
    audit_log=MicrosoftAuditLog,
)

_SENSITIVE_RESPONSE_KEYS = {
    "access_token",
    "refresh_token",
    "encrypted_refresh_token",
    "encrypted_token",
    "token",
    "token_material",
}
_CONFIRMATION_CODE_CONTRACTS = {
    "CONFIRMATION_EXPIRED": ("The confirmation has expired.", status.HTTP_409_CONFLICT),
    "CONFIRMATION_CONSUMED": ("The confirmation has already been consumed.", status.HTTP_409_CONFLICT),
    "PAYLOAD_HASH_MISMATCH": ("The confirmation payload hash does not match.", status.HTTP_409_CONFLICT),
    "OPERATION_MISMATCH": ("The confirmation operation does not match.", status.HTTP_409_CONFLICT),
    "DESTRUCTIVE_OPERATION_BLOCKED": ("The destructive operation is blocked by policy.", status.HTTP_403_FORBIDDEN),
    "INVALID_INPUT": ("The confirmation request is invalid.", status.HTTP_400_BAD_REQUEST),
}
_CONFIRMATION_ERROR_CONTRACTS = {
    "expired": ("CONFIRMATION_EXPIRED", "The confirmation has expired.", status.HTTP_409_CONFLICT),
    "consumed": ("CONFIRMATION_CONSUMED", "The confirmation has already been consumed.", status.HTTP_409_CONFLICT),
    "payload hash": (
        "PAYLOAD_HASH_MISMATCH",
        "The confirmation payload hash does not match.",
        status.HTTP_409_CONFLICT,
    ),
    "operation does not match": (
        "OPERATION_MISMATCH",
        "The confirmation operation does not match.",
        status.HTTP_409_CONFLICT,
    ),
    "destructive": (
        "DESTRUCTIVE_OPERATION_BLOCKED",
        "The destructive operation is blocked by policy.",
        status.HTTP_403_FORBIDDEN,
    ),
}


class MicrosoftConnectionResponse(MicrosoftContractModel):
    """Public Microsoft connection state without OAuth token material."""

    connection_id: str
    status: ConnectionStatus
    tenant_id: str | None = None
    granted_scopes: list[str] = Field(default_factory=list)
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    last_refreshed_at: datetime | None = None
    authorization_url: str | None = None


class MicrosoftConfirmationCreateRequest(MicrosoftContractModel):
    """Request to create a one-time confirmation for a protected operation."""

    connection_id: str
    operation: str
    risk_level: RiskLevel
    payload_hash: str
    preview: dict[str, Any] = Field(default_factory=dict)
    context: dict[str, Any] = Field(default_factory=dict)


class MicrosoftConfirmationApprovalRequest(MicrosoftContractModel):
    """Request body for approving a confirmation."""


class MicrosoftConfirmationResponse(MicrosoftContractModel):
    """Public confirmation state with sanitized preview and context."""

    confirmation_id: str
    connection_id: str
    operation: str
    risk_level: RiskLevel
    payload_hash: str
    preview: dict[str, Any] = Field(default_factory=dict)
    context: dict[str, Any] = Field(default_factory=dict)
    status: ConfirmationStatus
    expires_at: datetime
    consumed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class MicrosoftAuditEventResponse(MicrosoftContractModel):
    """Public sanitized Microsoft connector audit event."""

    audit_id: str
    connection_id: str
    user_id: str
    tenant_id: str
    application: str
    operation: str
    service: str
    api_family: str
    risk_level: str
    status: str
    request_hash: str
    response_status: int | None = None
    error_code: str | None = None
    error_message: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


@router.get("/health", status_code=200)
async def microsoft_connector_health() -> dict[str, str]:
    return {"status": "ok", "service": "microsoft-connector"}


@router.post("/connections", response_model=MicrosoftConnectionResponse, status_code=status.HTTP_201_CREATED)
async def create_microsoft_connection(
    payload: MicrosoftConnectionCreateRequest,
    session: DbSession,
    current_user: CurrentActiveUser,
) -> MicrosoftConnectionResponse:
    _ensure_connector_enabled()
    _configure_repository(session)
    try:
        response = await create_connection(current_user, payload)
    except MicrosoftConnectorError as exc:
        raise _http_error_from_microsoft_error(exc) from exc
    finally:
        reset_repository_factory()
    return MicrosoftConnectionResponse.model_validate(_sanitize_response(response))


@router.get("/oauth/callback", response_model=MicrosoftConnectionResponse)
async def complete_microsoft_oauth_callback(
    session: DbSession,
    code: Annotated[str, Query(min_length=1)],
    state: Annotated[str, Query(min_length=1)],
) -> MicrosoftConnectionResponse:
    _ensure_connector_enabled()
    _configure_repository(session)
    try:
        response = await complete_oauth_callback(code, state)
    except MicrosoftConnectorError as exc:
        raise _http_error_from_microsoft_error(exc) from exc
    finally:
        reset_repository_factory()
    return MicrosoftConnectionResponse.model_validate(_sanitize_response(response))


@router.get("/connections/{connection_id}", response_model=MicrosoftConnectionResponse)
async def get_microsoft_connection(
    connection_id: str,
    session: DbSession,
    current_user: CurrentActiveUser,
) -> MicrosoftConnectionResponse:
    _ensure_connector_enabled()
    _configure_repository(session)
    try:
        response = await get_connection_status(connection_id, current_user)
    except MicrosoftConnectorError as exc:
        raise _http_error_from_microsoft_error(exc) from exc
    finally:
        reset_repository_factory()
    return MicrosoftConnectionResponse.model_validate(_sanitize_response(response))


@router.post(
    "/confirmations",
    response_model=MicrosoftConfirmationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_microsoft_confirmation(
    payload: MicrosoftConfirmationCreateRequest,
    session: DbSession,
    current_user: CurrentActiveUser,
) -> MicrosoftConfirmationResponse:
    _ensure_connector_enabled()
    del current_user
    try:
        confirmation = await create_confirmation(
            payload.connection_id,
            payload.operation,
            payload.risk_level,
            payload.payload_hash,
            payload.preview,
            payload.context,
            session=session,
        )
    except ConfirmationError as exc:
        raise _http_error_from_confirmation_error(exc) from exc
    return _confirmation_response(confirmation)


@router.post("/confirmations/{confirmation_id}/approve", response_model=MicrosoftConfirmationResponse)
async def approve_microsoft_confirmation(
    confirmation_id: str,
    session: DbSession,
    current_user: CurrentActiveUser,
    payload: MicrosoftConfirmationApprovalRequest | None = None,
) -> MicrosoftConfirmationResponse:
    _ensure_connector_enabled()
    del payload
    try:
        confirmation = await approve_confirmation(confirmation_id, current_user=current_user, session=session)
    except ConfirmationError as exc:
        raise _http_error_from_confirmation_error(exc) from exc
    return _confirmation_response(confirmation)


@router.get("/confirmations/{confirmation_id}", response_model=MicrosoftConfirmationResponse)
async def get_microsoft_confirmation(
    confirmation_id: str,
    session: DbSession,
    current_user: CurrentActiveUser,
) -> MicrosoftConfirmationResponse:
    _ensure_connector_enabled()
    del current_user
    confirmation = await get_confirmation(confirmation_id, session=session)
    if confirmation is None:
        raise _confirmation_required_error()
    return _confirmation_response(confirmation)


@router.get("/audit", response_model=list[MicrosoftAuditEventResponse])
async def get_microsoft_audit_events(
    session: DbSession,
    current_user: CurrentActiveUser,
    connection_id: str | None = None,
    operation: str | None = None,
    application: str | None = None,
    audit_status: Annotated[str | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    cursor: str | None = None,
    offset: Annotated[int | None, Query(ge=0)] = None,
) -> list[MicrosoftAuditEventResponse]:
    _ensure_connector_enabled()
    del current_user
    try:
        events = await list_audit_events(
            connection_id=connection_id,
            operation=operation,
            application=application,
            status=audit_status,
            limit=limit,
            cursor=cursor,
            offset=offset,
            session=session,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_INPUT", "message": str(exc), "details": {}},
        ) from exc
    return [_audit_event_response(event) for event in events]


@router.delete("/connections/{connection_id}", response_model=MicrosoftConnectionResponse)
async def delete_microsoft_connection(
    connection_id: str,
    session: DbSession,
    current_user: CurrentActiveUser,
) -> MicrosoftConnectionResponse:
    _ensure_connector_enabled()
    _configure_repository(session)
    try:
        response = await revoke_connection(connection_id, current_user)
    except MicrosoftConnectorError as exc:
        raise _http_error_from_microsoft_error(exc) from exc
    finally:
        reset_repository_factory()
    return MicrosoftConnectionResponse.model_validate(_sanitize_response(response))


def _confirmation_response(confirmation: MicrosoftConfirmation) -> MicrosoftConfirmationResponse:
    return MicrosoftConfirmationResponse.model_validate(
        {
            "confirmation_id": confirmation.confirmation_id,
            "connection_id": confirmation.connection_id,
            "operation": confirmation.operation,
            "risk_level": confirmation.risk_level,
            "payload_hash": confirmation.payload_hash,
            "preview": sanitize_context(confirmation.preview),
            "context": sanitize_context(confirmation.context),
            "status": confirmation.status,
            "expires_at": confirmation.expires_at,
            "consumed_at": confirmation.consumed_at,
            "created_at": confirmation.created_at,
            "updated_at": confirmation.updated_at,
        }
    )


def _audit_event_response(event: MicrosoftAuditLog) -> MicrosoftAuditEventResponse:
    return MicrosoftAuditEventResponse.model_validate(
        {
            "audit_id": event.audit_id,
            "connection_id": event.connection_id,
            "user_id": str(event.user_id),
            "tenant_id": event.tenant_id,
            "application": event.application,
            "operation": event.operation,
            "service": event.service,
            "api_family": event.api_family,
            "risk_level": event.risk_level,
            "status": event.status,
            "request_hash": event.request_hash,
            "response_status": event.response_status,
            "error_code": event.error_code,
            "error_message": sanitize_text(event.error_message),
            "context": sanitize_context(event.context),
            "created_at": event.created_at,
        }
    )


def _confirmation_required_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={"code": "CONFIRMATION_REQUIRED", "message": "A valid confirmation is required.", "details": {}},
    )


def _http_error_from_confirmation_error(exc: ConfirmationError) -> HTTPException:
    if exc.code in _CONFIRMATION_CODE_CONTRACTS:
        message, status_code = _CONFIRMATION_CODE_CONTRACTS[exc.code]
        return HTTPException(status_code=status_code, detail={"code": exc.code, "message": message, "details": {}})
    normalized_message = str(exc).casefold()
    if "not found" in normalized_message or "required to approve" in normalized_message:
        return _confirmation_required_error()
    for message_fragment, (code, message, status_code) in _CONFIRMATION_ERROR_CONTRACTS.items():
        if message_fragment in normalized_message:
            return HTTPException(status_code=status_code, detail={"code": code, "message": message, "details": {}})
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={"code": "CONFIRMATION_REQUIRED", "message": "A valid confirmation is required.", "details": {}},
    )


class MicrosoftBackendConnectorRepository(MicrosoftConnectorRepository):
    """Backend repository adapter that preserves SQLModel UUID column types."""

    async def create_connection(self, **kwargs: Any) -> Any:
        kwargs["user_id"] = _coerce_uuid(kwargs["user_id"])
        return await super().create_connection(**kwargs)

    async def create_audit_log(self, **kwargs: Any) -> Any:
        kwargs["user_id"] = _coerce_uuid(kwargs["user_id"])
        return await super().create_audit_log(**kwargs)


def _configure_repository(session: Any) -> None:
    configure_repository_factory(
        lambda: MicrosoftBackendConnectorRepository(session, models=MICROSOFT_REPOSITORY_MODELS)
    )


def _coerce_uuid(value: Any) -> UUID:
    if isinstance(value, UUID):
        return value
    return UUID(str(value))


def _ensure_connector_enabled() -> None:
    try:
        settings = MicrosoftConnectorSettings()
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Microsoft connector is misconfigured.",
        ) from exc
    if not settings.connector_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Microsoft connector is disabled.",
        )


def _http_error_from_microsoft_error(exc: MicrosoftConnectorError) -> HTTPException:
    status_code = _status_code_from_microsoft_error(exc)
    return HTTPException(status_code=status_code, detail=_sanitize_error_detail(exc.to_dict()))


def _status_code_from_microsoft_error(exc: MicrosoftConnectorError) -> int:
    if exc.code == MicrosoftErrorCode.CONNECTION_NOT_FOUND.value:
        return status.HTTP_404_NOT_FOUND
    if exc.code == MicrosoftErrorCode.OPERATION_NOT_ALLOWED.value:
        return status.HTTP_404_NOT_FOUND
    if exc.code in {
        MicrosoftErrorCode.INVALID_INPUT.value,
        MicrosoftErrorCode.TENANT_NOT_ALLOWED.value,
        MicrosoftErrorCode.MISSING_PERMISSION.value,
    }:
        return status.HTTP_400_BAD_REQUEST
    if exc.code == MicrosoftErrorCode.TOKEN_REFRESH_FAILED.value:
        return status.HTTP_400_BAD_REQUEST
    if exc.code == MicrosoftErrorCode.RATE_LIMITED.value:
        return status.HTTP_503_SERVICE_UNAVAILABLE
    return status.HTTP_400_BAD_REQUEST


def _sanitize_response(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _sanitize_response(item) for key, item in value.items() if not _is_sensitive_key(key)}
    if isinstance(value, list):
        return [_sanitize_response(item) for item in value]
    return value


def _sanitize_error_detail(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _sanitize_error_detail(item) for key, item in value.items() if not _is_sensitive_key(key)}
    if isinstance(value, list):
        return [_sanitize_error_detail(item) for item in value]
    return value


def _is_sensitive_key(key: str) -> bool:
    normalized_key = key.lower()
    return normalized_key in _SENSITIVE_RESPONSE_KEYS or ("token" in normalized_key and "expires" not in normalized_key)
