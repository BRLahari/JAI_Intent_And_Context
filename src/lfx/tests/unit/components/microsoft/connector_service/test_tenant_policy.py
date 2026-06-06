from __future__ import annotations

import pytest
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings
from lfx.components.microsoft.connector_service.tenant_policy import is_tenant_allowed, validate_tenant_or_raise


def _settings(
    *, allowed_tenants: tuple[str, ...] = (), blocked_tenants: tuple[str, ...] = ()
) -> MicrosoftConnectorSettings:
    return MicrosoftConnectorSettings(allowed_tenants=allowed_tenants, blocked_tenants=blocked_tenants)


@pytest.mark.parametrize("tenant_id", ["tenant-a", " TENANT-A ", "Tenant-A"])
def test_is_tenant_allowed_normalizes_tenant_ids(tenant_id: str) -> None:
    settings = _settings(allowed_tenants=(" tenant-a ",))

    assert is_tenant_allowed(tenant_id, settings)


def test_is_tenant_allowed_loads_settings_when_not_injected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_ALLOWED_TENANTS", "tenant-a")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_BLOCKED_TENANTS", "tenant-b")

    assert is_tenant_allowed("TENANT-A")
    assert not is_tenant_allowed("tenant-b")


def test_blocklist_takes_precedence_over_allowlist() -> None:
    settings = _settings(allowed_tenants=("tenant-a",), blocked_tenants=("TENANT-A",))

    assert not is_tenant_allowed(" tenant-a ", settings)

    with pytest.raises(MicrosoftConnectorError) as exc_info:
        validate_tenant_or_raise(" tenant-a ", settings)

    assert exc_info.value.code == MicrosoftErrorCode.TENANT_NOT_ALLOWED.value


def test_empty_allowlist_allows_non_blocked_tenants() -> None:
    settings = _settings(blocked_tenants=("tenant-a",))

    assert is_tenant_allowed("tenant-b", settings)
    assert not is_tenant_allowed("tenant-a", settings)


def test_non_empty_allowlist_rejects_unlisted_tenant() -> None:
    settings = _settings(allowed_tenants=("tenant-a",))

    assert not is_tenant_allowed("tenant-b", settings)

    with pytest.raises(MicrosoftConnectorError) as exc_info:
        validate_tenant_or_raise("tenant-b", settings)

    assert exc_info.value.code == MicrosoftErrorCode.TENANT_NOT_ALLOWED.value
    assert exc_info.value.details == {"tenant_id": "tenant-b"}


@pytest.mark.parametrize("tenant_id", [None, "", " \n\t "])
def test_missing_tenant_id_is_rejected_with_controlled_error(tenant_id: str | None) -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        is_tenant_allowed(tenant_id, _settings())

    assert exc_info.value.code == MicrosoftErrorCode.TENANT_NOT_ALLOWED.value
    assert "required" in exc_info.value.message
