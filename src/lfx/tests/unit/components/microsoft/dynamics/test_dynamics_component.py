from __future__ import annotations

import pytest
from lfx.components.microsoft.dynamics import Dynamics365Operation


def _component(operation: str) -> Dynamics365Operation:
    component = Dynamics365Operation()
    component.connection_id = "conn-1"
    component.microsoft_connection_slot = "default"
    component.internal_user_id = "user-1"
    component.operation = operation
    component.account_id = "account-1"
    component.subject = "New lead"
    component.first_name = "Ada"
    component.last_name = "Lovelace"
    component.company = "Contoso"
    component.email = "ada@example.com"
    component.opportunity_id = "opp-1"
    component.changes = {"name": "Updated"}
    component.customer_id = "account-1"
    component.title = "Case title"
    component.description_text = "Case description"
    component.priority = "1"
    component.regarding_id = "account-1"
    component.activity_type = "task"
    component.include_opportunities = True
    component.include_cases = True
    component.confirmation_id = ""
    component.payload_hash = ""
    component.use_mock_connector = True
    component.connector_base_url = "http://localhost:7860/api/v1/microsoft"
    return component


def test_schema_exposes_connection_visibility() -> None:
    inputs = {input_.name: input_ for input_ in Dynamics365Operation.inputs}

    assert inputs["microsoft_connection"].advanced is False
    assert inputs["connection_slot"].value == "default"
    assert inputs["connection_slot"].advanced is True


@pytest.mark.asyncio
async def test_dynamics_component_read_preserves_standard_envelope() -> None:
    result = await _component("dynamics.get_account_summary").run_operation()

    assert result.data["ok"] is True
    assert result.data["application"] == "dynamics"
    assert result.data["operation"] == "dynamics.get_account_summary"
    assert "account_summary" in result.data["data"]


@pytest.mark.asyncio
async def test_dynamics_write_high_requires_confirmation() -> None:
    result = await _component("dynamics.create_lead").run_operation()

    assert result.data["ok"] is False
    assert result.data["requires_confirmation"] is True
    assert result.data["risk_level"] == "write_high"


def test_dynamics_component_has_no_direct_http_or_secret_inputs() -> None:
    source = __import__("inspect").getsource(Dynamics365Operation)

    assert "import httpx" not in source
    assert "import requests" not in source
    assert "access_token" not in source
    assert "refresh_token" not in source
    input_names = {input_.name for input_ in Dynamics365Operation.inputs}
    assert "connector_api_key" not in input_names
