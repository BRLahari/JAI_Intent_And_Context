"""Operation specification model for the Microsoft connector registry."""

import re
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from lfx.components.microsoft._shared.api_family import ApiFamily, ServiceName
from lfx.components.microsoft._shared.operation_phase import OperationPhase
from lfx.components.microsoft._shared.risk import RiskLevel
from lfx.components.microsoft._shared.schemas import MicrosoftOperationMetadata

_SECRET_FIELD_NAMES = frozenset({"client_secret", "access_token", "refresh_token", "connector_api_key"})


def _contains_secret_field(fields: tuple[str, ...]) -> bool:
    """Return whether public field metadata contains secret-bearing field names."""
    return any(field in _SECRET_FIELD_NAMES for field in fields)


class OperationSpec(BaseModel):
    """Stable metadata describing an invokable Microsoft connector operation."""

    model_config = ConfigDict(frozen=True, extra="forbid", use_enum_values=True)

    operation: str
    application: str
    display_name: str
    service: ServiceName
    api_family: ApiFamily
    risk_level: RiskLevel
    phase: OperationPhase
    required_scopes: tuple[str, ...]
    description: str
    supports_mock: bool = True
    requires_confirmation: bool = False
    request_fields: tuple[str, ...] = Field(default_factory=tuple)
    response_fields: tuple[str, ...] = Field(default_factory=tuple)

    @model_validator(mode="after")
    def validate_risk_policy(self) -> Self:
        """Require explicit confirmation for high-risk operations and stable metadata."""
        if re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", self.application) is None:
            msg = "application must be a snake_case machine value"
            raise ValueError(msg)
        if not self.required_scopes:
            msg = "Microsoft operations must declare at least one required scope"
            raise ValueError(msg)
        if self.risk_level in {RiskLevel.WRITE_HIGH, RiskLevel.DESTRUCTIVE} and not self.requires_confirmation:
            msg = "write_high and destructive Microsoft operations must require confirmation"
            raise ValueError(msg)
        if _contains_secret_field(self.request_fields) or _contains_secret_field(self.response_fields):
            msg = "Microsoft operation metadata must not expose secret fields"
            raise ValueError(msg)
        return self

    def to_metadata(self) -> MicrosoftOperationMetadata:
        """Return the public, application-level metadata contract for this operation."""
        return MicrosoftOperationMetadata.model_validate(self.model_dump())
