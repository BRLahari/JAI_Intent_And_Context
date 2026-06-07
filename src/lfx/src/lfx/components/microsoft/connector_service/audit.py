"""Sanitized Microsoft connector operation audit events."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from lfx.components.microsoft.connector_service.repositories import MicrosoftConnectorRepository

_SECRET_KEY_PARTS = {
    "access_token",
    "api_key",
    "authorization",
    "authorization_header",
    "client_secret",
    "connector_api_key",
    "connector_key",
    "cookie",
    "encrypted_refresh_token",
    "password",
    "refresh_token",
    "secret",
    "set_cookie",
    "token",
    "token_material",
}
_REDACTED = "[REDACTED]"
_MAX_PAGE_SIZE = 1000
_BEARER_PATTERN = re.compile(r"(?i)\bbearer\s+[a-z0-9._~+/=-]+")
_SECRET_ASSIGNMENT_PATTERN = re.compile(
    r"(?i)\b("
    r"access[_-]?token|api[_-]?key|authorization(?:[_-]?header)?|client[_-]?secret|"
    r"connector[_-]?(?:api[_-]?)?key|cookie|password|refresh[_-]?token|token"
    r")\b(\s*[:=]\s*)([^\s,;]+)"
)
_CAMEL_CASE_BOUNDARY_PATTERN = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def normalize_sensitive_key(key: Any) -> str:
    """Normalize secret-bearing keys before applying Microsoft connector redaction policy."""
    separated = _CAMEL_CASE_BOUNDARY_PATTERN.sub("_", str(key).strip())
    return re.sub(r"[^a-zA-Z0-9]+", "_", separated).strip("_").lower()


def is_sensitive_key(key: Any) -> bool:
    """Return whether a key is likely to contain Microsoft connector secret material."""
    normalized = normalize_sensitive_key(key)
    if "expires" in normalized:
        return False
    return any(part == normalized or normalized.endswith(f"_{part}") for part in _SECRET_KEY_PARTS)


def sanitize_text(value: str | None) -> str | None:
    """Redact common secret-bearing forms from free-text audit fields."""
    if value is None:
        return None
    redacted = _BEARER_PATTERN.sub(f"Bearer {_REDACTED}", value)
    return _SECRET_ASSIGNMENT_PATTERN.sub(lambda match: f"{match.group(1)}{match.group(2)}{_REDACTED}", redacted)


def sanitize_context(context: Mapping[str, Any] | None) -> dict[str, Any]:
    """Recursively remove secret-bearing fields from audit-safe context."""
    if context is None:
        return {}
    sanitized: dict[str, Any] = {}
    for key, value in context.items():
        string_key = str(key)
        if is_sensitive_key(string_key):
            continue
        if isinstance(value, Mapping):
            sanitized[string_key] = sanitize_context(value)
        elif isinstance(value, (list, tuple)):
            sanitized[string_key] = [_sanitize_value(item) for item in value]
        elif isinstance(value, str):
            sanitized[string_key] = sanitize_text(value)
        elif value is None or isinstance(value, (bool, int, float)):
            sanitized[string_key] = value
        else:
            sanitized[string_key] = sanitize_text(str(value))
    return sanitized


def _sanitize_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return sanitize_context(value)
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(item) for item in value]
    if isinstance(value, str):
        return sanitize_text(value)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return sanitize_text(str(value))


async def create_audit_event(
    repository: MicrosoftConnectorRepository,
    *,
    request_hash: str,
    operation: str,
    application: str,
    connection_id: str,
    status: str,
    risk_level: str,
    service: str,
    api_family: str,
    user_id: Any,
    tenant_id: str,
    response_status: int | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
    context: Mapping[str, Any] | None = None,
) -> Any:
    """Persist a sanitized audit event for a Microsoft connector operation."""
    return await repository.create_audit_log(
        request_hash=request_hash,
        operation=operation,
        application=application,
        connection_id=connection_id,
        status=status,
        risk_level=risk_level,
        service=service,
        api_family=api_family,
        user_id=user_id,
        tenant_id=tenant_id,
        response_status=response_status,
        error_code=error_code,
        error_message=sanitize_text(error_message),
        context=sanitize_context(context),
    )


async def mark_audit_success(
    repository: MicrosoftConnectorRepository,
    audit_id: str,
    response_status: int | None = None,
    *,
    context: Mapping[str, Any] | None = None,
) -> Any:
    """Mark an audit event successful and merge sanitized result context."""
    return await repository.mark_audit_success(
        audit_id,
        response_status=response_status,
        context=sanitize_context(context) if context is not None else None,
    )


async def mark_audit_failure(
    repository: MicrosoftConnectorRepository,
    audit_id: str,
    response_status: int | None = None,
    *,
    error_code: str | None = None,
    error_message: str | None = None,
    context: Mapping[str, Any] | None = None,
) -> Any:
    """Mark an audit event failed while ensuring failure details are sanitized."""
    return await repository.mark_audit_failure(
        audit_id,
        response_status=response_status,
        error_code=error_code,
        error_message=sanitize_text(error_message),
        context=sanitize_context(context) if context is not None else None,
    )


async def list_audit_events(
    repository: MicrosoftConnectorRepository,
    *,
    connection_id: str | None = None,
    user_id: Any | None = None,
    operation: str | None = None,
    application: str | None = None,
    status: str | None = None,
    limit: int = 100,
    cursor: str | None = None,
    offset: int | None = None,
) -> list[Any]:
    """List sanitized audit events using stable newest-first cursor/offset pagination."""
    if limit < 1 or limit > _MAX_PAGE_SIZE:
        msg = f"limit must be between 1 and {_MAX_PAGE_SIZE}."
        raise ValueError(msg)
    if offset is not None and offset < 0:
        msg = "offset must be greater than or equal to zero."
        raise ValueError(msg)

    events = await repository.list_audit_logs(
        connection_id=connection_id,
        user_id=user_id,
        operation=operation,
        application=application,
        status=status,
        limit=None,
    )
    if cursor is not None:
        events = _apply_cursor(events, cursor)
    if offset:
        events = events[offset:]
    return events[:limit]


def _apply_cursor(events: list[Any], cursor: str) -> list[Any]:
    for index, event in enumerate(events):
        if getattr(event, "audit_id", None) == cursor:
            return events[index + 1 :]
    return []


__all__ = [
    "create_audit_event",
    "is_sensitive_key",
    "list_audit_events",
    "mark_audit_failure",
    "mark_audit_success",
    "normalize_sensitive_key",
    "sanitize_context",
    "sanitize_text",
]
