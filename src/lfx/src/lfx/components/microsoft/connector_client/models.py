"""Client-facing models for the Microsoft connector HTTP API."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import Any

from pydantic import Field, model_validator

from lfx.components.microsoft._shared.api_family import ApiFamily, ServiceName  # noqa: TC001
from lfx.components.microsoft._shared.confirmation import ConfirmationStatus  # noqa: TC001
from lfx.components.microsoft._shared.risk import RiskLevel  # noqa: TC001
from lfx.components.microsoft._shared.schemas import (
    ConnectionStatus,
    MicrosoftAuditRecordRead,
    MicrosoftConfirmationInput,
    MicrosoftContractModel,
    MicrosoftInvokeContext,
    MicrosoftInvokeRequest,
    MicrosoftInvokeResponse,
    MicrosoftOperationMetadata,
)


class MicrosoftConnectionResponse(MicrosoftContractModel):
    """Public Microsoft connection state returned by connector routes."""

    connection_id: str
    status: ConnectionStatus
    tenant_id: str | None = None
    granted_scopes: list[str] = Field(default_factory=list)
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    last_refreshed_at: datetime | None = None
    authorization_url: str | None = None


MicrosoftConnectionStatusResponse = MicrosoftConnectionResponse


class MicrosoftInvokeArguments(MicrosoftContractModel):
    """Arguments accepted by :meth:`MicrosoftConnectorClient.invoke`.

    Callers may pass either a complete ``request`` or the individual invoke
    fields. When individual fields are used, ``params`` and ``body`` are
    preserved as separate stable request envelope fields. A complete ``request``
    cannot be mixed with individual fields.
    """

    request: MicrosoftInvokeRequest | None = None
    operation: str | None = None
    connection_id: str | None = None
    application: str | None = None
    service: ServiceName | None = None
    api_family: ApiFamily | None = None
    risk_level: RiskLevel | None = None
    required_scopes: list[str] | None = None
    params: dict[str, Any] | None = None
    body: dict[str, Any] | None = None
    context: MicrosoftInvokeContext | dict[str, Any] | None = None
    confirmation: MicrosoftConfirmationInput | dict[str, Any] | None = None
    confirmation_id: str | None = None
    payload_hash: str | None = None

    @model_validator(mode="after")
    def validate_invocation(self) -> MicrosoftInvokeArguments:
        """Reject ambiguous invocation arguments and incomplete confirmations."""
        individual_values = (
            self.operation,
            self.connection_id,
            self.application,
            self.service,
            self.api_family,
            self.risk_level,
            self.required_scopes,
            self.params,
            self.body,
            self.context,
            self.confirmation,
            self.confirmation_id,
            self.payload_hash,
        )
        if self.request is not None and any(value is not None for value in individual_values):
            msg = "request cannot be combined with individual invoke arguments"
            raise ValueError(msg)
        if self.request is None:
            missing = [field for field in ("operation", "connection_id") if getattr(self, field) in (None, "")]
            if missing:
                msg = f"{', '.join(missing)} are required when request is not provided"
                raise ValueError(msg)
        if (self.confirmation_id is None) != (self.payload_hash is None):
            msg = "confirmation_id and payload_hash must be provided together"
            raise ValueError(msg)
        if self.confirmation is not None and self.confirmation_id is not None:
            msg = "confirmation cannot be combined with confirmation_id and payload_hash"
            raise ValueError(msg)
        return self

    def to_invoke_request(self) -> MicrosoftInvokeRequest:
        """Build the stable service request without mutating caller dictionaries."""
        if self.request is not None:
            return self.request.model_copy(deep=True)
        from lfx.components.microsoft.connector_service.registry import get_operation_spec

        spec = get_operation_spec(self.operation or "")
        confirmation = self.confirmation
        if self.confirmation_id is not None and self.payload_hash is not None:
            confirmation = {"confirmation_id": self.confirmation_id, "payload_hash": self.payload_hash}
        return MicrosoftInvokeRequest.model_validate(
            {
                "operation": self.operation or "",
                "connection_id": self.connection_id or "",
                "application": self.application if self.application is not None else spec.application,
                "service": self.service if self.service is not None else spec.service,
                "api_family": self.api_family if self.api_family is not None else spec.api_family,
                "risk_level": self.risk_level if self.risk_level is not None else spec.risk_level,
                "required_scopes": (
                    self.required_scopes if self.required_scopes is not None else list(spec.required_scopes)
                ),
                "params": dict(self.params or {}),
                "body": dict(self.body or {}),
                "context": self.context,
                "confirmation": confirmation,
            }
        )


class MicrosoftConfirmationCreateRequest(MicrosoftContractModel):
    """Request to create a one-time connector confirmation."""

    connection_id: str
    operation: str
    risk_level: RiskLevel
    payload_hash: str
    preview: dict[str, Any] = Field(default_factory=dict)
    context: dict[str, Any] = Field(default_factory=dict)


class MicrosoftConfirmationResponse(MicrosoftContractModel):
    """Public state returned by the connector confirmation endpoints."""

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
    """Public sanitized audit event returned by the connector HTTP API."""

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


__all__ = [
    "MicrosoftAuditEventResponse",
    "MicrosoftAuditRecordRead",
    "MicrosoftConfirmationCreateRequest",
    "MicrosoftConfirmationResponse",
    "MicrosoftConnectionStatusResponse",
    "MicrosoftInvokeArguments",
    "MicrosoftInvokeContext",
    "MicrosoftInvokeRequest",
    "MicrosoftInvokeResponse",
    "MicrosoftOperationMetadata",
]
