"""Consistency tests for Microsoft connector migration indexes and SQLModel metadata."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from langflow.services.database.models.microsoft_connector.model import (
    MicrosoftAuditLog,
    MicrosoftConfirmation,
    MicrosoftConnection,
    MicrosoftConnectionSlot,
    MicrosoftTokenRecord,
)
from sqlalchemy import create_engine

if TYPE_CHECKING:
    from types import ModuleType

_MIGRATION_PATH = (
    Path(__file__).resolve().parents[4]
    / "base/langflow/alembic/versions/9f2a1b6c3d4e_add_microsoft_connector_tables.py"
)
_SLOT_MIGRATION_PATH = (
    Path(__file__).resolve().parents[4]
    / "base/langflow/alembic/versions/a8c7e2d4f901_add_microsoft_connection_slots.py"
)
_TABLE_MODELS = {
    "microsoft_connection": MicrosoftConnection,
    "microsoft_token_record": MicrosoftTokenRecord,
    "microsoft_confirmation": MicrosoftConfirmation,
    "microsoft_audit_log": MicrosoftAuditLog,
}
_SLOT_TABLE_MODELS = {"microsoft_connection_slot": MicrosoftConnectionSlot}
_EXPECTED_CREATED_AT_INDEXES = {
    "microsoft_connection": "ix_microsoft_connection_created_at",
    "microsoft_confirmation": "ix_microsoft_confirmation_created_at",
    "microsoft_audit_log": "ix_microsoft_audit_log_created_at",
    "microsoft_connection_slot": "ix_microsoft_connection_slot_created_at",
}
_EXPECTED_SLOT_SERVER_DEFAULTS = {
    "connection_slot": "default",
    "status": "active",
    "metadata": "{}",
}


def _load_migration_module(path: Path, module_name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        pytest.fail(f"Could not load migration module from {path}")

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def migration_module() -> ModuleType:
    """Import the numeric-prefixed base migration filename through importlib."""
    return _load_migration_module(_MIGRATION_PATH, "microsoft_connector_migration")


@pytest.fixture
def slot_migration_module() -> ModuleType:
    """Import the numeric-prefixed slot migration filename through importlib."""
    return _load_migration_module(_SLOT_MIGRATION_PATH, "microsoft_connection_slot_migration")


def _model_index_names(model: type) -> set[str]:
    return {index.name for index in model.__table__.indexes}


def _run_with_alembic_operations(connection: sa.Connection, migration_module: ModuleType, operation: str) -> None:
    operations = Operations(MigrationContext.configure(connection))
    migration_module.op = operations
    getattr(migration_module, operation)()


def _normalize_default(default: object) -> str | None:
    if default is None:
        return None
    default_text = str(default).strip()
    if default_text.startswith("'") and default_text.endswith("'"):
        default_text = default_text[1:-1]
    return default_text.replace("::json", "")


def test_microsoft_connector_migration_indexes_are_declared_on_sqlmodel_metadata(
    migration_module: ModuleType,
    slot_migration_module: ModuleType,
) -> None:
    migration_indexes = migration_module._INDEXES | slot_migration_module._INDEXES
    table_models = _TABLE_MODELS | _SLOT_TABLE_MODELS

    assert set(migration_indexes) == set(table_models)
    assert "microsoft_connection_slot" in table_models

    for table_name, model in table_models.items():
        migration_index_names = {index_name for index_name, _columns, _unique in migration_indexes[table_name]}
        model_index_names = _model_index_names(model)

        assert migration_index_names <= model_index_names

    for table_name, index_name in _EXPECTED_CREATED_AT_INDEXES.items():
        assert index_name in _model_index_names(table_models[table_name])

    assert "ix_microsoft_token_record_created_at" not in _model_index_names(MicrosoftTokenRecord)


def test_microsoft_connection_slot_fresh_migration_path_creates_table(
    migration_module: ModuleType,
    slot_migration_module: ModuleType,
) -> None:
    engine = create_engine("sqlite:///:memory:")

    with engine.begin() as connection:
        _run_with_alembic_operations(connection, migration_module, "upgrade")
        _run_with_alembic_operations(connection, slot_migration_module, "upgrade")

        inspector = sa.inspect(connection)
        assert "microsoft_connection_slot" in inspector.get_table_names()

        index_names = {index["name"] for index in inspector.get_indexes("microsoft_connection_slot")}
        assert slot_migration_module._INDEXES["microsoft_connection_slot"]  # Guard test fixture drift.
        assert {
            index_name for index_name, _columns, _unique in slot_migration_module._INDEXES["microsoft_connection_slot"]
        } <= index_names

        column_defaults = {
            column["name"]: _normalize_default(column.get("default"))
            for column in inspector.get_columns("microsoft_connection_slot")
        }
        for column_name, expected_default in _EXPECTED_SLOT_SERVER_DEFAULTS.items():
            assert column_defaults[column_name] == expected_default
