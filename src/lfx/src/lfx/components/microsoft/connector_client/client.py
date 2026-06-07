"""Asynchronous client for the Microsoft connector HTTP API."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import httpx
from pydantic import ValidationError

from lfx.components.microsoft._shared.errors import CONFIRMATION_REQUIRED
from lfx.components.microsoft._shared.schemas import (
    MicrosoftConfirmationInput,
    MicrosoftInvokeContext,
    MicrosoftInvokeRequest,
    MicrosoftInvokeResponse,
    MicrosoftOperationMetadata,
)
from lfx.components.microsoft.connector_client.exceptions import (
    ConnectorAuthError,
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

if TYPE_CHECKING:
    from lfx.components.microsoft._shared.api_family import ApiFamily, ServiceName
    from lfx.components.microsoft._shared.risk import RiskLevel

CONNECTOR_API_KEY_HEADER = "X-Langflow-Microsoft-Connector-Key"
CONNECTOR_USER_ID_HEADER = "X-Langflow-Microsoft-User-Id"
_TIMEOUT_MESSAGE = "Microsoft connector request timed out."
_TRANSPORT_MESSAGE = "Microsoft connector transport failed."
_INVALID_JSON_MESSAGE = "Microsoft connector returned an invalid JSON response."
_INVALID_CONTRACT_MESSAGE = "Microsoft connector returned an invalid response contract."
_USER_ID_REQUIRED_MESSAGE = "Microsoft connector user identity is required for this operation."


def build_context(
    component_name: str,
    tool_name: str,
    flow_id: str | None = None,
    session_id: str | None = None,
    request_id: str | None = None,
) -> MicrosoftInvokeContext:
    """Build stable invoke context for a component tool call."""
    return MicrosoftInvokeContext(
        component_id=component_name,
        tool=tool_name,
        flow_id=flow_id,
        session_id=session_id,
        request_id=request_id,
    )


def normalize_tool_response(response: MicrosoftInvokeResponse | dict[str, Any]) -> dict[str, Any]:
    """Normalize an invoke envelope to a serializable tool response, preserving ``audit_id``."""
    return MicrosoftInvokeResponse.model_validate(response).model_dump(mode="json")


def require_confirmation_response(
    response: MicrosoftInvokeResponse | dict[str, Any],
) -> dict[str, Any]:
    """Normalize a response or raise when the operation requires confirmation."""
    envelope = MicrosoftInvokeResponse.model_validate(response)
    error_code = str(envelope.error.code) if envelope.error is not None else None
    if error_code == CONFIRMATION_REQUIRED or (envelope.confirmation is not None and not envelope.ok):
        error = envelope.error
        raise ConnectorConfirmationRequired(
            error.message if error is not None else "Microsoft connector operation requires confirmation.",
            error_code=error_code or CONFIRMATION_REQUIRED,
            details=error.details if error is not None else {},
            confirmation=envelope.confirmation,
            audit_id=envelope.audit_id,
        )
    return normalize_tool_response(envelope)


class MicrosoftConnectorClient:
    """Async client authenticated by connector key and, for user-scoped calls, ``user_id``.

    ``list_operations`` and ``invoke`` authenticate the internal service with the
    connector key. Connection status, confirmation, and audit methods additionally
    require ``user_id`` so the server can enforce connection ownership and actor scope.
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

    async def get_connection_status(self) -> MicrosoftConnectionResponse:
        """Return the connection status through the user-scoped internal API."""
        payload = await self._user_request("GET", f"/internal/connections/{self.connection_id}")
        return self._validate_response(MicrosoftConnectionResponse, payload)

    async def list_operations(self) -> list[MicrosoftOperationMetadata]:
        """List operation metadata over the connector-key-protected HTTP API."""
        payload = await self._request("GET", "/operations")
        if isinstance(payload, dict) and "operations" in payload:
            payload = payload["operations"]
        return self._validate_response_list(MicrosoftOperationMetadata, payload)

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
        confirmation: MicrosoftConfirmationInput | dict[str, Any] | None = None,
        context: MicrosoftInvokeContext | dict[str, Any] | None = None,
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
            confirmation=confirmation,
            context=context,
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
        confirmation: MicrosoftConfirmationInput | dict[str, Any] | None = None,
        context: MicrosoftInvokeContext | dict[str, Any] | None = None,
        confirmation_id: str | None = None,
        payload_hash: str | None = None,
    ) -> MicrosoftInvokeResponse:
        """Invoke an operation and return the standard ``ok/data/requires_confirmation`` envelope."""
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
        payload = await self._request("POST", "/invoke", json=invoke_request.model_dump(mode="json"))
        return self._validate_response(MicrosoftInvokeResponse, payload)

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
        """Create a confirmation for an exact operation payload hash."""
        request = MicrosoftConfirmationCreateRequest(
            connection_id=connection_id or self.connection_id,
            operation=operation,
            risk_level=risk_level,
            payload_hash=payload_hash,
            preview=dict(preview or {}),
            context=dict(context or {}),
        )
        payload = await self._user_request("POST", "/internal/confirmations", json=request.model_dump(mode="json"))
        return self._validate_response(MicrosoftConfirmationResponse, payload)

    async def approve_confirmation(self, confirmation_id: str) -> MicrosoftConfirmationResponse:
        """Approve a pending connector confirmation."""
        payload = await self._user_request("POST", f"/internal/confirmations/{confirmation_id}/approve", json={})
        return self._validate_response(MicrosoftConfirmationResponse, payload)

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
        """List sanitized audit events using connector API filters."""
        params = {
            "connection_id": connection_id or self.connection_id,
            "operation": operation,
            "application": application,
            "status": status,
            "limit": limit,
            "cursor": cursor,
            "offset": offset,
        }
        payload = await self._user_request(
            "GET", "/internal/audit", params={key: value for key, value in params.items() if value is not None}
        )
        return self._validate_response_list(MicrosoftAuditEventResponse, payload)

    def _merged_context(self, context: MicrosoftInvokeContext | dict[str, Any] | None) -> MicrosoftInvokeContext:
        base = self.default_context.model_dump(exclude_none=True)
        if context is not None:
            incoming = (
                context.model_dump(exclude_none=True) if isinstance(context, MicrosoftInvokeContext) else dict(context)
            )
            base.update(incoming)
        return MicrosoftInvokeContext.model_validate(base)

    async def _user_request(self, method: str, path: str, **kwargs: Any) -> Any:
        """Issue a user-scoped internal request only when the actor identity is configured."""
        if not self.user_id:
            raise ConnectorAuthError(
                _USER_ID_REQUIRED_MESSAGE,
                status_code=401,
                error_code="CONNECTOR_USER_ID_REQUIRED",
                secret_values=(self._connector_api_key,),
            )
        return await self._request(method, path, **kwargs)

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        headers = {CONNECTOR_API_KEY_HEADER: self._connector_api_key}
        if self.user_id is not None:
            headers[CONNECTOR_USER_ID_HEADER] = self.user_id
        timeout = httpx.Timeout(self.timeout_seconds)
        try:
            async with httpx.AsyncClient(headers=headers, timeout=timeout) as client:
                response = await client.request(method, f"{self.connector_base_url}/{path.lstrip('/')}", **kwargs)
        except httpx.TimeoutException as exc:
            raise ConnectorClientError(_TIMEOUT_MESSAGE, error_code="CONNECTOR_TIMEOUT") from exc
        except httpx.TransportError as exc:
            raise ConnectorClientError(
                _TRANSPORT_MESSAGE,
                error_code="CONNECTOR_TRANSPORT_ERROR",
                details={"exception_type": type(exc).__name__},
                secret_values=(self._connector_api_key,),
            ) from exc
        payload = self._response_payload(response)
        if not response.is_success:
            self._raise_http_error(response.status_code, payload)
        return payload

    @staticmethod
    def _response_payload(response: httpx.Response) -> Any:
        try:
            return response.json()
        except ValueError as exc:
            raise ConnectorClientError(
                _INVALID_JSON_MESSAGE,
                status_code=response.status_code,
                error_code="INVALID_CONNECTOR_RESPONSE",
            ) from exc

    def _raise_http_error(self, status_code: int, payload: Any) -> None:
        envelope = payload if isinstance(payload, dict) else {}
        detail = envelope.get("detail", envelope)
        detail = detail if isinstance(detail, dict) else {}
        error_value = envelope.get("error")
        error: dict[str, Any] = error_value if isinstance(error_value, dict) else detail
        error_code = error.get("code") or f"HTTP_{status_code}"
        message = error.get("message") or "Microsoft connector request failed."
        exception_type = ConnectorAuthError if status_code in {401, 403} else ConnectorOperationError
        raise exception_type(
            message,
            status_code=status_code,
            error_code=error_code,
            details=error.get("details") if isinstance(error.get("details"), dict) else {},
            confirmation=envelope.get("confirmation"),
            audit_id=envelope.get("audit_id") or detail.get("audit_id"),
            secret_values=(self._connector_api_key,),
        )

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

    def _validate_response(self, model: type[Any], payload: Any) -> Any:
        try:
            return model.model_validate(payload)
        except ValidationError as exc:
            raise ConnectorClientError(
                _INVALID_CONTRACT_MESSAGE,
                error_code="INVALID_CONNECTOR_RESPONSE",
                details={"validation_errors": exc.errors(include_url=False)},
                secret_values=(self._connector_api_key,),
            ) from exc

    def _validate_response_list(self, model: type[Any], payload: Any) -> list[Any]:
        if not isinstance(payload, list):
            raise ConnectorClientError(
                _INVALID_CONTRACT_MESSAGE,
                error_code="INVALID_CONNECTOR_RESPONSE",
                secret_values=(self._connector_api_key,),
            )
        return [self._validate_response(model, item) for item in payload]


__all__ = [
    "CONNECTOR_API_KEY_HEADER",
    "CONNECTOR_USER_ID_HEADER",
    "MicrosoftConnectionResponse",
    "MicrosoftConnectorClient",
    "build_context",
    "normalize_tool_response",
    "require_confirmation_response",
]
