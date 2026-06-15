"""Add workspace approval resolution fields

Revision ID: c7a8e91f4b2d
Revises: b4f2d8c9a1e7, b4c2f8e9a1d3
Create Date: 2026-06-02 00:00:00.000000

Phase: EXPAND
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op
from langflow.utils import migration

# revision identifiers, used by Alembic.
revision: str = "c7a8e91f4b2d"
down_revision: str | Sequence[str] | None = ("b4f2d8c9a1e7", "b4c2f8e9a1d3")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE_NAME = "workspace_approval_request"


def upgrade() -> None:
    conn = op.get_bind()
    if not migration.table_exists(_TABLE_NAME, conn):
        return
    with op.batch_alter_table(_TABLE_NAME) as batch_op:
        if not migration.column_exists(_TABLE_NAME, "resolved_by", conn):
            batch_op.add_column(sa.Column("resolved_by", sqlmodel.sql.sqltypes.types.Uuid(), nullable=True))
        if not migration.column_exists(_TABLE_NAME, "resolution_comment", conn):
            batch_op.add_column(sa.Column("resolution_comment", sa.Text(), nullable=True))


def downgrade() -> None:
    conn = op.get_bind()
    if not migration.table_exists(_TABLE_NAME, conn):
        return
    with op.batch_alter_table(_TABLE_NAME) as batch_op:
        if migration.column_exists(_TABLE_NAME, "resolution_comment", conn):
            batch_op.drop_column("resolution_comment")
        if migration.column_exists(_TABLE_NAME, "resolved_by", conn):
            batch_op.drop_column("resolved_by")
