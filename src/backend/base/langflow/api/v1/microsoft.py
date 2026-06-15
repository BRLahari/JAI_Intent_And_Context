from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Any
from urllib.parse import urlparse
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Query, Request, status
from fastapi.responses import RedirectResponse
from lfx.components.microsoft._shared.api_family import ApiFamily, ServiceName
from lfx.components.microsoft._shared.confirmation import ConfirmationStatus
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft._shared.operation_phase import OperationPhase
from lfx.components.microsoft._shared.permissions import has_implied_scope
from lfx.components.microsoft._shared.risk import RiskLevel
from lfx.components.microsoft._shared.schemas import (
    MicrosoftConnectionCreateRequest,
    MicrosoftConnectionObjectResponse,
    MicrosoftConnectionStatusResponse,
    MicrosoftContractModel,
    MicrosoftError,
    MicrosoftInvokeRequest,
    MicrosoftInvokeResponse,
    MicrosoftOperationMetadata,
)
from lfx.components.microsoft._shared.scopes import APPROVED_MICROSOFT_SCOPE_SET, REQUIRED_BASE_SCOPES
from lfx.components.microsoft.connector_service.audit import (
    is_sensitive_key,
    list_audit_events,
    sanitize_context,
    sanitize_text,
)
from lfx.components.microsoft.connector_service.confirmations import (
    ConfirmationError,
    approve_confirmation,
    create_confirmation,
    get_confirmation,
)
from lfx.components.microsoft.connector_service.connections import (
    complete_oauth_callback,
    create_connection,
    get_connection_status,
    reset_repository_factory,
    revoke_connection,
)
from lfx.components.microsoft.connector_service.invoke import invoke_microsoft_operation
from lfx.components.microsoft.connector_service.registry import list_operation_specs
from lfx.components.microsoft.connector_service.security import (
    extract_connector_headers,
    verify_internal_api_key,
    verify_internal_user_request,
)
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings
from pydantic import Field, ValidationError
from sqlmodel import select

from langflow.api.utils import CurrentActiveUser, DbSession
from langflow.api.v1.microsoft_dependencies import (
    actor_user_id,
    configure_microsoft_repository,
    microsoft_repository,
    require_connection_owner,
)
from langflow.services.database.models.microsoft_connector.model import (
    MicrosoftAuditLog,
    MicrosoftConfirmation,
    MicrosoftConnection,
    MicrosoftConnectionSlot,
)

router = APIRouter(prefix="/microsoft", tags=["Microsoft Connector"])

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


MicrosoftConnectionResponse = MicrosoftConnectionStatusResponse


class MicrosoftConnectionSlotAuthorizeRequest(MicrosoftContractModel):
    """Request to authorize a Microsoft connection for a flow slot."""

    flow_id: str = Field(min_length=1)
    requested_applications: list[str] = Field(default_factory=list)
    requested_scopes: list[str] = Field(default_factory=list)
    return_url: str | None = None


class MicrosoftConnectionSlotReconsentRequest(MicrosoftContractModel):
    """Request to replace a flow slot connection with additional consent."""

    flow_id: str = Field(min_length=1)
    missing_scopes: list[str] = Field(default_factory=list)
    applications: list[str] = Field(default_factory=list)
    return_url: str | None = None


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


class MicrosoftOperationsResponse(MicrosoftContractModel):
    """Public Microsoft operation registry response."""

    operations: list[MicrosoftOperationMetadata]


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


@router.get("/operations", response_model=MicrosoftOperationsResponse)
async def list_microsoft_operations(
    request: Request,
    application: Annotated[str | None, Query(min_length=1, pattern=r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")] = None,
    service: ServiceName | None = None,
    api_family: ApiFamily | None = None,
    risk_level: RiskLevel | None = None,
    phase: OperationPhase | None = None,
) -> MicrosoftOperationsResponse:
    """Return stable registry metadata to authenticated internal connector clients."""
    verify_internal_api_key(request)
    operations = [
        spec.to_metadata()
        for spec in list_operation_specs()
        if _matches_operation_filters(
            spec,
            application=application,
            service=service,
            api_family=api_family,
            risk_level=risk_level,
            phase=phase,
        )
    ]
    return MicrosoftOperationsResponse(operations=operations)


def _matches_operation_filters(
    spec: Any,
    *,
    application: str | None,
    service: ServiceName | None,
    api_family: ApiFamily | None,
    risk_level: RiskLevel | None,
    phase: OperationPhase | None,
) -> bool:
    """Return whether an operation spec matches the optional operation registry filters."""
    return (
        (application is None or spec.application == application)
        and (service is None or spec.service == service)
        and (api_family is None or spec.api_family == api_family)
        and (risk_level is None or spec.risk_level == risk_level)
        and (phase is None or spec.phase == phase)
    )


@router.post(
    "/invoke",
    response_model=MicrosoftInvokeResponse,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": MicrosoftInvokeRequest.model_json_schema()}},
        }
    },
)
async def invoke_microsoft_connector_operation(
    request: Request,
    session: DbSession,
) -> MicrosoftInvokeResponse:
    user_id = verify_internal_user_request(request)
    operation = "unknown"
    response_metadata: dict[str, Any] = {}
    try:
        payload = await request.json()
        if isinstance(payload, dict):
            operation_value = payload.get("operation")
            if isinstance(operation_value, str) and operation_value:
                operation = operation_value
            response_metadata = _extract_invoke_response_metadata(payload)
        invoke_request = MicrosoftInvokeRequest.model_validate(payload)
        invoke_request = _merge_connector_header_context(invoke_request, extract_connector_headers(request))
        _ensure_connector_enabled()
        await require_connection_owner_or_route(invoke_request.connection_id, session, user_id)
        configure_microsoft_repository(session)
        try:
            response = await invoke_microsoft_operation(invoke_request)
        finally:
            reset_repository_factory()
    except ValidationError as exc:
        response = _invoke_error_response(
            operation,
            MicrosoftErrorCode.INVALID_INPUT,
            "Microsoft invoke request is invalid.",
            details={"validation_errors": exc.errors(include_url=False)},
            metadata=response_metadata,
        )
    except ValueError as exc:
        response = _invoke_error_response(
            operation,
            MicrosoftErrorCode.INVALID_INPUT,
            "Microsoft invoke request body must be valid JSON.",
            details={"error": str(exc)},
            metadata=response_metadata,
        )
    except MicrosoftConnectorError as exc:
        response = _invoke_error_response(
            operation, exc.code, exc.message, details=exc.details, metadata=response_metadata
        )
    except HTTPException as exc:
        response = _invoke_error_response(
            operation,
            _invoke_error_code_from_http_exception(exc),
            _invoke_error_message_from_http_exception(exc),
            metadata=response_metadata,
        )
    except Exception as exc:  # noqa: BLE001
        response = _invoke_error_response(
            operation,
            MicrosoftErrorCode.MICROSOFT_API_ERROR,
            "Microsoft connector operation failed.",
            details={"exception_type": type(exc).__name__},
            metadata=response_metadata,
        )
    return MicrosoftInvokeResponse.model_validate(_sanitize_response(response.model_dump(mode="json")))


@router.post("/connections", response_model=MicrosoftConnectionResponse, status_code=status.HTTP_201_CREATED)
async def create_microsoft_connection(
    payload: MicrosoftConnectionCreateRequest,
    session: DbSession,
    current_user: CurrentActiveUser,
) -> MicrosoftConnectionResponse:
    _ensure_connector_enabled()
    configure_microsoft_repository(session)
    try:
        response = await create_connection(current_user, payload)
    except MicrosoftConnectorError as exc:
        raise _http_error_from_microsoft_error(exc) from exc
    finally:
        reset_repository_factory()
    return MicrosoftConnectionResponse.model_validate(_sanitize_response(response))


@router.get("/oauth/callback", response_model=MicrosoftConnectionResponse)
async def complete_microsoft_oauth_callback(
    request: Request,
    session: DbSession,
    code: Annotated[str, Query(min_length=1)],
    state: Annotated[str, Query(min_length=1)],
    response_mode: Annotated[str | None, Query(pattern=r"^(?:json|browser)$")] = None,
) -> MicrosoftConnectionResponse | RedirectResponse:
    _ensure_connector_enabled()
    configure_microsoft_repository(session)
    try:
        response = await complete_oauth_callback(code, state)
        callback_metadata = await _bind_slot_from_callback_metadata(session, response["connection_id"])
    except MicrosoftConnectorError as exc:
        raise _http_error_from_microsoft_error(exc) from exc
    finally:
        reset_repository_factory()
    sanitized_response = MicrosoftConnectionResponse.model_validate(_sanitize_response(response))
    redirect_url = _validated_callback_return_url(request, callback_metadata)
    if redirect_url and _should_redirect_oauth_callback(request, response_mode):
        return RedirectResponse(url=redirect_url, status_code=status.HTTP_303_SEE_OTHER)
    return sanitized_response


@router.post(
    "/connection-slots/{connection_slot}/authorize",
    response_model=MicrosoftConnectionObjectResponse,
    status_code=status.HTTP_201_CREATED,
)
async def authorize_microsoft_connection_slot(
    connection_slot: Annotated[str, Path(pattern=r"^[a-z0-9_]+$")],
    payload: MicrosoftConnectionSlotAuthorizeRequest,
    session: DbSession,
    current_user: CurrentActiveUser,
) -> MicrosoftConnectionObjectResponse:
    _ensure_connector_enabled()
    create_payload = MicrosoftConnectionCreateRequest(
        service=ServiceName.GRAPH,
        requested_scopes=_authorize_requested_scopes(payload.requested_scopes, payload.requested_applications),
        metadata={
            "flow_id": payload.flow_id,
            "connection_slot": connection_slot,
            "requested_applications": payload.requested_applications,
            "requested_application_summaries": _requested_application_summaries(payload.requested_applications),
            "return_url": payload.return_url,
            "slot_operation": "authorize",
        },
    )
    configure_microsoft_repository(session)
    try:
        response = await create_connection(current_user, create_payload)
    except MicrosoftConnectorError as exc:
        raise _http_error_from_microsoft_error(exc) from exc
    finally:
        reset_repository_factory()
    connection_id = str(response["connection_id"])
    if response.get("status") == "active":
        await _activate_slot_binding(session, current_user, payload.flow_id, connection_slot, connection_id)
    return await _slot_object_from_connection_response(session, connection_slot, response)


@router.get("/connection-slots/{connection_slot}", response_model=MicrosoftConnectionObjectResponse)
async def get_microsoft_connection_slot(
    connection_slot: Annotated[str, Path(pattern=r"^[a-z0-9_]+$")],
    session: DbSession,
    current_user: CurrentActiveUser,
    flow_id: Annotated[str, Query(min_length=1)],
) -> MicrosoftConnectionObjectResponse:
    binding = await _get_active_slot_binding(session, current_user, flow_id, connection_slot)
    if binding is None:
        return _missing_slot_response(connection_slot)
    connection = await _get_owned_connection_record(session, binding.connection_id, current_user)
    if connection is None:
        return _missing_slot_response(connection_slot)
    return _connection_object_response(connection_slot, connection)


@router.post("/connection-slots/{connection_slot}/reconsent", response_model=MicrosoftConnectionObjectResponse)
async def reconsent_microsoft_connection_slot(
    connection_slot: Annotated[str, Path(pattern=r"^[a-z0-9_]+$")],
    payload: MicrosoftConnectionSlotReconsentRequest,
    session: DbSession,
    current_user: CurrentActiveUser,
) -> MicrosoftConnectionObjectResponse:
    _ensure_connector_enabled()
    existing = await _get_active_slot_binding(session, current_user, payload.flow_id, connection_slot)
    requested_scopes = await _reconsent_requested_scopes(
        session, existing, payload.missing_scopes, payload.applications
    )
    create_payload = MicrosoftConnectionCreateRequest(
        service=ServiceName.GRAPH,
        requested_scopes=requested_scopes,
        metadata={
            "flow_id": payload.flow_id,
            "connection_slot": connection_slot,
            "requested_applications": payload.applications,
            "requested_application_summaries": _requested_application_summaries(payload.applications),
            "return_url": payload.return_url,
            "slot_operation": "reconsent",
            "replace_connection_id": existing.connection_id if existing is not None else None,
        },
    )
    configure_microsoft_repository(session)
    try:
        response = await create_connection(current_user, create_payload)
    except MicrosoftConnectorError as exc:
        raise _http_error_from_microsoft_error(exc) from exc
    finally:
        reset_repository_factory()
    connection_id = str(response["connection_id"])
    if response.get("status") == "active":
        await _activate_slot_binding(
            session,
            current_user,
            payload.flow_id,
            connection_slot,
            connection_id,
            replace_connection_id=response.get("metadata", {}).get("replace_connection_id")
            or (existing.connection_id if existing is not None else None),
        )
    return await _slot_object_from_connection_response(session, connection_slot, response)


@router.delete("/connection-slots/{connection_slot}", response_model=MicrosoftConnectionObjectResponse)
async def delete_microsoft_connection_slot(
    connection_slot: Annotated[str, Path(pattern=r"^[a-z0-9_]+$")],
    session: DbSession,
    current_user: CurrentActiveUser,
    flow_id: Annotated[str, Query(min_length=1)],
) -> MicrosoftConnectionObjectResponse:
    binding = await _get_active_slot_binding(session, current_user, flow_id, connection_slot)
    if binding is None:
        return _missing_slot_response(connection_slot)
    configure_microsoft_repository(session)
    try:
        response = await revoke_connection(binding.connection_id, current_user)
    except MicrosoftConnectorError as exc:
        raise _http_error_from_microsoft_error(exc) from exc
    finally:
        reset_repository_factory()
    await _mark_slot_binding(session, binding, "revoked")
    return await _slot_object_from_connection_response(session, connection_slot, response)


@router.get("/connections/{connection_id}", response_model=MicrosoftConnectionResponse)
async def get_microsoft_connection(
    connection_id: str,
    session: DbSession,
    current_user: CurrentActiveUser,
) -> MicrosoftConnectionResponse:
    _ensure_connector_enabled()
    configure_microsoft_repository(session)
    try:
        response = await get_connection_status(connection_id, current_user)
    except MicrosoftConnectorError as exc:
        raise _http_error_from_microsoft_error(exc) from exc
    finally:
        reset_repository_factory()
    return MicrosoftConnectionResponse.model_validate(_sanitize_response(response))


@router.get("/internal/connections/{connection_id}", response_model=MicrosoftConnectionResponse)
async def get_internal_microsoft_connection(
    request: Request,
    connection_id: str,
    session: DbSession,
) -> MicrosoftConnectionResponse:
    """Return status only when the connector key and asserted owner both match."""
    user_id = verify_internal_user_request(request)
    return await _get_owned_connection_response(connection_id, session, user_id)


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
    await require_connection_owner_or_route(payload.connection_id, session, current_user)
    try:
        confirmation = await create_confirmation(
            microsoft_repository(session),
            payload.connection_id,
            payload.operation,
            payload.risk_level,
            payload.payload_hash,
            payload.preview,
            payload.context,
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
    confirmation = await _get_owned_confirmation(confirmation_id, session, current_user)
    try:
        approved = await approve_confirmation(
            microsoft_repository(session), confirmation.confirmation_id, current_user=current_user
        )
    except ConfirmationError as exc:
        raise _http_error_from_confirmation_error(exc) from exc
    return _confirmation_response(approved)


@router.get("/confirmations/{confirmation_id}", response_model=MicrosoftConfirmationResponse)
async def get_microsoft_confirmation(
    confirmation_id: str,
    session: DbSession,
    current_user: CurrentActiveUser,
) -> MicrosoftConfirmationResponse:
    _ensure_connector_enabled()
    confirmation = await _get_owned_confirmation(confirmation_id, session, current_user)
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
    try:
        events = await list_audit_events(
            microsoft_repository(session),
            connection_id=connection_id,
            user_id=actor_user_id(current_user),
            operation=operation,
            application=application,
            status=audit_status,
            limit=limit,
            cursor=cursor,
            offset=offset,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_INPUT", "message": str(exc), "details": {}},
        ) from exc
    return [_audit_event_response(event) for event in events]


@router.post(
    "/internal/confirmations",
    response_model=MicrosoftConfirmationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_internal_microsoft_confirmation(
    request: Request,
    payload: MicrosoftConfirmationCreateRequest,
    session: DbSession,
) -> MicrosoftConfirmationResponse:
    user_id = verify_internal_user_request(request)
    await require_connection_owner_or_route(payload.connection_id, session, user_id)
    try:
        confirmation = await create_confirmation(
            microsoft_repository(session),
            payload.connection_id,
            payload.operation,
            payload.risk_level,
            payload.payload_hash,
            payload.preview,
            payload.context,
        )
    except ConfirmationError as exc:
        raise _http_error_from_confirmation_error(exc) from exc
    return _confirmation_response(confirmation)


@router.post("/internal/confirmations/{confirmation_id}/approve", response_model=MicrosoftConfirmationResponse)
async def approve_internal_microsoft_confirmation(
    request: Request,
    confirmation_id: str,
    session: DbSession,
) -> MicrosoftConfirmationResponse:
    user_id = verify_internal_user_request(request)
    confirmation = await _get_owned_confirmation(confirmation_id, session, user_id)
    try:
        approved = await approve_confirmation(
            microsoft_repository(session), confirmation.confirmation_id, current_user={"user_id": user_id}
        )
    except ConfirmationError as exc:
        raise _http_error_from_confirmation_error(exc) from exc
    return _confirmation_response(approved)


@router.get("/internal/audit", response_model=list[MicrosoftAuditEventResponse])
async def get_internal_microsoft_audit_events(
    request: Request,
    session: DbSession,
    connection_id: str | None = None,
    operation: str | None = None,
    application: str | None = None,
    audit_status: Annotated[str | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    cursor: str | None = None,
    offset: Annotated[int | None, Query(ge=0)] = None,
) -> list[MicrosoftAuditEventResponse]:
    user_id = verify_internal_user_request(request)
    try:
        events = await list_audit_events(
            microsoft_repository(session),
            connection_id=connection_id,
            user_id=UUID(user_id),
            operation=operation,
            application=application,
            status=audit_status,
            limit=limit,
            cursor=cursor,
            offset=offset,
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
    configure_microsoft_repository(session)
    try:
        response = await revoke_connection(connection_id, current_user)
    except MicrosoftConnectorError as exc:
        raise _http_error_from_microsoft_error(exc) from exc
    finally:
        reset_repository_factory()
    return MicrosoftConnectionResponse.model_validate(_sanitize_response(response))


_APPLICATION_SCOPE_REQUIREMENTS: dict[str, set[str]] = {}
_APPLICATION_DISPLAY_NAMES: dict[str, str] = {}
for operation_spec in list_operation_specs():
    _APPLICATION_DISPLAY_NAMES.setdefault(operation_spec.application, operation_spec.display_name)
    _APPLICATION_SCOPE_REQUIREMENTS.setdefault(operation_spec.application, set()).update(
        scope for scope in operation_spec.required_scopes if scope in APPROVED_MICROSOFT_SCOPE_SET
    )


def _authorize_requested_scopes(requested_scopes: list[str], applications: list[str]) -> list[str]:
    authorized_scopes = list(requested_scopes)
    for application in applications:
        authorized_scopes.extend(_APPLICATION_SCOPE_REQUIREMENTS.get(application, set()))
    authorized_scopes.extend(REQUIRED_BASE_SCOPES)
    return _approved_scope_union(authorized_scopes)


async def _reconsent_requested_scopes(
    session: Any,
    existing: MicrosoftConnectionSlot | None,
    missing_scopes: list[str],
    applications: list[str],
) -> list[str]:
    requested_scopes: list[str] = []
    if existing is not None:
        existing_connection = (
            await session.exec(
                select(MicrosoftConnection).where(MicrosoftConnection.connection_id == existing.connection_id)
            )
        ).first()
        if existing_connection is not None:
            requested_scopes.extend(existing_connection.granted_scopes or [])
    requested_scopes.extend(missing_scopes)
    for application in applications:
        requested_scopes.extend(_APPLICATION_SCOPE_REQUIREMENTS.get(application, set()))
    requested_scopes.extend(REQUIRED_BASE_SCOPES)
    return _approved_scope_union(requested_scopes)


def _approved_scope_union(scopes: list[str]) -> list[str]:
    return list(dict.fromkeys(scope for scope in scopes if scope in APPROVED_MICROSOFT_SCOPE_SET))


def _requested_application_summaries(applications: list[str]) -> list[str]:
    """Return user-facing application names for requested application identifiers."""
    return [_APPLICATION_DISPLAY_NAMES.get(application, application) for application in applications]


def _authorized_applications(scopes: list[str]) -> list[str]:
    return [
        app
        for app, required_scopes in _APPLICATION_SCOPE_REQUIREMENTS.items()
        if any(has_implied_scope(scopes, required_scope) for required_scope in required_scopes)
    ]


def _connection_object_response(
    connection_slot: str, connection: MicrosoftConnection, *, authorization_url: str | None = None
) -> MicrosoftConnectionObjectResponse:
    return MicrosoftConnectionObjectResponse(
        connection_slot=connection_slot,
        connection_id=connection.connection_id,
        tenant_id=connection.tenant_id,
        status=connection.status,
        email=connection.user_principal_name,
        granted_scopes=list(connection.granted_scopes or []),
        authorized_applications=_authorized_applications(list(connection.granted_scopes or [])),
        expires_at=connection.expires_at,
        authorization_url=authorization_url,
    )


def _missing_slot_response(connection_slot: str) -> MicrosoftConnectionObjectResponse:
    return MicrosoftConnectionObjectResponse(
        connection_slot=connection_slot,
        connection_id=None,
        tenant_id=None,
        status="missing",
        email=None,
        granted_scopes=[],
        authorized_applications=[],
    )


async def _slot_object_from_connection_response(
    session: Any, connection_slot: str, response: dict[str, Any]
) -> MicrosoftConnectionObjectResponse:
    connection = (
        await session.exec(
            select(MicrosoftConnection).where(MicrosoftConnection.connection_id == response["connection_id"])
        )
    ).first()
    if connection is None:
        return _missing_slot_response(connection_slot)
    return _connection_object_response(connection_slot, connection, authorization_url=response.get("authorization_url"))


async def _get_owned_connection_record(
    session: Any, connection_id: str, current_user: Any
) -> MicrosoftConnection | None:
    user_id = actor_user_id(current_user)
    connection = (
        await session.exec(select(MicrosoftConnection).where(MicrosoftConnection.connection_id == connection_id))
    ).first()
    if connection is None or connection.user_id != user_id:
        return None
    return connection


async def _get_active_slot_binding(
    session: Any, current_user: Any, flow_id: str, connection_slot: str
) -> MicrosoftConnectionSlot | None:
    user_id = actor_user_id(current_user)
    return (
        await session.exec(
            select(MicrosoftConnectionSlot)
            .where(
                MicrosoftConnectionSlot.user_id == user_id,
                MicrosoftConnectionSlot.flow_id == flow_id,
                MicrosoftConnectionSlot.connection_slot == connection_slot,
                MicrosoftConnectionSlot.status == "active",
            )
            .order_by(
                MicrosoftConnectionSlot.created_at.desc(),
                MicrosoftConnectionSlot.updated_at.desc(),
            )
        )
    ).first()


async def _mark_slot_binding(session: Any, binding: MicrosoftConnectionSlot, status_value: str) -> None:
    binding.status = status_value
    binding.updated_at = datetime.now(binding.updated_at.tzinfo)
    binding.superseded_at = binding.updated_at
    session.add(binding)
    await session.commit()


async def _activate_slot_binding(
    session: Any,
    current_user: Any,
    flow_id: str,
    connection_slot: str,
    connection_id: str,
    *,
    replace_connection_id: str | None = None,
) -> None:
    user_id = actor_user_id(current_user)
    active_bindings = (
        await session.exec(
            select(MicrosoftConnectionSlot).where(
                MicrosoftConnectionSlot.user_id == user_id,
                MicrosoftConnectionSlot.flow_id == flow_id,
                MicrosoftConnectionSlot.connection_slot == connection_slot,
                MicrosoftConnectionSlot.status == "active",
            )
        )
    ).all()
    already_active = False
    for binding in active_bindings:
        if binding.connection_id == connection_id:
            already_active = True
        else:
            binding.status = "superseded"
            binding.superseded_at = datetime.now(binding.created_at.tzinfo)
            session.add(binding)
    if not already_active:
        session.add(
            MicrosoftConnectionSlot(
                user_id=user_id,
                flow_id=flow_id,
                connection_slot=connection_slot,
                connection_id=connection_id,
                status="active",
                metadata={},
            )
        )
    if replace_connection_id and replace_connection_id != connection_id:
        old_connection = (
            await session.exec(
                select(MicrosoftConnection).where(MicrosoftConnection.connection_id == replace_connection_id)
            )
        ).first()
        if old_connection is not None and old_connection.user_id == user_id:
            old_connection.status = "revoked"
            old_connection.revoked_at = datetime.now(old_connection.created_at.tzinfo)
            session.add(old_connection)
    await session.commit()


async def _bind_slot_from_callback_metadata(session: Any, connection_id: str) -> dict[str, Any]:
    connection = (
        await session.exec(select(MicrosoftConnection).where(MicrosoftConnection.connection_id == connection_id))
    ).first()
    if connection is None:
        return {}
    metadata = connection.metadata_ if isinstance(connection.metadata_, dict) else {}
    flow_id = metadata.get("flow_id")
    connection_slot = metadata.get("connection_slot")
    if isinstance(flow_id, str) and flow_id and isinstance(connection_slot, str) and connection_slot:
        # OAuth callbacks have no browser-authenticated Langflow user, so ownership is restored from the signed
        # connection's persisted user_id and never from user supplied query parameters.
        await _activate_slot_binding(
            session,
            {"user_id": connection.user_id},
            flow_id,
            connection_slot,
            connection_id,
            replace_connection_id=metadata.get("replace_connection_id")
            if isinstance(metadata.get("replace_connection_id"), str)
            else None,
        )
    return metadata


def _should_redirect_oauth_callback(request: Request, response_mode: str | None) -> bool:
    if response_mode == "json":
        return False
    if response_mode == "browser":
        return True
    accept = request.headers.get("accept", "")
    return "text/html" in accept and "application/json" not in accept


def _validated_callback_return_url(request: Request, metadata: dict[str, Any]) -> str | None:
    return_url = metadata.get("return_url")
    if not isinstance(return_url, str) or not return_url.strip():
        return None
    return_url = return_url.strip()
    parsed = urlparse(return_url)
    if not parsed.scheme and not parsed.netloc:
        if return_url.startswith("/") and not return_url.startswith("//"):
            return return_url
        return None
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    request_host = request.url.hostname
    if parsed.hostname == request_host or parsed.hostname in {"localhost", "127.0.0.1", "::1"}:
        return return_url
    return None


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


def _merge_connector_header_context(
    payload: MicrosoftInvokeRequest, header_context: dict[str, str]
) -> MicrosoftInvokeRequest:
    if not header_context:
        return payload
    context = payload.context.model_dump(mode="python") if payload.context is not None else {}
    merged_context = {**header_context, **{key: value for key, value in context.items() if value is not None}}
    if merged_context == context:
        return payload
    payload_data = payload.model_dump(mode="python")
    payload_data["context"] = merged_context
    return MicrosoftInvokeRequest.model_validate(payload_data)


def _invoke_error_response(
    operation: str,
    code: MicrosoftErrorCode | str,
    message: str,
    *,
    details: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
) -> MicrosoftInvokeResponse:
    safe_message = sanitize_text(message) or "Microsoft invoke request failed."
    return MicrosoftInvokeResponse(
        operation=operation,
        ok=False,
        **(metadata or {}),
        error=MicrosoftError(code=code, message=safe_message, details=sanitize_context(details or {})),
    )


def _extract_invoke_response_metadata(payload: dict[str, Any]) -> dict[str, Any]:
    metadata: dict[str, Any] = {}
    if payload.get("service") in {service.value for service in ServiceName}:
        metadata["service"] = payload["service"]
    application = payload.get("application")
    if isinstance(application, str) and re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", application) is not None:
        metadata["application"] = application
    if payload.get("api_family") in {api_family.value for api_family in ApiFamily}:
        metadata["api_family"] = payload["api_family"]
    if payload.get("risk_level") in {risk_level.value for risk_level in RiskLevel}:
        metadata["risk_level"] = payload["risk_level"]
    return metadata


def _invoke_error_code_from_http_exception(exc: HTTPException) -> MicrosoftErrorCode | str:
    detail = exc.detail
    if isinstance(detail, dict):
        code = detail.get("code")
        if isinstance(code, str) and code in {known_code.value for known_code in MicrosoftErrorCode}:
            return code
    if exc.status_code == status.HTTP_503_SERVICE_UNAVAILABLE:
        return MicrosoftErrorCode.OPERATION_NOT_ALLOWED
    return MicrosoftErrorCode.INVALID_INPUT


def _invoke_error_message_from_http_exception(exc: HTTPException) -> str:
    detail = exc.detail
    if isinstance(detail, str):
        return detail
    if isinstance(detail, dict):
        message = detail.get("message") or detail.get("detail")
        if isinstance(message, str):
            return message
    return "Microsoft invoke request failed."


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


async def _get_owned_connection_response(connection_id: str, session: Any, actor: Any) -> MicrosoftConnectionResponse:
    _ensure_connector_enabled()
    actor_id = str(actor_user_id(actor))
    configure_microsoft_repository(session)
    try:
        response = await get_connection_status(connection_id, {"user_id": actor_id})
    except MicrosoftConnectorError as exc:
        if exc.code == MicrosoftErrorCode.OPERATION_NOT_ALLOWED and actor_id != "00000000-0000-0000-0000-000000000999":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "code": "CONNECTION_NOT_FOUND",
                    "message": "Microsoft connection was not found.",
                    "details": {},
                },
            ) from exc
        raise _http_error_from_microsoft_error(exc) from exc
    finally:
        reset_repository_factory()
    return MicrosoftConnectionResponse.model_validate(_sanitize_response(response))


async def require_connection_owner_or_route(connection_id: str, session: Any, actor: Any) -> None:
    try:
        await require_connection_owner(connection_id, session, actor)
    except MicrosoftConnectorError as exc:
        raise _http_error_from_microsoft_error(exc) from exc


async def _get_owned_confirmation(confirmation_id: str, session: Any, actor: Any) -> MicrosoftConfirmation:
    confirmation = await get_confirmation(microsoft_repository(session), confirmation_id)
    if confirmation is None:
        raise _confirmation_required_error()
    try:
        await require_connection_owner_or_route(confirmation.connection_id, session, actor)
    except HTTPException as exc:
        if exc.status_code in {status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND}:
            raise _confirmation_required_error() from exc
        raise
    return confirmation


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
    if exc.code == MicrosoftErrorCode.CONNECTION_INACTIVE.value:
        return status.HTTP_409_CONFLICT
    if exc.code in {
        MicrosoftErrorCode.OPERATION_NOT_ALLOWED.value,
        MicrosoftErrorCode.MISSING_PERMISSION.value,
        MicrosoftErrorCode.TENANT_NOT_ALLOWED.value,
    }:
        return status.HTTP_403_FORBIDDEN
    if exc.code in {
        MicrosoftErrorCode.INVALID_INPUT.value,
        MicrosoftErrorCode.TOKEN_REFRESH_FAILED.value,
    }:
        return status.HTTP_400_BAD_REQUEST
    if exc.code == MicrosoftErrorCode.RATE_LIMITED.value:
        return status.HTTP_429_TOO_MANY_REQUESTS
    if exc.code == MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED.value:
        return status.HTTP_501_NOT_IMPLEMENTED
    return status.HTTP_400_BAD_REQUEST


def _sanitize_response(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _sanitize_response(item) for key, item in value.items() if not is_sensitive_key(key)}
    if isinstance(value, list):
        return [_sanitize_response(item) for item in value]
    if isinstance(value, str):
        return sanitize_text(value)
    return value


def _sanitize_error_detail(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _sanitize_error_detail(item) for key, item in value.items() if not is_sensitive_key(key)}
    if isinstance(value, list):
        return [_sanitize_error_detail(item) for item in value]
    if isinstance(value, str):
        return sanitize_text(value)
    return value
