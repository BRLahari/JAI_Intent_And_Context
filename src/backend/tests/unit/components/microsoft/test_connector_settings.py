"""Tests for Microsoft connector environment settings."""

from __future__ import annotations

import pytest
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings
from pydantic import ValidationError


def test_mock_mode_validation_does_not_require_live_oauth_secrets() -> None:
    settings = MicrosoftConnectorSettings(
        connector_enabled=True,
        connector_mode="mock",
        client_id=None,
        client_secret=None,
        redirect_uri=None,
    )

    assert settings.connector_enabled is True
    assert settings.connector_mode == "mock"
    assert settings.client_id is None
    assert settings.client_secret is None
    assert settings.redirect_uri is None


def test_live_mode_validation_requires_oauth_fields() -> None:
    with pytest.raises(ValidationError) as exc_info:
        MicrosoftConnectorSettings(connector_mode="live", client_id=None, client_secret=None, redirect_uri=None)

    error_text = str(exc_info.value)
    assert "client_id" in error_text
    assert "client_secret" in error_text
    assert "redirect_uri" in error_text


def test_live_mode_validation_requires_tenant_id_for_single_tenant_mode() -> None:
    with pytest.raises(ValidationError) as exc_info:
        MicrosoftConnectorSettings(
            connector_mode="live",
            client_id="client-id",
            client_secret="client-secret",  # noqa: S106
            tenant_mode="tenant",
            redirect_uri="https://example.test/oauth/callback",
        )

    assert "tenant_id" in str(exc_info.value)


def test_live_mode_validation_accepts_complete_oauth_settings() -> None:
    settings = MicrosoftConnectorSettings(
        connector_mode="live",
        client_id="client-id",
        client_secret="client-secret",  # noqa: S106
        tenant_mode="tenant",
        tenant_id="tenant-id",
        redirect_uri="https://example.test/oauth/callback",
    )

    assert settings.connector_mode == "live"
    assert settings.client_secret is not None
    assert settings.client_secret.get_secret_value() == "client-secret"


def test_settings_repr_and_dumps_redact_secret_values() -> None:
    client_secret = "super-sensitive-client-secret"  # noqa: S105
    internal_api_key = "super-sensitive-internal-key"

    settings = MicrosoftConnectorSettings(
        connector_enabled=True,
        connector_mode="mock",
        connector_internal_api_key=internal_api_key,
        client_secret=client_secret,
    )

    logging_safe_strings = [repr(settings), str(settings.model_dump()), settings.model_dump_json()]

    for safe_value in logging_safe_strings:
        assert client_secret not in safe_value
        assert internal_api_key not in safe_value
