"""Merge RBAC and Microsoft connection slot heads

Revision ID: c9d8e7f6a5b4
Revises: a8c7e2d4f901, b8c7d6e5f4a3
Create Date: 2026-06-15 00:00:00.000000

Phase: EXPAND
"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "c9d8e7f6a5b4"
down_revision: str | Sequence[str] | None = ("a8c7e2d4f901", "b8c7d6e5f4a3")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
