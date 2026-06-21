"""Add metadata to workspace guardrail events

Revision ID: g1a2b3c4d5e6
Revises: c8f1a2b3d4e5
Create Date: 2026-06-21 00:00:00.000000

Phase: EXPAND
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from langflow.utils import migration

# revision identifiers, used by Alembic.
revision: str = "g1a2b3c4d5e6"
down_revision: str | Sequence[str] | None = "c8f1a2b3d4e5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE_NAME = "workspace_guardrail_event"
_COLUMN_NAME = "metadata_json"


def upgrade() -> None:
    conn = op.get_bind()
    if not migration.table_exists(_TABLE_NAME, conn) or migration.column_exists(_TABLE_NAME, _COLUMN_NAME, conn):
        return
    with op.batch_alter_table(_TABLE_NAME, schema=None) as batch_op:
        batch_op.add_column(sa.Column(_COLUMN_NAME, sa.JSON(), nullable=True))


def downgrade() -> None:
    conn = op.get_bind()
    if not migration.table_exists(_TABLE_NAME, conn) or not migration.column_exists(_TABLE_NAME, _COLUMN_NAME, conn):
        return
    with op.batch_alter_table(_TABLE_NAME, schema=None) as batch_op:
        batch_op.drop_column(_COLUMN_NAME)
