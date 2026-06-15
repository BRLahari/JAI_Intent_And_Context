"""Merge main memory base and main-stage heads

Revision ID: d4e5f6a7b8c9
Revises: b4c2f8e9a1d3, c9d8e7f6a5b4, b7c4d8e9f012
Create Date: 2026-06-15 00:00:00.000000

Phase: EXPAND
"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "d4e5f6a7b8c9"
down_revision: str | Sequence[str] | None = ("b4c2f8e9a1d3", "c9d8e7f6a5b4", "b7c4d8e9f012")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
