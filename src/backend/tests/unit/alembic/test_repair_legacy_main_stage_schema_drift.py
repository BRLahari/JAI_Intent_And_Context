"""Tests for the legacy main-stage schema-drift repair migration."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine

if TYPE_CHECKING:
    from types import ModuleType

_REPAIR = importlib.import_module("langflow.alembic.versions.d1e2f3a4b5c6_repair_legacy_main_stage_schema_drift")


def _run_with_alembic_operations(connection: sa.Connection, migration_module: ModuleType) -> None:
    operations = Operations(MigrationContext.configure(connection))
    migration_module.op = operations
    migration_module.upgrade()


def _create_legacy_drift_schema(connection: sa.Connection) -> None:
    metadata = sa.MetaData()
    sa.Table("alembic_version", metadata, sa.Column("version_num", sa.String(32), primary_key=True))
    sa.Table("user", metadata, sa.Column("id", sa.Uuid(), primary_key=True))
    sa.Table("apikey", metadata, sa.Column("id", sa.Uuid(), primary_key=True))
    sa.Table("flow", metadata, sa.Column("id", sa.Uuid(), primary_key=True))
    sa.Table("folder", metadata, sa.Column("id", sa.Uuid(), primary_key=True))
    sa.Table(
        "deployment",
        metadata,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(), nullable=True),
    )
    sa.Table("job", metadata, sa.Column("job_id", sa.Uuid(), primary_key=True))
    sa.Table("message", metadata, sa.Column("id", sa.Uuid(), primary_key=True))
    metadata.create_all(connection)
    connection.execute(sa.text("INSERT INTO alembic_version (version_num) VALUES ('c9d8e7f6a5b4')"))


def _columns(inspector: sa.Inspector, table_name: str) -> set[str]:
    return {column["name"] for column in inspector.get_columns(table_name)}


def _indexes(inspector: sa.Inspector, table_name: str) -> set[str]:
    return {index["name"] for index in inspector.get_indexes(table_name)}


def test_repair_migration_extends_merged_main_stage_head():
    assert _REPAIR.revision == "d1e2f3a4b5c6"
    assert _REPAIR.down_revision == "c9d8e7f6a5b4"


def test_repair_migration_includes_api_key_timezone_repair():
    assert _REPAIR._REPAIR_MODULES == (
        "langflow.alembic.versions.f6b3ce6845d4_add_expires_at_to_api_key_table",
        "langflow.alembic.versions.7c8d9e0f1a2b_authz_foundations",
        "langflow.alembic.versions.c35e9db03a66_make_api_key_expires_at_timezone_aware",
        "langflow.alembic.versions.mb00a1b2c3d4_add_memory_base_schema",
        "langflow.alembic.versions.kb1a2b3c4d5e_add_knowledge_base_schema",
        "langflow.alembic.versions.mb01b2c3d4e5_add_preprocessing_output",
        "langflow.alembic.versions.b7c4d8e9f012_rename_deployment_name_to_display_name",
    )


def test_repair_migration_executes_against_sqlite_legacy_schema_drift():
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        _create_legacy_drift_schema(connection)

        _run_with_alembic_operations(connection, _REPAIR)
        _run_with_alembic_operations(connection, _REPAIR)

        inspector = sa.inspect(connection)
        assert {
            "casbin_rule",
            "authz_role",
            "memory_base",
            "memory_base_session",
            "memory_base_preprocessing_output",
            "memory_base_workflow_run",
            "message_ingestion_record",
            "knowledge_base",
            "ingestion_run",
        }.issubset(inspector.get_table_names())

        assert {"expires_at"}.issubset(_columns(inspector, "apikey"))
        assert {"workspace_id", "display_name"}.issubset(_columns(inspector, "deployment"))
        assert "name" not in _columns(inspector, "deployment")
        assert {"workspace_id"}.issubset(_columns(inspector, "flow"))
        assert {"workspace_id"}.issubset(_columns(inspector, "folder"))
        assert {"dedupe_key", "job_metadata"}.issubset(_columns(inspector, "job"))
        assert {"run_id", "is_output"}.issubset(_columns(inspector, "message"))

        assert "ix_flow_workspace_id" in _indexes(inspector, "flow")
        assert "ix_folder_workspace_id" in _indexes(inspector, "folder")
        assert "ix_deployment_workspace_id" in _indexes(inspector, "deployment")
        assert "ix_job_dedupe_key" in _indexes(inspector, "job")
        assert "ix_message_run_id" in _indexes(inspector, "message")
        assert "ix_casbin_rule_ptype" in _indexes(inspector, "casbin_rule")
        assert "ix_memory_base_user_id" in _indexes(inspector, "memory_base")
        assert "ix_knowledge_base_user_id" in _indexes(inspector, "knowledge_base")


def test_constraint_candidate_names_include_wrapped_check_name():
    constraint = sa.CheckConstraint(
        "permission_level IN ('read', 'write', 'execute', 'admin')",
        name="ck_authz_share_permission_enum",
    )

    assert _REPAIR._constraint_candidate_names("authz_share", constraint) == {
        "ck_authz_share_permission_enum",
        "ck_authz_share_ck_authz_share_permission_enum",
    }


def test_constraint_candidate_names_include_convention_names_for_unnamed_constraints():
    metadata = sa.MetaData()
    sa.Table("user", metadata, sa.Column("id", sa.Integer, primary_key=True))
    table = sa.Table(
        "authz_share",
        metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer),
        sa.Column("resource_id", sa.String()),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.UniqueConstraint("resource_id"),
    )

    foreign_key = next(
        constraint for constraint in table.constraints if isinstance(constraint, sa.ForeignKeyConstraint)
    )
    unique = next(constraint for constraint in table.constraints if isinstance(constraint, sa.UniqueConstraint))

    assert _REPAIR._constraint_candidate_names("authz_share", foreign_key) == {"fk_authz_share_user_id_user"}
    assert _REPAIR._constraint_candidate_names("authz_share", unique) == {"uq_authz_share_resource_id"}


def test_repair_missing_constraints_skips_existing_wrapped_check_name(monkeypatch):
    metadata = sa.MetaData()
    sa.Table(
        "authz_share",
        metadata,
        sa.Column("permission_level", sa.String(), nullable=False),
        sa.CheckConstraint(
            "permission_level IN ('read', 'write', 'execute', 'admin')",
            name="ck_authz_share_permission_enum",
        ),
    )
    created_constraints: list[str] = []

    class _Dialect:
        name = "postgresql"

    class _Connection:
        dialect = _Dialect()

    class _BatchOp:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def create_check_constraint(self, name, _condition, **_kwargs):
            created_constraints.append(name)

        def create_foreign_key(self, name, *_args, **_kwargs):
            created_constraints.append(name)

        def create_unique_constraint(self, name, *_args, **_kwargs):
            created_constraints.append(name)

    class _Operations:
        def batch_alter_table(self, _table_name, schema=None):
            _ = schema
            return _BatchOp()

    monkeypatch.setattr(_REPAIR.migration, "table_exists", lambda _table_name, _conn: True)
    monkeypatch.setattr(
        _REPAIR,
        "_constraint_names",
        lambda _conn, _table_name: {"ck_authz_share_ck_authz_share_permission_enum"},
    )
    monkeypatch.setattr(_REPAIR, "op", _Operations())

    _REPAIR._repair_missing_constraints(_Connection(), metadata, ["authz_share"])

    assert created_constraints == []
