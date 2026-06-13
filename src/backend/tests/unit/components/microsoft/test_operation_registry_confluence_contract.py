"""Confluence contract tests for Microsoft application-level operation names."""

import re

from langflow.api.v1.microsoft import MicrosoftOperationsResponse
from lfx.components.microsoft._shared.operation_phase import OperationPhase
from lfx.components.microsoft._shared.risk import RiskLevel
from lfx.components.microsoft._shared.schemas import MicrosoftOperationMetadata
from lfx.components.microsoft.connector_service.registry import list_operation_specs


def _legacy_operation(*parts: str) -> str:
    return ".".join(parts)


PHASE_1_OPERATIONS = {
    "outlook.search_emails",
    "outlook.read_email",
    "outlook.read_email_thread",
    "outlook.create_draft",
    "outlook.update_draft",
    "outlook.send_draft",
    "outlook.reply_email",
    "outlook.archive_email",
    "outlook.delete_email",
    "calendar.list_events",
    "calendar.get_event",
    "calendar.find_free_busy",
    "calendar.suggest_meeting_times",
    "calendar.create_event",
    "calendar.update_event",
    "calendar.cancel_event",
    "sharepoint.list_sites",
    "sharepoint.list_drives",
    "sharepoint.search_documents",
    "sharepoint.read_file",
    "sharepoint.list_items",
    "sharepoint.create_list_item",
    "sharepoint.update_list_item",
    "sharepoint.delete_item",
    "teams.list_teams",
    "teams.list_channels",
    "teams.list_chats",
    "teams.send_channel_message",
    "teams.send_chat_message",
    "teams.notify_user",
}

PHASE_2_OPERATIONS = {
    "excel.read_workbook",
    "excel.read_worksheet",
    "excel.read_table",
    "excel.read_range",
    "excel.append_rows",
    "excel.update_range",
    "excel.analyze_workbook",
    "todo.list_task_lists",
    "todo.list_tasks",
    "todo.create_task",
    "todo.update_task",
    "todo.complete_task",
    "todo.remove_task",
    "onedrive.search_files",
    "onedrive.read_file",
    "onedrive.list_folder",
    "onedrive.download_file",
    "onedrive.upload_file",
    "onedrive.create_folder",
    "onedrive.remove_file",
    "onedrive.index_folder_for_rag",
    "planner.list_plans",
    "planner.list_buckets",
    "planner.list_tasks",
    "planner.create_task",
    "planner.update_task",
    "planner.assign_task",
    "planner.remove_task",
}

PHASE_3_OPERATIONS = {
    "dataverse.query_table",
    "dataverse.get_record",
    "dataverse.create_record",
    "dataverse.update_record",
    "dataverse.remove_record",
    "dataverse.execute_action",
    "dynamics.get_account_summary",
    "dynamics.create_lead",
    "dynamics.update_opportunity",
    "dynamics.create_case",
    "dynamics.add_activity",
    "bookings.list_businesses",
    "bookings.list_services",
    "bookings.list_staff",
    "bookings.create_appointment",
    "bookings.cancel_appointment",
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
    "powerbi.list_workspaces",
    "powerbi.list_reports",
    "powerbi.list_datasets",
    "powerbi.query_dataset",
    "powerbi.refresh_dataset",
    "powerbi.get_report_metadata",
    "fabric.list_workspaces",
    "fabric.list_items",
    "fabric.get_item_definition",
    "fabric.run_pipeline",
    "fabric.get_operation_status",
    "fabric.query_warehouse",
}

REQUIRED_OPERATIONS = PHASE_1_OPERATIONS | PHASE_2_OPERATIONS | PHASE_3_OPERATIONS
OLD_PUBLIC_OPERATION_NAMES = {
    _legacy_operation("graph", "mail", "messages", "list"),
    _legacy_operation("graph", "mail", "messages", "get"),
    _legacy_operation("graph", "mail", "send"),
    _legacy_operation("graph", "calendar", "events", "list"),
    _legacy_operation("graph", "drive", "files", "list"),
    _legacy_operation("dataverse", "rows", "update"),
}
EXPECTED_PHASES = {
    **dict.fromkeys(PHASE_1_OPERATIONS, OperationPhase.PHASE_1),
    **dict.fromkeys(PHASE_2_OPERATIONS, OperationPhase.PHASE_2),
    **dict.fromkeys(PHASE_3_OPERATIONS, OperationPhase.PHASE_3),
}
EXPECTED_DISPLAY_NAMES = {
    "outlook_mail": "Outlook Mail",
    "calendar": "Outlook Calendar",
    "sharepoint": "SharePoint",
    "teams": "Microsoft Teams",
    "excel": "Excel",
    "todo": "Microsoft To Do",
    "onedrive": "OneDrive",
    "planner": "Planner",
    "bookings": "Bookings",
    "powerpoint": "PowerPoint",
    "powerbi": "Power BI",
    "fabric": "Microsoft Fabric",
    "dataverse": "Dataverse",
    "dynamics": "Dynamics 365",
}

INTERNAL_ONLY_TEST_APPLICATIONS = {"e2e_testing"}
INTERNAL_ONLY_TEST_OPERATION_PREFIXES = ("e2e.",)

INTERNAL_SMOKE_PUBLIC_OPERATIONS = {
    "connection_smoke": "outlook.search_emails",
    "read_operation": "outlook.search_emails",
    "high_risk_confirmation": "outlook.send_draft",
    "permission_failure": "outlook.search_emails",
    "error_normalization": "outlook.search_emails",
}


def _specs_by_operation():
    return {spec.operation: spec for spec in list_operation_specs()}


def test_every_required_confluence_operation_exists() -> None:
    specs = _specs_by_operation()

    assert specs.keys() >= REQUIRED_OPERATIONS


def test_no_old_service_level_public_operation_names_remain() -> None:
    specs = _specs_by_operation()

    assert OLD_PUBLIC_OPERATION_NAMES.isdisjoint(specs)


def test_internal_only_test_operations_are_not_public_registry_contracts() -> None:
    for spec in list_operation_specs():
        assert spec.application not in INTERNAL_ONLY_TEST_APPLICATIONS
        assert not spec.operation.startswith(INTERNAL_ONLY_TEST_OPERATION_PREFIXES)


def test_internal_smoke_coverage_uses_public_application_operations() -> None:
    specs = _specs_by_operation()

    assert set(INTERNAL_SMOKE_PUBLIC_OPERATIONS.values()) <= specs.keys()
    assert specs[INTERNAL_SMOKE_PUBLIC_OPERATIONS["high_risk_confirmation"]].requires_confirmation is True
    for operation in INTERNAL_SMOKE_PUBLIC_OPERATIONS.values():
        assert specs[operation].application not in INTERNAL_ONLY_TEST_APPLICATIONS


def test_application_is_snake_case_and_display_name_exists() -> None:
    for spec in list_operation_specs():
        assert re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", spec.application)
        assert spec.display_name
        if spec.application in EXPECTED_DISPLAY_NAMES:
            assert spec.display_name == EXPECTED_DISPLAY_NAMES[spec.application]


def test_phase_matches_confluence_expectations() -> None:
    specs = _specs_by_operation()

    for operation, phase in EXPECTED_PHASES.items():
        assert specs[operation].phase == phase


def test_onedrive_index_folder_for_rag_confluence_contract() -> None:
    spec = _specs_by_operation()["onedrive.index_folder_for_rag"]

    assert spec.risk_level == "write_low"
    assert spec.requires_confirmation is False
    assert spec.required_scopes == ("Files.Read.All",)
    assert spec.phase == OperationPhase.PHASE_2
    assert spec.application == "onedrive"


def test_write_high_and_destructive_operations_require_confirmation() -> None:
    for spec in list_operation_specs():
        if spec.risk_level in {RiskLevel.WRITE_HIGH, RiskLevel.DESTRUCTIVE}:
            assert spec.requires_confirmation is True


def test_every_operation_declares_scopes_request_fields_and_response_fields() -> None:
    for spec in list_operation_specs():
        assert spec.required_scopes
        assert spec.request_fields
        assert spec.response_fields


def test_operations_response_can_serialize_every_public_spec_without_internal_testing_applications() -> None:
    metadata = [MicrosoftOperationMetadata.model_validate(spec.model_dump()) for spec in list_operation_specs()]
    response = MicrosoftOperationsResponse(operations=metadata)

    assert response.model_dump_json()
    assert {operation.application for operation in response.operations}.isdisjoint(INTERNAL_ONLY_TEST_APPLICATIONS)
