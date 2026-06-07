"""Consistency tests for Microsoft connector migration indexes and SQLModel metadata."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from langflow.services.database.models.microsoft_connector.model import (
    MicrosoftAuditLog,
    MicrosoftConfirmation,
    MicrosoftConnection,
    MicrosoftTokenRecord,
)

if TYPE_CHECKING:
    from types import ModuleType

_MIGRATION_PATH = (
    Path(__file__).resolve().parents[4]
    / "base/langflow/alembic/versions/9f2a1b6c3d4e_add_microsoft_connector_tables.py"
)
_TABLE_MODELS = {
    "microsoft_connection": MicrosoftConnection,
    "microsoft_token_record": MicrosoftTokenRecord,
    "microsoft_confirmation": MicrosoftConfirmation,
    "microsoft_audit_log": MicrosoftAuditLog,
}
_EXPECTED_CREATED_AT_INDEXES = {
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


def _model_index_names(model: type) -> set[str]:
    return {index.name for index in model.__table__.indexes}


def test_microsoft_connector_migration_indexes_are_declared_on_sqlmodel_metadata(
    migration_module: ModuleType,
) -> None:
    migration_indexes = migration_module._INDEXES

    assert set(migration_indexes) == set(_TABLE_MODELS)

    for table_name, model in _TABLE_MODELS.items():
        migration_index_names = {index_name for index_name, _columns, _unique in migration_indexes[table_name]}
        model_index_names = _model_index_names(model)

        assert migration_index_names <= model_index_names

    for table_name, index_name in _EXPECTED_CREATED_AT_INDEXES.items():
        assert index_name in _model_index_names(_TABLE_MODELS[table_name])

    assert "ix_microsoft_token_record_created_at" not in _model_index_names(MicrosoftTokenRecord)
