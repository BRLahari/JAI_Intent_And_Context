"""Add RBAC V1 tables

Revision ID: b8c7d6e5f4a3
Revises: 9f2a1b6c3d4e
Create Date: 2026-06-12 00:00:00.000000

Phase: EXPAND
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING
from uuid import UUID

if TYPE_CHECKING:
    from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlmodel.sql.sqltypes import AutoString

# revision identifiers, used by Alembic.
revision: str = "b8c7d6e5f4a3"
down_revision: str | Sequence[str] | None = "9f2a1b6c3d4e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ROLE_SEEDS = (
    {
        "id": UUID("11111111-1111-4111-8111-111111111111"),
        "name": "OWNER",
        "description": "RBAC V1 group owner role",
        "is_system": True,
        "is_active": True,
    },
    {
        "id": UUID("22222222-2222-4222-8222-222222222222"),
        "name": "ADMIN",
        "description": "RBAC V1 group admin role",
        "is_system": True,
        "is_active": True,
    },
    {
        "id": UUID("33333333-3333-4333-8333-333333333333"),
        "name": "USER",
        "description": "RBAC V1 group user role",
        "is_system": True,
        "is_active": True,
    },
)

_TABLES = (
    "rbac_audit_log",
    "flow_distribution_target",
    "flow_distribution",
    "workflow_group_assignment",
    "user_group_permission",
    "user_group_membership",
    "user_group",
    "role",
)


def _table_exists(table_name: str) -> bool:
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def _seed_roles() -> None:
    role_table = sa.table(
        "role",
        sa.column("id", sa.Uuid()),
        sa.column("name", AutoString()),
        sa.column("description", sa.Text()),
        sa.column("is_system", sa.Boolean()),
        sa.column("is_active", sa.Boolean()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    bind = op.get_bind()
    now = datetime.now(timezone.utc)
    for role in _ROLE_SEEDS:
        exists = bind.execute(
            sa.select(sa.literal(1)).select_from(role_table).where(role_table.c.name == role["name"])
        ).first()
        if exists is None:
            bind.execute(role_table.insert().values(created_at=now, updated_at=now, **role))


def upgrade() -> None:
    if not _table_exists("role"):
        op.create_table(
            "role",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("name", AutoString(), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("is_system", sa.Boolean(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("name"),
        )
    _seed_roles()

    if not _table_exists("user_group"):
        op.create_table(
            "user_group",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("name", AutoString(), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("is_enabled", sa.Boolean(), nullable=False),
            sa.Column("created_by", sa.Uuid(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_by", sa.Uuid(), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("disabled_by", sa.Uuid(), nullable=True),
            sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["created_by"], ["user.id"]),
            sa.ForeignKeyConstraint(["updated_by"], ["user.id"]),
            sa.ForeignKeyConstraint(["disabled_by"], ["user.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("name", name="uq_user_group_name"),
        )
        with op.batch_alter_table("user_group", schema=None) as batch_op:
            batch_op.create_index(batch_op.f("ix_user_group_name"), ["name"], unique=False)

    if not _table_exists("user_group_membership"):
        op.create_table(
            "user_group_membership",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("group_id", sa.Uuid(), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("role_id", sa.Uuid(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("added_by", sa.Uuid(), nullable=False),
            sa.Column("added_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("removed_by", sa.Uuid(), nullable=True),
            sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_by", sa.Uuid(), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["added_by"], ["user.id"]),
            sa.ForeignKeyConstraint(["group_id"], ["user_group.id"]),
            sa.ForeignKeyConstraint(["removed_by"], ["user.id"]),
            sa.ForeignKeyConstraint(["role_id"], ["role.id"]),
            sa.ForeignKeyConstraint(["updated_by"], ["user.id"]),
            sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("group_id", "user_id", name="uq_user_group_membership_group_user"),
        )
        with op.batch_alter_table("user_group_membership", schema=None) as batch_op:
            batch_op.create_index(batch_op.f("ix_user_group_membership_group_id"), ["group_id"], unique=False)
            batch_op.create_index(batch_op.f("ix_user_group_membership_user_id"), ["user_id"], unique=False)
            batch_op.create_index(batch_op.f("ix_user_group_membership_role_id"), ["role_id"], unique=False)
            batch_op.create_index(batch_op.f("ix_user_group_membership_is_active"), ["is_active"], unique=False)

    if not _table_exists("user_group_permission"):
        op.create_table(
            "user_group_permission",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("group_id", sa.Uuid(), nullable=False),
            sa.Column("object_type", AutoString(), nullable=False),
            sa.Column("action", AutoString(), nullable=False),
            sa.Column("is_enabled", sa.Boolean(), nullable=False),
            sa.Column("created_by", sa.Uuid(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_by", sa.Uuid(), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["created_by"], ["user.id"]),
            sa.ForeignKeyConstraint(["group_id"], ["user_group.id"]),
            sa.ForeignKeyConstraint(["updated_by"], ["user.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "group_id", "object_type", "action", name="uq_user_group_permission_group_object_action"
            ),
        )
        with op.batch_alter_table("user_group_permission", schema=None) as batch_op:
            batch_op.create_index(batch_op.f("ix_user_group_permission_group_id"), ["group_id"], unique=False)
            batch_op.create_index(batch_op.f("ix_user_group_permission_object_type"), ["object_type"], unique=False)
            batch_op.create_index(batch_op.f("ix_user_group_permission_action"), ["action"], unique=False)

    if not _table_exists("workflow_group_assignment"):
        op.create_table(
            "workflow_group_assignment",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("flow_id", sa.Uuid(), nullable=False),
            sa.Column("group_id", sa.Uuid(), nullable=False),
            sa.Column("assigned_by", sa.Uuid(), nullable=False),
            sa.Column("assigned_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("removed_by", sa.Uuid(), nullable=True),
            sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["assigned_by"], ["user.id"]),
            sa.ForeignKeyConstraint(["flow_id"], ["flow.id"]),
            sa.ForeignKeyConstraint(["group_id"], ["user_group.id"]),
            sa.ForeignKeyConstraint(["removed_by"], ["user.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("flow_id", "group_id", name="uq_workflow_group_assignment_flow_group"),
        )
        with op.batch_alter_table("workflow_group_assignment", schema=None) as batch_op:
            batch_op.create_index(batch_op.f("ix_workflow_group_assignment_flow_id"), ["flow_id"], unique=False)
            batch_op.create_index(batch_op.f("ix_workflow_group_assignment_group_id"), ["group_id"], unique=False)
            batch_op.create_index(batch_op.f("ix_workflow_group_assignment_is_active"), ["is_active"], unique=False)

    if not _table_exists("flow_distribution"):
        op.create_table(
            "flow_distribution",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("source_flow_id", sa.Uuid(), nullable=True),
            sa.Column("source_owner_id", sa.Uuid(), nullable=False),
            sa.Column("group_id", sa.Uuid(), nullable=False),
            sa.Column("distributed_by", sa.Uuid(), nullable=False),
            sa.Column("mode", AutoString(), nullable=False),
            sa.Column("sanitize_secrets", sa.Boolean(), nullable=False),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["distributed_by"], ["user.id"]),
            sa.ForeignKeyConstraint(["group_id"], ["user_group.id"]),
            sa.ForeignKeyConstraint(["source_flow_id"], ["flow.id"]),
            sa.ForeignKeyConstraint(["source_owner_id"], ["user.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        with op.batch_alter_table("flow_distribution", schema=None) as batch_op:
            batch_op.create_index(batch_op.f("ix_flow_distribution_source_flow_id"), ["source_flow_id"], unique=False)
            batch_op.create_index(batch_op.f("ix_flow_distribution_source_owner_id"), ["source_owner_id"], unique=False)
            batch_op.create_index(batch_op.f("ix_flow_distribution_group_id"), ["group_id"], unique=False)
            batch_op.create_index(batch_op.f("ix_flow_distribution_distributed_by"), ["distributed_by"], unique=False)
            batch_op.create_index(batch_op.f("ix_flow_distribution_created_at"), ["created_at"], unique=False)

    if not _table_exists("flow_distribution_target"):
        op.create_table(
            "flow_distribution_target",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("distribution_id", sa.Uuid(), nullable=False),
            sa.Column("target_user_id", sa.Uuid(), nullable=False),
            sa.Column("target_flow_id", sa.Uuid(), nullable=True),
            sa.Column("status", AutoString(), nullable=False),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["distribution_id"], ["flow_distribution.id"]),
            sa.ForeignKeyConstraint(["target_flow_id"], ["flow.id"]),
            sa.ForeignKeyConstraint(["target_user_id"], ["user.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "distribution_id", "target_user_id", name="uq_flow_distribution_target_distribution_user"
            ),
        )
        with op.batch_alter_table("flow_distribution_target", schema=None) as batch_op:
            batch_op.create_index(
                batch_op.f("ix_flow_distribution_target_distribution_id"), ["distribution_id"], unique=False
            )
            batch_op.create_index(
                batch_op.f("ix_flow_distribution_target_target_user_id"), ["target_user_id"], unique=False
            )
            batch_op.create_index(
                batch_op.f("ix_flow_distribution_target_target_flow_id"), ["target_flow_id"], unique=False
            )
            batch_op.create_index(batch_op.f("ix_flow_distribution_target_status"), ["status"], unique=False)

    if not _table_exists("rbac_audit_log"):
        op.create_table(
            "rbac_audit_log",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("actor_user_id", sa.Uuid(), nullable=False),
            sa.Column("action", AutoString(), nullable=False),
            sa.Column("object_type", AutoString(), nullable=False),
            sa.Column("object_id", sa.Uuid(), nullable=True),
            sa.Column("group_id", sa.Uuid(), nullable=True),
            sa.Column("target_user_id", sa.Uuid(), nullable=True),
            sa.Column("metadata", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["actor_user_id"], ["user.id"]),
            sa.ForeignKeyConstraint(["group_id"], ["user_group.id"]),
            sa.ForeignKeyConstraint(["target_user_id"], ["user.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        with op.batch_alter_table("rbac_audit_log", schema=None) as batch_op:
            batch_op.create_index(batch_op.f("ix_rbac_audit_log_actor_user_id"), ["actor_user_id"], unique=False)
            batch_op.create_index(batch_op.f("ix_rbac_audit_log_action"), ["action"], unique=False)
            batch_op.create_index(batch_op.f("ix_rbac_audit_log_object_type"), ["object_type"], unique=False)
            batch_op.create_index(batch_op.f("ix_rbac_audit_log_object_id"), ["object_id"], unique=False)
            batch_op.create_index(batch_op.f("ix_rbac_audit_log_group_id"), ["group_id"], unique=False)
            batch_op.create_index(batch_op.f("ix_rbac_audit_log_target_user_id"), ["target_user_id"], unique=False)
            batch_op.create_index(batch_op.f("ix_rbac_audit_log_created_at"), ["created_at"], unique=False)


def downgrade() -> None:
    for table_name in _TABLES:
        if _table_exists(table_name):
            op.drop_table(table_name)
