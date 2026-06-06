"""Pydantic contracts shared by Microsoft connector components and services."""

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from lfx.components.microsoft._shared.api_family import ApiFamily, ServiceName
from lfx.components.microsoft._shared.confirmation import ConfirmationStatus
from lfx.components.microsoft._shared.errors import MicrosoftErrorCode
from lfx.components.microsoft._shared.operation_phase import OperationPhase
from lfx.components.microsoft._shared.risk import RiskLevel


class ConnectionStatus(str, Enum):
    """Stable status values for Microsoft connections."""

    PENDING = "pending"
    ACTIVE = "active"
    EXPIRED = "expired"
    REVOKED = "revoked"
    FAILED = "failed"


class MicrosoftContractModel(BaseModel):
    """Base model for Microsoft connector contracts."""

    model_config = ConfigDict(extra="forbid", use_enum_values=True)


class MicrosoftError(MicrosoftContractModel):
    """Serializable Microsoft connector error payload."""

    code: MicrosoftErrorCode | str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class MicrosoftConfirmationInput(MicrosoftContractModel):
    """Confirmation token submitted by a caller for a protected operation."""

    confirmation_id: str
    payload_hash: str


class MicrosoftConfirmationInfo(MicrosoftContractModel):
    """Confirmation state returned to callers when approval is required or tracked."""

    confirmation_id: str
    status: ConfirmationStatus
    payload_hash: str
    expires_at: datetime | None = None
    approved_at: datetime | None = None
    consumed_at: datetime | None = None
    message: str | None = None


class MicrosoftInvokeContext(MicrosoftContractModel):
    """Optional caller and runtime context for an operation invocation."""

    user_id: str | None = None
    tenant_id: str | None = None
    workspace_id: str | None = None
    flow_id: str | None = None
    session_id: str | None = None
    component_id: str | None = Field(default=None, validation_alias=AliasChoices("component_id", "X-JAI-Component"))
    tool: str | None = None
    request_id: str | None = None
    mock: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class MicrosoftInvokeRequest(MicrosoftContractModel):
    """Request to invoke a registered Microsoft connector operation."""

    operation: str
    connection_id: str
    application: str | None = None
    service: ServiceName | None = None
    api_family: ApiFamily | None = None
    risk_level: RiskLevel | None = None
    required_scopes: list[str] | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    context: MicrosoftInvokeContext | None = None
    confirmation: MicrosoftConfirmationInput | None = None


class MicrosoftInvokeResponse(MicrosoftContractModel):
    """Response from a Microsoft connector operation invocation."""

    operation: str
    success: bool
    audit_id: str | None = None
    result: dict[str, Any] = Field(default_factory=dict)
    error: MicrosoftError | None = None
    confirmation: MicrosoftConfirmationInfo | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class MicrosoftConnectionCreateRequest(MicrosoftContractModel):
    """Request to create a Microsoft connection authorization session."""

    service: ServiceName
    tenant_id: str | None = None
    requested_scopes: list[str] = Field(default_factory=list)
    redirect_uri: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class MicrosoftConnectionStatusResponse(MicrosoftContractModel):
    """Current state of a Microsoft connection."""

    connection_id: str
    service: ServiceName
    status: ConnectionStatus
    tenant_id: str | None = None
    granted_scopes: list[str] = Field(default_factory=list)
    expires_at: datetime | None = None
    last_refreshed_at: datetime | None = None
    error: MicrosoftError | None = None


class MicrosoftAuditRecordRead(MicrosoftContractModel):
    """Read model for Microsoft connector audit records."""

    audit_id: str
    operation: str
    connection_id: str
    service: ServiceName
    api_family: ApiFamily
    risk_level: RiskLevel
    success: bool
    created_at: datetime
    user_id: str | None = None
    tenant_id: str | None = None
    request_id: str | None = None
    confirmation_id: str | None = None
    error: MicrosoftError | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class MicrosoftOperationMetadata(MicrosoftContractModel):
    """Public metadata for a registered Microsoft connector operation."""

    operation: str
    application: str
    service: ServiceName
    api_family: ApiFamily
    risk_level: RiskLevel
    phase: OperationPhase
    required_scopes: list[str]
    description: str
    supports_mock: bool = True
    requires_confirmation: bool = False
    request_fields: list[str] = Field(default_factory=list)
    response_fields: list[str] = Field(default_factory=list)
