from __future__ import annotations

import inspect

import pytest
from lfx.components.microsoft.powerbi import MicrosoftPowerBIOperation


def _component(operation: str) -> MicrosoftPowerBIOperation:
    component = MicrosoftPowerBIOperation()
    component.connection_id = "conn-1"
    component.microsoft_connection_slot = "default"
    component.internal_user_id = "user-1"
    component.operation = operation
    component.workspace_id = "workspace-1"
    component.report_id = "report-1"
    component.dataset_id = "dataset-1"
    component.query = 'EVALUATE ROW("value", 1)'
    component.notify_option = "MailOnFailure"
    component.top = "10"
    component.confirmation_id = ""
    component.payload_hash = ""
    component.use_mock_connector = True
    component.connector_base_url = "http://localhost:7860/api/v1/microsoft"
    return component


@pytest.mark.asyncio
async def test_powerbi_component_preserves_envelope() -> None:
    result = await _component("powerbi.query_dataset").run_operation()

    assert result.data["ok"] is True
    assert result.data["application"] == "powerbi"
    assert result.data["operation"] == "powerbi.query_dataset"
    assert result.data["data"]["results"]
    assert "access_token" not in str(result.data)
    assert "connector_api_key" not in str(result.data)


@pytest.mark.asyncio
async def test_powerbi_refresh_requires_confirmation_and_response_shape() -> None:
    result = await _component("powerbi.refresh_dataset").run_operation()

    assert result.data["ok"] is False
    assert result.data["requires_confirmation"] is True
    assert result.data["risk_level"] == "write_high"
    assert {"confirmation_id", "payload_hash"} <= result.data["confirmation"].keys()


def test_powerbi_component_has_no_direct_http_or_secret_inputs() -> None:
    source = inspect.getsource(MicrosoftPowerBIOperation)
    assert "import httpx" not in source
    assert "import requests" not in source
    input_names = {input_.name for input_ in MicrosoftPowerBIOperation.inputs}
    assert "connector_api_key" not in input_names
