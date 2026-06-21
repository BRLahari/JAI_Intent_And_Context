from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langflow.api.router import router
import langflow.api.v1.workspace as workspace_module
from langflow.services.auth.utils import get_current_active_user
from langflow.services.database.models.user.model import User
from langflow.services.workspace.schemas import WorkspaceUserUsageWindowResponse
from langflow.services.workspace.service import WorkspaceRunService
from lfx.services.deps import injectable_session_scope


def _app(current_user: User | None = None) -> FastAPI:
    app = FastAPI()
    user = current_user or User(
        id=uuid4(), username="usage-api-user", password="not-used", is_active=True
    )

    async def current_user_override():
        return user

    async def session_override():
        yield SimpleNamespace()

    app.dependency_overrides[get_current_active_user] = current_user_override
    app.dependency_overrides[injectable_session_scope] = session_override
    app.include_router(router)
    return app


def _response(**overrides) -> WorkspaceUserUsageWindowResponse:
    now = datetime(2026, 1, 2, 12, tzinfo=timezone.utc)
    values = {
        "window_start": now - timedelta(hours=24),
        "window_end": now,
        "window_hours": 24,
        "total_tokens": 40_000,
        "agent_working_time_ms": 6 * 60 * 60 * 1000 + 30 * 60 * 1000,
        "run_count": 2,
        "active_run_count": 1,
        "scope": "global",
        "computed_at": now,
    }
    values.update(overrides)
    return WorkspaceUserUsageWindowResponse(**values)


def test_shared_usage_window_returns_camel_case_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_flow_id = uuid4()
    flow_id = uuid4()

    async def fake_get_user_usage_window(**kwargs):
        assert kwargs["source_flow_id"] == source_flow_id
        assert kwargs["window_hours"] == 24
        return _response(
            scope="shared_flow", source_flow_id=source_flow_id, flow_id=flow_id
        )

    monkeypatch.setattr(
        WorkspaceRunService, "get_user_usage_window", fake_get_user_usage_window
    )
    client = TestClient(_app())

    response = client.get(
        f"/api/v1/workspace/shared/flows/{source_flow_id}/usage/window?window_hours=24",
        headers={"Authorization": "Bearer explicit-token"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert {
        "windowStart",
        "windowEnd",
        "windowHours",
        "totalTokens",
        "agentWorkingTimeMs",
        "runCount",
        "activeRunCount",
        "scope",
        "sourceFlowId",
        "flowId",
        "computedAt",
    } <= set(payload)
    assert payload["sourceFlowId"] == str(source_flow_id)
    assert payload["flowId"] == str(flow_id)


def test_global_usage_window_returns_current_user_summary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    async def fake_get_user_usage_window(**kwargs):
        captured.update(kwargs)
        return _response()

    monkeypatch.setattr(
        WorkspaceRunService, "get_user_usage_window", fake_get_user_usage_window
    )
    client = TestClient(_app())

    response = client.get("/api/v1/workspace/usage/window?window_hours=24")

    assert response.status_code == 200
    assert response.json()["totalTokens"] == 40_000
    assert captured["window_hours"] == 24
    assert captured["flow_id"] is None


@pytest.mark.parametrize("window_hours", [0, 169])
def test_usage_window_rejects_invalid_window_hours(window_hours: int) -> None:
    client = TestClient(_app())

    response = client.get(f"/api/v1/workspace/usage/window?window_hours={window_hours}")

    assert response.status_code == 422


def test_shared_usage_window_rejects_auto_login_fallback_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fail_if_called(**_kwargs):
        raise AssertionError(
            "service must not be called without explicit shared identity"
        )

    monkeypatch.setattr(WorkspaceRunService, "get_user_usage_window", fail_if_called)
    monkeypatch.setattr(
        workspace_module,
        "get_settings_service",
        lambda: SimpleNamespace(auth_settings=SimpleNamespace(AUTO_LOGIN=True)),
    )
    client = TestClient(_app())

    response = client.get(
        f"/api/v1/workspace/shared/flows/{uuid4()}/usage/window?window_hours=24",
        cookies={"client_id": "public-browser-id"},
    )

    assert response.status_code == 403
    assert response.json() == {"detail": "Authentication required"}
