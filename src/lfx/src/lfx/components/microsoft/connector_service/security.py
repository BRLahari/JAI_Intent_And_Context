"""Security helpers for Microsoft connector internal service routes.

Internal callers must authenticate connector service requests with the stable
``X-Langflow-Microsoft-Connector-Key`` header. The submitted header value is a
secret and must never be logged, echoed in errors, or included in metadata.
"""

from __future__ import annotations

import secrets
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from pydantic import SecretStr

from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings

INTERNAL_API_KEY_HEADER = "X-Langflow-Microsoft-Connector-Key"

TENANT_ID_HEADER = "X-Langflow-Microsoft-Tenant-Id"
USER_ID_HEADER = "X-Langflow-Microsoft-User-Id"
CORRELATION_ID_HEADER = "X-Langflow-Correlation-Id"
REQUEST_ID_HEADER = "X-Request-Id"
JAI_FLOW_ID_HEADER = "X-JAI-Flow-Id"
JAI_SESSION_ID_HEADER = "X-JAI-Session-Id"
JAI_COMPONENT_HEADER = "X-JAI-Component"
JAI_TOOL_HEADER = "X-JAI-Tool"

_CONNECTOR_METADATA_HEADERS: dict[str, str] = {
    TENANT_ID_HEADER: "tenant_id",
    USER_ID_HEADER: "user_id",
    CORRELATION_ID_HEADER: "correlation_id",
    JAI_FLOW_ID_HEADER: "flow_id",
    JAI_SESSION_ID_HEADER: "session_id",
    JAI_COMPONENT_HEADER: "component_id",
    JAI_TOOL_HEADER: "tool",
    REQUEST_ID_HEADER: "request_id",
}
_MAX_METADATA_VALUE_LENGTH = 512


def _get_request_header(request: Any, header_name: str) -> str | None:
    headers = getattr(request, "headers", None)
    if headers is None:
        return None

    value = headers.get(header_name)
    if value is None:
        return None
    return str(value)


def _get_expected_internal_api_key(settings: MicrosoftConnectorSettings) -> str | None:
    expected_key = settings.connector_internal_api_key
    if expected_key is None:
        return None
    expected_key_value = expected_key.get_secret_value() if isinstance(expected_key, SecretStr) else str(expected_key)
    return expected_key_value or None


def _sanitize_metadata_value(value: str) -> str | None:
    sanitized = " ".join(value.replace("\x00", "").split()).strip()
    if not sanitized:
        return None
    return sanitized[:_MAX_METADATA_VALUE_LENGTH]


def verify_internal_api_key(request: Any, settings: MicrosoftConnectorSettings | None = None) -> None:
    """Verify the Microsoft connector internal API key header.

    The submitted key is read from ``X-Langflow-Microsoft-Connector-Key`` and
    compared with ``settings.connector_internal_api_key`` using
    ``secrets.compare_digest``. If ``settings`` is not supplied, the expected key
    is loaded from ``MicrosoftConnectorSettings`` using the standard
    ``LANGFLOW_MICROSOFT_*`` environment variables.

    Raises:
        HTTPException: ``401`` when the request omits the key, or ``403`` when
            the configured key is missing or the submitted key is invalid.
    """
    settings = settings or MicrosoftConnectorSettings()
    expected_key = _get_expected_internal_api_key(settings)
    if expected_key is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Microsoft connector internal authentication is not configured.",
        )

    submitted_key = _get_request_header(request, INTERNAL_API_KEY_HEADER)
    if submitted_key is None or submitted_key == "":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Microsoft connector internal authentication is required.",
        )

    if not secrets.compare_digest(submitted_key, expected_key):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Microsoft connector internal authentication failed.",
        )


def require_internal_user_id(request: Any) -> str:
    """Return the authenticated internal caller's user identity header.

    Internal connector-key authentication establishes the calling service, not the
    end-user identity. User-scoped endpoints must additionally require this header
    and enforce ownership with the returned identity.
    """
    user_id = _get_request_header(request, USER_ID_HEADER)
    if user_id is None or not user_id.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Microsoft connector internal user identity is required.",
        )
    try:
        return str(UUID(user_id.strip()))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Microsoft connector internal user identity is invalid.",
        ) from exc


def verify_internal_user_request(request: Any, settings: MicrosoftConnectorSettings | None = None) -> str:
    """Authenticate an internal service request and return its asserted user identity."""
    verify_internal_api_key(request, settings)
    return require_internal_user_id(request)


def extract_connector_headers(request: Any) -> dict[str, str]:
    """Return sanitized non-secret connector metadata from a request.

    Only whitelisted tenant, user, correlation, JAI runtime, and request
    identifiers are returned. Secrets such as client secrets, refresh tokens,
    bearer tokens, and submitted internal API keys are intentionally excluded.
    """
    metadata: dict[str, str] = {}
    for header_name, metadata_key in _CONNECTOR_METADATA_HEADERS.items():
        value = _get_request_header(request, header_name)
        if value is None:
            continue
        sanitized = _sanitize_metadata_value(value)
        if sanitized is not None:
            metadata[metadata_key] = sanitized
    return metadata


def require_connector_enabled(settings: MicrosoftConnectorSettings) -> None:
    """Reject requests when the Microsoft connector is disabled."""
    if not settings.connector_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Microsoft connector is disabled.",
        )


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
    "extract_connector_headers",
    "require_connector_enabled",
    "require_internal_user_id",
    "verify_internal_api_key",
    "verify_internal_user_request",
]
