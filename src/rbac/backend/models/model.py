"""SQLModel table definitions for RBAC V1."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import JSON, Boolean, DateTime, Index, Text, UniqueConstraint
from sqlmodel import Column, Field, SQLModel, func

from rbac.backend.constants import DISTRIBUTION_MODE_COPY


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Role(SQLModel, table=True):  # type: ignore[call-arg]
    """Role catalog for RBAC memberships."""

    __tablename__ = "role"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    name: str = Field(unique=True, nullable=False)
    description: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    is_system: bool = Field(default=True, sa_column=Column(Boolean, nullable=False, default=True))
    is_active: bool = Field(default=True, sa_column=Column(Boolean, nullable=False, default=True))
    created_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), nullable=False),
    )
    updated_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False),
    )


class UserGroup(SQLModel, table=True):  # type: ignore[call-arg]
    """User group; distinct from folders/projects."""

    __tablename__ = "user_group"
    __table_args__ = (Index("ix_user_group_name", "name"), UniqueConstraint("name", name="uq_user_group_name"))

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    name: str = Field(nullable=False)
    description: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    is_enabled: bool = Field(default=True, sa_column=Column(Boolean, nullable=False, default=True))
    created_by: UUID = Field(foreign_key="user.id", nullable=False)
    created_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), nullable=False),
    )
    updated_by: UUID | None = Field(default=None, foreign_key="user.id", nullable=True)
    updated_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False),
    )
    disabled_by: UUID | None = Field(default=None, foreign_key="user.id", nullable=True)
    disabled_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))


class UserGroupMembership(SQLModel, table=True):  # type: ignore[call-arg]
    """A user's active or historical membership in a user group."""

    __tablename__ = "user_group_membership"
    __table_args__ = (UniqueConstraint("group_id", "user_id", name="uq_user_group_membership_group_user"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    group_id: UUID = Field(foreign_key="user_group.id", index=True, nullable=False)
    user_id: UUID = Field(foreign_key="user.id", index=True, nullable=False)
    role_id: UUID = Field(foreign_key="role.id", index=True, nullable=False)
    is_active: bool = Field(default=True, sa_column=Column(Boolean, nullable=False, default=True, index=True))
    added_by: UUID = Field(foreign_key="user.id", nullable=False)
    added_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), nullable=False),
    )
    removed_by: UUID | None = Field(default=None, foreign_key="user.id", nullable=True)
    removed_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))
    updated_by: UUID | None = Field(default=None, foreign_key="user.id", nullable=True)
    updated_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False),
    )


class UserGroupPermission(SQLModel, table=True):  # type: ignore[call-arg]
    """Object/action permission attached to a user group."""

    __tablename__ = "user_group_permission"
    __table_args__ = (
        UniqueConstraint("group_id", "object_type", "action", name="uq_user_group_permission_group_object_action"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    group_id: UUID = Field(foreign_key="user_group.id", index=True, nullable=False)
    object_type: str = Field(index=True, nullable=False)
    action: str = Field(index=True, nullable=False)
    is_enabled: bool = Field(default=True, sa_column=Column(Boolean, nullable=False, default=True))
    created_by: UUID = Field(foreign_key="user.id", nullable=False)
    created_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), nullable=False),
    )
    updated_by: UUID | None = Field(default=None, foreign_key="user.id", nullable=True)
    updated_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False),
    )


class WorkflowGroupAssignment(SQLModel, table=True):  # type: ignore[call-arg]
    """Assignment boundary between an owned workflow and a user group."""

    __tablename__ = "workflow_group_assignment"
    __table_args__ = (UniqueConstraint("flow_id", "group_id", name="uq_workflow_group_assignment_flow_group"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    flow_id: UUID = Field(foreign_key="flow.id", index=True, nullable=False)
    group_id: UUID = Field(foreign_key="user_group.id", index=True, nullable=False)
    assigned_by: UUID = Field(foreign_key="user.id", nullable=False)
    assigned_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), nullable=False),
    )
    is_active: bool = Field(default=True, sa_column=Column(Boolean, nullable=False, default=True, index=True))
    removed_by: UUID | None = Field(default=None, foreign_key="user.id", nullable=True)
    removed_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))


class FlowDistribution(SQLModel, table=True):  # type: ignore[call-arg]
    """Copy-style workflow distribution batch."""

    __tablename__ = "flow_distribution"
    __table_args__ = (Index("ix_flow_distribution_created_at", "created_at"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    source_flow_id: UUID | None = Field(default=None, foreign_key="flow.id", index=True, nullable=True)
    source_owner_id: UUID = Field(foreign_key="user.id", index=True, nullable=False)
    group_id: UUID = Field(foreign_key="user_group.id", index=True, nullable=False)
    distributed_by: UUID = Field(foreign_key="user.id", index=True, nullable=False)
    mode: str = Field(default=DISTRIBUTION_MODE_COPY, nullable=False)
    sanitize_secrets: bool = Field(default=True, sa_column=Column(Boolean, nullable=False, default=True))
    note: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    created_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), nullable=False),
    )


class FlowDistributionTarget(SQLModel, table=True):  # type: ignore[call-arg]
    """Per-recipient result for a workflow distribution batch."""

    __tablename__ = "flow_distribution_target"
    __table_args__ = (
        UniqueConstraint("distribution_id", "target_user_id", name="uq_flow_distribution_target_distribution_user"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    distribution_id: UUID = Field(foreign_key="flow_distribution.id", index=True, nullable=False)
    target_user_id: UUID = Field(foreign_key="user.id", index=True, nullable=False)
    target_flow_id: UUID | None = Field(default=None, foreign_key="flow.id", index=True, nullable=True)
    status: str = Field(index=True, nullable=False)
    error: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    created_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), nullable=False),
    )


class RbacAuditLog(SQLModel, table=True):  # type: ignore[call-arg]
    """Append-only audit event for RBAC changes and cross-user reads."""

    __tablename__ = "rbac_audit_log"
    __table_args__ = (Index("ix_rbac_audit_log_created_at", "created_at"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    actor_user_id: UUID = Field(foreign_key="user.id", index=True, nullable=False)
    action: str = Field(index=True, nullable=False)
    object_type: str = Field(index=True, nullable=False)
    object_id: UUID | None = Field(default=None, index=True, nullable=True)
    group_id: UUID | None = Field(default=None, foreign_key="user_group.id", index=True, nullable=True)
    target_user_id: UUID | None = Field(default=None, foreign_key="user.id", index=True, nullable=True)
    metadata_: dict[str, Any] | None = Field(
        default=None, alias="metadata", sa_column=Column("metadata", JSON, nullable=True)
    )
    created_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), nullable=False),
    )
