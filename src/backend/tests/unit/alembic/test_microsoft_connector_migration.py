"""Smoke tests for the Microsoft connector Alembic migration."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import sqlalchemy as sa

if TYPE_CHECKING:
    from types import ModuleType
from alembic.migration import MigrationContext
from alembic.operations import Operations
from langflow.services.database.models.microsoft_connector.model import (
    MicrosoftAuditLog,
    MicrosoftConfirmation,
    MicrosoftConnection,
    MicrosoftTokenRecord,
)
from sqlalchemy import create_engine

_MIGRATION_PATH = (
    Path(__file__).resolve().parents[3]
    / "base/langflow/alembic/versions/9f2a1b6c3d4e_add_microsoft_connector_tables.py"
)
_EXPECTED_TABLES = {
    "microsoft_connection",
    "microsoft_token_record",
    "microsoft_confirmation",
    "microsoft_audit_log",
}
_EXPECTED_UNIQUE_COLUMNS = {
    "microsoft_connection": "connection_id",
    "microsoft_confirmation": "confirmation_id",
    "microsoft_audit_log": "audit_id",
}
_MIGRATION_TABLE_MODELS = {
    "microsoft_connection": MicrosoftConnection,
    "microsoft_token_record": MicrosoftTokenRecord,
    "microsoft_confirmation": MicrosoftConfirmation,
    "microsoft_audit_log": MicrosoftAuditLog,
}
_DATABASE_ONLY_INDEXES: dict[str, set[str]] = {
    "microsoft_connection": set(),
    "microsoft_token_record": set(),
    "microsoft_confirmation": set(),
    "microsoft_audit_log": set(),
}
_EXPECTED_MODEL_CREATED_AT_INDEXES = {
    "microsoft_connection": "ix_microsoft_connection_created_at",
    "microsoft_confirmation": "ix_microsoft_confirmation_created_at",
    "microsoft_audit_log": "ix_microsoft_audit_log_created_at",
}


@pytest.fixture
def migration_module() -> ModuleType:
    """Import the numeric-prefixed migration filename through importlib."""
    spec = importlib.util.spec_from_file_location("microsoft_connector_migration", _MIGRATION_PATH)
    if spec is None or spec.loader is None:
        pytest.fail(f"Could not load migration module from {_MIGRATION_PATH}")

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run_with_alembic_operations(connection: sa.Connection, migration_module: ModuleType, operation: str) -> None:
    operations = Operations(MigrationContext.configure(connection))
    migration_module.op = operations
    getattr(migration_module, operation)()


def _unique_index_columns(inspector: sa.Inspector, table_name: str) -> set[str]:
    return {
        column for index in inspector.get_indexes(table_name) if index["unique"] for column in index["column_names"]
    }


def _model_index_names(model: type) -> set[str]:
    return {index.name for index in model.__table__.indexes}


def test_microsoft_connector_migration_indexes_match_sqlmodel_metadata(migration_module: ModuleType) -> None:
    migration_indexes = migration_module._INDEXES

    assert set(migration_indexes) == set(_MIGRATION_TABLE_MODELS)
    assert set(_DATABASE_ONLY_INDEXES) == set(_MIGRATION_TABLE_MODELS)

    for table_name, model in _MIGRATION_TABLE_MODELS.items():
        declared_index_names = {index_name for index_name, _columns, _unique in migration_indexes[table_name]}
        model_index_names = _model_index_names(model)

        assert declared_index_names - model_index_names == _DATABASE_ONLY_INDEXES[table_name]

    for table_name, index_name in _EXPECTED_MODEL_CREATED_AT_INDEXES.items():
        assert index_name in _model_index_names(_MIGRATION_TABLE_MODELS[table_name])


def test_microsoft_connector_upgrade_creates_tables_and_unique_indexes(migration_module: ModuleType) -> None:
    engine = create_engine("sqlite:///:memory:")

    with engine.begin() as connection:
        _run_with_alembic_operations(connection, migration_module, "upgrade")

        inspector = sa.inspect(connection)
        assert set(inspector.get_table_names()) >= _EXPECTED_TABLES

        for table_name, unique_column in _EXPECTED_UNIQUE_COLUMNS.items():
            assert unique_column in _unique_index_columns(inspector, table_name)


def test_microsoft_connector_downgrade_removes_tables_after_sqlite_upgrade(migration_module: ModuleType) -> None:
    """SQLite supports this migration's table/index operations, so smoke-test downgrade too."""
    engine = create_engine("sqlite:///:memory:")

    with engine.begin() as connection:
        _run_with_alembic_operations(connection, migration_module, "upgrade")
        _run_with_alembic_operations(connection, migration_module, "downgrade")

        inspector = sa.inspect(connection)
        assert _EXPECTED_TABLES.isdisjoint(inspector.get_table_names())
