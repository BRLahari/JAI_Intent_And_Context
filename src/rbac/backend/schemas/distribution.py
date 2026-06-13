"""Pydantic/SQLModel schemas for RBAC workflow distribution."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from uuid import UUID  # noqa: TC003

from pydantic import ConfigDict, field_validator, model_validator
from sqlmodel import Field, SQLModel

from rbac.backend.constants import (
    DISTRIBUTION_MODE_COPY,
    DISTRIBUTION_STATUS_FAILED,
    DISTRIBUTION_STATUS_SKIPPED,
    DISTRIBUTION_STATUS_SUCCESS,
)

SUPPORTED_DISTRIBUTION_MODES = frozenset({DISTRIBUTION_MODE_COPY})
SUPPORTED_DISTRIBUTION_STATUSES = frozenset(
    {DISTRIBUTION_STATUS_SUCCESS, DISTRIBUTION_STATUS_FAILED, DISTRIBUTION_STATUS_SKIPPED}
)


class _RbacSchema(SQLModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True, populate_by_name=True)


class DistributionCreateRequest(_RbacSchema):
    """Request payload for distributing a workflow to group members."""

    target_user_ids: list[UUID] | None = None
    all_active_members: bool = False
    mode: str = DISTRIBUTION_MODE_COPY
    sanitize_secrets: bool = True
    note: str | None = None
    auto_assign_source_to_group: bool = False

    @model_validator(mode="after")
    def validate_target_selection(self) -> DistributionCreateRequest:
        if self.all_active_members:
            if self.target_user_ids is not None:
                msg = "target_user_ids cannot be specified when all_active_members is true."
                raise ValueError(msg)
            return self
        if not self.target_user_ids:
            msg = "target_user_ids must contain at least one user unless all_active_members is true."
            raise ValueError(msg)
        return self

    @field_validator("sanitize_secrets", mode="before")
    @classmethod
    def force_sanitize_secrets(cls, _value: object) -> bool:
        return True

    @field_validator("target_user_ids")
    @classmethod
    def deduplicate_target_user_ids(cls, value: list[UUID] | None) -> list[UUID] | None:
        if value is None:
            return None
        return list(dict.fromkeys(value))

    @field_validator("mode")
    @classmethod
    def validate_mode(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in SUPPORTED_DISTRIBUTION_MODES:
            msg = f"Unsupported distribution mode: {value}"
            raise ValueError(msg)
        return normalized


class DistributionUpdateRequest(_RbacSchema):
    """Request payload for mutable distribution metadata."""

    note: str | None = None


class DistributionListRequest(_RbacSchema):
    """Query-style filters for listing workflow distributions."""

    group_id: UUID
    source_flow_id: UUID | None = None
    distributed_by: UUID | None = None
    status: str | None = None
    limit: int | None = Field(default=None, ge=1, le=500)
    offset: int = Field(default=0, ge=0)

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().upper()
        if normalized not in SUPPORTED_DISTRIBUTION_STATUSES:
            msg = f"Unsupported distribution status: {value}"
            raise ValueError(msg)
        return normalized


class DistributionDetailRequest(_RbacSchema):
    """Request object for retrieving a distribution batch."""

    group_id: UUID
    distribution_id: UUID
    include_targets: bool = True


class DistributionTargetResponse(_RbacSchema):
    """Target-level status for a distribution recipient."""

    id: UUID
    distribution_id: UUID
    target_user_id: UUID
    target_username: str | None = None
    target_email: str | None = None
    target_flow_id: UUID | None = None
    status: str
    error: str | None = None
    created_at: datetime

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in SUPPORTED_DISTRIBUTION_STATUSES:
            msg = f"Unsupported distribution target status: {value}"
            raise ValueError(msg)
        return normalized


class DistributionResponse(_RbacSchema):
    """Distribution batch response with per-target statuses."""

    id: UUID
    source_flow_id: UUID | None = None
    source_flow_name: str | None = None
    source_owner_id: UUID
    source_owner_username: str | None = None
    group_id: UUID
    group_name: str | None = None
    distributed_by: UUID
    distributed_by_username: str | None = None
    mode: str
    sanitize_secrets: bool
    note: str | None = None
    created_at: datetime
    targets: list[DistributionTargetResponse] = Field(default_factory=list)


class DistributionCreateResponse(DistributionResponse):
    """Response returned after distributing a workflow."""


class DistributionUpdateResponse(DistributionResponse):
    """Response returned after updating distribution metadata."""


class DistributionListResponse(_RbacSchema):
    """Response envelope for distribution list results."""

    items: list[DistributionResponse]
    total: int | None = Field(default=None, ge=0)
    limit: int | None = Field(default=None, ge=1)
    offset: int = Field(default=0, ge=0)


class DistributionDetailResponse(DistributionResponse):
    """Detailed distribution response."""
