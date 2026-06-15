from __future__ import annotations

import inspect

from lfx.components.microsoft._shared.api_family import ServiceName
from lfx.components.microsoft.connector_service.adapters.graph_operations.registry import (
    list_graph_live_operation_names,
)
from lfx.components.microsoft.connector_service.registry import status
from lfx.components.microsoft.connector_service.registry.operations import list_operation_specs
from lfx.components.microsoft.connector_service.registry.status import (
    get_registered_operation_metadata,
    list_live_adapter_supported_operation_names,
    list_mock_supported_operation_names,
    list_operation_names_by_application,
    list_registered_operation_names,
)

_POWERPOINT_OPERATIONS = {
    "powerpoint.search_presentations",
    "powerpoint.get_presentation_metadata",
    "powerpoint.download_presentation",
    "powerpoint.extract_text",
    "powerpoint.create_from_template",
    "powerpoint.add_slide",
    "powerpoint.update_slide",
    "powerpoint.upload_presentation",
    "powerpoint.replace_presentation",
    "powerpoint.delete_presentation",
}


def test_registered_operation_names_document_current_count_including_powerpoint() -> None:
    operation_names = list_registered_operation_names()

    assert len(operation_names) == 96
    assert set(operation_names) >= _POWERPOINT_OPERATIONS


def test_public_operation_specs_do_not_expose_service_level_graph_operations() -> None:
    operation_names = [spec.operation for spec in list_operation_specs()]

    assert all(not operation.startswith("graph.") for operation in operation_names)


def test_operation_names_can_be_listed_by_application() -> None:
    operation_names_by_application = list_operation_names_by_application()

    assert operation_names_by_application["outlook_mail"][0] == "outlook.search_emails"
    assert len(operation_names_by_application["calendar"]) == 7
    assert set(operation_names_by_application["powerpoint"]) == _POWERPOINT_OPERATIONS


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
    assert all(not operation.startswith("graph.") for operation in live_supported)


def test_powerpoint_live_adapter_supported_operation_names_include_all_intended_operations() -> None:
    assert set(list_live_adapter_supported_operation_names("powerpoint")) == _POWERPOINT_OPERATIONS


def test_live_supported_graph_operation_count_matches_registered_graph_handlers() -> None:
    registered_graph_handler_names = {
        spec.operation
        for spec in list_operation_specs()
        if spec.service == ServiceName.GRAPH and spec.operation in list_graph_live_operation_names()
    }
    live_supported_graph_handler_names = set(list_live_adapter_supported_operation_names()) & set(
        list_graph_live_operation_names()
    )

    assert len(live_supported_graph_handler_names) == len(registered_graph_handler_names)
    assert live_supported_graph_handler_names == registered_graph_handler_names


def test_status_helper_imports_public_graph_registry_not_private_mapping() -> None:
    status_source = inspect.getsource(status)

    assert "list_graph_live_operation_names" in status_source
    assert "_GRAPH_OPERATIONS" not in status_source


def test_live_status_matrix_represents_all_live_adapter_families() -> None:
    live_by_application = {
        application: set(list_live_adapter_supported_operation_names(application))
        for application in list_operation_names_by_application()
    }

    assert live_by_application["graph"]
    assert live_by_application["powerbi"]
    assert live_by_application["fabric"]
    assert live_by_application["dataverse"]
    assert live_by_application["dynamics"]
    assert live_by_application["powerpoint"] == _POWERPOINT_OPERATIONS
