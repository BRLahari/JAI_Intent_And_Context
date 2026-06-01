from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langflow.api.router import router
from langflow.api.v1 import workspace_router
from langflow.services.workspace.schemas import (
    WorkspaceRunDetail,
    WorkspaceRunDisplayInfo,
    WorkspaceRunStatus,
    WorkspaceStageStatus,
)


def test_workspace_router_is_registered_under_api_v1():
    paths = {route.path for route in router.routes}

    assert "/api/v1/workspace" in paths

    app = FastAPI()
    app.include_router(router)
    response = TestClient(app).get("/api/v1/workspace")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_workspace_router_uses_expected_prefix_and_tags():
    assert workspace_router.prefix == "/workspace"
    assert workspace_router.tags == ["Workspace"]


def test_workspace_run_status_values_are_frontend_compatible_strings():
    assert [status.value for status in WorkspaceRunStatus] == [
        "PENDING",
        "RUNNING",
        "BLOCKED",
        "COMPLETED",
        "FAILED",
    ]
    assert WorkspaceRunStatus("RUNNING") is WorkspaceRunStatus.RUNNING
    assert [status.value for status in WorkspaceStageStatus] == ["DONE", "ACTIVE", "PENDING", "BLOCKED"]


def test_workspace_run_detail_validates_and_serializes_frontend_shape():
    flow_id = uuid4()
    user_id = uuid4()

    run = WorkspaceRunDetail(
        id=user_id,
        flow_id=flow_id,
        session_id="session-1",
        trace_id=None,
        title="Investigate revenue variance",
        status="RUNNING",
        tenant_id="tenant-a",
        environment="prod",
        scope="tenant",
        created_by=user_id,
        parent_run_id=None,
        created_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:00:01Z",
        display=WorkspaceRunDisplayInfo(
            environment_chip_text="prod",
            status_text=WorkspaceRunStatus.RUNNING,
            metrics_text={"p95": "120 ms"},
        ),
        metadata_json={"source": "test"},
        stages=[
            {
                "id": user_id,
                "run_id": user_id,
                "label": "Plan",
                "status": "ACTIVE",
                "position": 1,
            }
        ],
        tool_choices=[],
        metrics=[],
    )

    assert run.status is WorkspaceRunStatus.RUNNING
    assert run.stages[0].status is WorkspaceStageStatus.ACTIVE
    assert run.metadata_json == {"source": "test"}

    payload = run.model_dump(mode="json", by_alias=True)

    assert payload["flowId"] == str(flow_id)
    assert payload["createdBy"] == str(user_id)
    assert payload["display"]["environmentChipText"] == "prod"
    assert payload["metadataJson"] == {"source": "test"}
    assert payload["stages"][0]["runId"] == str(user_id)
