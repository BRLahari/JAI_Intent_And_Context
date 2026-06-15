from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from lfx.components.microsoft._shared.errors import CONFIRMATION_REQUIRED, MISSING_PERMISSION, OPERATION_NOT_ALLOWED
from lfx.components.microsoft._shared.schemas import MicrosoftError, MicrosoftInvokeResponse
from lfx.components.microsoft.planner import PlannerComponent

APP_DIR = Path(__file__).parents[5] / "src" / "lfx" / "components" / "microsoft" / "planner"
OPERATIONS = [
    "planner.list_plans",
    "planner.list_buckets",
    "planner.list_tasks",
    "planner.create_task",
    "planner.update_task",
    "planner.assign_task",
    "planner.remove_task",
]


def _component(operation: str = "planner.list_plans", body: dict[str, object] | None = None, client: Any = None):
    component = PlannerComponent()
    component.operation = operation
    component.connection_slot = "default"
    component.microsoft_connection = {"connection_id": "conn-1", "connector_base_url": "mock://connector"}
    component.params = {}
    component.body = body or {}
    component.confirmation = {}
    if client is not None:
        component._microsoft_client = client
    return component


def test_schema_exposes_planner_operations_and_connection_slot() -> None:
    assert PlannerComponent.name == "MicrosoftPlanner"
    assert next(item for item in PlannerComponent.inputs if item.name == "operation").options == OPERATIONS
    assert next(item for item in PlannerComponent.inputs if item.name == "connection_slot").value == "default"
    assert next(item for item in PlannerComponent.inputs if item.name == "microsoft_connection").advanced is False
    assert next(item for item in PlannerComponent.inputs if item.name == "connection_slot").advanced is True


@pytest.mark.asyncio
async def test_assign_requires_confirmation_in_mock_component() -> None:
    result = await _component("planner.assign_task", {"task_id": "task-1", "user_id": "user-1"}).run_operation()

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
                application="planner",
                api_family="microsoft_graph",
                risk_level="read",
                error=MicrosoftError(
                    code=MISSING_PERMISSION, message="missing", details={"missing_scopes": ["Planner.Read.All"]}
                ),
                metadata={"reconsent_required": True, "missing_scopes": ["Planner.Read.All"]},
            )

    result = await _component("planner.list_tasks", client=MissingPermissionClient()).run_operation()

    assert result.data["metadata"] == {"reconsent_required": True, "missing_scopes": ["Planner.Read.All"]}


@pytest.mark.asyncio
async def test_destructive_remove_blocked_policy_response_is_preserved() -> None:
    class BlockedClient:
        async def raw_invoke(self, **kwargs):
            return MicrosoftInvokeResponse(
                operation=kwargs["operation"],
                ok=False,
                service="graph",
                application="planner",
                api_family="microsoft_graph",
                risk_level="destructive",
                error=MicrosoftError(code=OPERATION_NOT_ALLOWED, message="blocked", details={}),
                metadata={"policy": "destructive_disabled"},
            )

    result = await _component("planner.remove_task", {"task_id": "task-1"}, BlockedClient()).run_operation()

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
