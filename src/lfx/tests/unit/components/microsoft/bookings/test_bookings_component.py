from __future__ import annotations

import inspect

import pytest
from lfx.components.microsoft.bookings import MicrosoftBookingsOperation


def _component(operation: str) -> MicrosoftBookingsOperation:
    component = MicrosoftBookingsOperation()
    component.connection_id = "conn-1"
    component.microsoft_connection_slot = "default"
    component.internal_user_id = "user-1"
    component.operation = operation
    component.business_id = "business-1"
    component.service_id = "service-1"
    component.appointment_id = "appointment-1"
    component.customer = {"emailAddress": "customer@example.invalid"}
    component.staff_member_ids = {"primary": "staff-1"}
    component.start = "2025-01-15T12:00:00Z"
    component.end = "2025-01-15T13:00:00Z"
    component.reason = "Customer requested cancellation"
    component.top = "10"
    component.confirmation_id = ""
    component.payload_hash = ""
    component.use_mock_connector = True
    component.connector_base_url = "http://localhost:7860/api/v1/microsoft"
    return component


def test_schema_exposes_connection_visibility() -> None:
    inputs = {input_.name: input_ for input_ in MicrosoftBookingsOperation.inputs}

    assert inputs["microsoft_connection"].advanced is False
    assert inputs["connection_slot"].value == "default"
    assert inputs["connection_slot"].advanced is True


@pytest.mark.asyncio
async def test_bookings_component_preserves_envelope() -> None:
    result = await _component("bookings.list_businesses").run_operation()

    assert result.data["ok"] is True
    assert result.data["application"] == "bookings"
    assert result.data["operation"] == "bookings.list_businesses"
    assert result.data["data"]["businesses"]
    assert "access_token" not in str(result.data)
    assert "connector_api_key" not in str(result.data)


@pytest.mark.asyncio
async def test_bookings_create_requires_confirmation_and_cancel_is_blocked() -> None:
    create_result = await _component("bookings.create_appointment").run_operation()
    cancel_result = await _component("bookings.cancel_appointment").run_operation()

    assert create_result.data["requires_confirmation"] is True
    assert create_result.data["risk_level"] == "write_high"
    assert cancel_result.data["ok"] is False
    assert cancel_result.data["risk_level"] == "destructive"
    assert cancel_result.data["requires_confirmation"] is True
    assert cancel_result.data["error"]["code"] == "CONFIRMATION_REQUIRED"


def test_bookings_component_has_no_direct_http_or_secret_inputs() -> None:
    source = inspect.getsource(MicrosoftBookingsOperation)
    assert "import httpx" not in source
    assert "import requests" not in source
    input_names = {input_.name for input_ in MicrosoftBookingsOperation.inputs}
    assert "connector_api_key" not in input_names
