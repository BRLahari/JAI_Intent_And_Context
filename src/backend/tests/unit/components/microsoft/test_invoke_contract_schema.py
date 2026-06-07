"""Tests for the Microsoft connector invoke envelope schema."""

import pytest
from lfx.components.microsoft._shared.schemas import (
    MicrosoftInvokeRequest,
    MicrosoftInvokeResponse,
    MicrosoftOperationMetadata,
)
from lfx.components.microsoft.connector_service.registry import get_operation_spec
from pydantic import ValidationError


def _standard_request_payload(operation: str = "outlook.search_emails") -> dict[str, object]:
    spec = get_operation_spec(operation)
    return {
        "connection_id": "conn-1",
        "service": spec.service,
        "application": spec.application,
        "operation": spec.operation,
        "api_family": spec.api_family,
        "risk_level": spec.risk_level,
        "required_scopes": list(spec.required_scopes),
        "params": {"select": ["displayName", "mail"]},
        "body": {},
    }


def test_standard_request_envelope_validates() -> None:
    request = MicrosoftInvokeRequest.model_validate(_standard_request_payload())

    assert request.connection_id == "conn-1"
    assert request.application == "outlook_mail"
    assert request.params == {"select": ["displayName", "mail"]}
    assert request.body == {}
    assert "payload" not in request.model_dump(mode="json")


@pytest.mark.parametrize("field", ["required_scopes", "service", "application", "api_family", "risk_level"])
def test_request_envelope_requires_explicit_contract_metadata(field: str) -> None:
    payload = _standard_request_payload()
    payload.pop(field)

    with pytest.raises(ValidationError):
        MicrosoftInvokeRequest.model_validate(payload)


def test_request_accepts_legacy_payload_as_input_only() -> None:
    payload = _standard_request_payload()
    payload["payload"] = {"subject": "hello"}
    payload.pop("body")
    payload.pop("params")

    request = MicrosoftInvokeRequest.model_validate(payload)
    dumped = request.model_dump(mode="json")

    assert request.body == {"subject": "hello"}
    assert request.context is not None
    assert request.context.metadata["deprecated_fields"] == ["payload"]
    assert "payload" not in dumped
    assert dumped["body"] == {"subject": "hello"}


def test_standard_response_envelope_outputs_new_contract_fields() -> None:
    response = MicrosoftInvokeResponse(
        ok=True,
        service="graph",
        application="outlook_mail",
        operation="outlook.search_emails",
        api_family="microsoft_graph",
        risk_level="read",
        data={"id": "user-1"},
    )

    dumped = response.model_dump(mode="json")

    assert dumped["ok"] is True
    assert dumped["data"] == {"id": "user-1"}
    assert dumped["requires_confirmation"] is False
    assert "success" not in dumped
    assert "result" not in dumped


def test_response_accepts_legacy_success_result_as_input_only() -> None:
    response = MicrosoftInvokeResponse.model_validate(
        {"operation": "outlook.search_emails", "success": True, "result": {"id": "user-1"}}
    )
    dumped = response.model_dump(mode="json")

    assert response.ok is True
    assert response.data == {"id": "user-1"}
    assert "success" not in dumped
    assert "result" not in dumped
    assert dumped["metadata"]["deprecated_fields"] == ["success", "result"]


@pytest.mark.parametrize("model", [MicrosoftInvokeRequest, MicrosoftInvokeResponse, MicrosoftOperationMetadata])
def test_application_must_be_snake_case(model: type) -> None:
    if model is MicrosoftInvokeRequest:
        payload = _standard_request_payload()
        payload["application"] = "Microsoft Graph"
    elif model is MicrosoftInvokeResponse:
        payload = {"ok": True, "operation": "outlook.search_emails", "application": "Microsoft Graph"}
    else:
        spec = get_operation_spec("outlook.search_emails")
        payload = {
            "operation": spec.operation,
            "application": "Microsoft Graph",
            "display_name": spec.display_name,
            "service": spec.service,
            "api_family": spec.api_family,
            "risk_level": spec.risk_level,
            "phase": spec.phase,
            "required_scopes": list(spec.required_scopes),
            "description": spec.description,
        }

    with pytest.raises(ValidationError):
        model.model_validate(payload)
