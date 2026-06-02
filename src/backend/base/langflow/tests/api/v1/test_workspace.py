from __future__ import annotations

from types import SimpleNamespace
from urllib.parse import urlencode
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langflow.api.v1.workspace import router as workspace_router
from langflow.services.auth.utils import get_current_active_user
from langflow.services.workspace.schemas import WorkspaceRunListResponse
from langflow.services.workspace.service import WorkspaceRunService
from lfx.services.deps import injectable_session_scope


@pytest.fixture
def workspace_client() -> TestClient:
    app = FastAPI()

    @app.middleware("http")
    async def flatten_query_string_lists(request, call_next):
        flattened: list[tuple[str, str]] = []
        for key, value in request.query_params.multi_items():
            flattened.extend((key, entry) for entry in value.split(","))
        request.scope["query_string"] = urlencode(flattened, doseq=True).encode("utf-8")
        return await call_next(request)

    async def fake_current_user():
        return SimpleNamespace(id=uuid4(), username="workspace-user")

    async def fake_session():
        return SimpleNamespace()

    app.dependency_overrides[get_current_active_user] = fake_current_user
    app.dependency_overrides[injectable_session_scope] = fake_session
    app.include_router(workspace_router)
    return TestClient(app)


def test_list_workspace_runs_preserves_comma_separated_status_filter(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured_status: dict[str, str | None] = {}

    async def fake_list_runs(**kwargs):
        captured_status["value"] = kwargs["status"]
        return WorkspaceRunListResponse(items=[], next_cursor=None)

    monkeypatch.setattr(WorkspaceRunService, "list_runs", fake_list_runs)

    response = workspace_client.get(f"/workspace/flows/{uuid4()}/runs?status=RUNNING,COMPLETED")

    assert response.status_code == 200
    assert response.json() == {"items": [], "nextCursor": None}
    assert captured_status["value"] == "RUNNING,COMPLETED"
