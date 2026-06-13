"""Add Microsoft connection slot bindings

Revision ID: a8c7e2d4f901
Revises: 9f2a1b6c3d4e
Create Date: 2026-06-13 00:00:00.000000

Phase: EXPAND
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlmodel.sql.sqltypes import AutoString

revision: str = "a8c7e2d4f901"
down_revision: str | Sequence[str] | None = "9f2a1b6c3d4e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _table_exists(table_name: str) -> bool:
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if _table_exists("microsoft_connection_slot"):
        return
    op.create_table(
        "microsoft_connection_slot",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("flow_id", AutoString(), nullable=False),
        sa.Column("connection_slot", AutoString(), nullable=False),
        sa.Column("connection_id", AutoString(), nullable=False),
        sa.Column("status", AutoString(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("microsoft_connection_slot", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_microsoft_connection_slot_user_id"), ["user_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_microsoft_connection_slot_flow_id"), ["flow_id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_microsoft_connection_slot_connection_slot"), ["connection_slot"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_microsoft_connection_slot_connection_id"), ["connection_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_microsoft_connection_slot_status"), ["status"], unique=False)
        batch_op.create_index(batch_op.f("ix_microsoft_connection_slot_created_at"), ["created_at"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_microsoft_connection_slot_user_flow_slot_status"),
            ["user_id", "flow_id", "connection_slot", "status"],
            unique=False,
        )


def downgrade() -> None:
    if _table_exists("microsoft_connection_slot"):
        op.drop_table("microsoft_connection_slot")
