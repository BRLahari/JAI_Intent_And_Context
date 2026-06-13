"""Deterministic in-memory mock for the Microsoft connector client."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError

from lfx.components.microsoft._shared.confirmation import ConfirmationStatus
from lfx.components.microsoft._shared.errors import (
    CONFIRMATION_EXPIRED,
    CONFIRMATION_REQUIRED,
    INVALID_INPUT,
    OPERATION_NOT_ALLOWED,
    PAYLOAD_HASH_MISMATCH,
    MicrosoftConnectorError,
)
from lfx.components.microsoft._shared.schemas import (
    ConnectionStatus,
    MicrosoftConfirmationInfo,
    MicrosoftConfirmationInput,
    MicrosoftError,
    MicrosoftInvokeContext,
    MicrosoftInvokeRequest,
    MicrosoftInvokeResponse,
    MicrosoftOperationMetadata,
)
from lfx.components.microsoft.connector_client.exceptions import (
    ConnectorClientError,
    ConnectorConfirmationRequired,
    ConnectorOperationError,
)
from lfx.components.microsoft.connector_client.models import (
    MicrosoftAuditEventResponse,
    MicrosoftConfirmationCreateRequest,
    MicrosoftConfirmationResponse,
    MicrosoftConnectionResponse,
    MicrosoftInvokeArguments,
)
from lfx.components.microsoft.connector_service.adapters.mock import MockMicrosoftAdapter
from lfx.components.microsoft.connector_service.registry import list_operation_specs, resolve_operation_spec

if TYPE_CHECKING:
    from lfx.components.microsoft._shared.api_family import ApiFamily, ServiceName
    from lfx.components.microsoft._shared.risk import RiskLevel
    from lfx.components.microsoft.connector_service.registry.operation_spec import OperationSpec

_INVALID_PAYLOAD_MESSAGE = "Microsoft operation payload must be JSON serializable."
_INVALID_CONTRACT_MESSAGE = "Microsoft mock connector received an invalid contract."
_CONFIRMATION_NOT_FOUND_MESSAGE = "Microsoft confirmation was not found."
_MOCK_TENANT_ID = "mock-tenant"
_MOCK_USER_ID = "mock-user"
_MOCK_START = datetime(2025, 1, 1, tzinfo=UTC)
_CONFIRMATION_TTL = timedelta(minutes=15)


class MockMicrosoftConnectorClient:
    """Drop-in async mock client backed by the operation registry and mock adapter.

    The mock never performs network I/O. Operation metadata comes from
    :func:`list_operation_specs`, and successful operation results are delegated to
    :class:`MockMicrosoftAdapter` so tests and local flows exercise the same
    operation contracts as the connector service mock mode.
    """

    def __init__(
        self,
        connector_base_url: str,
        connector_api_key: str,
        connection_id: str,
        user_id: str,
        timeout_seconds: float = 30.0,
        default_context: MicrosoftInvokeContext | dict[str, Any] | None = None,
    ) -> None:
        self.connector_base_url = connector_base_url.rstrip("/")
        self._connector_api_key = connector_api_key
        self.connection_id = connection_id
        self.user_id = user_id
        self.timeout_seconds = timeout_seconds
        self.default_context = MicrosoftInvokeContext.model_validate(default_context or {})
        self._adapter = MockMicrosoftAdapter()
        self._audit_sequence = 0
        self._confirmation_sequence = 0
        self._confirmations: dict[str, MicrosoftConfirmationResponse] = {}
        self._audit_events: list[MicrosoftAuditEventResponse] = []
        self._operation_specs = {spec.operation: spec for spec in list_operation_specs()}

    async def get_connection_status(self) -> MicrosoftConnectionResponse:
        """Return a deterministic active connection status for the mock connection."""
        scopes = sorted({scope for spec in self._operation_specs.values() for scope in spec.required_scopes})
        return MicrosoftConnectionResponse(
            connection_id=self.connection_id,
            service="graph",
            status=ConnectionStatus.ACTIVE,
            tenant_id=_MOCK_TENANT_ID,
            granted_scopes=scopes,
            expires_at=_MOCK_START + timedelta(days=365),
            last_refreshed_at=_MOCK_START,
        )

    async def list_operations(self) -> list[MicrosoftOperationMetadata]:
        """List metadata for every registered Microsoft connector operation."""
        return [_operation_metadata(spec) for spec in list_operation_specs()]

    async def invoke(
        self,
        request: MicrosoftInvokeRequest | None = None,
        *,
        operation: str | None = None,
        connection_id: str | None = None,
        application: str | None = None,
        service: ServiceName | None = None,
        api_family: ApiFamily | None = None,
        risk_level: RiskLevel | None = None,
        required_scopes: list[str] | None = None,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        context: MicrosoftInvokeContext | dict[str, Any] | None = None,
        confirmation: MicrosoftConfirmationInput | dict[str, Any] | None = None,
        confirmation_id: str | None = None,
        payload_hash: str | None = None,
    ) -> MicrosoftInvokeResponse:
        """Invoke an operation and raise typed exceptions for ``ok=false`` envelopes."""
        response = await self.raw_invoke(
            request=request,
            operation=operation,
            connection_id=connection_id,
            application=application,
            service=service,
            api_family=api_family,
            risk_level=risk_level,
            required_scopes=required_scopes,
            params=params,
            body=body,
            context=context,
            confirmation=confirmation,
            confirmation_id=confirmation_id,
            payload_hash=payload_hash,
        )
        if not response.ok:
            self._raise_envelope_error(response)
        return response

    async def raw_invoke(
        self,
        request: MicrosoftInvokeRequest | None = None,
        *,
        operation: str | None = None,
        connection_id: str | None = None,
        application: str | None = None,
        service: ServiceName | None = None,
        api_family: ApiFamily | None = None,
        risk_level: RiskLevel | None = None,
        required_scopes: list[str] | None = None,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        context: MicrosoftInvokeContext | dict[str, Any] | None = None,
        confirmation: MicrosoftConfirmationInput | dict[str, Any] | None = None,
        confirmation_id: str | None = None,
        payload_hash: str | None = None,
    ) -> MicrosoftInvokeResponse:
        """Invoke a registered operation and return its standard envelope without business exceptions."""
        try:
            invoke_request = MicrosoftInvokeArguments(
                request=request,
                operation=operation,
                connection_id=connection_id
                if connection_id is not None
                else (None if request is not None else self.connection_id),
                application=application,
                service=service,
                api_family=api_family,
                risk_level=risk_level,
                required_scopes=required_scopes,
                params=params,
                body=body,
                context=self._merged_context(context) if request is None else context,
                confirmation=confirmation,
                confirmation_id=confirmation_id,
                payload_hash=payload_hash,
            ).to_invoke_request()
            spec = resolve_operation_spec(invoke_request)
            request_hash = _payload_hash(invoke_request.payload)
            if spec.requires_confirmation:
                confirmation_error = self._confirmation_error(invoke_request, spec, request_hash)
                if confirmation_error is not None:
                    return confirmation_error

            result = await self._adapter.execute(spec, invoke_request, "")
            audit = self._record_audit(spec, invoke_request, request_hash, status="success", response_status=200)
            return MicrosoftInvokeResponse(
                operation=invoke_request.operation,
                ok=True,
                service=spec.service,
                application=spec.application,
                api_family=spec.api_family,
                risk_level=spec.risk_level,
                audit_id=audit.audit_id,
                data=dict(result),
                metadata={"mock": True},
            )
        except MicrosoftConnectorError as exc:
            return _error_response(operation or (request.operation if request is not None else ""), exc)
        except (TypeError, ValueError, ValidationError) as exc:
            error = MicrosoftConnectorError(
                code=INVALID_INPUT,
                message=_INVALID_CONTRACT_MESSAGE,
                details={"exception_type": type(exc).__name__},
            )
            return _error_response(operation or (request.operation if request is not None else ""), error)

    def _raise_envelope_error(self, response: MicrosoftInvokeResponse) -> None:
        error = response.error
        error_code = str(error.code) if error is not None else "CONNECTOR_OPERATION_FAILED"
        message = error.message if error is not None else "Microsoft connector operation failed."
        details = error.details if error is not None else {}
        exception_type = (
            ConnectorConfirmationRequired
            if error_code == CONFIRMATION_REQUIRED or response.requires_confirmation
            else ConnectorOperationError
        )
        raise exception_type(
            message,
            error_code=error_code,
            details=details,
            confirmation=response.confirmation,
            audit_id=response.audit_id,
            secret_values=(self._connector_api_key,),
        )

    async def create_confirmation(
        self,
        operation: str,
        risk_level: RiskLevel,
        payload_hash: str,
        *,
        preview: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
        connection_id: str | None = None,
    ) -> MicrosoftConfirmationResponse:
        """Create a deterministic pending confirmation for an exact operation payload hash."""
        request = MicrosoftConfirmationCreateRequest(
            connection_id=connection_id or self.connection_id,
            operation=operation,
            risk_level=risk_level,
            payload_hash=payload_hash,
            preview=dict(preview or {}),
            context=dict(context or {}),
        )
        self._confirmation_sequence += 1
        now = _timestamp(self._confirmation_sequence)
        confirmation_id = _confirmation_id(request.connection_id, request.operation, request.payload_hash)
        confirmation = MicrosoftConfirmationResponse(
            confirmation_id=confirmation_id,
            connection_id=request.connection_id,
            operation=request.operation,
            risk_level=request.risk_level,
            payload_hash=request.payload_hash,
            preview=request.preview,
            context=request.context,
            status=ConfirmationStatus.PENDING,
            expires_at=now + _CONFIRMATION_TTL,
            created_at=now,
            updated_at=now,
        )
        self._confirmations[confirmation_id] = confirmation
        return confirmation

    async def approve_confirmation(self, confirmation_id: str) -> MicrosoftConfirmationResponse:
        """Approve a pending mock confirmation."""
        confirmation = self._confirmations.get(confirmation_id)
        if confirmation is None:
            raise ConnectorClientError(
                _CONFIRMATION_NOT_FOUND_MESSAGE,
                error_code=CONFIRMATION_REQUIRED,
                details={"confirmation_id": confirmation_id},
            )
        if confirmation.status != ConfirmationStatus.PENDING.value:
            return confirmation
        updated = _next_confirmation_state(
            confirmation,
            status=ConfirmationStatus.APPROVED,
            updated_at=_timestamp(self._confirmation_sequence + 1),
        )
        self._confirmation_sequence += 1
        self._confirmations[confirmation_id] = updated
        return updated

    async def list_audit(
        self,
        *,
        connection_id: str | None = None,
        operation: str | None = None,
        application: str | None = None,
        status: str | None = None,
        limit: int = 100,
        cursor: str | None = None,
        offset: int | None = None,
    ) -> list[MicrosoftAuditEventResponse]:
        """List deterministic in-memory audit events using the HTTP client filter shape."""
        events = list(self._audit_events)
        target_connection_id = connection_id or self.connection_id
        events = [event for event in events if event.connection_id == target_connection_id]
        if operation is not None:
            events = [event for event in events if event.operation == operation]
        if application is not None:
            events = [event for event in events if event.application == application]
        if status is not None:
            events = [event for event in events if event.status == status]
        ordered_events = list(events)
        start = offset or 0
        if cursor is not None:
            cursor_index = next((index for index, event in enumerate(ordered_events) if event.audit_id == cursor), None)
            if cursor_index is not None:
                start = cursor_index + 1
        return ordered_events[start : start + limit]

    def _merged_context(self, context: MicrosoftInvokeContext | dict[str, Any] | None) -> MicrosoftInvokeContext:
        base = self.default_context.model_dump(exclude_none=True)
        if context is not None:
            incoming = (
                context.model_dump(exclude_none=True) if isinstance(context, MicrosoftInvokeContext) else dict(context)
            )
            base.update(incoming)
        return MicrosoftInvokeContext.model_validate(base)

    def _confirmation_error(
        self, request: MicrosoftInvokeRequest, spec: OperationSpec, request_hash: str
    ) -> MicrosoftInvokeResponse | None:
        submitted = request.confirmation
        if submitted is None:
            confirmation_id = _confirmation_id(request.connection_id, request.operation, request_hash)
            confirmation = self._confirmations.get(confirmation_id)
            if confirmation is None:
                now = _timestamp(self._confirmation_sequence + 1)
                confirmation = MicrosoftConfirmationResponse(
                    confirmation_id=confirmation_id,
                    connection_id=request.connection_id,
                    operation=request.operation,
                    risk_level=spec.risk_level,
                    payload_hash=request_hash,
                    preview=dict(request.payload),
                    context=request.context.model_dump(mode="json") if request.context is not None else {},
                    status=ConfirmationStatus.PENDING,
                    expires_at=now + _CONFIRMATION_TTL,
                    created_at=now,
                    updated_at=now,
                )
                self._confirmation_sequence += 1
                self._confirmations[confirmation_id] = confirmation
            return _confirmation_required_response(request.operation, confirmation, spec=spec)

        confirmation = self._confirmations.get(submitted.confirmation_id)
        if confirmation is None:
            return _confirmation_required_response(
                request.operation, None, confirmation_id=submitted.confirmation_id, spec=spec
            )
        if confirmation.operation != request.operation or confirmation.connection_id != request.connection_id:
            error = MicrosoftConnectorError(
                code=OPERATION_NOT_ALLOWED,
                message="Microsoft confirmation is not valid for this operation and connection.",
                details={"confirmation_id": submitted.confirmation_id},
            )
            return _error_response(request.operation, error)
        if submitted.payload_hash != request_hash or confirmation.payload_hash != request_hash:
            error = MicrosoftConnectorError(
                code=PAYLOAD_HASH_MISMATCH,
                message="Microsoft confirmation payload hash does not match.",
                details={"confirmation_id": submitted.confirmation_id},
            )
            return _error_response(request.operation, error)
        if confirmation.status == ConfirmationStatus.CONSUMED.value:
            return _confirmation_required_response(request.operation, confirmation, spec=spec)
        if confirmation.status != ConfirmationStatus.APPROVED.value:
            return _confirmation_required_response(request.operation, confirmation, spec=spec)
        if confirmation.expires_at <= _timestamp(self._confirmation_sequence + 1):
            expired = _next_confirmation_state(
                confirmation,
                status=ConfirmationStatus.EXPIRED,
                updated_at=_timestamp(self._confirmation_sequence + 1),
            )
            self._confirmation_sequence += 1
            self._confirmations[confirmation.confirmation_id] = expired
            error = MicrosoftConnectorError(
                code=CONFIRMATION_EXPIRED,
                message="Microsoft confirmation has expired.",
                details={"confirmation_id": submitted.confirmation_id},
            )
            return _error_response(request.operation, error)
        consumed = _next_confirmation_state(
            confirmation,
            status=ConfirmationStatus.CONSUMED,
            consumed_at=_timestamp(self._confirmation_sequence + 1),
            updated_at=_timestamp(self._confirmation_sequence + 1),
        )
        self._confirmation_sequence += 1
        self._confirmations[confirmation.confirmation_id] = consumed
        return None

    def _record_audit(
        self,
        spec: OperationSpec,
        request: MicrosoftInvokeRequest,
        request_hash: str,
        *,
        status: str,
        response_status: int | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> MicrosoftAuditEventResponse:
        self._audit_sequence += 1
        audit_id = f"mock-audit-{self._audit_sequence:06d}"
        context = request.context.model_dump(mode="json") if request.context is not None else {}
        event = MicrosoftAuditEventResponse(
            audit_id=audit_id,
            connection_id=request.connection_id,
            user_id=self._audit_user_id(request),
            tenant_id=self._audit_tenant_id(request),
            application=spec.application,
            operation=spec.operation,
            service=spec.service,
            api_family=spec.api_family,
            risk_level=spec.risk_level,
            status=status,
            request_hash=request_hash,
            response_status=response_status,
            error_code=error_code,
            error_message=error_message,
            context=context,
            created_at=_timestamp(self._audit_sequence),
        )
        self._audit_events.append(event)
        return event

    def _audit_user_id(self, request: MicrosoftInvokeRequest) -> str:
        if request.context is not None and request.context.user_id:
            return request.context.user_id
        return self.user_id or _MOCK_USER_ID

    @staticmethod
    def _audit_tenant_id(request: MicrosoftInvokeRequest) -> str:
        if request.context is not None and request.context.tenant_id:
            return request.context.tenant_id
        return _MOCK_TENANT_ID


def _operation_metadata(spec: OperationSpec) -> MicrosoftOperationMetadata:
    return MicrosoftOperationMetadata(
        operation=spec.operation,
        application=spec.application,
        display_name=spec.display_name,
        service=spec.service,
        api_family=spec.api_family,
        risk_level=spec.risk_level,
        phase=spec.phase,
        required_scopes=list(spec.required_scopes),
        description=spec.description,
        supports_mock=spec.supports_mock,
        requires_confirmation=spec.requires_confirmation,
        request_fields=list(spec.request_fields),
        response_fields=list(spec.response_fields),
    )


def _payload_hash(payload: dict[str, Any]) -> str:
    try:
        serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise MicrosoftConnectorError(code=INVALID_INPUT, message=_INVALID_PAYLOAD_MESSAGE) from exc
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _confirmation_id(connection_id: str, operation: str, payload_hash: str) -> str:
    material = {"connection_id": connection_id, "operation": operation, "payload_hash": payload_hash}
    serialized = json.dumps(material, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return f"mock-confirmation-{hashlib.sha256(serialized.encode('utf-8')).hexdigest()[:16]}"


def _confirmation_required_response(
    operation: str,
    confirmation: MicrosoftConfirmationResponse | None,
    *,
    confirmation_id: str | None = None,
    spec: OperationSpec | None = None,
) -> MicrosoftInvokeResponse:
    details = {"confirmation_id": confirmation.confirmation_id if confirmation is not None else confirmation_id}
    info = None
    if confirmation is not None:
        info = MicrosoftConfirmationInfo(
            confirmation_id=confirmation.confirmation_id,
            status=confirmation.status,
            payload_hash=confirmation.payload_hash,
            expires_at=confirmation.expires_at,
            consumed_at=confirmation.consumed_at,
            message="User approval is required before this operation can execute.",
        )
    return MicrosoftInvokeResponse(
        operation=operation,
        ok=False,
        service=spec.service if spec is not None else None,
        application=spec.application if spec is not None else None,
        api_family=spec.api_family if spec is not None else None,
        risk_level=spec.risk_level if spec is not None else None,
        requires_confirmation=True,
        error=MicrosoftError(
            code=CONFIRMATION_REQUIRED,
            message="Microsoft operation requires confirmation.",
            details={key: value for key, value in details.items() if value is not None},
        ),
        confirmation=info,
        metadata={"mock": True},
    )


def _error_response(operation: str, exc: MicrosoftConnectorError) -> MicrosoftInvokeResponse:
    return MicrosoftInvokeResponse(
        operation=operation,
        ok=False,
        error=MicrosoftError(code=exc.code, message=exc.message, details=exc.details),
        metadata={"mock": True},
    )


def _next_confirmation_state(
    confirmation: MicrosoftConfirmationResponse,
    *,
    status: ConfirmationStatus,
    updated_at: datetime,
    consumed_at: datetime | None = None,
) -> MicrosoftConfirmationResponse:
    return confirmation.model_copy(
        update={
            "status": status,
            "updated_at": updated_at,
            "consumed_at": consumed_at if consumed_at is not None else confirmation.consumed_at,
        }
    )


def _timestamp(sequence: int) -> datetime:
    return _MOCK_START + timedelta(seconds=sequence)


__all__ = ["MockMicrosoftConnectorClient"]
