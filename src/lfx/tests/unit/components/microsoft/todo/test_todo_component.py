from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from lfx.components.microsoft._shared.errors import MISSING_PERMISSION, OPERATION_NOT_ALLOWED
from lfx.components.microsoft._shared.schemas import MicrosoftError, MicrosoftInvokeResponse
from lfx.components.microsoft.todo import ToDoComponent

APP_DIR = Path(__file__).parents[5] / "src" / "lfx" / "components" / "microsoft" / "todo"
OPERATIONS = [
    "todo.list_task_lists",
    "todo.list_tasks",
    "todo.create_task",
    "todo.update_task",
    "todo.complete_task",
    "todo.remove_task",
]


def _component(operation: str = "todo.list_task_lists", body: dict[str, object] | None = None, client: Any = None):
    component = ToDoComponent()
    component.operation = operation
    component.connection_slot = "default"
    component.microsoft_connection = {"connection_id": "conn-1", "connector_base_url": "mock://connector"}
    component.params = {}
    component.body = body or {}
    component.confirmation = {}
    if client is not None:
        component._microsoft_client = client
    return component


def test_schema_exposes_todo_operations_and_connection_slot() -> None:
    assert ToDoComponent.name == "MicrosoftToDo"
    assert next(item for item in ToDoComponent.inputs if item.name == "operation").options == OPERATIONS
    assert next(item for item in ToDoComponent.inputs if item.name == "connection_slot").value == "default"
    assert next(item for item in ToDoComponent.inputs if item.name == "microsoft_connection").advanced is False
    assert next(item for item in ToDoComponent.inputs if item.name == "connection_slot").advanced is True


@pytest.mark.asyncio
async def test_list_task_lists_success_preserves_envelope() -> None:
    result = await _component().run_operation()

    assert result.data["ok"] is True
    assert result.data["operation"] == "todo.list_task_lists"
    assert result.data["data"]


@pytest.mark.asyncio
async def test_write_low_audit_preservation() -> None:
    class AuditClient:
        async def raw_invoke(self, **kwargs):
            return MicrosoftInvokeResponse(
                operation=kwargs["operation"],
                ok=True,
                service="graph",
                application="todo",
                api_family="microsoft_graph",
                risk_level="write_low",
                audit_id="audit-1",
                data={"task": {"id": "task-1"}},
            )

    result = await _component(
        "todo.create_task", {"task_list_id": "list-1", "title": "Task"}, AuditClient()
    ).run_operation()

    assert result.data["audit_id"] == "audit-1"
    assert result.data["data"] == {"task": {"id": "task-1"}}


@pytest.mark.asyncio
async def test_destructive_remove_blocked_policy_response_is_preserved() -> None:
    class BlockedClient:
        async def raw_invoke(self, **kwargs):
            return MicrosoftInvokeResponse(
                operation=kwargs["operation"],
                ok=False,
                service="graph",
                application="todo",
                api_family="microsoft_graph",
                risk_level="destructive",
                error=MicrosoftError(code=OPERATION_NOT_ALLOWED, message="blocked", details={}),
                metadata={"policy": "destructive_disabled"},
            )

    result = await _component(
        "todo.remove_task", {"task_list_id": "list-1", "task_id": "task-1"}, BlockedClient()
    ).run_operation()

    assert result.data["ok"] is False
    assert result.data["metadata"] == {"policy": "destructive_disabled"}


@pytest.mark.asyncio
async def test_missing_permission_reconsent_metadata_is_preserved() -> None:
    class MissingPermissionClient:
        async def raw_invoke(self, **kwargs):
            return MicrosoftInvokeResponse(
                operation=kwargs["operation"],
                ok=False,
                service="graph",
                application="todo",
                api_family="microsoft_graph",
                risk_level="read",
                error=MicrosoftError(
                    code=MISSING_PERMISSION, message="missing", details={"missing_scopes": ["Tasks.Read"]}
                ),
                metadata={"reconsent_required": True, "missing_scopes": ["Tasks.Read"]},
            )

    result = await _component("todo.list_tasks", client=MissingPermissionClient()).run_operation()

    assert result.data["metadata"] == {"reconsent_required": True, "missing_scopes": ["Tasks.Read"]}


def test_no_direct_http_imports() -> None:
    for path in APP_DIR.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imports = [node.names[0].name for node in ast.walk(tree) if isinstance(node, ast.Import)]
        imports += [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        assert "httpx" not in imports
        assert "requests" not in imports


@pytest.mark.asyncio
async def test_secret_fields_are_not_returned() -> None:
    result = await _component(body={"refresh_token": "secret", "connector_api_key": "secret"}).run_operation()

    assert "secret" not in repr(result.data)
