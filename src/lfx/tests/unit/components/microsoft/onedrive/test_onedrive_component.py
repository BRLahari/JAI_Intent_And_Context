from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from lfx.components.microsoft._shared.errors import CONFIRMATION_REQUIRED, OPERATION_NOT_ALLOWED
from lfx.components.microsoft._shared.schemas import MicrosoftError, MicrosoftInvokeResponse
from lfx.components.microsoft.onedrive import OneDriveComponent

APP_DIR = Path(__file__).parents[5] / "src" / "lfx" / "components" / "microsoft" / "onedrive"
OPERATIONS = [
    "onedrive.search_files",
    "onedrive.read_file",
    "onedrive.list_folder",
    "onedrive.download_file",
    "onedrive.upload_file",
    "onedrive.create_folder",
    "onedrive.remove_file",
    "onedrive.index_folder_for_rag",
]


def _component(operation: str = "onedrive.search_files", body: dict[str, object] | None = None, client: Any = None):
    component = OneDriveComponent()
    component.operation = operation
    component.connection_slot = "default"
    component.microsoft_connection = {"connection_id": "conn-1", "connector_base_url": "mock://connector"}
    component.params = {}
    component.body = body or {}
    component.confirmation = {}
    if client is not None:
        component._microsoft_client = client
    return component


def test_schema_exposes_onedrive_operations_and_connection_slot() -> None:
    assert OneDriveComponent.name == "MicrosoftOneDrive"
    assert next(item for item in OneDriveComponent.inputs if item.name == "operation").options == OPERATIONS
    assert next(item for item in OneDriveComponent.inputs if item.name == "connection_slot").value == "default"
    assert next(item for item in OneDriveComponent.inputs if item.name == "microsoft_connection").advanced is False
    assert next(item for item in OneDriveComponent.inputs if item.name == "connection_slot").advanced is True


@pytest.mark.asyncio
async def test_file_metadata_is_preserved_in_standard_envelope() -> None:
    result = await _component("onedrive.search_files", {"query": "report"}).run_operation()

    assert result.data["ok"] is True
    assert result.data["operation"] == "onedrive.search_files"
    file = result.data["data"]["files"][0]
    assert {"drive_id", "item_id", "web_url", "last_modified"} <= set(file)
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
async def test_upload_requires_confirmation_in_mock_component() -> None:
    result = await _component(
        "onedrive.upload_file", {"drive_id": "drive-1", "name": "a.txt", "content": "hello"}
    ).run_operation()

    assert result.data["ok"] is False
    assert result.data["requires_confirmation"] is True
    assert result.data["error"]["code"] == CONFIRMATION_REQUIRED


@pytest.mark.asyncio
async def test_destructive_remove_blocked_policy_response_is_preserved() -> None:
    class BlockedClient:
        async def raw_invoke(self, **kwargs):
            return MicrosoftInvokeResponse(
                operation=kwargs["operation"],
                ok=False,
                service="graph",
                application="onedrive",
                api_family="microsoft_graph",
                risk_level="destructive",
                error=MicrosoftError(code=OPERATION_NOT_ALLOWED, message="blocked", details={}),
                metadata={"policy": "destructive_disabled"},
            )

    result = await _component("onedrive.remove_file", {"item_id": "item-1"}, BlockedClient()).run_operation()

    assert result.data["ok"] is False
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
