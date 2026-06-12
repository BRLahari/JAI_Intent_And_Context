"""Pydantic/SQLModel schemas for RBAC audit logs."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import Any
from uuid import UUID  # noqa: TC003

from pydantic import ConfigDict, field_validator
from sqlmodel import Field, SQLModel

SUPPORTED_AUDIT_ACTIONS = frozenset(
    {
        "GroupCreated",
        "GroupUpdated",
        "GroupDisabled",
        "MemberAdded",
        "MemberRemoved",
        "MemberRoleChanged",
        "PermissionGranted",
        "PermissionRevoked",
        "WorkflowAssignedToGroup",
        "WorkflowRemovedFromGroup",
        "WorkflowDistributed",
        "WorkflowDistributionTargetCreated",
        "AdminViewedWorkflow",
        "AdminViewedWorkflowMessages",
        "AdminViewedWorkflowLogs",
        "AdminViewedWorkflowHistory",
    }
)


class _RbacSchema(SQLModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True, populate_by_name=True)


class AuditCreateRequest(_RbacSchema):
    """Service-facing request object for recording an RBAC audit event."""

    actor_user_id: UUID
    action: str
    object_type: str
    object_id: UUID | None = None
    group_id: UUID | None = None
    target_user_id: UUID | None = None
    metadata_: dict[str, Any] | None = Field(default=None, alias="metadata")

    @field_validator("action")
    @classmethod
    def validate_action(cls, value: str) -> str:
        if value not in SUPPORTED_AUDIT_ACTIONS:
            msg = f"Unsupported RBAC audit action: {value}"
            raise ValueError(msg)
        return value

    @field_validator("object_type")
    @classmethod
    def normalize_object_type(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            msg = "object_type must not be empty."
            raise ValueError(msg)
        return normalized


class AuditUpdateRequest(_RbacSchema):
    """Placeholder update contract; audit logs are append-only."""

    metadata_: dict[str, Any] | None = Field(default=None, alias="metadata")


class AuditListRequest(_RbacSchema):
    """Query-style filters for listing RBAC audit events."""

    group_id: UUID | None = None
    actor_user_id: UUID | None = None
    target_user_id: UUID | None = None
    action: str | None = None
    object_type: str | None = None
    object_id: UUID | None = None
    limit: int = Field(default=100, ge=1, le=500)
    offset: int = Field(default=0, ge=0)

    @field_validator("action")
    @classmethod
    def validate_optional_action(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return AuditCreateRequest.validate_action(value)


class AuditDetailRequest(_RbacSchema):
    """Request object for retrieving one RBAC audit event."""

    audit_log_id: UUID


class AuditLogResponse(_RbacSchema):
    """RBAC audit event response."""

    id: UUID
    actor_user_id: UUID
    actor_username: str | None = None
    action: str
    object_type: str
    object_id: UUID | None = None
    group_id: UUID | None = None
    group_name: str | None = None
    target_user_id: UUID | None = None
    target_username: str | None = None
    metadata_: dict[str, Any] | None = Field(default=None, alias="metadata")
    created_at: datetime


class AuditCreateResponse(AuditLogResponse):
    """Response returned after recording an audit event."""


class AuditUpdateResponse(AuditLogResponse):
    """Response shape reserved for future append-only audit annotations."""


class AuditListResponse(_RbacSchema):
    """Response envelope for RBAC audit list results."""

    items: list[AuditLogResponse]
    total: int | None = Field(default=None, ge=0)
    limit: int = Field(default=100, ge=1)
    offset: int = Field(default=0, ge=0)


class AuditDetailResponse(AuditLogResponse):
    """Detailed RBAC audit event response."""
