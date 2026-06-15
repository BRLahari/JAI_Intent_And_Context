from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from lfx.components.microsoft._shared.errors import CONFIRMATION_REQUIRED, OPERATION_NOT_ALLOWED
from lfx.components.microsoft._shared.schemas import MicrosoftError, MicrosoftInvokeResponse
from lfx.components.microsoft.sharepoint import SharePointComponent

APP_DIR = Path(__file__).parents[5] / "src" / "lfx" / "components" / "microsoft" / "sharepoint"
OPERATIONS = [
    "sharepoint.list_sites",
    "sharepoint.list_drives",
    "sharepoint.search_documents",
    "sharepoint.read_file",
    "sharepoint.list_items",
    "sharepoint.create_list_item",
    "sharepoint.update_list_item",
    "sharepoint.delete_item",
]


def _component(operation: str = "sharepoint.list_sites", body: dict[str, object] | None = None, client: Any = None):
    component = SharePointComponent()
    component.operation = operation
    component.connection_slot = "default"
    component.microsoft_connection = {"connection_id": "conn-1", "connector_base_url": "mock://connector"}
    component.params = {}
    component.body = body or {}
    component.confirmation = {}
    if client is not None:
        component._microsoft_client = client
    return component


def test_schema_exposes_sharepoint_operations_and_connection_slot() -> None:
    assert SharePointComponent.name == "MicrosoftSharePoint"
    assert next(item for item in SharePointComponent.inputs if item.name == "operation").options == OPERATIONS
    assert next(item for item in SharePointComponent.inputs if item.name == "connection_slot").value == "default"
    assert next(item for item in SharePointComponent.inputs if item.name == "microsoft_connection").advanced is False
    assert next(item for item in SharePointComponent.inputs if item.name == "connection_slot").advanced is True


@pytest.mark.asyncio
async def test_success_preserves_connector_envelope_and_source_metadata() -> None:
    result = await _component("sharepoint.search_documents", {"site_id": "site-1", "query": "report"}).run_operation()

    assert result.data["ok"] is True
    assert result.data["operation"] == "sharepoint.search_documents"
    document = result.data["data"]["documents"][0]
    assert {"site_id", "drive_id", "item_id", "web_url", "last_modified_at"} <= set(document)
    assert set(result.data) >= {
        "ok",
        "service",
        "application",
        "operation",
        "api_family",
        "risk_level",
        "data",
        "requires_confirmation",
        "confirmation",
        "audit_id",
        "warnings",
        "error",
        "metadata",
    }


@pytest.mark.asyncio
async def test_destructive_delete_requires_confirmation_in_mock_component() -> None:
    result = await _component(
        "sharepoint.delete_item", {"site_id": "site-1", "list_id": "list-1", "item_id": "item-1"}
    ).run_operation()

    assert result.data["ok"] is False
    assert result.data["requires_confirmation"] is True
    assert result.data["error"]["code"] == CONFIRMATION_REQUIRED


@pytest.mark.asyncio
async def test_destructive_blocked_policy_response_is_preserved() -> None:
    class BlockedClient:
        async def raw_invoke(self, **kwargs):
            return MicrosoftInvokeResponse(
                operation=kwargs["operation"],
                ok=False,
                service="graph",
                application="sharepoint",
                api_family="microsoft_graph",
                risk_level="destructive",
                error=MicrosoftError(
                    code=OPERATION_NOT_ALLOWED, message="blocked", details={"operation": kwargs["operation"]}
                ),
                metadata={"policy": "destructive_disabled"},
            )

    result = await _component("sharepoint.delete_item", {"item_id": "item-1"}, BlockedClient()).run_operation()

    assert result.data["ok"] is False
    assert result.data["error"]["code"] == OPERATION_NOT_ALLOWED
    assert result.data["metadata"] == {"policy": "destructive_disabled"}


def test_no_direct_http_imports() -> None:
    for path in APP_DIR.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imports = [node.names[0].name for node in ast.walk(tree) if isinstance(node, ast.Import)]
        imports += [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        assert "httpx" not in imports
        assert "requests" not in imports


@pytest.mark.asyncio
async def test_secret_fields_are_not_returned() -> None:
    result = await _component(body={"access_token": "secret", "connector_api_key": "secret"}).run_operation()

    assert "secret" not in repr(result.data)
