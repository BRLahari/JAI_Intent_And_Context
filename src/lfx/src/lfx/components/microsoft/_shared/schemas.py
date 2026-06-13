"""Pydantic contracts shared by Microsoft connector components and services."""

import re
from datetime import datetime
from enum import Enum
from typing import Any, Self

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_validator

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

    connection_id: str
    service: ServiceName
    application: str
    operation: str
    api_family: ApiFamily
    risk_level: RiskLevel
    required_scopes: list[str]
    params: dict[str, Any] = Field(default_factory=dict)
    body: dict[str, Any] = Field(default_factory=dict)
    confirmation: MicrosoftConfirmationInput | None = None
    context: MicrosoftInvokeContext | None = None

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_payload(cls, data: Any) -> Any:
        """Temporarily accept the legacy ``payload`` input field as request body."""
        if isinstance(data, dict) and "payload" in data:
            normalized = dict(data)
            legacy_payload = normalized.pop("payload")
            if "body" not in normalized and "params" not in normalized:
                normalized["body"] = legacy_payload
            else:
                body = dict(normalized.get("body") or {})
                if isinstance(legacy_payload, dict):
                    body.update(legacy_payload)
                normalized["body"] = body
            context = normalized.get("context")
            context_data = dict(context) if isinstance(context, dict) else {}
            metadata = dict(context_data.get("metadata") or {})
            warnings = list(metadata.get("warnings") or [])
            warnings.append("payload is deprecated; use params and body instead.")
            metadata["warnings"] = warnings
            metadata["deprecated_fields"] = [*list(metadata.get("deprecated_fields") or []), "payload"]
            context_data["metadata"] = metadata
            normalized["context"] = context_data
            return normalized
        return data

    @model_validator(mode="after")
    def validate_application_machine_value(self) -> Self:
        """Require the application identifier to be a snake_case machine value."""
        if re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", self.application) is None:
            msg = "application must be a snake_case machine value"
            raise ValueError(msg)
        return self

    @property
    def payload(self) -> dict[str, Any]:
        """Compatibility view combining params and body; not part of the serialized contract."""
        payload = dict(self.params)
        payload.update(self.body)
        return payload


class MicrosoftInvokeResponse(MicrosoftContractModel):
    """Response from a Microsoft connector operation invocation."""

    ok: bool
    service: ServiceName | None = None
    application: str | None = None
    operation: str
    api_family: ApiFamily | None = None
    risk_level: RiskLevel | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    requires_confirmation: bool = False
    confirmation: MicrosoftConfirmationInfo | None = None
    audit_id: str | None = None
    warnings: list[str] = Field(default_factory=list)
    error: MicrosoftError | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_envelope(cls, data: Any) -> Any:
        """Temporarily accept legacy ``success``/``result`` response fields."""
        if not isinstance(data, dict):
            return data
        normalized = dict(data)
        used_legacy_fields: list[str] = []
        if "success" in normalized and "ok" not in normalized:
            normalized["ok"] = normalized.pop("success")
            used_legacy_fields.append("success")
        if "result" in normalized and "data" not in normalized:
            normalized["data"] = normalized.pop("result")
            used_legacy_fields.append("result")
        if used_legacy_fields:
            warnings = list(normalized.get("warnings") or [])
            warnings.append("success/result are deprecated; use ok/data instead.")
            normalized["warnings"] = warnings
            metadata = dict(normalized.get("metadata") or {})
            metadata["deprecated_fields"] = [*list(metadata.get("deprecated_fields") or []), *used_legacy_fields]
            normalized["metadata"] = metadata
        return normalized

    @model_validator(mode="after")
    def validate_application_machine_value(self) -> Self:
        """Require response application metadata to use snake_case when present."""
        if self.application is not None and re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", self.application) is None:
            msg = "application must be a snake_case machine value"
            raise ValueError(msg)
        return self

    @property
    def success(self) -> bool:
        """Backward-compatible read-only alias for ``ok``."""
        return self.ok

    @property
    def result(self) -> dict[str, Any]:
        """Backward-compatible read-only alias for ``data``."""
        return self.data


class MicrosoftConnectionCreateRequest(MicrosoftContractModel):
    """Request to create a Microsoft connection authorization session."""

    service: ServiceName
    tenant_id: str | None = None
    requested_scopes: list[str] = Field(default_factory=list)
    redirect_uri: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class MicrosoftConnectionObjectResponse(MicrosoftContractModel):
    """Sanitized flow-slot Microsoft connection object for canvas/runtime use."""

    connection_slot: str
    connection_id: str | None = None
    tenant_id: str | None = None
    status: ConnectionStatus | str
    email: str | None = None
    granted_scopes: list[str] = Field(default_factory=list)
    authorized_applications: list[str] = Field(default_factory=list)
    expires_at: datetime | None = None
    authorization_url: str | None = None
    error: MicrosoftError | None = None


class MicrosoftConnectionStatusResponse(MicrosoftContractModel):
    """Current public state of a Microsoft connection without token material."""

    connection_id: str
    service: ServiceName | str = ServiceName.GRAPH
    status: ConnectionStatus
    tenant_id: str | None = None
    granted_scopes: list[str] = Field(default_factory=list)
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    last_refreshed_at: datetime | None = None
    authorization_url: str | None = None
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


_SECRET_OPERATION_METADATA_FIELDS = frozenset({"client_secret", "access_token", "refresh_token", "connector_api_key"})


class MicrosoftOperationMetadata(MicrosoftContractModel):
    """Public application-level metadata for a registered Microsoft connector operation."""

    operation: str
    application: str
    display_name: str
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

    @model_validator(mode="after")
    def validate_application_metadata(self) -> Self:
        """Require stable public application metadata and forbid secret field names."""
        if re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", self.application) is None:
            msg = "application must be a snake_case machine value"
            raise ValueError(msg)
        metadata_fields = {*self.request_fields, *self.response_fields}
        if metadata_fields & _SECRET_OPERATION_METADATA_FIELDS:
            msg = "Microsoft operation metadata must not expose secret fields"
            raise ValueError(msg)
        return self
