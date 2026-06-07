"""Microsoft connector service domain helpers."""

from lfx.components.microsoft.connector_service.adapters import (
    MicrosoftAdapterExecutor,
    MicrosoftAdapterRegistry,
    MicrosoftRateLimitError,
    configure_adapter_registry,
    reset_adapter_registry,
)
from lfx.components.microsoft.connector_service.audit import (
    create_audit_event,
    list_audit_events,
    mark_audit_failure,
    mark_audit_success,
)
from lfx.components.microsoft.connector_service.confirmations import (
    ConfirmationError,
    approve_confirmation,
    consume_confirmation,
    create_confirmation,
    get_confirmation,
    validate_confirmation_for_invoke,
)
from lfx.components.microsoft.connector_service.connections import (
    complete_oauth_callback,
    create_connection,
    get_connection_status,
    revoke_connection,
)
from lfx.components.microsoft.connector_service.invoke import invoke_microsoft_operation
from lfx.components.microsoft.connector_service.oauth import (
    NormalizedTokenResponse,
    build_authorization_url,
    configure_repository_factory,
    exchange_code_for_token,
    normalize_token_response,
    refresh_access_token,
    reset_repository_factory,
)
from lfx.components.microsoft.connector_service.policy import (
    ConfirmationPolicyDecision,
    consume_confirmation_after_invoke,
    validate_confirmation_policy_for_invoke,
)
from lfx.components.microsoft.connector_service.repositories import (
    ConfirmationTransitionError,
    MicrosoftConnectorRepository,
    MicrosoftConnectorRepositoryModels,
)
from lfx.components.microsoft.connector_service.security import (
    CORRELATION_ID_HEADER,
    INTERNAL_API_KEY_HEADER,
    JAI_COMPONENT_HEADER,
    JAI_FLOW_ID_HEADER,
    JAI_SESSION_ID_HEADER,
    JAI_TOOL_HEADER,
    REQUEST_ID_HEADER,
    TENANT_ID_HEADER,
    USER_ID_HEADER,
    extract_connector_headers,
    require_connector_enabled,
    verify_internal_api_key,
)
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings
from lfx.components.microsoft.connector_service.tenant_policy import is_tenant_allowed, validate_tenant_or_raise

__all__ = [
    "CORRELATION_ID_HEADER",
    "INTERNAL_API_KEY_HEADER",
    "JAI_COMPONENT_HEADER",
    "JAI_FLOW_ID_HEADER",
    "JAI_SESSION_ID_HEADER",
    "JAI_TOOL_HEADER",
    "REQUEST_ID_HEADER",
    "TENANT_ID_HEADER",
    "USER_ID_HEADER",
    "ConfirmationError",
    "ConfirmationPolicyDecision",
    "ConfirmationTransitionError",
    "MicrosoftAdapterExecutor",
    "MicrosoftAdapterRegistry",
    "MicrosoftConnectorRepository",
    "MicrosoftConnectorRepositoryModels",
    "MicrosoftConnectorSettings",
    "MicrosoftRateLimitError",
    "NormalizedTokenResponse",
    "approve_confirmation",
    "build_authorization_url",
    "complete_oauth_callback",
    "configure_adapter_registry",
    "configure_repository_factory",
    "consume_confirmation",
    "consume_confirmation_after_invoke",
    "create_audit_event",
    "create_confirmation",
    "create_connection",
    "exchange_code_for_token",
    "extract_connector_headers",
    "get_confirmation",
    "get_connection_status",
    "invoke_microsoft_operation",
    "is_tenant_allowed",
    "list_audit_events",
    "mark_audit_failure",
    "mark_audit_success",
    "normalize_token_response",
    "refresh_access_token",
    "require_connector_enabled",
    "reset_adapter_registry",
    "reset_repository_factory",
    "revoke_connection",
    "validate_confirmation_for_invoke",
    "validate_confirmation_policy_for_invoke",
    "validate_tenant_or_raise",
    "verify_internal_api_key",
]
