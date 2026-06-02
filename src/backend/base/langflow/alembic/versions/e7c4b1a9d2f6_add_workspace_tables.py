"""Add workspace tables

Revision ID: e7c4b1a9d2f6
Revises: a4f9c2d8e1b3
Create Date: 2026-06-02 00:00:00.000000

Phase: EXPAND
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op
from langflow.utils import migration

# revision identifiers, used by Alembic.
revision: str = "e7c4b1a9d2f6"
down_revision: str | Sequence[str] | None = "a4f9c2d8e1b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_WORKSPACE_RUN_STATUS = sa.Enum("PENDING", "RUNNING", "BLOCKED", "COMPLETED", "FAILED", name="workspace_run_status")
_WORKSPACE_STAGE_STATUS = sa.Enum("DONE", "ACTIVE", "PENDING", "BLOCKED", name="workspace_stage_status")

_TABLE_INDEXES = {
    "workspace_run": (
        ("ix_workspace_run_flow_id", ["flow_id"]),
        ("ix_workspace_run_session_id", ["session_id"]),
        ("ix_workspace_run_trace_id", ["trace_id"]),
        ("ix_workspace_run_tenant_id", ["tenant_id"]),
        ("ix_workspace_run_created_by", ["created_by"]),
        ("ix_workspace_run_parent_run_id", ["parent_run_id"]),
        ("ix_workspace_run_flow_id_created_at", ["flow_id", "created_at"]),
        ("ix_workspace_run_tenant_id_created_at", ["tenant_id", "created_at"]),
        ("ix_workspace_run_parent_run_id_lookup", ["parent_run_id"]),
        ("ix_workspace_run_status", ["status"]),
        ("ix_workspace_run_created_by_created_at", ["created_by", "created_at"]),
    ),
    "workspace_run_event": (
        ("ix_workspace_run_event_run_id", ["run_id"]),
        ("ix_workspace_run_event_event_type", ["event_type"]),
    ),
    "workspace_run_stage": (("ix_workspace_run_stage_run_id", ["run_id"]),),
    "workspace_tool_choice": (("ix_workspace_tool_choice_run_id", ["run_id"]),),
    "workspace_run_attachment": (("ix_workspace_run_attachment_run_id", ["run_id"]),),
    "workspace_guardrail_check": (
        ("ix_workspace_guardrail_check_run_id", ["run_id"]),
        ("ix_workspace_guardrail_check_status", ["status"]),
    ),
    "workspace_guardrail_event": (
        ("ix_workspace_guardrail_event_run_id", ["run_id"]),
        ("ix_workspace_guardrail_event_check_id", ["check_id"]),
        ("ix_workspace_guardrail_event_status", ["status"]),
    ),
    "workspace_evidence_source": (("ix_workspace_evidence_source_run_id", ["run_id"]),),
    "workspace_approval_request": (
        ("ix_workspace_approval_request_run_id", ["run_id"]),
        ("ix_workspace_approval_request_status", ["status"]),
    ),
    "workspace_memory_entry": (
        ("ix_workspace_memory_entry_run_id", ["run_id"]),
        ("ix_workspace_memory_entry_scope", ["scope"]),
        ("ix_workspace_memory_entry_run_operation_created_at", ["run_id", "operation", "created_at"]),
        ("ix_workspace_memory_entry_rolled_back_entry_id", ["rolled_back_entry_id"]),
    ),
    "workspace_ops_metric": (
        ("ix_workspace_ops_metric_run_id", ["run_id"]),
        ("ix_workspace_ops_metric_status", ["status"]),
    ),
}


def _index_exists(index_name: str, table_name: str, conn) -> bool:
    inspector = sa.inspect(conn)
    return any(index["name"] == index_name for index in inspector.get_indexes(table_name))


def _create_indexes(table_name: str, conn) -> None:
    for index_name, columns in _TABLE_INDEXES[table_name]:
        if not _index_exists(index_name, table_name, conn):
            op.create_index(index_name, table_name, columns)


def _drop_table(table_name: str, conn) -> None:
    if not migration.table_exists(table_name, conn):
        return
    for index_name, _columns in reversed(_TABLE_INDEXES[table_name]):
        if _index_exists(index_name, table_name, conn):
            op.drop_index(index_name, table_name=table_name)
    op.drop_table(table_name)


def upgrade() -> None:
    conn = op.get_bind()

    # Earlier phase migrations are additive and intentionally no-op when the
    # base workspace tables are absent. This consolidation migration creates
    # the final first-release table shape for fresh databases, while the
    # trailing index pass below also repairs indexes on pre-existing dev/test
    # tables that may have been created outside Alembic.
    if not migration.table_exists("workspace_run", conn):
        op.create_table(
            "workspace_run",
            sa.Column("id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("flow_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("session_id", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
            sa.Column("trace_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=True),
            sa.Column("title", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("status", _WORKSPACE_RUN_STATUS, nullable=False),
            sa.Column("tenant_id", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
            sa.Column("environment", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
            sa.Column("scope", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
            sa.Column("created_by", sqlmodel.sql.sqltypes.types.Uuid(), nullable=True),
            sa.Column("parent_run_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("failed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        _create_indexes("workspace_run", conn)

    if not migration.table_exists("workspace_run_event", conn):
        op.create_table(
            "workspace_run_event",
            sa.Column("id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("run_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("sequence", sa.Integer(), nullable=False),
            sa.Column("event_type", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("actor", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
            sa.Column("summary", sa.Text(), nullable=True),
            sa.Column("payload_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        _create_indexes("workspace_run_event", conn)

    if not migration.table_exists("workspace_run_stage", conn):
        op.create_table(
            "workspace_run_stage",
            sa.Column("id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("run_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("label", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("status", _WORKSPACE_STAGE_STATUS, nullable=False),
            sa.Column("position", sa.Integer(), nullable=False),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        _create_indexes("workspace_run_stage", conn)

    if not migration.table_exists("workspace_tool_choice", conn):
        op.create_table(
            "workspace_tool_choice",
            sa.Column("id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("run_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("name", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("reason", sa.Text(), nullable=True),
            sa.Column("score", sa.Float(), nullable=True),
            sa.Column("selected", sa.Boolean(), nullable=False),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        _create_indexes("workspace_tool_choice", conn)

    if not migration.table_exists("workspace_run_attachment", conn):
        op.create_table(
            "workspace_run_attachment",
            sa.Column("id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("run_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("name", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("content_type", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
            sa.Column("uri", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        _create_indexes("workspace_run_attachment", conn)

    if not migration.table_exists("workspace_guardrail_check", conn):
        op.create_table(
            "workspace_guardrail_check",
            sa.Column("id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("run_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("name", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("status", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("detail", sa.Text(), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        _create_indexes("workspace_guardrail_check", conn)

    if not migration.table_exists("workspace_guardrail_event", conn):
        op.create_table(
            "workspace_guardrail_event",
            sa.Column("id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("run_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("check_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=True),
            sa.Column("status", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        _create_indexes("workspace_guardrail_event", conn)

    if not migration.table_exists("workspace_evidence_source", conn):
        op.create_table(
            "workspace_evidence_source",
            sa.Column("id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("run_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("name", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("source_type", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("freshness", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
            sa.Column("confidence", sa.Float(), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        _create_indexes("workspace_evidence_source", conn)

    if not migration.table_exists("workspace_approval_request", conn):
        op.create_table(
            "workspace_approval_request",
            sa.Column("id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("run_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("title", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("status", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("recommended_action", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("resolved_by", sqlmodel.sql.sqltypes.types.Uuid(), nullable=True),
            sa.Column("resolution_comment", sa.Text(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        _create_indexes("workspace_approval_request", conn)

    if not migration.table_exists("workspace_memory_entry", conn):
        op.create_table(
            "workspace_memory_entry",
            sa.Column("id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("run_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("scope", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("key", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("value", sa.Text(), nullable=False),
            sa.Column("operation", sa.String(), server_default="write", nullable=False),
            sa.Column("rollback_allowed", sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column("trace_event_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=True),
            sa.Column("rolled_back_entry_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=True),
            sa.Column("reason", sa.Text(), nullable=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        _create_indexes("workspace_memory_entry", conn)

    if not migration.table_exists("workspace_ops_metric", conn):
        op.create_table(
            "workspace_ops_metric",
            sa.Column("id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("run_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("name", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("value", sa.Float(), nullable=False),
            sa.Column("unit", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
            sa.Column("status", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
            sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        _create_indexes("workspace_ops_metric", conn)

    for table_name in _TABLE_INDEXES:
        if migration.table_exists(table_name, conn):
            _create_indexes(table_name, conn)


def downgrade() -> None:
    conn = op.get_bind()
    _drop_table("workspace_ops_metric", conn)
    _drop_table("workspace_memory_entry", conn)
    _drop_table("workspace_approval_request", conn)
    _drop_table("workspace_evidence_source", conn)
    _drop_table("workspace_guardrail_event", conn)
    _drop_table("workspace_guardrail_check", conn)
    _drop_table("workspace_run_attachment", conn)
    _drop_table("workspace_tool_choice", conn)
    _drop_table("workspace_run_stage", conn)
    _drop_table("workspace_run_event", conn)
    _drop_table("workspace_run", conn)
    _WORKSPACE_STAGE_STATUS.drop(conn, checkfirst=True)
    _WORKSPACE_RUN_STATUS.drop(conn, checkfirst=True)
