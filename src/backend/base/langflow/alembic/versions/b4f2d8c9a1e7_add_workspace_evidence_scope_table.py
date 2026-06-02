"""Add workspace evidence scope table

Revision ID: b4f2d8c9a1e7
Revises: 0e6138e7a0c2
Create Date: 2026-06-02 00:00:00.000000

Phase: EXPAND
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op
from langflow.utils import migration

# revision identifiers, used by Alembic.
revision: str = "b4f2d8c9a1e7"
down_revision: str | None = "0e6138e7a0c2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    conn = op.get_bind()
    if migration.table_exists("workspace_evidence_scope", conn):
        return

    op.create_table(
        "workspace_evidence_scope",
        sa.Column("id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
        sa.Column("flow_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=False),
        sa.Column("user_id", sqlmodel.sql.sqltypes.types.Uuid(), nullable=True),
        sa.Column("tenant_id", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
        sa.Column("scope", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_workspace_evidence_scope_flow_id", "workspace_evidence_scope", ["flow_id"])
    op.create_index("ix_workspace_evidence_scope_scope", "workspace_evidence_scope", ["scope"])
    op.create_index("ix_workspace_evidence_scope_tenant_id", "workspace_evidence_scope", ["tenant_id"])
    op.create_index("ix_workspace_evidence_scope_user_id", "workspace_evidence_scope", ["user_id"])
    op.create_index(
        "ix_workspace_evidence_scope_flow_tenant_scope",
        "workspace_evidence_scope",
        ["flow_id", "tenant_id", "scope"],
    )
    op.create_index(
        "ix_workspace_evidence_scope_user_tenant",
        "workspace_evidence_scope",
        ["user_id", "tenant_id"],
    )


def downgrade() -> None:
    conn = op.get_bind()
    if migration.table_exists("workspace_evidence_scope", conn):
        op.drop_index("ix_workspace_evidence_scope_user_tenant", table_name="workspace_evidence_scope")
        op.drop_index("ix_workspace_evidence_scope_flow_tenant_scope", table_name="workspace_evidence_scope")
        op.drop_index("ix_workspace_evidence_scope_user_id", table_name="workspace_evidence_scope")
        op.drop_index("ix_workspace_evidence_scope_tenant_id", table_name="workspace_evidence_scope")
        op.drop_index("ix_workspace_evidence_scope_scope", table_name="workspace_evidence_scope")
        op.drop_index("ix_workspace_evidence_scope_flow_id", table_name="workspace_evidence_scope")
        op.drop_table("workspace_evidence_scope")
