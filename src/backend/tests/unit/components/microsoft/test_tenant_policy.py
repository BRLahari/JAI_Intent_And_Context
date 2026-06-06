"""Tests for Microsoft connector tenant policy enforcement."""

from __future__ import annotations

import pytest
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings
from lfx.components.microsoft.connector_service.tenant_policy import is_tenant_allowed, validate_tenant_or_raise


def test_empty_allowlist_allows_unblocked_tenants() -> None:
    settings = MicrosoftConnectorSettings(
        connector_mode="mock", allowed_tenants=(), blocked_tenants=("blocked-tenant",)
    )

    assert is_tenant_allowed("tenant-a", settings) is True
    assert is_tenant_allowed(" BLOCKED-TENANT ", settings) is False


def test_allowlist_limits_tenants_case_insensitively() -> None:
    settings = MicrosoftConnectorSettings(
        connector_mode="mock", allowed_tenants=("tenant-a", "TENANT-B"), blocked_tenants=()
    )

    assert is_tenant_allowed(" Tenant-A ", settings) is True
    assert is_tenant_allowed("tenant-b", settings) is True
    assert is_tenant_allowed("tenant-c", settings) is False


def test_blocklist_takes_precedence_over_allowlist() -> None:
    settings = MicrosoftConnectorSettings(
        connector_mode="mock",
        allowed_tenants=("tenant-a", "tenant-b"),
        blocked_tenants=("TENANT-A",),
    )

    assert is_tenant_allowed("tenant-a", settings) is False
    assert is_tenant_allowed("tenant-b", settings) is True


def test_validate_tenant_or_raise_uses_controlled_error_for_blocked_tenant() -> None:
    settings = MicrosoftConnectorSettings(
        connector_mode="mock", allowed_tenants=("tenant-a",), blocked_tenants=("tenant-a",)
    )

    with pytest.raises(MicrosoftConnectorError) as exc_info:
        validate_tenant_or_raise("tenant-a", settings)

    assert exc_info.value.code == MicrosoftErrorCode.TENANT_NOT_ALLOWED
    assert exc_info.value.details == {"tenant_id": "tenant-a"}


@pytest.mark.parametrize("tenant_id", [None, "", "   "])
def test_missing_tenant_raises_controlled_error(tenant_id: str | None) -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        is_tenant_allowed(
            tenant_id, MicrosoftConnectorSettings(connector_mode="mock", allowed_tenants=(), blocked_tenants=())
        )

    assert exc_info.value.code == MicrosoftErrorCode.TENANT_NOT_ALLOWED
