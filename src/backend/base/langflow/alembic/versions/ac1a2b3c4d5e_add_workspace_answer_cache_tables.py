"""Add workspace answer cache tables

Revision ID: ac1a2b3c4d5e
Revises: g1a2b3c4d5e6
Create Date: 2026-08-08 00:00:00.000000

Phase: EXPAND
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op
from langflow.utils import migration

# revision identifiers, used by Alembic.
revision: str = "ac1a2b3c4d5e"
down_revision: str | Sequence[str] | None = "g1a2b3c4d5e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ENTRY_TABLE = "workspace_answer_cache_entry"
_PROBE_TABLE = "workspace_answer_cache_probe"
_ENTRY_UNIQUE = "uq_workspace_answer_cache_entry_scope_question"

_TABLE_INDEXES = {
    _ENTRY_TABLE: (
        ("ix_workspace_answer_cache_entry_scope_key", ["scope_key"]),
        ("ix_workspace_answer_cache_entry_question_hash", ["question_hash"]),
        ("ix_workspace_answer_cache_entry_user_id", ["user_id"]),
        ("ix_workspace_answer_cache_entry_flow_id", ["flow_id"]),
        ("ix_workspace_answer_cache_entry_source_run_id", ["source_run_id"]),
        ("ix_workspace_answer_cache_entry_scope_expires_at", ["scope_key", "expires_at"]),
        ("ix_workspace_answer_cache_entry_flow_id_created_at", ["flow_id", "created_at"]),
    ),
    _PROBE_TABLE: (
        ("ix_workspace_answer_cache_probe_run_id", ["run_id"]),
        ("ix_workspace_answer_cache_probe_scope_key", ["scope_key"]),
        ("ix_workspace_answer_cache_probe_question_hash", ["question_hash"]),
        ("ix_workspace_answer_cache_probe_matched_entry_id", ["matched_entry_id"]),
        ("ix_workspace_answer_cache_probe_verdict_created_at", ["verdict", "created_at"]),
        ("ix_workspace_answer_cache_probe_scope_key_created_at", ["scope_key", "created_at"]),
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

    if not migration.table_exists(_ENTRY_TABLE, conn):
        op.create_table(
            _ENTRY_TABLE,
            sa.Column("id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("scope_key", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("question_hash", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("question_text", sa.Text(), nullable=False),
            sa.Column("normalized_question", sa.Text(), nullable=False),
            sa.Column("user_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("flow_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("source_run_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("source_message_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=True),
            sa.Column("answer_preview", sa.Text(), nullable=True),
            sa.Column("plan_json", sa.JSON(), nullable=True),
            sa.Column("source_manifest_json", sa.JSON(), nullable=True),
            sa.Column(
                "question_class",
                sqlmodel.sql.sqltypes.AutoString(),
                server_default="operational",
                nullable=False,
            ),
            sa.Column("answer_eligible", sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column("embedding_model", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
            sa.Column("hit_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_validated_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
            # The reuse boundary is part of the key, so a lookup cannot even express
            # "find this question outside my scope".
            sa.UniqueConstraint("scope_key", "question_hash", name=_ENTRY_UNIQUE),
        )
        _create_indexes(_ENTRY_TABLE, conn)

    if not migration.table_exists(_PROBE_TABLE, conn):
        op.create_table(
            _PROBE_TABLE,
            sa.Column("id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("run_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
            sa.Column("scope_key", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("question_hash", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("verdict", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("matched_entry_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=True),
            sa.Column("similarity", sa.Float(), nullable=True),
            sa.Column("reject_reason", sa.Text(), nullable=True),
            sa.Column("freshness_json", sa.JSON(), nullable=True),
            sa.Column("estimated_tokens_saved", sa.Integer(), nullable=True),
            sa.Column("lookup_ms", sa.Float(), nullable=True),
            sa.Column("served", sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        _create_indexes(_PROBE_TABLE, conn)


def downgrade() -> None:
    conn = op.get_bind()
    _drop_table(_PROBE_TABLE, conn)
    _drop_table(_ENTRY_TABLE, conn)
