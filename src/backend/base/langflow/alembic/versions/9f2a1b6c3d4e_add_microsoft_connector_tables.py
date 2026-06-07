"""Add Microsoft connector tables

Revision ID: 9f2a1b6c3d4e
Revises: e7c4b1a9d2f6
Create Date: 2026-06-05 23:22:00.000000

Phase: EXPAND
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlmodel.sql.sqltypes import AutoString

# revision identifiers, used by Alembic.
revision: str = "9f2a1b6c3d4e"
down_revision: str | Sequence[str] | None = "e7c4b1a9d2f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = (
    "microsoft_audit_log",
    "microsoft_confirmation",
    "microsoft_token_record",
    "microsoft_connection",
)

_INDEXES = {
    "microsoft_connection": (
        ("ix_microsoft_connection_connection_id", ["connection_id"], True),
        ("ix_microsoft_connection_user_id", ["user_id"], False),
        ("ix_microsoft_connection_tenant_id", ["tenant_id"], False),
        ("ix_microsoft_connection_created_at", ["created_at"], False),
        ("ix_microsoft_connection_microsoft_user_id", ["microsoft_user_id"], False),
        ("ix_microsoft_connection_user_principal_name", ["user_principal_name"], False),
        ("ix_microsoft_connection_provider", ["provider"], False),
        ("ix_microsoft_connection_status", ["status"], False),
    ),
    "microsoft_token_record": (("ix_microsoft_token_record_connection_id", ["connection_id"], False),),
    "microsoft_confirmation": (
        ("ix_microsoft_confirmation_confirmation_id", ["confirmation_id"], True),
        ("ix_microsoft_confirmation_connection_id", ["connection_id"], False),
        ("ix_microsoft_confirmation_operation", ["operation"], False),
        ("ix_microsoft_confirmation_created_at", ["created_at"], False),
        ("ix_microsoft_confirmation_risk_level", ["risk_level"], False),
        ("ix_microsoft_confirmation_payload_hash", ["payload_hash"], False),
        ("ix_microsoft_confirmation_status", ["status"], False),
    ),
    "microsoft_audit_log": (
        ("ix_microsoft_audit_log_audit_id", ["audit_id"], True),
        ("ix_microsoft_audit_log_connection_id", ["connection_id"], False),
        ("ix_microsoft_audit_log_user_id", ["user_id"], False),
        ("ix_microsoft_audit_log_tenant_id", ["tenant_id"], False),
        ("ix_microsoft_audit_log_application", ["application"], False),
        ("ix_microsoft_audit_log_operation", ["operation"], False),
        ("ix_microsoft_audit_log_created_at", ["created_at"], False),
        ("ix_microsoft_audit_log_service", ["service"], False),
        ("ix_microsoft_audit_log_api_family", ["api_family"], False),
        ("ix_microsoft_audit_log_risk_level", ["risk_level"], False),
        ("ix_microsoft_audit_log_status", ["status"], False),
        ("ix_microsoft_audit_log_request_hash", ["request_hash"], False),
        ("ix_microsoft_audit_log_error_code", ["error_code"], False),
    ),
}


def _table_exists(table_name: str) -> bool:
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def _create_indexes(table_name: str) -> None:
    with op.batch_alter_table(table_name, schema=None) as batch_op:
        for index_name, columns, unique in _INDEXES[table_name]:
            batch_op.create_index(batch_op.f(index_name), columns, unique=unique)


def _drop_indexes(table_name: str) -> None:
    with op.batch_alter_table(table_name, schema=None) as batch_op:
        for index_name, _columns, _unique in reversed(_INDEXES[table_name]):
            batch_op.drop_index(batch_op.f(index_name))


def upgrade() -> None:
    if not _table_exists("microsoft_connection"):
        op.create_table(
            "microsoft_connection",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("connection_id", AutoString(), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("tenant_id", AutoString(), nullable=False),
            sa.Column("microsoft_user_id", AutoString(), nullable=False),
            sa.Column("user_principal_name", AutoString(), nullable=False),
            sa.Column("provider", AutoString(), nullable=False),
            sa.Column("status", AutoString(), nullable=False),
            sa.Column("granted_scopes", sa.JSON(), nullable=False),
            sa.Column("admin_consent_granted", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("metadata", sa.JSON(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        _create_indexes("microsoft_connection")

    if not _table_exists("microsoft_token_record"):
        op.create_table(
            "microsoft_token_record",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("connection_id", AutoString(), nullable=False),
            sa.Column("encrypted_refresh_token", sa.Text(), nullable=False),
            sa.Column("access_token_expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("token_type", AutoString(), nullable=False),
            sa.Column("scope_snapshot", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        _create_indexes("microsoft_token_record")

    if not _table_exists("microsoft_confirmation"):
        op.create_table(
            "microsoft_confirmation",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("confirmation_id", AutoString(), nullable=False),
            sa.Column("connection_id", AutoString(), nullable=False),
            sa.Column("operation", AutoString(), nullable=False),
            sa.Column("risk_level", AutoString(), nullable=False),
            sa.Column("payload_hash", AutoString(), nullable=False),
            sa.Column("preview", sa.JSON(), nullable=False),
            sa.Column("status", AutoString(), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("context", sa.JSON(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        _create_indexes("microsoft_confirmation")

    if not _table_exists("microsoft_audit_log"):
        op.create_table(
            "microsoft_audit_log",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("audit_id", AutoString(), nullable=False),
            sa.Column("connection_id", AutoString(), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("tenant_id", AutoString(), nullable=False),
            sa.Column("application", AutoString(), nullable=False),
            sa.Column("operation", AutoString(), nullable=False),
            sa.Column("service", AutoString(), nullable=False),
            sa.Column("api_family", AutoString(), nullable=False),
            sa.Column("risk_level", AutoString(), nullable=False),
            sa.Column("status", AutoString(), nullable=False),
            sa.Column("request_hash", AutoString(), nullable=False),
            sa.Column("response_status", sa.Integer(), nullable=True),
            sa.Column("error_code", AutoString(), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("context", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        _create_indexes("microsoft_audit_log")


def downgrade() -> None:
    for table_name in _TABLES:
        if _table_exists(table_name):
            _drop_indexes(table_name)
            op.drop_table(table_name)
