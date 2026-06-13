from __future__ import annotations

from lfx.components.microsoft.connector_service.registry.status import (
    get_registered_operation_metadata,
    list_live_adapter_supported_operation_names,
    list_mock_supported_operation_names,
    list_operation_names_by_application,
    list_registered_operation_names,
)


def test_registered_operation_names_document_current_count_before_powerpoint() -> None:
    operation_names = list_registered_operation_names()

    assert len(operation_names) == 86
    assert "powerpoint.create_presentation" not in operation_names


def test_operation_names_can_be_listed_by_application() -> None:
    operation_names_by_application = list_operation_names_by_application()

    assert operation_names_by_application["outlook_mail"][0] == "outlook.search_emails"
    assert len(operation_names_by_application["calendar"]) == 7
    assert "powerpoint" not in operation_names_by_application


def test_registered_operation_metadata_is_public_metadata_model() -> None:
    metadata = get_registered_operation_metadata("outlook.search_emails")

    assert metadata.operation == "outlook.search_emails"
    assert metadata.application == "outlook_mail"
    assert metadata.request_fields == ["query", "folder_id", "top", "select"]


def test_mock_and_live_adapter_status_are_explicit_and_separate() -> None:
    registered = set(list_registered_operation_names())
    mock_supported = set(list_mock_supported_operation_names())
    live_supported = set(list_live_adapter_supported_operation_names())

    assert mock_supported <= registered
    assert live_supported <= registered
    assert mock_supported == registered
    assert "outlook.search_emails" in live_supported
    assert "excel.create_workbook" not in live_supported
