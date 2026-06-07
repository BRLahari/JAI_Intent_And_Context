"""Tests for Microsoft connector persistence model indexes."""

from langflow.services.database.models.microsoft_connector.model import (
    MicrosoftAuditLog,
    MicrosoftConfirmation,
    MicrosoftConnection,
    MicrosoftTokenRecord,
)


def _index_names(model: type) -> set[str]:
    return {index.name for index in model.__table__.indexes}


def _index_column_names(model: type, index_name: str) -> list[str]:
    index = next(index for index in model.__table__.indexes if index.name == index_name)
    return [column.name for column in index.columns]


def test_microsoft_connection_has_created_at_index():
    assert "ix_microsoft_connection_created_at" in _index_names(MicrosoftConnection)
    assert _index_column_names(MicrosoftConnection, "ix_microsoft_connection_created_at") == ["created_at"]


def test_microsoft_confirmation_has_created_at_index():
    assert "ix_microsoft_confirmation_created_at" in _index_names(MicrosoftConfirmation)
    assert _index_column_names(MicrosoftConfirmation, "ix_microsoft_confirmation_created_at") == ["created_at"]


def test_microsoft_audit_log_has_created_at_index():
    assert "ix_microsoft_audit_log_created_at" in _index_names(MicrosoftAuditLog)
    assert _index_column_names(MicrosoftAuditLog, "ix_microsoft_audit_log_created_at") == ["created_at"]


def test_microsoft_token_record_has_no_created_at_index():
    assert "ix_microsoft_token_record_created_at" not in _index_names(MicrosoftTokenRecord)
