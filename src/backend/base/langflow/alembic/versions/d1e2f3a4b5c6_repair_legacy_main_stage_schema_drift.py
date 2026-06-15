"""repair legacy main-stage schema drift

Revision ID: d1e2f3a4b5c6
Revises: c9d8e7f6a5b4
Create Date: 2026-06-15 00:00:00.000000

Phase: EXPAND

Some long-lived databases were stamped at the merged main-stage head while
missing additive objects from side-branch migrations. This repair migration is
intentionally idempotent: it only creates missing tables, columns, indexes, and
constraints and never drops existing data.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

import sqlalchemy as sa
from alembic import op
from langflow.utils import migration

revision: str = "d1e2f3a4b5c6"  # pragma: allowlist secret
down_revision: str | None = "c9d8e7f6a5b4"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REPAIR_MODULES: tuple[str, ...] = (
    "langflow.alembic.versions.f6b3ce6845d4_add_expires_at_to_api_key_table",
    "langflow.alembic.versions.7c8d9e0f1a2b_authz_foundations",
    "langflow.alembic.versions.c35e9db03a66_make_api_key_expires_at_timezone_aware",
    "langflow.alembic.versions.mb00a1b2c3d4_add_memory_base_schema",
    "langflow.alembic.versions.kb1a2b3c4d5e_add_knowledge_base_schema",
    "langflow.alembic.versions.mb01b2c3d4e5_add_preprocessing_output",
    "langflow.alembic.versions.b7c4d8e9f012_rename_deployment_name_to_display_name",
)

_INDEX_REPAIR_TABLES: tuple[str, ...] = (
    "casbin_rule",
    "authz_role",
    "authz_role_assignment",
    "authz_team",
    "authz_team_member",
    "authz_share",
    "authz_audit_log",
    "authz_edit_lock",
    "knowledge_base",
    "ingestion_run",
    "memory_base",
    "memory_base_session",
    "memory_base_preprocessing_output",
    "memory_base_workflow_run",
    "message_ingestion_record",
    "deployment",
    "flow",
    "folder",
    "job",
    "message",
)

_CONSTRAINT_REPAIR_TABLES: tuple[str, ...] = tuple(
    t for t in _INDEX_REPAIR_TABLES if t not in {"flow", "folder", "job", "message", "deployment"}
)


def _load_models_metadata() -> sa.MetaData:
    # Importing the model package populates SQLModel.metadata with every table
    # Alembic's env.py compares during command.check().
    import langflow.services.database.models  # noqa: F401
    from sqlmodel import SQLModel

    return SQLModel.metadata


def _index_exists(conn: sa.Connection, table_name: str, index_name: str) -> bool:
    return index_name in {idx["name"] for idx in sa.inspect(conn).get_indexes(table_name)}


def _constraint_names(conn: sa.Connection, table_name: str) -> set[str]:
    inspector = sa.inspect(conn)
    names: set[str] = set()
    for getter in (inspector.get_foreign_keys, inspector.get_unique_constraints, inspector.get_check_constraints):
        for item in getter(table_name):
            if item.get("name"):
                names.add(item["name"])
    pk = inspector.get_pk_constraint(table_name)
    if pk.get("name"):
        names.add(pk["name"])
    return names


def _constraint_candidate_names(table_name: str, constraint: sa.Constraint) -> set[str]:
    names: set[str] = set()
    if constraint.name:
        names.add(constraint.name)

    if isinstance(constraint, sa.CheckConstraint):
        if constraint.name:
            names.add(f"ck_{table_name}_{constraint.name}")
    elif isinstance(constraint, sa.ForeignKeyConstraint):
        local_column = next((element.parent.name for element in constraint.elements), None)
        referred_table = next((element.column.table.name for element in constraint.elements), None)
        if local_column and referred_table:
            names.add(f"fk_{table_name}_{local_column}_{referred_table}")
    elif isinstance(constraint, sa.UniqueConstraint):
        first_column = next((column.name for column in constraint.columns), None)
        if first_column:
            names.add(f"uq_{table_name}_{first_column}")

    return names


def _run_original_idempotent_repairs() -> None:
    for module_name in _REPAIR_MODULES:
        module = importlib.import_module(module_name)
        module.op = op
        module.upgrade()


def _table_is_empty(conn: sa.Connection, table_name: str) -> bool:
    return conn.execute(sa.select(sa.literal(1)).select_from(sa.table(table_name)).limit(1)).first() is None


def _repair_missing_columns(conn: sa.Connection, metadata: sa.MetaData, table_names: Iterable[str]) -> None:
    for table_name in table_names:
        if table_name not in metadata.tables or not migration.table_exists(table_name, conn):
            continue
        is_empty = _table_is_empty(conn, table_name)
        with op.batch_alter_table(table_name, schema=None) as batch_op:
            for column in metadata.tables[table_name].columns:
                if migration.column_exists(table_name, column.name, conn):
                    continue
                column_copy = column.copy()
                if not is_empty and not column_copy.nullable and column_copy.server_default is None:
                    msg = (
                        f"Cannot automatically add non-nullable column {table_name}.{column.name} to a populated "
                        "legacy table without a safe default; clean/backfill this data before rerunning repair."
                    )
                    raise RuntimeError(msg)
                batch_op.add_column(column_copy)


def _repair_missing_indexes(conn: sa.Connection, metadata: sa.MetaData, table_names: Iterable[str]) -> None:
    for table_name in table_names:
        if table_name not in metadata.tables or not migration.table_exists(table_name, conn):
            continue
        for index in metadata.tables[table_name].indexes:
            if index.name and not _index_exists(conn, table_name, index.name):
                op.create_index(
                    index.name,
                    table_name,
                    [expr.name for expr in index.expressions],
                    unique=index.unique,
                    **index.dialect_kwargs,
                )


def _repair_missing_constraints(conn: sa.Connection, metadata: sa.MetaData, table_names: Iterable[str]) -> None:
    # PostgreSQL can add constraints in-place. SQLite cannot add most
    # constraints without table rebuilds, and SQLite legacy-drift repair is not
    # the production failure mode; skip rather than risking data rewrites.
    if conn.dialect.name == "sqlite":
        return

    for table_name in table_names:
        if table_name not in metadata.tables or not migration.table_exists(table_name, conn):
            continue
        existing = _constraint_names(conn, table_name)
        table = metadata.tables[table_name]
        with op.batch_alter_table(table_name, schema=None) as batch_op:
            for constraint in table.constraints:
                candidate_names = _constraint_candidate_names(table_name, constraint)
                if candidate_names & existing:
                    continue
                if not constraint.name:
                    continue
                if isinstance(constraint, sa.ForeignKeyConstraint):
                    referred = constraint.elements[0].column.table.name
                    kwargs = {"ondelete": constraint.ondelete}
                    if conn.dialect.name == "postgresql":
                        # Avoid validating legacy rows while installing the FK. Operators can
                        # validate later after cleaning any pre-existing orphan rows.
                        kwargs["postgresql_not_valid"] = True
                    batch_op.create_foreign_key(
                        constraint.name,
                        referred,
                        [element.parent.name for element in constraint.elements],
                        [element.column.name for element in constraint.elements],
                        **kwargs,
                    )
                elif isinstance(constraint, sa.UniqueConstraint):
                    # PostgreSQL has no NOT VALID mode for UNIQUE constraints; duplicate legacy rows
                    # must be cleaned before this strict repair can succeed.
                    batch_op.create_unique_constraint(constraint.name, [column.name for column in constraint.columns])
                elif isinstance(constraint, sa.CheckConstraint):
                    kwargs = {"postgresql_not_valid": True} if conn.dialect.name == "postgresql" else {}
                    batch_op.create_check_constraint(constraint.name, constraint.sqltext, **kwargs)


def upgrade() -> None:
    conn = op.get_bind()

    _run_original_idempotent_repairs()

    metadata = _load_models_metadata()
    _repair_missing_columns(conn, metadata, _INDEX_REPAIR_TABLES)
    _repair_missing_indexes(conn, metadata, _INDEX_REPAIR_TABLES)
    _repair_missing_constraints(conn, metadata, _CONSTRAINT_REPAIR_TABLES)

    # The authz foundations repair is responsible for idempotent system-role
    # seeding. Re-run it after constraint/index repair in case the table already
    # existed before this migration but the legacy DB missed the seed rows.
    importlib.import_module("langflow.alembic.versions.7c8d9e0f1a2b_authz_foundations")._seed_system_roles(conn)  # noqa: SLF001


def downgrade() -> None:
    # Repair migration is additive and intentionally has no destructive
    # downgrade; dropping repaired objects could delete operator data.
    pass
