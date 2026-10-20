"""Persist workspace task progress from actual graph execution events."""

from datetime import datetime, timezone
from uuid import UUID

from sqlmodel import select

from langflow.services.database.models.flow.model import Flow
from langflow.services.database.models.workspace import WorkspaceRunStage
from langflow.services.workspace.schemas import WorkspaceStageStatus

STAGE_ORDER = ("Plan", "Retrieve", "Reason", "Tool", "Validate", "Respond")


def classify_task(node: dict) -> str:
    """Classify component roles, rather than matching arbitrary prompt text."""
    data = node.get("data", {})
    component = data.get("node", {})
    kind = str(data.get("type") or node.get("id", "")).lower()
    name = str(component.get("display_name", "")).lower()
    template = component.get("template", {})
    if "chatoutput" in kind:
        return "Respond"
    if any(word in kind + name for word in ("guardrail", "validat", "approval")):
        return "Validate"
    if any(word in kind + name for word in ("schema", "retriev", "search", "knowledge")):
        return "Retrieve"
    if component.get("tool_mode") or template.get("tool_mode", {}).get("value") or "sql" in kind:
        return "Tool"
    if any(word in kind for word in ("agent", "model", "llm")):
        return "Reason"
    return "Plan"


async def initialize_task_stages(session, run):
    """Reset this run's graph tasks for each new execution; retain plugin stages."""
    source_id = (run.metadata_json or {}).get("source_flow_id")
    flow = await session.get(Flow, UUID(str(source_id)) if source_id else run.flow_id)
    if not flow or not isinstance(flow.data, dict):
        return {}
    existing = list((await session.exec(select(WorkspaceRunStage).where(WorkspaceRunStage.run_id == run.id))).all())
    if any(not (stage.metadata_json or {}).get("graph_task_id") for stage in existing):
        return {}
    by_node = {(stage.metadata_json or {}).get("graph_task_id"): stage for stage in existing}
    tasks = {}
    for node in flow.data.get("nodes", []):
        node_id = node.get("id")
        if not node_id or node.get("type") == "noteNode":
            continue
        label = classify_task(node)
        stage = by_node.get(node_id) or WorkspaceRunStage(run_id=run.id, label=label)
        stage.label = label
        stage.position = STAGE_ORDER.index(label)
        stage.status = WorkspaceStageStatus.PENDING
        stage.started_at = None
        stage.completed_at = None
        stage.metadata_json = {
            "graph_task_id": node_id,
            "task_label": node.get("data", {}).get("node", {}).get("display_name") or node_id,
        }
        session.add(stage)
        tasks[node_id] = stage
    for node_id, stage in by_node.items():
        if node_id not in tasks:
            await session.delete(stage)
    await session.commit()
    return dict(sorted(tasks.items(), key=lambda item: item[1].position))


def update_task_stages(tasks, event_type, data):
    """Return changed rows; no timer or estimated completion is used."""
    build = data.get("build_data", data)
    node_id = build.get("id") or data.get("id")
    stage = tasks.get(node_id) if isinstance(node_id, str) else None
    changes = []
    now = datetime.now(timezone.utc)

    def update(task, status):
        if task.status == status:
            return
        task.status = status
        if status == WorkspaceStageStatus.ACTIVE:
            task.started_at = now
            task.completed_at = None
        elif status == WorkspaceStageStatus.DONE:
            task.completed_at = now
        changes.append(task)

    if event_type in {"build_start", "vertex.start", "start_vertex"} and stage:
        update(stage, WorkspaceStageStatus.ACTIVE)
    elif event_type == "vertices_sorted":
        for task_id in data.get("ids", []):
            if task_id in tasks:
                update(tasks[task_id], WorkspaceStageStatus.ACTIVE)
    elif event_type in {"end_vertex", "vertex.end", "vertex.completed", "endVertex", "build_end"} and stage:
        update(stage, WorkspaceStageStatus.BLOCKED if build.get("valid") is False else WorkspaceStageStatus.DONE)
        if build.get("valid") is not False:
            for task_id in build.get("next_vertices_ids", []):
                if task_id in tasks:
                    update(tasks[task_id], WorkspaceStageStatus.ACTIVE)
    elif event_type == "token":
        for task in tasks.values():
            if task.label == "Respond" and task.status == WorkspaceStageStatus.PENDING:
                update(task, WorkspaceStageStatus.ACTIVE)
    elif event_type in {"error", "cancel", "cancelled", "canceled"}:
        for task in tasks.values():
            if task.status == WorkspaceStageStatus.ACTIVE:
                update(task, WorkspaceStageStatus.BLOCKED)
    return changes


async def finish_task_stages(session, run, *, failed):
    tasks = (await session.exec(select(WorkspaceRunStage).where(WorkspaceRunStage.run_id == run.id))).all()
    for task in tasks:
        if (task.metadata_json or {}).get("graph_task_id") and task.status == WorkspaceStageStatus.ACTIVE:
            task.status = WorkspaceStageStatus.BLOCKED if failed else WorkspaceStageStatus.DONE
            task.completed_at = None if failed else datetime.now(timezone.utc)
            session.add(task)
