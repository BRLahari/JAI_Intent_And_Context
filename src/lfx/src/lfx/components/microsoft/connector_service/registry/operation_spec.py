"""Operation specification model for the Microsoft connector registry."""

from pydantic import BaseModel, ConfigDict, Field, model_validator

from lfx.components.microsoft._shared.api_family import ApiFamily, ServiceName
from lfx.components.microsoft._shared.operation_phase import OperationPhase
from lfx.components.microsoft._shared.risk import RiskLevel


class OperationSpec(BaseModel):
    """Stable metadata describing an invokable Microsoft connector operation."""

    model_config = ConfigDict(frozen=True, extra="forbid", use_enum_values=True)

    operation: str
    application: str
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
    def validate_risk_policy(self) -> "OperationSpec":
        """Require explicit confirmation for high-risk operations."""
        if not self.required_scopes:
            msg = "Microsoft operations must declare at least one required scope"
            raise ValueError(msg)
        if self.risk_level in {RiskLevel.WRITE_HIGH, RiskLevel.DESTRUCTIVE} and not self.requires_confirmation:
            msg = "write_high and destructive Microsoft operations must require confirmation"
            raise ValueError(msg)
        return self
