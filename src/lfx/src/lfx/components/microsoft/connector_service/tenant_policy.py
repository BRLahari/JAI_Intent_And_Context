"""Tenant policy helpers for the Microsoft connector service."""

from __future__ import annotations

from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings


def _raise_tenant_not_allowed(tenant_id: str | None, message: str) -> None:
    details: dict[str, str] = {}
    if tenant_id is not None:
        details["tenant_id"] = tenant_id.strip()
    raise MicrosoftConnectorError(
        code=MicrosoftErrorCode.TENANT_NOT_ALLOWED,
        message=message,
        details=details,
    )


def _normalize_tenant_id(tenant_id: str | None) -> str:
    if tenant_id is None:
        _raise_tenant_not_allowed(tenant_id, "Microsoft connector tenant ID is required.")

    normalized_tenant_id = str(tenant_id).strip().casefold()
    if not normalized_tenant_id:
        _raise_tenant_not_allowed(tenant_id, "Microsoft connector tenant ID is required.")
    return normalized_tenant_id


def _normalize_tenant_list(tenant_ids: tuple[str, ...]) -> set[str]:
    return {normalized for tenant_id in tenant_ids if (normalized := str(tenant_id).strip().casefold())}


def is_tenant_allowed(tenant_id: str | None, settings: MicrosoftConnectorSettings | None = None) -> bool:
    """Return whether ``tenant_id`` is allowed by the Microsoft connector policy.

    Policy is loaded from ``MicrosoftConnectorSettings`` unless a settings
    object is supplied. Tenant IDs are trimmed and compared case-insensitively.
    The blocklist takes precedence over the allowlist; an empty allowlist allows
    every tenant that is not blocked.

    Raises:
        MicrosoftConnectorError: If ``tenant_id`` is missing or empty.
    """
    normalized_tenant_id = _normalize_tenant_id(tenant_id)
    settings = MicrosoftConnectorSettings() if settings is None else settings

    blocked_tenants = _normalize_tenant_list(settings.blocked_tenants)
    if normalized_tenant_id in blocked_tenants:
        return False

    allowed_tenants = _normalize_tenant_list(settings.allowed_tenants)
    return not allowed_tenants or normalized_tenant_id in allowed_tenants


def validate_tenant_or_raise(tenant_id: str | None, settings: MicrosoftConnectorSettings | None = None) -> None:
    """Validate that ``tenant_id`` is allowed by the Microsoft connector policy.

    Raises:
        MicrosoftConnectorError: If ``tenant_id`` is missing, empty, blocked, or
            not present in a non-empty allowlist.
    """
    if is_tenant_allowed(tenant_id, settings):
        return

    _raise_tenant_not_allowed(tenant_id, "Microsoft connector tenant is not allowed.")


__all__ = ["is_tenant_allowed", "validate_tenant_or_raise"]
