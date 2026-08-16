"""Microsoft connector operation invocation workflow."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from lfx.components.microsoft._shared.confirmation import ConfirmationStatus
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft._shared.resources import resource_scope_for
from lfx.components.microsoft._shared.risk import RiskLevel
from lfx.components.microsoft._shared.schemas import (
    ConnectionStatus,
    MicrosoftConfirmationInfo,
    MicrosoftError,
    MicrosoftInvokeRequest,
    MicrosoftInvokeResponse,
)
from lfx.components.microsoft.connector_service.adapters import (
    MicrosoftRateLimitError,
    get_adapter,
    get_configured_adapter_registry,
)
from lfx.components.microsoft.connector_service.audit import sanitize_context
from lfx.components.microsoft.connector_service.oauth import (
    configure_repository_factory,
    get_configured_repository,
    refresh_access_token,
    reset_repository_factory,
)
from lfx.components.microsoft.connector_service.payload_hash import compute_invoke_payload_hash
from lfx.components.microsoft.connector_service.registry import operations
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings
from lfx.components.microsoft.connector_service.tenant_policy import validate_tenant_or_raise

_PROTECTED_RISK_LEVELS = {RiskLevel.WRITE_HIGH.value, RiskLevel.DESTRUCTIVE.value}
_SENSITIVE_KEY_PARTS = (
    "access_token",
    "api_key",
    "authorization",
    "authorization_header",
    "client_secret",
    "connector_api_key",
    "connector_key",
    "password",
    "refresh_token",
    "token",
    "token_material",
)
_REDACTED = "[REDACTED]"
_HTTP_TOO_MANY_REQUESTS = 429
_SENSITIVE_TEXT_PATTERN = re.compile(
    r"(?i)("
    r"bearer\s+|(?:access|refresh)[_-]?token\s*[:=]\s*|"
    r"api[_-]?key\s*[:=]\s*|authorization(?:[_-]?header)?\s*[:=]\s*|"
    r"client[_-]?secret\s*[:=]\s*|connector[_-]?(?:api[_-]?)?key\s*[:=]\s*"
    r")[^\s,;]+"
)
_CAMEL_CASE_BOUNDARY_PATTERN = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")

if TYPE_CHECKING:
    from lfx.components.microsoft.connector_service.registry.operation_spec import OperationSpec


async def invoke_microsoft_operation(request: MicrosoftInvokeRequest) -> MicrosoftInvokeResponse:
    """Validate and asynchronously execute a registered Microsoft operation.

    Validation and confirmation failures happen before an execution audit exists. An audit is created
    immediately before adapter dispatch, and every response after that boundary carries its ``audit_id``.
    """
    audit_id: str | None = None
    repository: Any = None
    spec: OperationSpec | None = None
    try:
        spec = _resolve_operation_spec(request)
        settings = MicrosoftConnectorSettings()
        repository = get_configured_repository()
        connection = await repository.get_connection(request.connection_id)
        _validate_connection(connection, request.connection_id, settings)
        operations.validate_required_scopes(spec.required_scopes, _get_attr(connection, "granted_scopes", []))

        payload_hash = _payload_hash(request)
        confirmation = None
        if spec.risk_level == RiskLevel.DESTRUCTIVE.value and not settings.destructive_operations_enabled:
            raise MicrosoftConnectorError(
                code=MicrosoftErrorCode.OPERATION_NOT_ALLOWED,
                message="Destructive Microsoft operations are disabled by service policy.",
                details={"operation": request.operation},
            )
        if spec.risk_level in _PROTECTED_RISK_LEVELS:
            if request.confirmation is None:
                return await _confirmation_required_response(
                    repository, request, spec, payload_hash, settings, connection
                )
            confirmation = await _validate_and_consume_confirmation(repository, request, payload_hash)

        audit = await repository.create_audit_log(
            connection_id=request.connection_id,
            user_id=_get_attr(connection, "user_id"),
            tenant_id=_get_attr(connection, "tenant_id"),
            application=spec.application,
            operation=spec.operation,
            service=spec.service,
            api_family=spec.api_family,
            risk_level=spec.risk_level,
            status="started",
            request_hash=payload_hash,
            confirmation_id=_get_attr(confirmation, "confirmation_id") if confirmation is not None else None,
            context=_safe_context(request),
        )
        audit_id = str(_get_attr(audit, "audit_id"))

        try:
            registry = get_configured_adapter_registry()
            if registry.is_registered(spec.operation):
                result = await registry.execute(operation=spec, request=request, connection=connection)
            else:
                # One resolved metadata mapping feeds both the adapter's base URL and the
                # token audience. Resolving them separately is how a Dataverse call ends up
                # holding a token minted for a different environment than it is calling.
                metadata = _resolved_connection_metadata(connection, settings)
                adapter = get_adapter(
                    spec.service,
                    settings.connector_mode,
                    connection_metadata=metadata,
                )
                access_token = (
                    ""
                    if settings.connector_mode == "mock"
                    else await refresh_access_token(
                        request.connection_id,
                        resource_scope=_resource_scope(spec, metadata),
                    )
                )
                result = await adapter.execute(spec, request, access_token)
            normalized_result = _normalize_result(result)
        except MicrosoftConnectorError as exc:
            await repository.mark_audit_failure(
                audit_id, error_code=exc.code, error_message=_sanitize_text(exc.message)
            )
            return _error_response(request.operation, exc, audit_id=audit_id, request=request, spec=spec)
        except Exception as exc:  # noqa: BLE001
            error = _adapter_error(exc)
            await repository.mark_audit_failure(audit_id, error_code=error.code, error_message=error.message)
            return _error_response(request.operation, error, audit_id=audit_id, request=request, spec=spec)

        await repository.mark_audit_success(audit_id)
        return MicrosoftInvokeResponse(
            operation=request.operation,
            ok=True,
            service=spec.service,
            application=spec.application,
            api_family=spec.api_family,
            risk_level=spec.risk_level,
            audit_id=audit_id,
            data=normalized_result,
        )
    except MicrosoftConnectorError as exc:
        return _error_response(request.operation, exc, audit_id=audit_id, request=request, spec=spec)
    except Exception as exc:  # noqa: BLE001
        error = MicrosoftConnectorError(
            code=MicrosoftErrorCode.MICROSOFT_API_ERROR,
            message="Microsoft connector operation failed.",
            details={"exception_type": type(exc).__name__},
        )
        return _error_response(request.operation, error, audit_id=audit_id, request=request, spec=spec)


def _resolve_operation_spec(request: MicrosoftInvokeRequest) -> OperationSpec:
    return operations.resolve_operation_spec(request)


def _validate_connection(connection: Any, connection_id: str, settings: MicrosoftConnectorSettings) -> None:
    if connection is None:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.CONNECTION_NOT_FOUND,
            message="Microsoft connection was not found.",
            details={"connection_id": connection_id},
        )
    status = _enum_value(_get_attr(connection, "status"))
    if status != ConnectionStatus.ACTIVE.value:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.CONNECTION_INACTIVE,
            message="Microsoft connection is not active.",
            details={"connection_id": connection_id, "status": status},
        )
    validate_tenant_or_raise(_get_attr(connection, "tenant_id"), settings)


async def _confirmation_required_response(
    repository: Any,
    request: MicrosoftInvokeRequest,
    spec: OperationSpec,
    payload_hash: str,
    settings: MicrosoftConnectorSettings,
    connection: Any,
) -> MicrosoftInvokeResponse:
    confirmation = await repository.create_confirmation(
        connection_id=request.connection_id,
        operation=request.operation,
        risk_level=spec.risk_level,
        payload_hash=payload_hash,
        expires_at=datetime.now(UTC) + timedelta(seconds=settings.confirmation_ttl_seconds),
        preview=_sanitize(request.payload),
        context=_safe_context(request),
    )
    info = _confirmation_info(confirmation, message="User approval is required before this operation can execute.")
    audit_context = _safe_context(request)
    audit_context["confirmation_id"] = info.confirmation_id
    audit = await repository.create_audit_log(
        connection_id=request.connection_id,
        user_id=_get_attr(connection, "user_id"),
        tenant_id=_get_attr(connection, "tenant_id"),
        application=spec.application,
        operation=spec.operation,
        service=spec.service,
        api_family=spec.api_family,
        risk_level=spec.risk_level,
        status="confirmation_required",
        request_hash=payload_hash,
        confirmation_id=info.confirmation_id,
        context=audit_context,
    )
    audit_id = str(_get_attr(audit, "audit_id"))
    error = MicrosoftConnectorError(
        code=MicrosoftErrorCode.CONFIRMATION_REQUIRED,
        message="Microsoft operation requires confirmation.",
        details={"confirmation_id": info.confirmation_id},
    )
    response = _error_response(request.operation, error, audit_id=audit_id, request=request, spec=spec)
    return response.model_copy(update={"confirmation": info, "requires_confirmation": True})


async def _validate_and_consume_confirmation(
    repository: Any, request: MicrosoftInvokeRequest, payload_hash: str
) -> Any:
    submitted = request.confirmation
    if submitted is None:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.CONFIRMATION_REQUIRED,
            message="Microsoft operation requires confirmation.",
        )
    confirmation = await repository.get_confirmation(submitted.confirmation_id)
    if confirmation is None:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.CONFIRMATION_REQUIRED,
            message="Microsoft confirmation was not found.",
            details={"confirmation_id": submitted.confirmation_id},
        )
    if (
        _get_attr(confirmation, "operation") != request.operation
        or _get_attr(confirmation, "connection_id") != request.connection_id
    ):
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.OPERATION_NOT_ALLOWED,
            message="Microsoft confirmation is not valid for this operation and connection.",
            details={"confirmation_id": submitted.confirmation_id},
        )
    stored_hash = str(_get_attr(confirmation, "payload_hash", ""))
    if submitted.payload_hash != payload_hash or stored_hash != payload_hash:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.PAYLOAD_HASH_MISMATCH,
            message="Microsoft confirmation payload hash does not match.",
            details={"confirmation_id": submitted.confirmation_id},
        )
    expires_at = _as_utc(_get_attr(confirmation, "expires_at"))
    if expires_at is None or expires_at <= datetime.now(UTC):
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.CONFIRMATION_EXPIRED,
            message="Microsoft confirmation has expired.",
            details={"confirmation_id": submitted.confirmation_id},
        )
    status = _enum_value(_get_attr(confirmation, "status"))
    if status == ConfirmationStatus.CONSUMED.value:
        raise MicrosoftConnectorError(
            code="CONFIRMATION_CONSUMED",
            message="Microsoft confirmation has already been consumed.",
            details={"confirmation_id": submitted.confirmation_id},
        )
    if status != ConfirmationStatus.APPROVED.value:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.CONFIRMATION_REQUIRED,
            message="Microsoft confirmation is not approved.",
            details={"confirmation_id": submitted.confirmation_id},
        )
    return await repository.consume_confirmation(submitted.confirmation_id)


def _payload_hash(request: MicrosoftInvokeRequest) -> str:
    try:
        return compute_invoke_payload_hash(params=request.params, body=request.body)
    except (TypeError, ValueError) as exc:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.INVALID_INPUT,
            message="Microsoft operation payload must be JSON serializable.",
        ) from exc


def _normalize_result(result: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(result, Mapping):
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.MICROSOFT_API_ERROR,
            message="Microsoft adapter returned an invalid result.",
        )
    return _sanitize(dict(result))


def _adapter_error(exc: Exception) -> MicrosoftConnectorError:
    response = getattr(exc, "response", None)
    status_code = getattr(response, "status_code", None) or getattr(exc, "status_code", None)
    if isinstance(exc, MicrosoftRateLimitError) or status_code == _HTTP_TOO_MANY_REQUESTS:
        return MicrosoftConnectorError(
            code=MicrosoftErrorCode.RATE_LIMITED,
            message="Microsoft API rate limit was exceeded.",
        )
    return MicrosoftConnectorError(
        code=MicrosoftErrorCode.MICROSOFT_API_ERROR,
        message="Microsoft API operation failed.",
        details={"exception_type": type(exc).__name__},
    )


def _error_response(
    operation: str,
    exc: MicrosoftConnectorError,
    *,
    audit_id: str | None = None,
    request: MicrosoftInvokeRequest | None = None,
    spec: OperationSpec | None = None,
) -> MicrosoftInvokeResponse:
    metadata: dict[str, Any] = {}
    if exc.code == MicrosoftErrorCode.MISSING_PERMISSION.value:
        missing_scopes = exc.details.get("missing_scopes", [])
        metadata["reconsent_required"] = True
        metadata["missing_scopes"] = missing_scopes if isinstance(missing_scopes, list) else []
    return MicrosoftInvokeResponse(
        operation=operation,
        ok=False,
        audit_id=audit_id,
        **_response_metadata(request=request, spec=spec),
        error=MicrosoftError(code=exc.code, message=_sanitize_text(exc.message), details=_sanitize(exc.details)),
        metadata=metadata,
    )


def _response_metadata(
    *, request: MicrosoftInvokeRequest | None = None, spec: OperationSpec | None = None
) -> dict[str, Any]:
    source = spec if spec is not None else request
    if source is None:
        return {}
    return {
        "service": _get_attr(source, "service"),
        "application": _get_attr(source, "application"),
        "api_family": _get_attr(source, "api_family"),
        "risk_level": _get_attr(source, "risk_level"),
    }


def _confirmation_info(confirmation: Any, *, message: str | None = None) -> MicrosoftConfirmationInfo:
    return MicrosoftConfirmationInfo(
        confirmation_id=str(_get_attr(confirmation, "confirmation_id")),
        status=_get_attr(confirmation, "status"),
        payload_hash=str(_get_attr(confirmation, "payload_hash")),
        expires_at=_get_attr(confirmation, "expires_at"),
        approved_at=_get_attr(confirmation, "approved_at"),
        consumed_at=_get_attr(confirmation, "consumed_at"),
        message=message,
    )


def _safe_context(request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return sanitize_context(request.context.model_dump(mode="json") if request.context is not None else {})


def _sanitize(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _REDACTED if _is_sensitive_key(str(key)) else _sanitize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    if isinstance(value, tuple):
        return [_sanitize(item) for item in value]
    if isinstance(value, str):
        return _sanitize_text(value)
    return value


def _sanitize_text(value: str) -> str:
    return _SENSITIVE_TEXT_PATTERN.sub(lambda match: f"{match.group(1)}{_REDACTED}", value)


def _is_sensitive_key(key: str) -> bool:
    normalized = _CAMEL_CASE_BOUNDARY_PATTERN.sub("_", key.strip())
    normalized = re.sub(r"[^a-zA-Z0-9]+", "_", normalized).strip("_").lower()
    if "expires" in normalized:
        return False
    return any(part == normalized or normalized.endswith(f"_{part}") for part in _SENSITIVE_KEY_PARTS)


def _get_attr(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)


def _connection_metadata(connection: Any) -> Mapping[str, Any]:
    metadata = _get_attr(connection, "metadata_")
    if not isinstance(metadata, Mapping):
        metadata = _get_attr(connection, "metadata", {})
    return metadata if isinstance(metadata, Mapping) else {}


def _resolved_connection_metadata(connection: Any, settings: MicrosoftConnectorSettings) -> Mapping[str, Any]:
    """Connection metadata with the deployment's Dataverse environment filled in.

    Connection metadata wins so a tenant with several Dataverse environments can pin one
    per connection; the setting is the fallback for the ordinary single-environment case,
    which otherwise has nowhere to record the origin at all.
    """
    metadata = dict(_connection_metadata(connection))
    if not metadata.get("environment_url") and settings.dataverse_environment_url:
        metadata["environment_url"] = settings.dataverse_environment_url
    return metadata


def _resource_scope(spec: OperationSpec, metadata: Mapping[str, Any]) -> str | None:
    """Resolve the token audience for this operation's API family.

    A missing Dataverse environment surfaces here as INVALID_INPUT naming the setting,
    rather than as the 401 the caller would otherwise get from a Graph-audience token
    hitting a Dataverse host.
    """
    try:
        return resource_scope_for(spec.api_family, environment_url=metadata.get("environment_url"))
    except ValueError as exc:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.INVALID_INPUT,
            message=str(exc),
            details={"operation": spec.operation, "api_family": _enum_value(spec.api_family)},
        ) from exc


def _enum_value(value: Any) -> Any:
    return getattr(value, "value", value)


def _as_utc(value: Any) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


__all__ = ["configure_repository_factory", "invoke_microsoft_operation", "reset_repository_factory"]
