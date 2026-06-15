"""Add Microsoft connection slot bindings

Revision ID: a8c7e2d4f901
Revises: 9f2a1b6c3d4e, b7c4d8e9f012
Create Date: 2026-06-13 00:00:00.000000

Phase: EXPAND
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlmodel.sql.sqltypes import AutoString

revision: str = "a8c7e2d4f901"
down_revision: str | Sequence[str] | None = ("9f2a1b6c3d4e", "b7c4d8e9f012")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEXES = {
    "microsoft_connection_slot": (
        ("ix_microsoft_connection_slot_user_id", ["user_id"], False),
        ("ix_microsoft_connection_slot_flow_id", ["flow_id"], False),
        ("ix_microsoft_connection_slot_connection_slot", ["connection_slot"], False),
        ("ix_microsoft_connection_slot_connection_id", ["connection_id"], False),
        ("ix_microsoft_connection_slot_status", ["status"], False),
        ("ix_microsoft_connection_slot_created_at", ["created_at"], False),
        (
            "ix_microsoft_connection_slot_user_flow_slot_status",
            ["user_id", "flow_id", "connection_slot", "status"],
            False,
        ),
    ),
}


def _table_exists(table_name: str) -> bool:
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def _index_exists(table_name: str, index_name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return any(index["name"] == index_name for index in inspector.get_indexes(table_name))


def _json_object_server_default() -> sa.TextClause:
    dialect_name = op.get_bind().dialect.name
    if dialect_name == "postgresql":
        return sa.text("'{}'::json")
    return sa.text("'{}'")


def _create_indexes(table_name: str) -> None:
    with op.batch_alter_table(table_name, schema=None) as batch_op:
        for index_name, columns, unique in _INDEXES[table_name]:
            batch_op.create_index(batch_op.f(index_name), columns, unique=unique)


def _drop_indexes(table_name: str) -> None:
    with op.batch_alter_table(table_name, schema=None) as batch_op:
        for index_name, _columns, _unique in reversed(_INDEXES[table_name]):
            if _index_exists(table_name, index_name):
                batch_op.drop_index(batch_op.f(index_name))


def upgrade() -> None:
    if _table_exists("microsoft_connection_slot"):
        return
    op.create_table(
        "microsoft_connection_slot",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("flow_id", AutoString(), nullable=False),
        sa.Column("connection_slot", AutoString(), server_default="default", nullable=False),
        sa.Column("connection_id", AutoString(), nullable=False),
        sa.Column("status", AutoString(), server_default="active", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("metadata", sa.JSON(), server_default=_json_object_server_default(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    _create_indexes("microsoft_connection_slot")


def downgrade() -> None:
    if _table_exists("microsoft_connection_slot"):
        _drop_indexes("microsoft_connection_slot")
        op.drop_table("microsoft_connection_slot")
