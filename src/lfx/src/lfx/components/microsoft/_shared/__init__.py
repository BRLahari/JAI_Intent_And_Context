"""Shared Microsoft connector contracts."""

from lfx.components.microsoft._shared.api_family import ApiFamily, ServiceName
from lfx.components.microsoft._shared.confirmation import ConfirmationStatus
from lfx.components.microsoft._shared.errors import (
    CONFIRMATION_EXPIRED,
    CONFIRMATION_REQUIRED,
    CONNECTION_INACTIVE,
    CONNECTION_NOT_FOUND,
    INVALID_INPUT,
    MICROSOFT_API_ERROR,
    MISSING_PERMISSION,
    OPERATION_NOT_ALLOWED,
    OPERATION_NOT_IMPLEMENTED,
    PAYLOAD_HASH_MISMATCH,
    RATE_LIMITED,
    TENANT_NOT_ALLOWED,
    TOKEN_REFRESH_FAILED,
    MicrosoftConnectorError,
    MicrosoftErrorCode,
)
from lfx.components.microsoft._shared.operation_phase import OperationPhase
from lfx.components.microsoft._shared.permissions import validate_required_scopes
from lfx.components.microsoft._shared.risk import RiskLevel
from lfx.components.microsoft._shared.schemas import (
    ConnectionStatus,
    MicrosoftAuditRecordRead,
    MicrosoftConfirmationInfo,
    MicrosoftConfirmationInput,
    MicrosoftConnectionCreateRequest,
    MicrosoftConnectionStatusResponse,
    MicrosoftError,
    MicrosoftInvokeContext,
    MicrosoftInvokeRequest,
    MicrosoftInvokeResponse,
    MicrosoftOperationMetadata,
)

__all__ = [
    "CONFIRMATION_EXPIRED",
    "CONFIRMATION_REQUIRED",
    "CONNECTION_INACTIVE",
    "CONNECTION_NOT_FOUND",
    "INVALID_INPUT",
    "MICROSOFT_API_ERROR",
    "MISSING_PERMISSION",
    "OPERATION_NOT_ALLOWED",
    "OPERATION_NOT_IMPLEMENTED",
    "PAYLOAD_HASH_MISMATCH",
    "RATE_LIMITED",
    "TENANT_NOT_ALLOWED",
    "TOKEN_REFRESH_FAILED",
    "ApiFamily",
    "ConfirmationStatus",
    "ConnectionStatus",
    "MicrosoftAuditRecordRead",
    "MicrosoftConfirmationInfo",
    "MicrosoftConfirmationInput",
    "MicrosoftConnectionCreateRequest",
    "MicrosoftConnectionStatusResponse",
    "MicrosoftConnectorError",
    "MicrosoftError",
    "MicrosoftErrorCode",
    "MicrosoftInvokeContext",
    "MicrosoftInvokeRequest",
    "MicrosoftInvokeResponse",
    "MicrosoftOperationMetadata",
    "OperationPhase",
    "RiskLevel",
    "ServiceName",
    "validate_required_scopes",
]
