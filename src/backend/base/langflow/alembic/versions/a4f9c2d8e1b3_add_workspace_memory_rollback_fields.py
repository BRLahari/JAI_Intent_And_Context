"""Add workspace memory rollback fields

Revision ID: a4f9c2d8e1b3
Revises: c7a8e91f4b2d
Create Date: 2026-06-02 00:00:00.000000

Phase: EXPAND
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op
from langflow.utils import migration

# revision identifiers, used by Alembic.
revision: str = "a4f9c2d8e1b3"
down_revision: str | Sequence[str] | None = "c7a8e91f4b2d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE_NAME = "workspace_memory_entry"
_OPERATION_INDEX = "ix_workspace_memory_entry_run_operation_created_at"
_ROLLED_BACK_ENTRY_INDEX = "ix_workspace_memory_entry_rolled_back_entry_id"


def _index_exists(index_name: str, table_name: str, conn) -> bool:
    inspector = sa.inspect(conn)
    return any(index["name"] == index_name for index in inspector.get_indexes(table_name))


def upgrade() -> None:
    conn = op.get_bind()
    if not migration.table_exists(_TABLE_NAME, conn):
        return

    with op.batch_alter_table(_TABLE_NAME) as batch_op:
        if not migration.column_exists(_TABLE_NAME, "operation", conn):
            batch_op.add_column(
                sa.Column("operation", sqlmodel.sql.sqltypes.AutoString(), server_default="write", nullable=False)
            )
        if not migration.column_exists(_TABLE_NAME, "rollback_allowed", conn):
            batch_op.add_column(sa.Column("rollback_allowed", sa.Boolean(), server_default=sa.false(), nullable=False))
        if not migration.column_exists(_TABLE_NAME, "trace_event_id", conn):
            batch_op.add_column(sa.Column("trace_event_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=True))
        if not migration.column_exists(_TABLE_NAME, "rolled_back_entry_id", conn):
            batch_op.add_column(sa.Column("rolled_back_entry_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=True))
        if not migration.column_exists(_TABLE_NAME, "metadata_json", conn):
            batch_op.add_column(sa.Column("metadata_json", sa.JSON(), nullable=True))

    if not _index_exists(_OPERATION_INDEX, _TABLE_NAME, conn):
        op.create_index(_OPERATION_INDEX, _TABLE_NAME, ["run_id", "operation", "created_at"])
    if not _index_exists(_ROLLED_BACK_ENTRY_INDEX, _TABLE_NAME, conn):
        op.create_index(_ROLLED_BACK_ENTRY_INDEX, _TABLE_NAME, ["rolled_back_entry_id"])


def downgrade() -> None:
    conn = op.get_bind()
    if not migration.table_exists(_TABLE_NAME, conn):
        return

    if _index_exists(_ROLLED_BACK_ENTRY_INDEX, _TABLE_NAME, conn):
        op.drop_index(_ROLLED_BACK_ENTRY_INDEX, table_name=_TABLE_NAME)
    if _index_exists(_OPERATION_INDEX, _TABLE_NAME, conn):
        op.drop_index(_OPERATION_INDEX, table_name=_TABLE_NAME)

    with op.batch_alter_table(_TABLE_NAME) as batch_op:
        if migration.column_exists(_TABLE_NAME, "metadata_json", conn):
            batch_op.drop_column("metadata_json")
        if migration.column_exists(_TABLE_NAME, "rolled_back_entry_id", conn):
            batch_op.drop_column("rolled_back_entry_id")
        if migration.column_exists(_TABLE_NAME, "trace_event_id", conn):
            batch_op.drop_column("trace_event_id")
        if migration.column_exists(_TABLE_NAME, "rollback_allowed", conn):
            batch_op.drop_column("rollback_allowed")
        if migration.column_exists(_TABLE_NAME, "operation", conn):
            batch_op.drop_column("operation")
