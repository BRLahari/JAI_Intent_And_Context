from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from lfx.components.microsoft._shared.errors import CONFIRMATION_REQUIRED, MISSING_PERMISSION
from lfx.components.microsoft._shared.schemas import MicrosoftError, MicrosoftInvokeResponse
from lfx.components.microsoft.excel import ExcelComponent

APP_DIR = Path(__file__).parents[5] / "src" / "lfx" / "components" / "microsoft" / "excel"
OPERATIONS = [
    "excel.read_workbook",
    "excel.read_worksheet",
    "excel.read_table",
    "excel.read_range",
    "excel.append_rows",
    "excel.update_range",
    "excel.analyze_workbook",
]


def _component(operation: str = "excel.read_workbook", body: dict[str, object] | None = None, client: Any = None):
    component = ExcelComponent()
    component.operation = operation
    component.connection_slot = "default"
    component.microsoft_connection = {"connection_id": "conn-1", "connector_base_url": "mock://connector"}
    component.params = {}
    component.body = body or {"drive_id": "drive-1", "item_id": "item-1"}
    component.confirmation = {}
    if client is not None:
        component._microsoft_client = client
    return component


def test_schema_exposes_excel_operations_and_connection_slot() -> None:
    assert ExcelComponent.name == "MicrosoftExcel"
    assert next(item for item in ExcelComponent.inputs if item.name == "operation").options == OPERATIONS
    assert next(item for item in ExcelComponent.inputs if item.name == "connection_slot").value == "default"
    assert next(item for item in ExcelComponent.inputs if item.name == "microsoft_connection").advanced is False
    assert next(item for item in ExcelComponent.inputs if item.name == "connection_slot").advanced is True


@pytest.mark.asyncio
async def test_read_workbook_success_preserves_envelope() -> None:
    result = await _component().run_operation()

    assert result.data["ok"] is True
    assert result.data["operation"] == "excel.read_workbook"
    assert result.data["data"]


@pytest.mark.asyncio
async def test_write_high_append_requires_confirmation() -> None:
    result = await _component(
        "excel.append_rows", {"drive_id": "drive-1", "item_id": "item-1", "values": [["A"]]}
    ).run_operation()

    assert result.data["ok"] is False
    assert result.data["requires_confirmation"] is True
    assert result.data["error"]["code"] == CONFIRMATION_REQUIRED


@pytest.mark.asyncio
async def test_missing_permission_reconsent_metadata_is_preserved() -> None:
    class MissingPermissionClient:
        async def raw_invoke(self, **kwargs):
            return MicrosoftInvokeResponse(
                operation=kwargs["operation"],
                ok=False,
                service="graph",
                application="excel",
                api_family="microsoft_graph",
                risk_level="read",
                error=MicrosoftError(
                    code=MISSING_PERMISSION, message="missing", details={"missing_scopes": ["Files.Read.All"]}
                ),
                metadata={"reconsent_required": True, "missing_scopes": ["Files.Read.All"]},
            )

    result = await _component(client=MissingPermissionClient()).run_operation()

    assert result.data["metadata"] == {"reconsent_required": True, "missing_scopes": ["Files.Read.All"]}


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


def test_excel_client_uses_safe_runtime_connection_id() -> None:
    component = _component()
    component.microsoft_connection = {
        "connection_slot": "default",
        "connection_id": "conn-runtime-1",
        "tenant_id": "tenant-1",
        "status": "active",
        "email": "user@example.com",
        "granted_scopes": ["Files.Read.All"],
        "authorized_applications": ["Excel"],
        "expires_at": "2026-01-01T00:00:00Z",
    }

    client = component._client()

    assert client.connection_id == "conn-runtime-1"


def test_excel_with_only_slot_raises_controlled_connection_required_error() -> None:
    component = _component()
    component.microsoft_connection = {"connection_slot": "default"}

    with pytest.raises(Exception) as exc_info:
        component._client()

    assert getattr(exc_info.value, "message", "") == "Microsoft connection required"


def test_graph_connection_to_excel_canvas_wiring_uses_safe_connection_object() -> None:
    component = _component()
    component.microsoft_connection = {
        "connection_slot": "default",
        "connection_id": "conn-wired-1",
        "status": "active",
        "authorized_applications": ["Excel"],
    }

    client = component._client()

    assert client.connection_id == "conn-wired-1"
