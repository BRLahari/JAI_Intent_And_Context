from __future__ import annotations

import pytest
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings
from pydantic import SecretStr, ValidationError


@pytest.fixture(autouse=True)
def clear_microsoft_connector_env(monkeypatch: pytest.MonkeyPatch) -> None:
    env_vars = (
        "LANGFLOW_MICROSOFT_CONNECTOR_ENABLED",
        "LANGFLOW_MICROSOFT_CONNECTOR_MODE",
        "LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY",
        "LANGFLOW_MICROSOFT_CLIENT_ID",
        "LANGFLOW_MICROSOFT_CLIENT_SECRET",
        "LANGFLOW_MICROSOFT_TENANT_MODE",
        "LANGFLOW_MICROSOFT_TENANT_ID",
        "LANGFLOW_MICROSOFT_REDIRECT_URI",
        "LANGFLOW_MICROSOFT_ALLOWED_TENANTS",
        "LANGFLOW_MICROSOFT_BLOCKED_TENANTS",
        "LANGFLOW_MICROSOFT_CONFIRMATION_TTL_SECONDS",
        "LANGFLOW_MICROSOFT_DESTRUCTIVE_OPERATIONS_ENABLED",
        "LANGFLOW_MICROSOFT_HTTP_TIMEOUT_SECONDS",
    )
    for env_var in env_vars:
        monkeypatch.delenv(env_var, raising=False)


def test_reads_supported_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_ENABLED", "true")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "live")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY", "internal-secret")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CLIENT_ID", "client-id")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CLIENT_SECRET", "oauth-secret")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_TENANT_MODE", "tenant")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_TENANT_ID", "tenant-id")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_REDIRECT_URI", "https://example.test/oauth/callback")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_ALLOWED_TENANTS", "tenant-a, tenant-b,, tenant-c ")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_BLOCKED_TENANTS", "blocked-a,blocked-b")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONFIRMATION_TTL_SECONDS", "900")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_DESTRUCTIVE_OPERATIONS_ENABLED", "true")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_HTTP_TIMEOUT_SECONDS", "12.5")

    settings = MicrosoftConnectorSettings()

    assert settings.connector_enabled is True
    assert settings.connector_mode == "live"
    assert isinstance(settings.connector_internal_api_key, SecretStr)
    assert settings.connector_internal_api_key.get_secret_value() == "internal-secret"
    assert settings.client_id == "client-id"
    assert isinstance(settings.client_secret, SecretStr)
    assert settings.client_secret.get_secret_value() == "oauth-secret"
    assert settings.tenant_mode == "tenant"
    assert settings.tenant_id == "tenant-id"
    assert settings.redirect_uri == "https://example.test/oauth/callback"
    assert settings.allowed_tenants == ("tenant-a", "tenant-b", "tenant-c")
    assert settings.blocked_tenants == ("blocked-a", "blocked-b")
    assert settings.confirmation_ttl_seconds == 900
    assert settings.destructive_operations_enabled is True
    assert settings.http_timeout_seconds == 12.5


@pytest.mark.parametrize(
    ("field_name", "kwargs"),
    [
        ("client_id", {"client_id": None}),
        ("client_secret", {"client_secret": None}),
        ("redirect_uri", {"redirect_uri": None}),
        ("tenant_id", {"tenant_mode": "tenant", "tenant_id": None}),
    ],
)
def test_live_mode_requires_oauth_fields(field_name: str, kwargs: dict[str, object]) -> None:
    values = {
        "connector_mode": "live",
        "client_id": "client-id",
        "client_secret": "oauth-secret",
        "redirect_uri": "https://example.test/oauth/callback",
        **kwargs,
    }

    with pytest.raises(ValidationError) as exc_info:
        MicrosoftConnectorSettings(**values)

    assert field_name in str(exc_info.value)


def test_mock_mode_does_not_require_oauth_fields() -> None:
    settings = MicrosoftConnectorSettings(connector_mode="mock")

    assert settings.client_id is None
    assert settings.client_secret is None
    assert settings.redirect_uri is None
    assert settings.destructive_operations_enabled is False


def test_secrets_are_redacted_in_repr_and_model_dump() -> None:
    settings = MicrosoftConnectorSettings(
        connector_internal_api_key="internal-secret",
        client_secret="oauth-secret",  # noqa: S106
    )

    rendered = repr(settings)
    dumped = settings.model_dump()
    json_dumped = settings.model_dump(mode="json")

    assert "internal-secret" not in rendered
    assert "oauth-secret" not in rendered
    assert "internal-secret" not in str(dumped)
    assert "oauth-secret" not in str(dumped)
    assert "internal-secret" not in str(json_dumped)
    assert "oauth-secret" not in str(json_dumped)
    assert dumped["connector_internal_api_key"] == "*" * 10
    assert dumped["client_secret"] == "*" * 10
