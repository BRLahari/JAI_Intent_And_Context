"""Confluence operation-set contract for Microsoft Connector Service consumers."""

from lfx.components.microsoft._shared.api_family import ApiFamily, ServiceName
from lfx.components.microsoft._shared.operation_phase import OperationPhase
from lfx.components.microsoft._shared.risk import RiskLevel
from lfx.components.microsoft.connector_service.registry import list_operation_specs


def _legacy_operation(*parts: str) -> str:
    return ".".join(parts)


EXPECTED_CONFLUENCE_OPERATIONS = {
    "outlook.search_emails": ("outlook_mail", ServiceName.GRAPH, ApiFamily.MICROSOFT_GRAPH, RiskLevel.READ),
    "calendar.create_event": ("calendar", ServiceName.GRAPH, ApiFamily.MICROSOFT_GRAPH, RiskLevel.WRITE_HIGH),
    "todo.create_task": ("todo", ServiceName.GRAPH, ApiFamily.MICROSOFT_GRAPH, RiskLevel.WRITE_LOW),
    "onedrive.search_files": ("onedrive", ServiceName.GRAPH, ApiFamily.MICROSOFT_GRAPH, RiskLevel.READ),
    "planner.assign_task": ("planner", ServiceName.GRAPH, ApiFamily.MICROSOFT_GRAPH, RiskLevel.WRITE_HIGH),
    "excel.read_range": ("excel", ServiceName.GRAPH, ApiFamily.MICROSOFT_GRAPH, RiskLevel.READ),
    "bookings.create_appointment": ("bookings", ServiceName.GRAPH, ApiFamily.MICROSOFT_GRAPH, RiskLevel.WRITE_HIGH),
    "powerbi.refresh_dataset": ("powerbi", ServiceName.POWERBI, ApiFamily.POWERBI_REST, RiskLevel.WRITE_HIGH),
    "fabric.run_pipeline": ("fabric", ServiceName.FABRIC, ApiFamily.FABRIC_REST, RiskLevel.WRITE_HIGH),
    "dataverse.update_record": (
        "dataverse",
        ServiceName.DATAVERSE,
        ApiFamily.DATAVERSE_WEB_API,
        RiskLevel.WRITE_HIGH,
    ),
    "dynamics.create_lead": ("dynamics", ServiceName.DATAVERSE, ApiFamily.DATAVERSE_WEB_API, RiskLevel.WRITE_HIGH),
}
EXPECTED_PHASES = {
    "outlook.search_emails": OperationPhase.PHASE_1,
    "calendar.create_event": OperationPhase.PHASE_1,
    "todo.create_task": OperationPhase.PHASE_2,
    "onedrive.search_files": OperationPhase.PHASE_2,
    "planner.assign_task": OperationPhase.PHASE_2,
    "excel.read_range": OperationPhase.PHASE_2,
    "bookings.create_appointment": OperationPhase.PHASE_3,
    "powerbi.refresh_dataset": OperationPhase.PHASE_3,
    "fabric.run_pipeline": OperationPhase.PHASE_3,
    "dataverse.update_record": OperationPhase.PHASE_3,
    "dynamics.create_lead": OperationPhase.PHASE_3,
}
REMOVED_LEGACY_OPERATIONS = {
    _legacy_operation("graph", "mail", "messages", "list"),
    _legacy_operation("graph", "mail", "send"),
    _legacy_operation("dataverse", "rows", "update"),
}


def _specs_by_operation():
    return {spec.operation: spec for spec in list_operation_specs()}


def test_confluence_required_operation_set_is_registered() -> None:
    specs = _specs_by_operation()

    assert specs.keys() >= EXPECTED_CONFLUENCE_OPERATIONS.keys()
    assert specs.keys().isdisjoint(REMOVED_LEGACY_OPERATIONS)


def test_confluence_operations_keep_expected_routing_metadata() -> None:
    specs = _specs_by_operation()

    for operation, (application, service, api_family, risk_level) in EXPECTED_CONFLUENCE_OPERATIONS.items():
        spec = specs[operation]
        assert spec.application == application
        assert spec.service == service
        assert spec.api_family == api_family
        assert spec.risk_level == risk_level
        assert spec.phase == EXPECTED_PHASES[operation]
        assert spec.required_scopes
        assert spec.request_fields
        assert spec.response_fields


def test_high_risk_confluence_operations_require_confirmation() -> None:
    specs = _specs_by_operation()

    for operation in EXPECTED_CONFLUENCE_OPERATIONS:
        spec = specs[operation]
        assert spec.risk_level in {RiskLevel.READ, RiskLevel.WRITE_LOW, RiskLevel.WRITE_HIGH}
        if spec.risk_level == RiskLevel.WRITE_HIGH:
            assert spec.requires_confirmation is True
