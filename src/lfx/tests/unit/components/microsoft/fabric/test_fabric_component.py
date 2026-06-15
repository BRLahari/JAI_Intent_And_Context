from __future__ import annotations

import inspect

import pytest
from lfx.components.microsoft.fabric import MicrosoftFabricOperation


def _component(operation: str) -> MicrosoftFabricOperation:
    component = MicrosoftFabricOperation()
    component.connection_id = "conn-1"
    component.microsoft_connection_slot = "default"
    component.internal_user_id = "user-1"
    component.operation = operation
    component.workspace_id = "workspace-1"
    component.item_id = "item-1"
    component.pipeline_id = "pipeline-1"
    component.operation_id = "operation-1"
    component.warehouse_id = "warehouse-1"
    component.query = "select 1"
    component.type = "Pipeline"
    component.parameters = {"name": "daily"}
    component.confirmation_id = ""
    component.payload_hash = ""
    component.use_mock_connector = True
    component.connector_base_url = "http://localhost:7860/api/v1/microsoft"
    return component


def test_schema_exposes_connection_visibility() -> None:
    inputs = {input_.name: input_ for input_ in MicrosoftFabricOperation.inputs}

    assert inputs["microsoft_connection"].advanced is False
    assert inputs["connection_slot"].value == "default"
    assert inputs["connection_slot"].advanced is True


@pytest.mark.asyncio
async def test_fabric_component_preserves_envelope() -> None:
    result = await _component("fabric.get_item_definition").run_operation()

    assert result.data["ok"] is True
    assert result.data["application"] == "fabric"
    assert result.data["operation"] == "fabric.get_item_definition"
    assert result.data["data"]["definition"]
    assert "access_token" not in str(result.data)
    assert "connector_api_key" not in str(result.data)


@pytest.mark.asyncio
async def test_fabric_run_pipeline_requires_confirmation() -> None:
    result = await _component("fabric.run_pipeline").run_operation()

    assert result.data["ok"] is False
    assert result.data["requires_confirmation"] is True
    assert result.data["risk_level"] == "write_high"


def test_fabric_component_has_no_direct_http_or_secret_inputs() -> None:
    source = inspect.getsource(MicrosoftFabricOperation)
    assert "import httpx" not in source
    assert "import requests" not in source
    input_names = {input_.name for input_ in MicrosoftFabricOperation.inputs}
    assert "connector_api_key" not in input_names
