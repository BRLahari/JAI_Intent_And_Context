"""Tests for Microsoft connector persistence table registration and token fields."""

from sqlmodel import SQLModel


def _model_field_names(model: type) -> set[str]:
    fields = getattr(model, "model_fields", None) or getattr(model, "__fields__", {})
    return set(fields)


def test_microsoft_connector_tables_are_registered_in_sqlmodel_metadata():
    import langflow.services.database.models  # noqa: F401

    expected_tables = {
        "microsoft_connection",
        "microsoft_token_record",
        "microsoft_confirmation",
        "microsoft_audit_log",
    }

    assert expected_tables.issubset(SQLModel.metadata.tables)


def test_microsoft_token_record_persists_only_encrypted_refresh_token_metadata():
    import langflow.services.database.models  # noqa: F401
    from langflow.services.database.models.microsoft_connector import MicrosoftTokenRecord

    field_names = _model_field_names(MicrosoftTokenRecord)
    column_names = set(MicrosoftTokenRecord.__table__.columns.keys())

    assert "encrypted_refresh_token" in field_names
    assert "encrypted_refresh_token" in column_names

    allowed_access_token_metadata = {"access_token_expires_at"}
    persisted_access_token_fields = {name for name in field_names | column_names if "access_token" in name}

    assert persisted_access_token_fields <= allowed_access_token_metadata
    assert "refresh_token" not in field_names
    assert "refresh_token" not in column_names
