from datetime import timezone
from uuid import uuid4

from langflow.services.database.models.workspace import WorkspaceRun, WorkspaceRunEvent
from langflow.services.workspace.schemas import WorkspaceRunStatus


def test_workspace_run_constructs_with_required_fields_and_defaults():
    flow_id = uuid4()
    created_by = uuid4()
    metadata = {"requestId": "req-1"}

    run = WorkspaceRun(
        flow_id=flow_id,
        session_id="session-1",
        title="Investigate revenue variance",
        status=WorkspaceRunStatus.RUNNING,
        tenant_id="tenant-a",
        environment="prod",
        scope="tenant",
        created_by=created_by,
        metadata_json=metadata,
    )

    assert run.id is not None
    assert run.flow_id == flow_id
    assert run.status is WorkspaceRunStatus.RUNNING
    assert run.metadata_json == metadata
    assert run.created_at.tzinfo is not None
    assert run.created_at.utcoffset() == timezone.utc.utcoffset(run.created_at)
    assert run.updated_at.tzinfo is not None


def test_workspace_run_table_has_required_indexes():
    index_names = {index.name for index in WorkspaceRun.__table__.indexes}

    assert "ix_workspace_run_flow_id_created_at" in index_names
    assert "ix_workspace_run_tenant_id_created_at" in index_names
    assert "ix_workspace_run_parent_run_id_lookup" in index_names
    assert "ix_workspace_run_status" in index_names
    assert "ix_workspace_run_created_by_created_at" in index_names


def test_workspace_run_event_constructs_with_payload():
    run_id = uuid4()
    payload = {"stage": "plan"}

    event = WorkspaceRunEvent(
        run_id=run_id,
        sequence=1,
        event_type="stage.updated",
        actor="assistant",
        summary="Plan stage started",
        payload_json=payload,
    )

    assert event.id is not None
    assert event.run_id == run_id
    assert event.sequence == 1
    assert event.event_type == "stage.updated"
    assert event.payload_json == payload
    assert event.created_at.tzinfo is not None
