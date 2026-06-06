"""Tests for the Microsoft connector operation registry contracts."""

import pytest
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError
from lfx.components.microsoft._shared.risk import RiskLevel
from lfx.components.microsoft._shared.schemas import (
    MicrosoftError,
    MicrosoftInvokeContext,
    MicrosoftInvokeRequest,
    MicrosoftInvokeResponse,
)
from lfx.components.microsoft.connector_service.registry import (
    get_operation_spec,
    list_operation_specs,
    resolve_operation_spec,
)
from lfx.components.microsoft.connector_service.registry.operation_spec import OperationSpec
from pydantic import ValidationError


def test_all_operation_names_are_unique() -> None:
    specs = list_operation_specs()

    operation_names = [spec.operation for spec in specs]

    assert len(operation_names) == len(set(operation_names))


def test_every_operation_has_required_contract_metadata() -> None:
    for spec in list_operation_specs():
        assert spec.risk_level
        assert spec.api_family
        assert spec.required_scopes


def test_write_high_and_destructive_operations_require_confirmation() -> None:
    for spec in list_operation_specs():
        if spec.risk_level in {RiskLevel.WRITE_HIGH, RiskLevel.DESTRUCTIVE}:
            assert spec.requires_confirmation is True


def test_unknown_operation_raises_controlled_microsoft_error() -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        get_operation_spec("graph.unknown.operation")

    assert exc_info.value.code == "OPERATION_NOT_IMPLEMENTED"
    assert exc_info.value.details == {"operation": "graph.unknown.operation"}


def test_microsoft_invoke_request_validates_valid_payload() -> None:
    request = MicrosoftInvokeRequest(
        operation="graph.me.get",
        connection_id="conn_123",
        payload={"select": ["displayName", "mail"]},
    )

    assert request.operation == "graph.me.get"
    assert request.connection_id == "conn_123"
    assert request.payload == {"select": ["displayName", "mail"]}


def test_microsoft_invoke_request_accepts_matching_operation_metadata() -> None:
    request = MicrosoftInvokeRequest(
        operation="graph.me.get",
        connection_id="conn_123",
        application="Microsoft Graph",
        service="graph",
        api_family="microsoft_graph",
        risk_level="read",
        required_scopes=["User.Read"],
    )

    spec = resolve_operation_spec(request)

    assert spec == get_operation_spec(request.operation)


def test_microsoft_invoke_request_uses_registry_metadata_when_omitted() -> None:
    request = MicrosoftInvokeRequest(operation="graph.me.get", connection_id="conn_123")

    spec = resolve_operation_spec(request)

    assert spec.application == "Microsoft Graph"
    assert spec.service == "graph"
    assert spec.api_family == "microsoft_graph"
    assert spec.risk_level == "read"


@pytest.mark.parametrize(
    ("field", "provided", "expected"),
    [
        ("application", "Outlook Mail", "Microsoft Graph"),
        ("service", "powerbi", "graph"),
        ("api_family", "powerbi_rest", "microsoft_graph"),
        ("risk_level", "write_low", "read"),
    ],
)
def test_microsoft_invoke_request_rejects_operation_metadata_mismatch(field: str, provided: str, expected: str) -> None:
    request = MicrosoftInvokeRequest(operation="graph.me.get", connection_id="conn_123", **{field: provided})

    with pytest.raises(MicrosoftConnectorError) as exc_info:
        resolve_operation_spec(request)

    assert exc_info.value.code == "INVALID_INPUT"
    assert exc_info.value.details == {
        "operation": "graph.me.get",
        "mismatches": {field: {"provided": provided, "expected": expected}},
    }


def test_microsoft_invoke_request_rejects_required_scope_mismatch() -> None:
    request = MicrosoftInvokeRequest(
        operation="graph.me.get",
        connection_id="conn_123",
        required_scopes=["Mail.Read"],
    )

    with pytest.raises(MicrosoftConnectorError) as exc_info:
        resolve_operation_spec(request)

    assert exc_info.value.code == "INVALID_INPUT"
    assert exc_info.value.details == {
        "operation": "graph.me.get",
        "mismatches": {"required_scopes": {"provided": ["Mail.Read"], "expected": ["User.Read"]}},
    }


def test_microsoft_invoke_context_maps_jai_component_header() -> None:
    context = MicrosoftInvokeContext.model_validate(
        {"session_id": "session_123", "X-JAI-Component": "component_123", "tool": "graph_me_get"}
    )

    assert context.session_id == "session_123"
    assert context.component_id == "component_123"
    assert context.tool == "graph_me_get"
    assert context.model_dump()["component_id"] == "component_123"


def test_successful_microsoft_invoke_response_serializes_audit_id() -> None:
    response = MicrosoftInvokeResponse(operation="graph.me.get", success=True, audit_id="maudit_123")

    assert response.model_dump()["audit_id"] == "maudit_123"


def test_error_microsoft_invoke_response_serializes_audit_id() -> None:
    response = MicrosoftInvokeResponse(
        operation="graph.me.get",
        success=False,
        audit_id="maudit_123",
        error=MicrosoftError(code="MICROSOFT_API_ERROR", message="Request failed"),
    )

    assert response.model_dump()["audit_id"] == "maudit_123"


def test_invalid_risk_level_fails_validation() -> None:
    with pytest.raises(ValidationError):
        OperationSpec(
            operation="graph.invalid",
            application="Microsoft Graph",
            service="graph",
            api_family="microsoft_graph",
            risk_level="unsafe",
            required_scopes=("User.Read",),
            description="Invalid risk test operation.",
        )
