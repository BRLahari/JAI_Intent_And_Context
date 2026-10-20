from uuid import uuid4

from langflow.services.database.models.workspace import WorkspaceRunStage
from langflow.services.workspace.schemas import WorkspaceStageStatus
from langflow.services.workspace.stage_progress import classify_task, update_task_stages


def test_task_lifecycle_restarts_tool_and_marks_failures():
    task = WorkspaceRunStage(run_id=uuid4(), label="Tool")
    tasks = {"SQL-1": task}
    update_task_stages(tasks, "build_start", {"id": "SQL-1"})
    assert task.status == WorkspaceStageStatus.ACTIVE
    update_task_stages(tasks, "end_vertex", {"build_data": {"id": "SQL-1", "valid": True}})
    assert task.status == WorkspaceStageStatus.DONE
    update_task_stages(tasks, "build_start", {"id": "SQL-1"})
    assert task.status == WorkspaceStageStatus.ACTIVE
    assert task.completed_at is None
    update_task_stages(tasks, "error", {})
    assert task.status == WorkspaceStageStatus.BLOCKED


def test_tokens_activate_response_without_completing_waiting_tasks():
    response = WorkspaceRunStage(run_id=uuid4(), label="Respond")
    validation = WorkspaceRunStage(run_id=uuid4(), label="Validate")
    tasks = {"ChatOutput-1": response, "Guardrail-1": validation}
    assert update_task_stages(tasks, "token", {"chunk": "answer"}) == [response]
    assert response.status == WorkspaceStageStatus.ACTIVE
    assert validation.status == WorkspaceStageStatus.PENDING
    assert update_task_stages(tasks, "token", {"chunk": "more"}) == []


def test_invalid_vertex_does_not_show_completion():
    task = WorkspaceRunStage(run_id=uuid4(), label="Retrieve")
    update_task_stages({"schema": task}, "end_vertex", {"build_data": {"id": "schema", "valid": False}})
    assert task.status == WorkspaceStageStatus.BLOCKED


def test_scheduler_events_activate_initial_and_next_tasks():
    first = WorkspaceRunStage(run_id=uuid4(), label="Plan")
    second = WorkspaceRunStage(run_id=first.run_id, label="Retrieve")
    tasks = {"input": first, "schema": second}
    update_task_stages(tasks, "vertices_sorted", {"ids": ["input"]})
    assert first.status == WorkspaceStageStatus.ACTIVE
    assert second.status == WorkspaceStageStatus.PENDING
    update_task_stages(
        tasks, "end_vertex", {"build_data": {"id": "input", "valid": True, "next_vertices_ids": ["schema"]}}
    )
    assert first.status == WorkspaceStageStatus.DONE
    assert second.status == WorkspaceStageStatus.ACTIVE


def test_component_roles_match_top_bar_phases():
    cases = {
        "ChatInput": "Plan",
        "Prompt Template": "Plan",
        "SchemaDiscovery": "Retrieve",
        "Agent": "Reason",
        "SQLComponent": "Tool",
        "Guardrail": "Validate",
        "ChatOutput": "Respond",
    }
    for kind, expected in cases.items():
        assert classify_task({"data": {"type": kind}}) == expected
