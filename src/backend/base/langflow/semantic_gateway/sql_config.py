"""Deployment configuration for JAI Stage 3 SQL validation."""

from pydantic import Field, model_validator
from pydantic_settings import (
    BaseSettings,
    SettingsConfigDict,
)

from .sql_freshness import FreshnessConfig


class SQLValidationSettings(BaseSettings):

    model_config = SettingsConfigDict(
        env_prefix="JAI_SQL_VALIDATION_",
        case_sensitive=False,
        extra="forbid",
        frozen=True,
        validate_default=True,
    )

    # Result and SQL size limits.

    max_rows: int = Field(
        default=10000,
        ge=1,
        le=100000,
    )

    max_sql_length: int = Field(
        default=100000,
        ge=1,
        le=1000000,
    )

    max_sql_tokens: int = Field(
        default=20000,
        ge=1,
        le=100000,
    )

    max_parameters: int = Field(
        default=100,
        ge=0,
        le=1000,
    )

    # Query complexity limits.

    max_ast_nodes: int = Field(
        default=5000,
        ge=1,
        le=50000,
    )

    max_ast_depth: int = Field(
        default=100,
        ge=1,
        le=500,
    )

    max_selects: int = Field(
        default=50,
        ge=1,
        le=500,
    )

    max_joins: int = Field(
        default=20,
        ge=0,
        le=100,
    )

    max_ctes: int = Field(
        default=20,
        ge=0,
        le=100,
    )

    max_subqueries: int = Field(
        default=30,
        ge=0,
        le=200,
    )

    max_set_operations: int = Field(
        default=20,
        ge=0,
        le=100,
    )

    # Parameter resource limits.

    max_parameter_bytes: int = Field(
        default=65536,
        ge=1,
        le=1048576,
    )

    max_total_parameter_bytes: int = Field(
        default=1048576,
        ge=1,
        le=16777216,
    )

    # Expression resource limits.

    max_numeric_literal_chars: int = Field(
        default=256,
        ge=1,
        le=4096,
    )

    max_numeric_exponent: int = Field(
        default=1000,
        ge=1,
        le=10000,
    )

    max_power_exponent: int = Field(
        default=1000,
        ge=1,
        le=100000,
    )

    max_window_offset: int = Field(
        default=10000,
        ge=0,
        le=1000000,
    )

    # Approval and freshness limits.

    approval_ttl_seconds: int = Field(
        default=300,
        ge=1,
        le=3600,
    )

    max_metadata_age_seconds: int = Field(
        default=300,
        ge=1,
        le=86400,
    )

    max_authorization_age_seconds: int = Field(
        default=60,
        ge=1,
        le=3600,
    )

    max_clock_skew_seconds: int = Field(
        default=5,
        ge=0,
        le=30,
    )

    @model_validator(mode="after")
    def validate_configuration(self):

        if (
            self.max_parameter_bytes
            > self.max_total_parameter_bytes
        ):
            raise ValueError(
                "Individual parameter limit exceeds total limit"
            )

        return self

    def freshness_config(self) -> FreshnessConfig:

        return FreshnessConfig(
            max_metadata_age_seconds=(
                self.max_metadata_age_seconds
            ),
            max_authorization_age_seconds=(
                self.max_authorization_age_seconds
            ),
            max_clock_skew_seconds=(
                self.max_clock_skew_seconds
            ),
        )

    def policy_limits(self) -> dict[str, int]:

        return self.model_dump(
            exclude={
                "max_metadata_age_seconds",
                "max_authorization_age_seconds",
                "max_clock_skew_seconds",
            }
        )


def load_sql_validation_settings() -> SQLValidationSettings:
    """Load validated deployment settings.

    Invalid configuration must prevent Stage 3 initialization.
    Never silently fall back to permissive settings.
    """

    return SQLValidationSettings()
