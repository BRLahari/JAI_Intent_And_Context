"""Tests for Microsoft connector persistence model indexes."""

from langflow.services.database.models.microsoft_connector.model import (
    MicrosoftAuditLog,
    MicrosoftConfirmation,
    MicrosoftConnection,
    MicrosoftConnectionSlot,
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


def test_microsoft_connection_slot_has_expected_indexes():
    assert {
        "ix_microsoft_connection_slot_user_id",
        "ix_microsoft_connection_slot_flow_id",
        "ix_microsoft_connection_slot_connection_slot",
        "ix_microsoft_connection_slot_connection_id",
        "ix_microsoft_connection_slot_status",
        "ix_microsoft_connection_slot_created_at",
        "ix_microsoft_connection_slot_user_flow_slot_status",
    } <= _index_names(MicrosoftConnectionSlot)
    assert _index_column_names(MicrosoftConnectionSlot, "ix_microsoft_connection_slot_user_flow_slot_status") == [
        "user_id",
        "flow_id",
        "connection_slot",
        "status",
    ]
