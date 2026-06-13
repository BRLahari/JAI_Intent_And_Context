"""Stable public API for the asynchronous Microsoft connector client."""

from lfx.components.microsoft.connector_client.client import (
    CONNECTOR_API_KEY_HEADER,
    CONNECTOR_USER_ID_HEADER,
    MicrosoftConnectorClient,
    build_context,
    normalize_tool_response,
    require_confirmation_response,
)
from lfx.components.microsoft.connector_client.exceptions import (
    ConnectorAuthError,
    ConnectorClientError,
    ConnectorConfirmationRequired,
    ConnectorOperationError,
)
from lfx.components.microsoft.connector_client.factory import build_connector_client
from lfx.components.microsoft.connector_client.mock_client import MockMicrosoftConnectorClient
from lfx.components.microsoft.connector_client.models import (
    MicrosoftAuditEventResponse,
    MicrosoftAuditRecordRead,
    MicrosoftConfirmationCreateRequest,
    MicrosoftConfirmationResponse,
    MicrosoftConnectionResponse,
    MicrosoftConnectionStatusResponse,
    MicrosoftInvokeArguments,
    MicrosoftInvokeContext,
    MicrosoftInvokeRequest,
    MicrosoftInvokeResponse,
    MicrosoftOperationMetadata,
)

__all__ = [
    "CONNECTOR_API_KEY_HEADER",
    "CONNECTOR_USER_ID_HEADER",
    "ConnectorAuthError",
    "ConnectorClientError",
    "ConnectorConfirmationRequired",
    "ConnectorOperationError",
    "MicrosoftAuditEventResponse",
    "MicrosoftAuditRecordRead",
    "MicrosoftConfirmationCreateRequest",
    "MicrosoftConfirmationResponse",
    "MicrosoftConnectionResponse",
    "MicrosoftConnectionStatusResponse",
    "MicrosoftConnectorClient",
    "MicrosoftInvokeArguments",
    "MicrosoftInvokeContext",
    "MicrosoftInvokeRequest",
    "MicrosoftInvokeResponse",
    "MicrosoftOperationMetadata",
    "MockMicrosoftConnectorClient",
    "build_connector_client",
    "build_context",
    "normalize_tool_response",
    "require_confirmation_response",
]
