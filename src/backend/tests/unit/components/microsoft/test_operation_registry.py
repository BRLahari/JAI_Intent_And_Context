"""Tests for the Microsoft connector operation registry contracts."""

import pytest
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError
from lfx.components.microsoft._shared.risk import RiskLevel
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeContext, MicrosoftOperationMetadata
from lfx.components.microsoft.connector_service.registry import (
    get_operation_spec,
    list_operation_specs,
    resolve_operation_spec,
)
from lfx.components.microsoft.connector_service.registry.operation_spec import OperationSpec
from pydantic import ValidationError

DEFAULT_OPERATION = "outlook.search_emails"


def _request_payload(operation: str = DEFAULT_OPERATION) -> dict[str, object]:
    spec = get_operation_spec(operation)
    return {
        "operation": spec.operation,
        "connection_id": "conn_123",
        "application": spec.application,
        "service": spec.service,
        "api_family": spec.api_family,
        "risk_level": spec.risk_level,
        "required_scopes": list(spec.required_scopes),
    }


def test_all_operation_names_are_unique() -> None:
    specs = list_operation_specs()

    operation_names = [spec.operation for spec in specs]

    assert len(operation_names) == len(set(operation_names))


def test_every_operation_has_required_contract_metadata() -> None:
    for spec in list_operation_specs():
        assert spec.risk_level
        assert spec.api_family
        assert spec.required_scopes
        assert spec.request_fields
        assert spec.response_fields


def test_write_high_and_destructive_operations_require_confirmation() -> None:
    for spec in list_operation_specs():
        if spec.risk_level in {RiskLevel.WRITE_HIGH, RiskLevel.DESTRUCTIVE}:
            assert spec.requires_confirmation is True


def test_unknown_operation_raises_controlled_microsoft_error() -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        get_operation_spec("graph.unknown.operation")

    assert exc_info.value.code == "OPERATION_NOT_IMPLEMENTED"
    assert exc_info.value.details == {"operation": "graph.unknown.operation"}


def test_registry_specs_use_snake_case_application_and_display_name() -> None:
    for spec in list_operation_specs():
        assert spec.application == spec.application.lower()
        assert " " not in spec.application
        assert spec.display_name
        assert spec.phase


def test_onedrive_index_folder_for_rag_registry_contract() -> None:
    spec = get_operation_spec("onedrive.index_folder_for_rag")

    assert spec.risk_level == "write_low"
    assert spec.requires_confirmation is False
    assert spec.required_scopes == ("Files.Read.All",)
    assert spec.application == "onedrive"


def test_operation_metadata_can_serialize_every_spec() -> None:
    for spec in list_operation_specs():
        metadata = MicrosoftOperationMetadata.model_validate(spec.model_dump())
        assert metadata.model_dump_json()


def test_microsoft_invoke_request_accepts_matching_operation_metadata() -> None:
    from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest

    request = MicrosoftInvokeRequest.model_validate(_request_payload())

    spec = resolve_operation_spec(request)

    assert spec == get_operation_spec(request.operation)


@pytest.mark.parametrize(
    ("field", "provided", "expected"),
    [
        ("application", "calendar", "outlook_mail"),
        ("service", "powerbi", "graph"),
        ("api_family", "powerbi_rest", "microsoft_graph"),
        ("risk_level", "write_low", "read"),
    ],
)
def test_microsoft_invoke_request_rejects_operation_metadata_mismatch(field: str, provided: str, expected: str) -> None:
    from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest

    payload = _request_payload()
    payload[field] = provided
    request = MicrosoftInvokeRequest.model_validate(payload)

    with pytest.raises(MicrosoftConnectorError) as exc_info:
        resolve_operation_spec(request)

    assert exc_info.value.code == "INVALID_INPUT"
    assert exc_info.value.details == {
        "operation": DEFAULT_OPERATION,
        "mismatches": {field: {"provided": provided, "expected": expected}},
    }


def test_microsoft_invoke_request_rejects_required_scope_mismatch() -> None:
    from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest

    payload = _request_payload()
    payload["required_scopes"] = ["Mail.Send"]
    request = MicrosoftInvokeRequest.model_validate(payload)

    with pytest.raises(MicrosoftConnectorError) as exc_info:
        resolve_operation_spec(request)

    assert exc_info.value.code == "INVALID_INPUT"
    assert exc_info.value.details == {
        "operation": DEFAULT_OPERATION,
        "mismatches": {"required_scopes": {"provided": ["Mail.Send"], "expected": ["Mail.Read"]}},
    }


def test_microsoft_invoke_context_maps_jai_component_header() -> None:
    context = MicrosoftInvokeContext.model_validate(
        {"session_id": "session_123", "X-JAI-Component": "component_123", "tool": "outlook_search_emails"}
    )

    assert context.session_id == "session_123"
    assert context.component_id == "component_123"
    assert context.tool == "outlook_search_emails"
    assert context.model_dump()["component_id"] == "component_123"


def test_invalid_risk_level_fails_validation() -> None:
    with pytest.raises(ValidationError):
        OperationSpec(
            operation="outlook.invalid",
            application="outlook_mail",
            display_name="Outlook Mail",
            service="graph",
            api_family="microsoft_graph",
            risk_level="unsafe",
            phase="phase_1",
            required_scopes=("Mail.Read",),
            description="Invalid risk test operation.",
        )


def test_registry_contains_current_operation_count_with_powerpoint() -> None:
    operation_names = [spec.operation for spec in list_operation_specs()]

    assert len(operation_names) == 96
    assert "powerpoint.create_presentation" not in operation_names
    assert all(not operation.startswith("graph.") for operation in operation_names)


def test_powerpoint_registry_contracts() -> None:
    specs = {spec.operation: spec for spec in list_operation_specs() if spec.application == "powerpoint"}

    assert set(specs) == {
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
    assert all(spec.application == "powerpoint" for spec in specs.values())
    assert all(
        spec.requires_confirmation is True
        for spec in specs.values()
        if spec.risk_level in {RiskLevel.WRITE_HIGH, RiskLevel.DESTRUCTIVE}
    )
    assert specs["powerpoint.extract_text"].risk_level == RiskLevel.READ
    assert specs["powerpoint.extract_text"].response_fields == ("text", "slides")
    assert "index_id" not in specs["powerpoint.extract_text"].response_fields
    assert specs["powerpoint.delete_presentation"].risk_level == RiskLevel.DESTRUCTIVE
