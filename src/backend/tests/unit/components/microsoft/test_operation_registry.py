"""Tests for the Microsoft connector operation registry contracts."""

import pytest
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError
from lfx.components.microsoft._shared.risk import RiskLevel
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
from lfx.components.microsoft.connector_service.registry import get_operation_spec, list_operation_specs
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
