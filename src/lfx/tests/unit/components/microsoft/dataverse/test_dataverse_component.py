from __future__ import annotations

import pytest
from lfx.components.microsoft.dataverse import DataverseOperation


def test_schema_exposes_connection_visibility() -> None:
    inputs = {input_.name: input_ for input_ in DataverseOperation.inputs}

    assert inputs["microsoft_connection"].advanced is False
    assert inputs["connection_slot"].value == "default"
    assert inputs["connection_slot"].advanced is True


@pytest.mark.asyncio
async def test_dataverse_component_uses_connector_client_and_preserves_envelope() -> None:
    component = DataverseOperation()
    component.connection_id = "conn-1"
    component.microsoft_connection_slot = "default"
    component.internal_user_id = "user-1"
    component.operation = "dataverse.query_table"
    component.table = "accounts"
    component.record_id = ""
    component.values = {}
    component.select = "name"
    component.filter = ""
    component.top = ""
    component.action_name = ""
    component.parameters = {}
    component.bound_table = ""
    component.bound_record_id = ""
    component.confirmation_id = ""
    component.payload_hash = ""
    component.use_mock_connector = True
    component.connector_base_url = "http://localhost:7860/api/v1/microsoft"

    result = await component.run_operation()

    assert result.data["ok"] is True
    assert result.data["application"] == "dataverse"
    assert result.data["operation"] == "dataverse.query_table"
    assert result.data["data"]["records"]
    assert "access_token" not in str(result.data)
    assert "connector_api_key" not in str(result.data)


@pytest.mark.asyncio
async def test_dataverse_write_high_requires_confirmation() -> None:
    component = DataverseOperation()
    component.connection_id = "conn-1"
    component.microsoft_connection_slot = "default"
    component.internal_user_id = "user-1"
    component.operation = "dataverse.create_record"
    component.table = "accounts"
    component.record_id = ""
    component.values = {"name": "Contoso"}
    component.select = ""
    component.filter = ""
    component.top = ""
    component.action_name = ""
    component.parameters = {}
    component.bound_table = ""
    component.bound_record_id = ""
    component.confirmation_id = ""
    component.payload_hash = ""
    component.use_mock_connector = True
    component.connector_base_url = "http://localhost:7860/api/v1/microsoft"

    result = await component.run_operation()

    assert result.data["ok"] is False
    assert result.data["requires_confirmation"] is True
    assert result.data["risk_level"] == "write_high"


def test_dataverse_component_has_no_direct_http_or_secret_inputs() -> None:
    source = __import__("inspect").getsource(DataverseOperation)

    assert "import httpx" not in source
    assert "import requests" not in source
    assert "access_token" not in source
    assert "refresh_token" not in source
    input_names = {input_.name for input_ in DataverseOperation.inputs}
    assert "connector_api_key" not in input_names
