from __future__ import annotations

import inspect
from types import SimpleNamespace

import pytest
from lfx.components.microsoft._shared.errors import MicrosoftConnectionRequiredError
from lfx.components.microsoft.powerbi import MicrosoftPowerBIOperation
from lfx.io import DataInput, DictInput
from lfx.schema import Data


class _RawInvokeClient:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    async def raw_invoke(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            model_dump=lambda mode="json": {
                "ok": True,
                "application": "powerbi",
                "operation": kwargs["operation"],
                "data": {"items": []},
                "secret": "redacted",
            }
        )


def _component(operation: str) -> MicrosoftPowerBIOperation:
    component = MicrosoftPowerBIOperation()
    component.microsoft_connection = {"connection_id": "conn-1", "connection_slot": "default"}
    component.connection_slot = "default"
    component.operation = operation
    component.params = {"workspace_id": "workspace-1", "top": "10"}
    component.body = {"dataset_id": "dataset-1", "query": 'EVALUATE ROW("value", 1)'}
    component.confirmation = {}
    return component


@pytest.mark.asyncio
async def test_powerbi_run_operation_with_resolved_connection_invokes_raw_invoke() -> None:
    component = _component("powerbi.query_dataset")
    client = _RawInvokeClient()
    component._microsoft_client = client

    result = await component.run_operation()

    assert result.data["ok"] is True
    assert result.data["operation"] == "powerbi.query_dataset"
    assert client.calls == [
        {
            "operation": "powerbi.query_dataset",
            "params": {"workspace_id": "workspace-1", "top": "10"},
            "body": {"dataset_id": "dataset-1", "query": 'EVALUATE ROW("value", 1)'},
            "confirmation": None,
        }
    ]


@pytest.mark.asyncio
async def test_powerbi_run_operation_with_only_slot_returns_controlled_connection_required_error() -> None:
    component = _component("powerbi.list_workspaces")
    component.microsoft_connection = None

    with pytest.raises(MicrosoftConnectionRequiredError) as exc_info:
        await component.run_operation()

    assert "Microsoft connection is required" in str(exc_info.value)
    assert exc_info.value.details == {"connection_slot": "default"}


def test_powerbi_source_component_uses_excel_style_connection_pattern() -> None:
    inputs = {input_.name: input_ for input_ in MicrosoftPowerBIOperation.inputs}

    assert isinstance(inputs["microsoft_connection"], DataInput)
    assert inputs["microsoft_connection"].advanced is False
    assert inputs["connection_slot"].value == "default"
    assert inputs["connection_slot"].advanced is True
    assert inputs["operation"].value == "powerbi.list_workspaces"
    assert isinstance(inputs["params"], DictInput)
    assert isinstance(inputs["body"], DictInput)
    assert isinstance(inputs["confirmation"], DictInput)
    assert inputs["params"].value == {}
    assert inputs["body"].value == {}
    assert inputs["confirmation"].value == {}
    assert {output.display_name for output in MicrosoftPowerBIOperation.outputs} == {"JSON"}


def test_powerbi_component_no_longer_exposes_legacy_visible_fields() -> None:
    source = inspect.getsource(MicrosoftPowerBIOperation)
    assert "import httpx" not in source
    assert "import requests" not in source
    input_names = {input_.name for input_ in MicrosoftPowerBIOperation.inputs}
    assert (
        not {
            "connection_id",
            "internal_user_id",
            "connector_base_url",
            "use_mock_connector",
            "microsoft_connection_slot",
        }
        & input_names
    )
    assert 'Output(display_name="Response")' not in source


def test_powerbi_component_accepts_data_connection_object() -> None:
    component = _component("powerbi.list_workspaces")
    component.microsoft_connection = Data(data={"connection_id": "conn-1"})

    client = component._client()

    assert client.connection_id == "conn-1"
