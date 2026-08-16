"""Settings for the Microsoft connector service.

This module intentionally lives in ``lfx`` and does not import ``langflow.*`` so
connector configuration can be shared by runtime code without depending on the
backend package.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, SecretStr, field_serializer, field_validator, model_validator
from pydantic_settings import BaseSettings, EnvSettingsSource, PydanticBaseSettingsSource, SettingsConfigDict
from typing_extensions import override

ConnectorMode = Literal["mock", "live"]
TenantMode = Literal["common", "organizations", "tenant"]

_REDACTED_SECRET = "*" * 10


def _parse_csv(value: Any) -> tuple[str, ...]:
    """Parse a comma-separated setting into a clean tuple of values."""
    if value is None or value == "":
        return ()
    if isinstance(value, str):
        return tuple(item for item in (part.strip() for part in value.split(",")) if item)
    if isinstance(value, (list, tuple, set)):
        return tuple(str(item).strip() for item in value if str(item).strip())
    return (str(value).strip(),) if str(value).strip() else ()


def _is_blank_secret(value: SecretStr | str | None) -> bool:
    if value is None:
        return True
    if isinstance(value, SecretStr):
        return value.get_secret_value().strip() == ""
    return str(value).strip() == ""


class _MicrosoftConnectorEnvSource(EnvSettingsSource):
    """Env source that accepts comma-separated tenant allow/block lists."""

    @override
    def prepare_field_value(self, field_name: str, field: Any, value: Any, value_is_complex: bool) -> Any:  # type: ignore[misc]
        if field_name in {"allowed_tenants", "blocked_tenants"}:
            return _parse_csv(value)
        return super().prepare_field_value(field_name, field, value, value_is_complex)


class MicrosoftConnectorSettings(BaseSettings):
    """Configuration for Microsoft connector OAuth and execution mode."""

    model_config = SettingsConfigDict(
        validate_assignment=True,
        extra="ignore",
        env_prefix="LANGFLOW_MICROSOFT_",
        hide_input_in_errors=True,
    )

    connector_enabled: bool = False
    connector_mode: ConnectorMode = "mock"
    connector_internal_api_key: SecretStr | None = Field(default=None, repr=False)
    oauth_state_secret: SecretStr | None = Field(default=None, repr=False)

    client_id: str | None = None
    client_secret: SecretStr | None = Field(default=None, repr=False)
    tenant_mode: TenantMode = "common"
    tenant_id: str | None = None
    redirect_uri: str | None = None
    allowed_tenants: tuple[str, ...] = Field(default_factory=tuple)
    blocked_tenants: tuple[str, ...] = Field(default_factory=tuple)

    # Dataverse addresses the customer's own environment origin rather than a fixed
    # Microsoft hostname, and that origin is also the token audience. It is deployment
    # configuration, not a per-call argument: letting a payload choose it would let a
    # flow point the user's credentials at an arbitrary host. Connection metadata may
    # still override it for tenants running more than one environment.
    dataverse_environment_url: str | None = None

    confirmation_ttl_seconds: int = Field(default=600, gt=0)
    destructive_operations_enabled: bool = False
    oauth_state_ttl_seconds: int = Field(default=600, gt=0)
    http_timeout_seconds: float = Field(default=30.0, gt=0)

    @field_validator("client_id", "tenant_id", "redirect_uri", "dataverse_environment_url", mode="before")
    @classmethod
    def _blank_strings_to_none(cls, value: Any) -> Any:
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value

    @field_validator("connector_internal_api_key", "oauth_state_secret", "client_secret", mode="before")
    @classmethod
    def _blank_secrets_to_none(cls, value: Any) -> Any:
        if _is_blank_secret(value):
            return None
        return value

    @field_validator("allowed_tenants", "blocked_tenants", mode="before")
    @classmethod
    def _parse_tenant_lists(cls, value: Any) -> tuple[str, ...]:
        return _parse_csv(value)

    @field_serializer("connector_internal_api_key", "oauth_state_secret", "client_secret", when_used="always")
    def _serialize_secret(self, value: SecretStr | None) -> str | None:
        """Keep dumps/logging redacted while retaining SecretStr field access."""
        if value is None:
            return None
        return _REDACTED_SECRET

    @model_validator(mode="after")
    def _validate_live_oauth_settings(self) -> MicrosoftConnectorSettings:
        if self.connector_mode != "live":
            return self

        missing_fields: list[str] = []
        if not self.client_id:
            missing_fields.append("client_id")
        if _is_blank_secret(self.client_secret):
            missing_fields.append("client_secret")
        if not self.redirect_uri:
            missing_fields.append("redirect_uri")
        if self.tenant_mode == "tenant" and not self.tenant_id:
            missing_fields.append("tenant_id")

        if missing_fields:
            msg = f"Microsoft connector live mode requires: {', '.join(missing_fields)}"
            raise ValueError(msg)
        return self

    @classmethod
    @override
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (init_settings, _MicrosoftConnectorEnvSource(settings_cls), dotenv_settings, file_secret_settings)


__all__ = ["ConnectorMode", "MicrosoftConnectorSettings", "TenantMode"]
