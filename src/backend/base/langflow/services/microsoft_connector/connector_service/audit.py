# ruff: noqa: TRY003, EM101, EM102
"""Sanitized Microsoft connector operation audit events."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, cast
from uuid import UUID, uuid4

from sqlalchemy import select

from langflow.services.database.models.microsoft_connector.model import MicrosoftAuditLog

from ._database import commit_refresh, execute, use_session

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
    session: Any | None = None,
) -> MicrosoftAuditLog:
    """Persist a sanitized audit event for a Microsoft connector operation."""
    event = MicrosoftAuditLog(
        audit_id=f"maudit_{uuid4().hex}",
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
    async with use_session(session) as db:
        await commit_refresh(db, event)
    return event


async def _get_audit_event(db: Any, audit_id: str, *, lock: bool = False) -> MicrosoftAuditLog | None:
    model = cast("Any", MicrosoftAuditLog)
    statement = select(model).where(model.audit_id == audit_id)
    if lock:
        statement = statement.with_for_update()
    result = await execute(db, statement)
    return result.scalars().first()


async def mark_audit_success(
    audit_id: str,
    response_status: int | None = None,
    *,
    context: Mapping[str, Any] | None = None,
    session: Any | None = None,
) -> MicrosoftAuditLog:
    """Mark an audit event successful and merge sanitized result context."""
    return await _mark_audit_event(
        audit_id,
        status="success",
        response_status=response_status,
        context=context,
        session=session,
    )


async def mark_audit_failure(
    audit_id: str,
    response_status: int | None = None,
    *,
    error_code: str | None = None,
    error_message: str | None = None,
    context: Mapping[str, Any] | None = None,
    session: Any | None = None,
) -> MicrosoftAuditLog:
    """Mark an audit event failed while ensuring failure details are sanitized."""
    return await _mark_audit_event(
        audit_id,
        status="failed",
        response_status=response_status,
        error_code=error_code,
        error_message=error_message,
        context=context,
        session=session,
    )


async def _mark_audit_event(
    audit_id: str,
    *,
    status: str,
    response_status: int | None,
    error_code: str | None = None,
    error_message: str | None = None,
    context: Mapping[str, Any] | None = None,
    session: Any | None,
) -> MicrosoftAuditLog:
    async with use_session(session) as db:
        event = await _get_audit_event(db, audit_id, lock=True)
        if event is None:
            raise ValueError(f"Audit event {audit_id!r} was not found.")
        event.status = status
        event.response_status = response_status
        event.error_code = error_code
        event.error_message = sanitize_text(error_message)
        event.context = sanitize_context({**event.context, **(context or {})})
        await commit_refresh(db, event)
        return event


async def list_audit_events(
    *,
    connection_id: str | None = None,
    user_id: UUID | None = None,
    operation: str | None = None,
    application: str | None = None,
    status: str | None = None,
    limit: int = 100,
    cursor: str | None = None,
    offset: int | None = None,
    session: Any | None = None,
) -> list[MicrosoftAuditLog]:
    """List sanitized audit events in newest-first order with cursor or offset pagination."""
    if limit < 1 or limit > _MAX_PAGE_SIZE:
        raise ValueError("limit must be between 1 and 1000.")
    if cursor is not None and offset is not None:
        raise ValueError("Use either cursor or offset pagination, not both.")
    if offset is not None and offset < 0:
        raise ValueError("offset must not be negative.")

    async with use_session(session) as db:
        model = cast("Any", MicrosoftAuditLog)
        statement = select(model)
        columns = model
        for field, value in (
            (columns.connection_id, connection_id),
            (columns.user_id, user_id),
            (columns.operation, operation),
            (columns.application, application),
            (columns.status, status),
        ):
            if value is not None:
                statement = statement.where(field == value)
        if cursor is not None:
            cursor_event = await _get_audit_event(db, cursor)
            if cursor_event is None:
                raise ValueError(f"Audit cursor {cursor!r} was not found.")
            statement = statement.where(
                (columns.created_at < cursor_event.created_at)
                | ((columns.created_at == cursor_event.created_at) & (columns.id < cursor_event.id))
            )
        statement = statement.order_by(columns.created_at.desc(), columns.id.desc()).limit(limit)
        if offset is not None:
            statement = statement.offset(offset)
        result = await execute(db, statement)
        events = list(result.scalars().all())
        for event in events:
            event.context = sanitize_context(event.context)
            event.error_message = sanitize_text(event.error_message)
        return events
