"""Normalize trace enum labels to Python enum names

Revision ID: c8f1a2b3d4e5
Revises: d1e2f3a4b5c6
Create Date: 2026-06-17 00:00:00.000000

Phase: EXPAND
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from langflow.utils import migration

# revision identifiers, used by Alembic.
revision: str = "c8f1a2b3d4e5"  # pragma: allowlist secret
down_revision: str | None = "d1e2f3a4b5c6"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SPANSTATUS_VALUES = ("UNSET", "OK", "ERROR")
_SPANTYPE_VALUES = ("CHAIN", "LLM", "TOOL", "RETRIEVER", "EMBEDDING", "PARSER", "AGENT")


def _postgres_type_exists(conn, type_name: str) -> bool:
    return bool(
        conn.execute(sa.text("SELECT 1 FROM pg_type WHERE typname = :type_name"), {"type_name": type_name}).scalar()
    )


def _add_enum_values_if_missing(conn, type_name: str, values: tuple[str, ...]) -> None:
    if not _postgres_type_exists(conn, type_name):
        return

    with op.get_context().autocommit_block():
        for value in values:
            op.execute(sa.text(f'ALTER TYPE {type_name} ADD VALUE IF NOT EXISTS \'{value}\''))  # noqa: S608


def _normalize_trace_rows(conn) -> None:
    if migration.table_exists("trace", conn):
        op.execute(
            sa.text(
                """
                UPDATE trace
                SET status = upper(status::text)::spanstatus
                WHERE status::text IN ('unset', 'ok', 'error')
                """
            )
        )

    if migration.table_exists("span", conn):
        op.execute(
            sa.text(
                """
                UPDATE span
                SET status = upper(status::text)::spanstatus
                WHERE status::text IN ('unset', 'ok', 'error')
                """
            )
        )
        op.execute(
            sa.text(
                """
                UPDATE span
                SET span_type = upper(span_type::text)::spantype
                WHERE span_type::text IN ('chain', 'llm', 'tool', 'retriever', 'embedding', 'parser', 'agent')
                """
            )
        )


def upgrade() -> None:
    conn = op.get_bind()
    if conn.dialect.name != "postgresql":
        return

    _add_enum_values_if_missing(conn, "spanstatus", _SPANSTATUS_VALUES)
    _add_enum_values_if_missing(conn, "spantype", _SPANTYPE_VALUES)
    _normalize_trace_rows(conn)


def downgrade() -> None:
    # PostgreSQL enum value removal is not safe/trivial, and converting rows
    # back to lowercase would break databases whose enum types only contain
    # uppercase labels. Leave the expanded enum labels and normalized data in place.
    return
