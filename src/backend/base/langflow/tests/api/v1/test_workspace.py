from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import urlencode
from uuid import UUID, uuid4

import langflow.services.workspace.service as workspace_service_module
import pytest
from fastapi import FastAPI, HTTPException, status
from fastapi.responses import Response
from fastapi.testclient import TestClient
from langflow.api.router import router as api_router
from langflow.api.v1.workspace import router as workspace_router
from langflow.services.auth.utils import get_current_active_user
from langflow.services.database.models.flow.model import AccessTypeEnum, Flow
from langflow.services.database.models.message.model import MessageTable
from langflow.services.database.models.user.model import User
from langflow.services.database.models.workspace import (
    WorkspaceApprovalRequest,
    WorkspaceEvidenceScope,
    WorkspaceOpsMetric,
    WorkspaceRun,
    WorkspaceRunEvent,
    WorkspaceRunStage,
)
from langflow.services.workspace.schemas import (
    WorkspaceApprovalRequestListResponse,
    WorkspaceApprovalRequestRead,
    WorkspaceEvidenceScopeListResponse,
    WorkspaceEvidenceScopeRead,
    WorkspaceRunDetail,
    WorkspaceRunListResponse,
    WorkspaceRunMessageCreate,
    WorkspaceRunStatus,
    WorkspaceSessionListItem,
    WorkspaceStageStatus,
    WorkspaceUserUsageWindowResponse,
)
from langflow.services.workspace.service import WorkspaceRunService, compute_virtual_flow_id
from lfx.services.deps import injectable_session_scope
from sqlalchemy import event
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, col, select
from sqlmodel.ext.asyncio.session import AsyncSession


@pytest.fixture
def workspace_api_client() -> TestClient:
    app = FastAPI()

    async def fake_current_user():
        return SimpleNamespace(id=uuid4(), username="workspace-user")

    async def fake_session():
        return SimpleNamespace()

    app.dependency_overrides[get_current_active_user] = fake_current_user
    app.dependency_overrides[injectable_session_scope] = fake_session
    app.include_router(api_router)
    return TestClient(app)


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


def _create_sqlite_engine():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _enable_fk(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


@pytest.fixture
async def workspace_db():
    engine = _create_sqlite_engine()
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        yield session
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
    await engine.dispose()


async def _persist_workspace_records(session: AsyncSession, *records) -> None:
    session.add_all(records)
    await session.commit()
    for record in records:
        await session.refresh(record)


def _workspace_test_app(*, current_user: User, session: AsyncSession) -> FastAPI:
    app = FastAPI()

    async def fake_current_user():
        return current_user

    async def fake_session():
        return session

    app.dependency_overrides[get_current_active_user] = fake_current_user
    app.dependency_overrides[injectable_session_scope] = fake_session
    app.include_router(workspace_router)
    return app


def _workspace_api_test_app(*, current_user: User, session: AsyncSession) -> FastAPI:
    app = FastAPI()

    async def fake_current_user():
        return current_user

    async def fake_session():
        return session

    app.dependency_overrides[get_current_active_user] = fake_current_user
    app.dependency_overrides[injectable_session_scope] = fake_session
    app.include_router(api_router)
    return app


def _workspace_user(username: str = "workspace-user") -> User:
    return User(username=username, password="hashed", is_active=True)  # noqa: S106


def _workspace_flow(owner: User, *, access_type: AccessTypeEnum = AccessTypeEnum.PRIVATE) -> Flow:
    return Flow(
        name=f"{owner.username}-flow",
        user_id=owner.id,
        data={"nodes": [], "edges": []},
        access_type=access_type,
    )


def _workspace_run(
    *,
    flow_id,
    created_by,
    title: str,
    status: WorkspaceRunStatus,
    session_id: str,
    updated_at: datetime,
    metadata_json: dict | None = None,
) -> WorkspaceRun:
    return WorkspaceRun(
        flow_id=flow_id,
        created_by=created_by,
        title=title,
        status=status,
        session_id=session_id,
        created_at=updated_at,
        updated_at=updated_at,
        metadata_json=metadata_json,
    )


def _workspace_message(*, flow_id, current_user: User, session_id: str, timestamp: datetime) -> MessageTable:
    return MessageTable(
        flow_id=flow_id,
        session_id=session_id,
        sender="User",
        sender_name="Workspace User",
        text="Message-only session",
        timestamp=timestamp,
        files=[],
        content_blocks=[],
        category="message",
        session_metadata={"user_id": str(current_user.id)},
    )


def _collect_mapping_key_paths(value: object, prefix: tuple[str, ...] = ()) -> set[tuple[str, ...]]:
    if isinstance(value, dict):
        paths = {(*prefix, str(key)) for key in value}
        for key, child in value.items():
            paths.update(_collect_mapping_key_paths(child, (*prefix, str(key))))
        return paths
    if isinstance(value, list):
        paths: set[tuple[str, ...]] = set()
        for child in value:
            paths.update(_collect_mapping_key_paths(child, prefix))
        return paths
    return set()


def _raw_workspace_key_paths(value: object) -> set[tuple[str, ...]]:
    raw_keys = {
        "payload",
        "payloadJson",
        "metadataJson",
        "events",
        "messages",
        "memory",
        "evidence",
        "trace",
        "traceEvents",
    }
    allowed_metric_event_paths = {("metricsText", "events"), ("display", "metricsText", "events")}
    return {
        path
        for path in _collect_mapping_key_paths(value)
        if path[-1] in raw_keys and path not in allowed_metric_event_paths
    }


def _topbar_workspace_run(*, flow_id, created_by, now: datetime) -> WorkspaceRun:
    return WorkspaceRun(
        flow_id=flow_id,
        created_by=created_by,
        title="Route topbar run",
        status=WorkspaceRunStatus.RUNNING,
        session_id="route-topbar-session",
        tenant_id="tenant-route",
        environment="prod",
        scope="route-scope",
        created_at=now,
        updated_at=now,
        started_at=now,
        completed_at=now + timedelta(seconds=10),
        metadata_json={
            "scope_locked": True,
            "payload": {"secret": "must-not-leak"},
            "traceEvents": [{"secret": "must-not-leak"}],
        },
    )


async def test_cancel_workspace_run_api_returns_cancel_payload_and_safe_metadata(
    workspace_db: AsyncSession,
) -> None:
    current_user = _workspace_user()
    owned_flow = _workspace_flow(current_user)
    await _persist_workspace_records(workspace_db, current_user, owned_flow)
    run = _workspace_run(
        flow_id=owned_flow.id,
        created_by=current_user.id,
        title="Running run",
        status=WorkspaceRunStatus.RUNNING,
        session_id="running-session",
        updated_at=datetime(2026, 1, 3, tzinfo=timezone.utc),
        metadata_json={
            "agent_name": "Visible Agent",
            "rawToolPayload": {"token": "secret"},
            "safe_existing": "must not leak through cancel response",
        },
    )
    await _persist_workspace_records(workspace_db, run)

    response = TestClient(_workspace_api_test_app(current_user=current_user, session=workspace_db)).post(
        f"/api/v1/workspace/runs/{run.id}/cancel", json={"reason": "Stop requested"}
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["cancelled"] is True
    assert payload["eventId"]
    assert payload["status"] == "FAILED"
    assert payload["metadata"]["cancelled"] is True
    assert payload["metadata"]["cancelled_at"]
    assert payload["metadata"]["cancel_reason"] == "Stop requested"
    assert payload["metadata"]["cancelled_by"] == str(current_user.id)
    assert "rawToolPayload" not in payload["metadata"]
    assert "safeExisting" not in payload["metadata"]
    assert "safe_existing" not in payload["metadata"]
    assert "agentName" not in payload["metadata"]
    assert "secret" not in str(payload)
    assert payload["run"]["id"] == str(run.id)
    assert payload["run"]["status"] == "FAILED"
    event = (await workspace_db.exec(select(WorkspaceRunEvent).where(WorkspaceRunEvent.run_id == run.id))).one()
    assert payload["eventId"] == str(event.id)


async def test_cancel_workspace_run_api_foreign_run_returns_not_found(workspace_db: AsyncSession) -> None:
    current_user = _workspace_user()
    foreign_user = _workspace_user("foreign-workspace-user")
    owned_flow = _workspace_flow(current_user)
    await _persist_workspace_records(workspace_db, current_user, foreign_user, owned_flow)
    run = _workspace_run(
        flow_id=owned_flow.id,
        created_by=foreign_user.id,
        title="Foreign run",
        status=WorkspaceRunStatus.RUNNING,
        session_id="foreign-session",
        updated_at=datetime(2026, 1, 3, tzinfo=timezone.utc),
    )
    await _persist_workspace_records(workspace_db, run)

    response = TestClient(_workspace_api_test_app(current_user=current_user, session=workspace_db)).post(
        f"/api/v1/workspace/runs/{run.id}/cancel", json={}
    )

    assert response.status_code == 404


async def test_cancel_workspace_run_api_missing_run_returns_not_found(workspace_db: AsyncSession) -> None:
    current_user = _workspace_user()
    await _persist_workspace_records(workspace_db, current_user)

    response = TestClient(_workspace_api_test_app(current_user=current_user, session=workspace_db)).post(
        f"/api/v1/workspace/runs/{uuid4()}/cancel", json={}
    )

    assert response.status_code == 404


async def test_get_workspace_run_topbar_api_returns_camel_case_payload(workspace_db: AsyncSession) -> None:
    current_user = _workspace_user()
    owned_flow = _workspace_flow(current_user)
    await _persist_workspace_records(workspace_db, current_user, owned_flow)
    now = datetime(2026, 1, 5, 12, 0, tzinfo=timezone.utc)
    run = _topbar_workspace_run(flow_id=owned_flow.id, created_by=current_user.id, now=now)
    await _persist_workspace_records(workspace_db, run)
    await _persist_workspace_records(
        workspace_db,
        WorkspaceRunStage(run_id=run.id, label="Second", status=WorkspaceStageStatus.ACTIVE, position=20),
        WorkspaceRunStage(run_id=run.id, label="First", status=WorkspaceStageStatus.DONE, position=10),
        WorkspaceApprovalRequest(run_id=run.id, title="Pending", status="PENDING"),
        WorkspaceApprovalRequest(run_id=run.id, title="Resolved", status="APPROVED", resolved_at=now),
        WorkspaceRunEvent(run_id=run.id, sequence=1, event_type="stage.updated", payload_json={"level": "warning"}),
        WorkspaceRunEvent(run_id=run.id, sequence=2, event_type="stage.updated", payload_json={"level": "error"}),
        WorkspaceOpsMetric(run_id=run.id, name="p95_ms", value=120, unit="ms", recorded_at=now),
        WorkspaceOpsMetric(run_id=run.id, name="tokens", value=250, recorded_at=now + timedelta(seconds=1)),
        WorkspaceOpsMetric(
            run_id=run.id, name="cost_usd", value=0.25, unit="USD", recorded_at=now + timedelta(seconds=2)
        ),
    )

    client = TestClient(_workspace_api_test_app(current_user=current_user, session=workspace_db))
    patch_response = client.patch(f"/api/v1/workspace/runs/{run.id}", json={"scopeLocked": False})
    assert patch_response.status_code == 200

    response = client.get(f"/api/v1/workspace/runs/{run.id}/topbar")

    assert response.status_code == 200
    payload = response.json()
    assert payload["id"] == str(run.id)
    assert payload["title"] == "Route topbar run"
    assert payload["status"] == "RUNNING"
    assert payload["environment"] == "prod"
    assert payload["scope"] == "route-scope"
    assert payload["tenant"] == "tenant-route"
    assert [stage["label"] for stage in payload["stages"]] == ["First", "Second"]
    assert [stage["status"] for stage in payload["stages"]] == ["DONE", "ACTIVE"]
    assert payload["metricsText"] == {
        "step": "1/2",
        "elapsed": "10s",
        "events": "2",
        "p95": "120 ms",
        "tokens": "250",
        "cost": "0.25 USD",
    }
    assert payload["approvalSummary"] == {"pendingCount": 1}
    assert payload["notificationSummary"] == {"warningCount": 1, "errorCount": 1, "attentionCount": 2}
    assert payload["display"]["topBarTitle"] == "Route topbar run"
    assert payload["display"]["scopeLocked"] is False
    assert payload["display"]["metricsText"]["events"] == "2"
    assert not _raw_workspace_key_paths(payload)
    assert "must-not-leak" not in str(payload)


async def test_get_workspace_run_topbar_api_requires_authentication(
    workspace_db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = FastAPI()

    async def fake_session():
        return workspace_db

    class AuthRequiredService:
        async def get_current_user(self, *_args):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")

    monkeypatch.setattr("langflow.services.auth.utils._auth_service", lambda: AuthRequiredService())
    app.dependency_overrides[injectable_session_scope] = fake_session
    app.include_router(api_router)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{uuid4()}/topbar")

    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"


async def test_get_workspace_run_topbar_api_missing_run_returns_not_found(workspace_db: AsyncSession) -> None:
    current_user = _workspace_user()
    await _persist_workspace_records(workspace_db, current_user)

    response = TestClient(_workspace_api_test_app(current_user=current_user, session=workspace_db)).get(
        f"/api/v1/workspace/runs/{uuid4()}/topbar"
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Run not found"


async def test_get_workspace_run_topbar_api_unauthorized_run_returns_not_found(
    workspace_db: AsyncSession,
) -> None:
    current_user = _workspace_user()
    foreign_user = _workspace_user("foreign-route-user")
    owned_flow = _workspace_flow(current_user)
    await _persist_workspace_records(workspace_db, current_user, foreign_user, owned_flow)
    run = _workspace_run(
        flow_id=owned_flow.id,
        created_by=foreign_user.id,
        title="Unauthorized topbar run",
        status=WorkspaceRunStatus.RUNNING,
        session_id="unauthorized-topbar-session",
        updated_at=datetime(2026, 1, 5, tzinfo=timezone.utc),
    )
    await _persist_workspace_records(workspace_db, run)

    response = TestClient(_workspace_api_test_app(current_user=current_user, session=workspace_db)).get(
        f"/api/v1/workspace/runs/{run.id}/topbar"
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Run not found"


async def test_cancel_workspace_run_api_terminal_run_returns_conflict(workspace_db: AsyncSession) -> None:
    current_user = _workspace_user()
    owned_flow = _workspace_flow(current_user)
    await _persist_workspace_records(workspace_db, current_user, owned_flow)
    run = _workspace_run(
        flow_id=owned_flow.id,
        created_by=current_user.id,
        title="Completed run",
        status=WorkspaceRunStatus.COMPLETED,
        session_id="completed-session",
        updated_at=datetime(2026, 1, 3, tzinfo=timezone.utc),
    )
    await _persist_workspace_records(workspace_db, run)

    response = TestClient(_workspace_api_test_app(current_user=current_user, session=workspace_db)).post(
        f"/api/v1/workspace/runs/{run.id}/cancel", json={}
    )

    assert response.status_code == 409


async def test_list_workspace_sessions_status_filter_keeps_default_and_hides_message_only_sessions(
    workspace_db: AsyncSession,
) -> None:
    current_user = _workspace_user()
    owned_flow = _workspace_flow(current_user)
    await _persist_workspace_records(workspace_db, current_user, owned_flow)
    running_run = _workspace_run(
        flow_id=owned_flow.id,
        created_by=current_user.id,
        title="Running workspace session",
        status=WorkspaceRunStatus.RUNNING,
        session_id="running-session",
        updated_at=datetime(2026, 1, 3, tzinfo=timezone.utc),
    )
    completed_run = _workspace_run(
        flow_id=owned_flow.id,
        created_by=current_user.id,
        title="Completed workspace session",
        status=WorkspaceRunStatus.COMPLETED,
        session_id="completed-session",
        updated_at=datetime(2026, 1, 4, tzinfo=timezone.utc),
    )
    message_only = _workspace_message(
        flow_id=owned_flow.id,
        current_user=current_user,
        session_id="message-only-session",
        timestamp=datetime(2026, 1, 5, tzinfo=timezone.utc),
    )
    await _persist_workspace_records(workspace_db, running_run, completed_run, message_only)

    response = TestClient(_workspace_test_app(current_user=current_user, session=workspace_db)).get(
        f"/workspace/flows/{owned_flow.id}/sessions?status=RUNNING"
    )

    assert response.status_code == 200
    payload = response.json()
    assert [(item["id"], item["title"], item["status"], item["isDefault"]) for item in payload["items"]] == [
        ("default-session", "Default Session", None, True),
        ("running-session", "Running workspace session", "RUNNING", False),
    ]
    assert payload["nextCursor"] is None


async def test_list_shared_workspace_sessions_status_filter_keeps_default_and_hides_message_only_sessions(
    workspace_db: AsyncSession,
) -> None:
    current_user = _workspace_user()
    source_owner = _workspace_user("source-owner")
    public_flow = _workspace_flow(source_owner, access_type=AccessTypeEnum.PUBLIC)
    await _persist_workspace_records(workspace_db, current_user, source_owner, public_flow)
    virtual_flow_id = compute_virtual_flow_id(current_user.id, public_flow.id)
    running_run = _workspace_run(
        flow_id=virtual_flow_id,
        created_by=current_user.id,
        title="Running shared session",
        status=WorkspaceRunStatus.RUNNING,
        session_id="running-shared-session",
        updated_at=datetime(2026, 1, 3, tzinfo=timezone.utc),
    )
    completed_run = _workspace_run(
        flow_id=virtual_flow_id,
        created_by=current_user.id,
        title="Completed shared session",
        status=WorkspaceRunStatus.COMPLETED,
        session_id="completed-shared-session",
        updated_at=datetime(2026, 1, 4, tzinfo=timezone.utc),
    )
    message_only = _workspace_message(
        flow_id=virtual_flow_id,
        current_user=current_user,
        session_id="message-only-shared-session",
        timestamp=datetime(2026, 1, 5, tzinfo=timezone.utc),
    )
    await _persist_workspace_records(workspace_db, running_run, completed_run, message_only)

    response = TestClient(_workspace_test_app(current_user=current_user, session=workspace_db)).get(
        f"/workspace/shared/flows/{public_flow.id}/sessions?status=RUNNING",
        headers={"Authorization": "Bearer explicit-token"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert [(item["id"], item["title"], item["status"], item["isDefault"]) for item in payload["items"]] == [
        (str(virtual_flow_id), "Default Session", None, True),
        ("running-shared-session", "Running shared session", "RUNNING", False),
    ]
    assert payload["nextCursor"] is None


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


def test_create_shared_workspace_run_rejects_client_virtual_flow_id(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail_if_called(**_kwargs):
        msg = "virtual flow ids must be derived by the shared workspace service"
        raise AssertionError(msg)

    monkeypatch.setattr(WorkspaceRunService, "create_shared_run", fail_if_called)

    response = workspace_client.post(
        f"/workspace/shared/flows/{uuid4()}/runs",
        json={"title": "Forged virtual flow", "virtualFlowId": str(uuid4())},
    )

    assert response.status_code == 422


def test_create_shared_workspace_run_routes_source_flow_id_and_current_user_to_service(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_workspace_auto_login(monkeypatch, enabled=True)
    source_flow_id = uuid4()
    run_id = uuid4()
    now = datetime.now(timezone.utc)
    captured: dict[str, object] = {}

    async def fake_create_shared_run(**kwargs):
        captured.update(kwargs)
        return {
            "id": run_id,
            "flowId": uuid4(),
            "sessionId": f"workspace-run-{run_id}",
            "title": kwargs["payload"].title,
            "status": "PENDING",
            "tenantId": "trusted-server-tenant",
            "scope": "user",
            "createdBy": kwargs["current_user"].id,
            "createdAt": now,
            "updatedAt": now,
        }

    monkeypatch.setattr(WorkspaceRunService, "create_shared_run", fake_create_shared_run)

    response = workspace_client.post(
        f"/workspace/shared/flows/{source_flow_id}/runs",
        headers={"Authorization": "Bearer explicit-token"},
        json={"title": "Shared run", "tenantId": "client-tenant", "scope": "client-scope"},
    )

    assert response.status_code == 200
    assert response.json()["id"] == str(run_id)
    assert captured["source_flow_id"] == source_flow_id
    assert str(captured["current_user"].id) == response.json()["createdBy"]
    assert captured["payload"].tenant_id == "client-tenant"
    assert captured["payload"].scope == "client-scope"


@pytest.mark.parametrize(
    ("method", "path_template", "json_body"),
    [
        ("get", "/workspace/shared/flows/{source_flow_id}/sessions", None),
        ("post", "/workspace/shared/flows/{source_flow_id}/runs", {"title": "Run"}),
        ("patch", "/workspace/shared/flows/{source_flow_id}/sessions/session-1", {"title": "Rename"}),
        ("delete", "/workspace/shared/flows/{source_flow_id}/sessions/session-1", None),
    ],
)
def test_shared_workspace_source_flow_id_must_be_well_formed_uuid(
    workspace_client: TestClient,
    method: str,
    path_template: str,
    json_body: dict[str, str] | None,
) -> None:
    response = workspace_client.request(
        method.upper(),
        path_template.format(source_flow_id="not-a-uuid"),
        headers={"Authorization": "Bearer explicit-token"},
        json=json_body,
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("method", "path", "json_body"),
    [
        ("get", "/workspace/shared/flows//sessions", None),
        ("post", "/workspace/shared/flows//runs", {"title": "Run"}),
        ("patch", "/workspace/shared/flows//sessions/session-1", {"title": "Rename"}),
        ("delete", "/workspace/shared/flows//sessions/session-1", None),
    ],
)
def test_shared_workspace_source_flow_id_is_required_by_route(
    workspace_client: TestClient,
    method: str,
    path: str,
    json_body: dict[str, str] | None,
) -> None:
    response = workspace_client.request(
        method.upper(), path, headers={"Authorization": "Bearer explicit-token"}, json=json_body
    )

    assert response.status_code in {404, 405}


@pytest.mark.parametrize(
    ("method", "path_template", "service_name", "json_body"),
    [
        (
            "patch",
            "/workspace/shared/flows/{source_flow_id}/sessions/session-1",
            "rename_shared_session",
            {"title": "Rename"},
        ),
        ("delete", "/workspace/shared/flows/{source_flow_id}/sessions/session-1", "delete_shared_session", None),
    ],
)
def test_shared_workspace_session_mutations_route_to_shared_service_methods(
    workspace_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    path_template: str,
    service_name: str,
    json_body: dict[str, str] | None,
) -> None:
    _patch_workspace_auto_login(monkeypatch, enabled=True)
    source_flow_id = uuid4()
    virtual_flow_id = uuid4()
    captured: dict[str, object] = {}

    async def fake_shared_workspace_flow_id_for_source(_session, _current_user, route_source_flow_id):
        captured["virtual_source_flow_id"] = route_source_flow_id
        return virtual_flow_id

    async def fake_rename_shared_session(**kwargs):
        captured.update(kwargs)
        return WorkspaceSessionListItem(id=kwargs["session_id"], title=kwargs["payload"].title, has_messages=True)

    async def fake_delete_shared_session(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(
        WorkspaceRunService, "shared_workspace_flow_id_for_source", fake_shared_workspace_flow_id_for_source
    )
    monkeypatch.setattr(WorkspaceRunService, service_name, locals()[f"fake_{service_name}"])

    response = workspace_client.request(
        method.upper(),
        path_template.format(source_flow_id=source_flow_id),
        headers={"Authorization": "Bearer explicit-token"},
        json=json_body,
    )

    assert response.status_code == (200 if method == "patch" else 204)
    assert captured["virtual_source_flow_id"] == source_flow_id
    assert captured["source_flow_id"] == source_flow_id
    assert captured["virtual_flow_id"] == virtual_flow_id
    assert captured["session_id"] == "session-1"


def _patch_workspace_auto_login(monkeypatch: pytest.MonkeyPatch, *, enabled: bool) -> None:
    monkeypatch.setattr(
        "langflow.api.v1.workspace.get_settings_service",
        lambda: SimpleNamespace(auth_settings=SimpleNamespace(AUTO_LOGIN=enabled)),
    )


def test_shared_workspace_sessions_reject_auto_login_without_real_identity(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_workspace_auto_login(monkeypatch, enabled=True)

    async def fail_if_called(**_kwargs):
        msg = "shared workspace persistence must not use AUTO_LOGIN fallback identity"
        raise AssertionError(msg)

    monkeypatch.setattr(WorkspaceRunService, "list_shared_sessions", fail_if_called)

    response = workspace_client.get(
        f"/workspace/shared/flows/{uuid4()}/sessions",
        cookies={"client_id": "public-browser-id"},
    )

    assert response.status_code == 403
    assert response.json() == {"detail": "Authentication required"}


def test_shared_workspace_sessions_allow_auto_login_with_explicit_identity(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_workspace_auto_login(monkeypatch, enabled=True)
    captured: dict[str, object] = {}

    source_flow_id = uuid4()
    virtual_flow_id = uuid4()

    async def fake_shared_workspace_flow_id_for_source(_session, _current_user, route_source_flow_id):
        captured["virtual_source_flow_id"] = route_source_flow_id
        return virtual_flow_id

    async def fake_list_shared_sessions(**kwargs):
        captured.update(kwargs)
        return {"items": [], "nextCursor": None}

    monkeypatch.setattr(
        WorkspaceRunService, "shared_workspace_flow_id_for_source", fake_shared_workspace_flow_id_for_source
    )
    monkeypatch.setattr(WorkspaceRunService, "list_shared_sessions", fake_list_shared_sessions)

    response = workspace_client.get(
        f"/workspace/shared/flows/{source_flow_id}/sessions",
        headers={"Authorization": "Bearer explicit-token"},
    )

    assert response.status_code == 200
    assert response.json() == {"items": [], "nextCursor": None}
    assert captured["virtual_source_flow_id"] == source_flow_id
    assert captured["source_flow_id"] == source_flow_id
    assert captured["virtual_flow_id"] == virtual_flow_id


def test_workspace_usage_window_routes_to_service_with_optional_flow_id(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}
    flow_id = uuid4()
    now = datetime.now(timezone.utc)

    async def fake_get_user_usage_window(**kwargs):
        captured.update(kwargs)
        return WorkspaceUserUsageWindowResponse(
            window_start=now - timedelta(hours=6),
            window_end=now,
            window_hours=6,
            total_tokens=40_000,
            agent_working_time_ms=90_000,
            run_count=2,
            active_run_count=1,
            scope="flow",
            flow_id=flow_id,
            computed_at=now,
        )

    monkeypatch.setattr(WorkspaceRunService, "get_user_usage_window", fake_get_user_usage_window)

    response = workspace_client.get(f"/workspace/usage/window?flow_id={flow_id}&window_hours=6")

    assert response.status_code == 200
    assert response.json()["totalTokens"] == 40_000
    assert captured["flow_id"] == flow_id
    assert captured["window_hours"] == 6
    assert "source_flow_id" not in captured


def test_workspace_usage_window_rejects_invalid_window_hours(workspace_client: TestClient) -> None:
    response = workspace_client.get("/workspace/usage/window?window_hours=0")

    assert response.status_code == 422


def test_shared_workspace_usage_window_requires_explicit_identity(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_workspace_auto_login(monkeypatch, enabled=True)

    async def fail_if_called(**_kwargs):
        msg = "shared workspace usage must not use AUTO_LOGIN fallback identity"
        raise AssertionError(msg)

    monkeypatch.setattr(WorkspaceRunService, "get_user_usage_window", fail_if_called)

    response = workspace_client.get(
        f"/workspace/shared/flows/{uuid4()}/usage/window",
        cookies={"client_id": "public-browser-id"},
    )

    assert response.status_code == 403
    assert response.json() == {"detail": "Authentication required"}


def test_shared_workspace_usage_window_routes_to_service_with_source_flow_id(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_workspace_auto_login(monkeypatch, enabled=True)
    captured: dict[str, object] = {}
    source_flow_id = uuid4()
    now = datetime.now(timezone.utc)

    async def fake_get_user_usage_window(**kwargs):
        captured.update(kwargs)
        return WorkspaceUserUsageWindowResponse(
            window_start=now - timedelta(hours=24),
            window_end=now,
            window_hours=24,
            total_tokens=300_000,
            agent_working_time_ms=23_400_000,
            run_count=3,
            active_run_count=0,
            scope="shared_flow",
            source_flow_id=source_flow_id,
            computed_at=now,
        )

    monkeypatch.setattr(WorkspaceRunService, "get_user_usage_window", fake_get_user_usage_window)

    response = workspace_client.get(
        f"/workspace/shared/flows/{source_flow_id}/usage/window",
        headers={"Authorization": "Bearer explicit-token"},
    )

    assert response.status_code == 200
    assert response.json()["sourceFlowId"] == str(source_flow_id)
    assert captured["source_flow_id"] == source_flow_id
    assert captured["window_hours"] == 24


def test_get_workspace_run_detail_returns_frontend_response_shape(
    workspace_api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id = uuid4()
    flow_id = uuid4()
    now = datetime.now(timezone.utc)

    async def fake_get_run_detail(_session, _current_user, route_run_id):
        assert route_run_id == run_id
        return WorkspaceRunDetail(
            id=run_id,
            flow_id=flow_id,
            title="Frontend contract run",
            status=WorkspaceRunStatus.PENDING,
            created_at=now,
            updated_at=now,
        )

    monkeypatch.setattr(WorkspaceRunService, "get_run_detail", fake_get_run_detail)

    response = workspace_api_client.get(f"/api/v1/workspace/runs/{run_id}")

    assert response.status_code == 200
    payload = response.json()
    assert {
        "id",
        "title",
        "runDisplayId",
        "agentName",
        "agentPath",
        "environment",
        "scope",
        "tenant",
        "startedAt",
        "initiatedBy",
        "status",
        "currentStep",
        "totalSteps",
        "stages",
        "plan",
        "toolChoices",
        "metrics",
        "approval",
        "uncertainty",
        "evidence",
        "guardrails",
        "trace",
        "events",
        "guardrailChecks",
        "guardrailEvents",
        "evidenceSources",
        "traceEvents",
        "memoryLedger",
        "opsEvalMetrics",
        "latencySamples",
    }.issubset(payload)
    assert payload["status"] in {"PENDING", "RUNNING", "BLOCKED", "COMPLETED", "FAILED"}
    for key in (
        "stages",
        "plan",
        "toolChoices",
        "metrics",
        "events",
        "guardrailChecks",
        "guardrailEvents",
        "evidenceSources",
        "traceEvents",
        "memoryLedger",
        "opsEvalMetrics",
        "latencySamples",
    ):
        assert payload[key] == []


def test_list_workspace_runs_preserves_repeated_status_filters(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured_status: dict[str, str | None] = {}

    async def fake_list_runs(**kwargs):
        captured_status["value"] = kwargs["status"]
        return WorkspaceRunListResponse(items=[], next_cursor=None)

    monkeypatch.setattr(WorkspaceRunService, "list_runs", fake_list_runs)

    response = workspace_client.get(f"/workspace/flows/{uuid4()}/runs?status=active&status=FAILED")

    assert response.status_code == 200
    assert response.json() == {"items": [], "nextCursor": None}
    assert captured_status["value"] == "active,FAILED"


def test_list_workspace_runs_returns_422_for_invalid_status(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_list_runs(**kwargs):
        WorkspaceRunService._parse_status_filter(kwargs["status"])
        return WorkspaceRunListResponse(items=[], next_cursor=None)

    monkeypatch.setattr(WorkspaceRunService, "list_runs", fake_list_runs)

    response = workspace_client.get(f"/workspace/flows/{uuid4()}/runs?status=not-a-status")

    assert response.status_code == 422


@pytest.mark.parametrize(
    "protected_field",
    [
        "status",
        "flow_id",
        "created_by",
        "tenant_id",
        "source_flow_id",
        "virtual_flow_id",
        "flowId",
        "createdBy",
        "tenantId",
        "sourceFlowId",
        "virtualFlowId",
    ],
)
def test_update_workspace_run_rejects_protected_fields(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch, protected_field: str
) -> None:
    async def fail_update_run(*_args, **_kwargs):
        pytest.fail("WorkspaceRunService.update_run should not be called for invalid payloads")

    monkeypatch.setattr(WorkspaceRunService, "update_run", fail_update_run)

    response = workspace_client.patch(f"/workspace/runs/{uuid4()}", json={protected_field: "protected"})

    assert response.status_code == 422


def test_update_workspace_run_rejects_client_supplied_virtual_flow_id_in_metadata(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail_update_run(*_args, **_kwargs):
        pytest.fail("WorkspaceRunService.update_run should not be called for invalid payloads")

    monkeypatch.setattr(WorkspaceRunService, "update_run", fail_update_run)

    response = workspace_client.patch(f"/workspace/runs/{uuid4()}", json={"metadata": {"virtualFlowId": str(uuid4())}})

    assert response.status_code == 422


async def test_update_shared_workspace_run_allows_current_user_virtual_namespace(
    workspace_db: AsyncSession,
) -> None:
    current_user = _workspace_user()
    source_owner = _workspace_user("shared-source-owner")
    public_flow = _workspace_flow(source_owner, access_type=AccessTypeEnum.PUBLIC)
    await _persist_workspace_records(workspace_db, current_user, source_owner, public_flow)
    virtual_flow_id = compute_virtual_flow_id(current_user.id, public_flow.id)
    run = _workspace_run(
        flow_id=virtual_flow_id,
        created_by=current_user.id,
        title="Shared title before patch",
        status=WorkspaceRunStatus.RUNNING,
        session_id="shared-patch-session",
        updated_at=datetime(2026, 1, 6, tzinfo=timezone.utc),
        metadata_json={"source_flow_id": str(public_flow.id), "scope_locked": False, "pinned": False},
    )
    await _persist_workspace_records(workspace_db, run)

    response = TestClient(_workspace_test_app(current_user=current_user, session=workspace_db)).patch(
        f"/workspace/runs/{run.id}",
        json={"title": "Shared title after patch", "scopeLocked": True, "pinned": True},
    )

    assert response.status_code == 200
    assert response.json()["title"] == "Shared title after patch"
    await workspace_db.refresh(run)
    assert run.title == "Shared title after patch"
    assert run.flow_id == virtual_flow_id
    assert run.created_by == current_user.id
    assert run.metadata_json == {"source_flow_id": str(public_flow.id), "scope_locked": True, "pinned": True}


async def test_update_shared_workspace_run_by_another_user_returns_non_leaking_404(
    workspace_db: AsyncSession,
) -> None:
    current_user = _workspace_user()
    other_user = _workspace_user("other-shared-user")
    source_owner = _workspace_user("shared-source-owner")
    public_flow = _workspace_flow(source_owner, access_type=AccessTypeEnum.PUBLIC)
    await _persist_workspace_records(workspace_db, current_user, other_user, source_owner, public_flow)
    run = _workspace_run(
        flow_id=compute_virtual_flow_id(current_user.id, public_flow.id),
        created_by=current_user.id,
        title="Private shared title",
        status=WorkspaceRunStatus.RUNNING,
        session_id="other-user-shared-patch-session",
        updated_at=datetime(2026, 1, 6, tzinfo=timezone.utc),
        metadata_json={"source_flow_id": str(public_flow.id), "scope_locked": False, "pinned": False},
    )
    await _persist_workspace_records(workspace_db, run)

    response = TestClient(_workspace_test_app(current_user=other_user, session=workspace_db)).patch(
        f"/workspace/runs/{run.id}",
        json={"title": "Leaked shared title", "scopeLocked": True, "pinned": True},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Run not found"
    await workspace_db.refresh(run)
    assert run.title == "Private shared title"
    assert run.metadata_json == {"source_flow_id": str(public_flow.id), "scope_locked": False, "pinned": False}


@pytest.mark.parametrize("metadata_json", [{}, {"source_flow_id": "not-a-uuid"}, {"sourceFlowId": ""}])
async def test_update_shared_workspace_run_with_malformed_or_missing_source_flow_returns_non_leaking_404(
    workspace_db: AsyncSession, metadata_json: dict[str, str]
) -> None:
    current_user = _workspace_user()
    source_owner = _workspace_user("shared-source-owner")
    public_flow = _workspace_flow(source_owner, access_type=AccessTypeEnum.PUBLIC)
    await _persist_workspace_records(workspace_db, current_user, source_owner, public_flow)
    run = _workspace_run(
        flow_id=compute_virtual_flow_id(current_user.id, public_flow.id),
        created_by=current_user.id,
        title="Malformed shared metadata title",
        status=WorkspaceRunStatus.RUNNING,
        session_id=f"malformed-shared-patch-session-{len(metadata_json)}",
        updated_at=datetime(2026, 1, 6, tzinfo=timezone.utc),
        metadata_json=metadata_json,
    )
    await _persist_workspace_records(workspace_db, run)

    response = TestClient(_workspace_test_app(current_user=current_user, session=workspace_db)).patch(
        f"/workspace/runs/{run.id}",
        json={"title": "Should not persist"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Run not found"
    await workspace_db.refresh(run)
    assert run.title == "Malformed shared metadata title"
    assert run.metadata_json == metadata_json


async def test_update_shared_workspace_run_returns_non_leaking_404_when_source_flow_is_no_longer_public(
    workspace_db: AsyncSession,
) -> None:
    current_user = _workspace_user()
    source_owner = _workspace_user("shared-source-owner")
    source_flow = _workspace_flow(source_owner, access_type=AccessTypeEnum.PUBLIC)
    await _persist_workspace_records(workspace_db, current_user, source_owner, source_flow)
    source_flow.access_type = AccessTypeEnum.PRIVATE
    await _persist_workspace_records(workspace_db, source_flow)
    run = _workspace_run(
        flow_id=compute_virtual_flow_id(current_user.id, source_flow.id),
        created_by=current_user.id,
        title="No longer public shared title",
        status=WorkspaceRunStatus.RUNNING,
        session_id="private-source-shared-patch-session",
        updated_at=datetime(2026, 1, 6, tzinfo=timezone.utc),
        metadata_json={"source_flow_id": str(source_flow.id), "scope_locked": False, "pinned": False},
    )
    await _persist_workspace_records(workspace_db, run)

    response = TestClient(_workspace_test_app(current_user=current_user, session=workspace_db)).patch(
        f"/workspace/runs/{run.id}",
        json={"title": "Should not persist"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Run not found"
    await workspace_db.refresh(run)
    assert run.title == "No longer public shared title"
    assert run.metadata_json == {"source_flow_id": str(source_flow.id), "scope_locked": False, "pinned": False}


@pytest.mark.parametrize(
    "protected_field", ["virtual_flow_id", "virtualFlowId", "flow_id", "flowId", "created_by", "createdBy"]
)
async def test_update_workspace_run_rejects_protected_fields_and_leaves_persisted_run_unchanged(
    workspace_db: AsyncSession, protected_field: str
) -> None:
    current_user = _workspace_user()
    owned_flow = _workspace_flow(current_user)
    await _persist_workspace_records(workspace_db, current_user, owned_flow)
    run = _workspace_run(
        flow_id=owned_flow.id,
        created_by=current_user.id,
        title="Protected fields title",
        status=WorkspaceRunStatus.RUNNING,
        session_id=f"protected-field-{protected_field}",
        updated_at=datetime(2026, 1, 6, tzinfo=timezone.utc),
        metadata_json={"scope_locked": False, "pinned": False},
    )
    await _persist_workspace_records(workspace_db, run)
    original_flow_id = run.flow_id
    original_created_by = run.created_by
    original_metadata = dict(run.metadata_json or {})

    response = TestClient(_workspace_test_app(current_user=current_user, session=workspace_db)).patch(
        f"/workspace/runs/{run.id}",
        json={"title": "Should not persist", protected_field: str(uuid4())},
    )

    assert response.status_code == 422
    await workspace_db.refresh(run)
    assert run.title == "Protected fields title"
    assert run.flow_id == original_flow_id
    assert run.created_by == original_created_by
    assert run.metadata_json == original_metadata


def test_rename_workspace_session_routes_to_service(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    flow_id = uuid4()
    captured: dict[str, object] = {}

    async def fake_rename_session(session, current_user, route_flow_id, session_id, payload):
        captured["session"] = session
        captured["current_user"] = current_user
        captured["flow_id"] = route_flow_id
        captured["session_id"] = session_id
        captured["payload"] = payload
        return WorkspaceSessionListItem(id=session_id, title=payload.title, has_messages=True)

    monkeypatch.setattr(WorkspaceRunService, "rename_session", fake_rename_session)

    response = workspace_client.patch(
        f"/workspace/flows/{flow_id}/sessions/run-backed-session", json={"title": "Renamed from route"}
    )

    assert response.status_code == 200
    assert response.json()["id"] == "run-backed-session"
    assert response.json()["title"] == "Renamed from route"
    assert captured["flow_id"] == flow_id
    assert captured["session_id"] == "run-backed-session"
    assert captured["payload"].title == "Renamed from route"


def test_delete_workspace_session_routes_to_service(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    flow_id = uuid4()
    captured: dict[str, object] = {}

    async def fake_delete_session(session, current_user, route_flow_id, session_id):
        captured["session"] = session
        captured["current_user"] = current_user
        captured["flow_id"] = route_flow_id
        captured["session_id"] = session_id

    monkeypatch.setattr(WorkspaceRunService, "delete_session", fake_delete_session)

    response = workspace_client.delete(f"/workspace/flows/{flow_id}/sessions/message-only-session")

    assert response.status_code == 204
    assert response.content == b""
    assert captured["flow_id"] == flow_id
    assert captured["session_id"] == "message-only-session"


def test_rename_workspace_session_rejects_blank_title(workspace_client: TestClient) -> None:
    response = workspace_client.patch(f"/workspace/flows/{uuid4()}/sessions/session-1", json={"title": ""})

    assert response.status_code == 422


def test_rename_workspace_session_rejects_whitespace_title(workspace_client: TestClient) -> None:
    response = workspace_client.patch(f"/workspace/flows/{uuid4()}/sessions/session-1", json={"title": "   "})

    assert response.status_code == 422


def test_workspace_run_read_handlers_route_to_service(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    flow_id = uuid4()
    run_id = uuid4()
    called: list[tuple[str, tuple[object, ...], dict[str, object]]] = []

    async def fake_list_run_events(**kwargs):
        called.append(("list_run_events", (), kwargs))
        return {"items": [], "nextCursor": None}

    async def fake_get_run_trace(*args):
        called.append(("get_run_trace", args, {}))
        return {"traceId": None, "lanes": [], "segments": [], "rawEvents": [], "retryGroups": []}

    async def fake_get_run_trace_summary(*args):
        called.append(("get_run_trace_summary", args, {}))
        return {"timeline": [], "handoff": {}, "replayAvailable": False}

    async def fake_get_run_guardrails(*args):
        called.append(("get_run_guardrails", args, {}))
        return {"summary": {}, "checks": [], "events": []}

    async def fake_get_run_evidence(*args):
        called.append(("get_run_evidence", args, {}))
        return {"summary": {}, "sources": []}

    async def fake_list_evidence_scopes(*args):
        called.append(("list_evidence_scopes", args, {}))
        return {"items": []}

    monkeypatch.setattr(WorkspaceRunService, "list_run_events", fake_list_run_events)
    monkeypatch.setattr(WorkspaceRunService, "get_run_trace", fake_get_run_trace)
    monkeypatch.setattr(WorkspaceRunService, "get_run_trace_summary", fake_get_run_trace_summary)
    monkeypatch.setattr(WorkspaceRunService, "get_run_guardrails", fake_get_run_guardrails)
    monkeypatch.setattr(WorkspaceRunService, "get_run_evidence", fake_get_run_evidence)
    monkeypatch.setattr(WorkspaceRunService, "list_evidence_scopes", fake_list_evidence_scopes)

    responses = [
        workspace_client.get(
            f"/workspace/runs/{run_id}/events?level=warn,error&event_type=trace.event.created&limit=10&cursor=abc"
        ),
        workspace_client.get(f"/workspace/runs/{run_id}/trace"),
        workspace_client.get(f"/workspace/runs/{run_id}/trace/summary"),
        workspace_client.get(f"/workspace/runs/{run_id}/guardrails"),
        workspace_client.get(f"/workspace/runs/{run_id}/evidence"),
        workspace_client.get(f"/workspace/evidence-scopes?flow_id={flow_id}&tenant_id=tenant-1"),
    ]

    assert [response.status_code for response in responses] == [200, 200, 200, 200, 200, 200]
    assert [entry[0] for entry in called] == [
        "list_run_events",
        "get_run_trace",
        "get_run_trace_summary",
        "get_run_guardrails",
        "get_run_evidence",
        "list_evidence_scopes",
    ]
    events_kwargs = called[0][2]
    assert events_kwargs["run_id"] == run_id
    assert events_kwargs["level"] == "warn,error"
    assert events_kwargs["event_type"] == "trace.event.created"
    assert events_kwargs["limit"] == 10
    assert events_kwargs["cursor"] == "abc"
    assert called[-1][1][2] == flow_id
    assert called[-1][1][3] == "tenant-1"


def test_list_workspace_evidence_scopes_response_includes_persisted_uuid_id(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    persisted_scope_id = uuid4()

    async def fake_list_evidence_scopes(*_args):
        return WorkspaceEvidenceScopeListResponse(
            items=[
                WorkspaceEvidenceScopeRead(
                    id=persisted_scope_id,
                    scope="finance_curated",
                    tenant_id="tenant-1",
                    run_count=2,
                ),
                WorkspaceEvidenceScopeRead(
                    scope="run-only-scope",
                    tenant_id="tenant-1",
                    run_count=1,
                    disabled=True,
                    disabled_reason="This evidence scope cannot be selected because it has no persisted UUID id.",
                ),
            ]
        )

    monkeypatch.setattr(WorkspaceRunService, "list_evidence_scopes", fake_list_evidence_scopes)

    response = workspace_client.get(f"/workspace/evidence-scopes?flow_id={uuid4()}&tenant_id=tenant-1")

    assert response.status_code == 200
    payload = response.json()
    selectable_items = [item for item in payload["items"] if item["disabled"] is False]
    selectable_scope_ids = [UUID(item["id"]) for item in selectable_items]
    assert selectable_scope_ids
    assert any(item["scope"] == "finance_curated" and item["disabled"] is False for item in selectable_items)
    assert payload == {
        "items": [
            {
                "id": str(persisted_scope_id),
                "scope": "finance_curated",
                "tenantId": "tenant-1",
                "runCount": 2,
                "disabled": False,
                "disabledReason": None,
            },
            {
                "id": None,
                "scope": "run-only-scope",
                "tenantId": "tenant-1",
                "runCount": 1,
                "disabled": True,
                "disabledReason": "This evidence scope cannot be selected because it has no persisted UUID id.",
            },
        ]
    }


@pytest.mark.asyncio
async def test_list_workspace_evidence_scopes_api_returns_persisted_uuid_selectable_and_run_scope_disabled(
    workspace_db: AsyncSession,
) -> None:
    current_user = _workspace_user()
    object.__setattr__(current_user, "tenant_id", "tenant-1")
    owned_flow = _workspace_flow(current_user)
    await _persist_workspace_records(workspace_db, current_user, owned_flow)

    persisted_scope = WorkspaceEvidenceScope(
        flow_id=owned_flow.id,
        user_id=current_user.id,
        tenant_id="tenant-1",
        scope="finance_curated",
    )
    run_only_scope = _workspace_run(
        flow_id=owned_flow.id,
        created_by=current_user.id,
        title="Run-derived evidence scope",
        status="RUNNING",
        session_id="run-derived-scope-session",
        updated_at=datetime(2026, 1, 3, 12, 0, tzinfo=timezone.utc),
    )
    run_only_scope.scope = "run-only-scope"
    run_only_scope.tenant_id = "tenant-1"
    await _persist_workspace_records(workspace_db, persisted_scope, run_only_scope)

    response = TestClient(_workspace_api_test_app(current_user=current_user, session=workspace_db)).get(
        f"/api/v1/workspace/evidence-scopes?flow_id={owned_flow.id}&tenant_id=tenant-1"
    )

    assert response.status_code == 200
    payload = response.json()
    selectable_items = [item for item in payload["items"] if item["disabled"] is False]
    selectable_scope_ids = [UUID(item["id"]) for item in selectable_items]
    assert selectable_scope_ids
    assert any(item["scope"] == "finance_curated" and item["disabled"] is False for item in selectable_items)
    assert payload == {
        "items": [
            {
                "id": str(persisted_scope.id),
                "scope": "finance_curated",
                "tenantId": "tenant-1",
                "runCount": 0,
                "disabled": False,
                "disabledReason": None,
            },
            {
                "id": None,
                "scope": "run-only-scope",
                "tenantId": "tenant-1",
                "runCount": 1,
                "disabled": True,
                "disabledReason": "This evidence scope cannot be selected because it has no persisted UUID id.",
            },
        ]
    }


def test_list_workspace_run_events_rejects_invalid_limit(workspace_client: TestClient) -> None:
    response = workspace_client.get(f"/workspace/runs/{uuid4()}/events?limit=0")

    assert response.status_code == 422


def test_stream_workspace_run_events_routes_to_service(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id = uuid4()
    called: dict[str, object] = {}

    async def fake_stream_run_events_response(session, current_user, route_run_id):
        called["session"] = session
        called["current_user"] = current_user
        called["run_id"] = route_run_id
        return Response("", media_type="text/event-stream")

    monkeypatch.setattr(WorkspaceRunService, "stream_run_events_response", fake_stream_run_events_response)

    response = workspace_client.get(f"/workspace/runs/{run_id}/events/stream")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert called["run_id"] == run_id


def test_stream_workspace_run_message_routes_to_service(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id = uuid4()
    called: dict[str, object] = {}

    async def fake_stream_run_message_response(session, current_user, route_run_id, payload):
        called["session"] = session
        called["current_user"] = current_user
        called["run_id"] = route_run_id
        called["payload_text"] = payload.text
        return Response("", media_type="text/event-stream")

    monkeypatch.setattr(WorkspaceRunService, "stream_run_message_response", fake_stream_run_message_response)

    response = workspace_client.post(f"/workspace/runs/{run_id}/messages/stream", json={"text": "hello"})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert called["run_id"] == run_id
    assert called["payload_text"] == "hello"


def test_workspace_approval_handlers_route_to_service(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id = uuid4()
    approval_id = uuid4()
    now = datetime.now(timezone.utc)
    called: list[tuple[str, object]] = []

    async def fake_list_run_approvals(_session, _current_user, route_run_id):
        called.append(("list", route_run_id))
        return WorkspaceApprovalRequestListResponse(items=[])

    async def fake_resolve_approval(_session, current_user, route_approval_id, payload):
        called.append(("resolve", (route_approval_id, payload.action, payload.comment)))
        return WorkspaceApprovalRequestRead(
            id=route_approval_id,
            run_id=run_id,
            title="Approval",
            status="APPROVED",
            created_at=now,
            resolved_at=now,
            resolved_by=current_user.id,
            resolution_comment=payload.comment,
        )

    monkeypatch.setattr(WorkspaceRunService, "list_run_approvals", fake_list_run_approvals)
    monkeypatch.setattr(WorkspaceRunService, "resolve_approval", fake_resolve_approval)

    list_response = workspace_client.get(f"/workspace/runs/{run_id}/approvals")
    resolve_response = workspace_client.post(
        f"/workspace/approvals/{approval_id}/resolve", json={"action": "approve", "comment": "Looks good"}
    )

    assert list_response.status_code == 200
    assert list_response.json() == {"items": []}
    assert resolve_response.status_code == 200
    assert resolve_response.json()["resolvedBy"] is not None
    assert called == [("list", run_id), ("resolve", (approval_id, "approve", "Looks good"))]


def test_resolve_workspace_approval_rejects_invalid_action(workspace_client: TestClient) -> None:
    response = workspace_client.post(f"/workspace/approvals/{uuid4()}/resolve", json={"action": "skip"})

    assert response.status_code == 422


def test_branch_workspace_run_routes_camel_case_payload_to_service(
    workspace_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_run_id = uuid4()
    child_run_id = uuid4()
    flow_id = uuid4()
    boundary_id = uuid4()
    now = datetime.now(timezone.utc)
    captured: dict[str, object] = {}

    async def fake_branch_run(session, current_user, route_run_id, payload):
        captured["session"] = session
        captured["current_user"] = current_user
        captured["run_id"] = route_run_id
        captured["payload"] = payload
        return {
            "id": child_run_id,
            "flowId": flow_id,
            "sessionId": f"workspace-run-{child_run_id}",
            "title": payload.title,
            "status": "PENDING",
            "parentRunId": route_run_id,
            "createdAt": now,
            "updatedAt": now,
        }

    monkeypatch.setattr(WorkspaceRunService, "branch_run", fake_branch_run)

    response = workspace_client.post(
        f"/workspace/runs/{source_run_id}/branch",
        json={
            "title": "Child run",
            "fromMessageId": str(boundary_id),
            "copyEvidenceScope": True,
            "copyMemoryScope": True,
            "copyToolChoices": True,
            "initialMessage": "Continue here",
        },
    )

    assert response.status_code == 200
    assert response.json()["parentRunId"] == str(source_run_id)
    assert captured["run_id"] == source_run_id
    payload = captured["payload"]
    assert payload.from_message_id == boundary_id
    assert payload.copy_evidence_scope is True
    assert payload.copy_memory_scope is True
    assert payload.copy_tool_choices is True
    assert payload.initial_message == "Continue here"


def test_branch_workspace_run_rejects_unknown_client_context_fields(workspace_client: TestClient) -> None:
    response = workspace_client.post(
        f"/workspace/runs/{uuid4()}/branch",
        json={"tenantId": "client-tenant", "environment": "client-env", "scope": "client-scope"},
    )

    assert response.status_code == 422


def _parse_sse_envelope(chunk: dict[str, str]) -> dict:
    data = chunk["data"]
    return json.loads(data)


async def _collect_stream_envelopes(stream) -> list[dict]:
    return [_parse_sse_envelope(chunk) async for chunk in stream]


def _patch_workspace_stream_queue_service(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeQueueEventManager:
        def on_end(self, data):
            self.ended_with = data

    class FakeQueueService:
        def get_queue_data(self, _job_id):
            return asyncio.Queue(), FakeQueueEventManager(), None, None

    monkeypatch.setattr(workspace_service_module, "get_queue_service", lambda: FakeQueueService())


async def test_stream_workspace_run_message_api_rejects_foreign_run(workspace_db: AsyncSession) -> None:
    current_user = _workspace_user()
    foreign_user = _workspace_user("foreign-stream-user")
    foreign_flow = _workspace_flow(foreign_user)
    await _persist_workspace_records(workspace_db, current_user, foreign_user, foreign_flow)
    run = _workspace_run(
        flow_id=foreign_flow.id,
        created_by=foreign_user.id,
        title="Foreign stream run",
        status=WorkspaceRunStatus.RUNNING,
        session_id="foreign-stream-session",
        updated_at=datetime(2026, 1, 3, tzinfo=timezone.utc),
    )
    await _persist_workspace_records(workspace_db, run)

    response = TestClient(_workspace_api_test_app(current_user=current_user, session=workspace_db)).post(
        f"/api/v1/workspace/runs/{run.id}/messages/stream", json={"text": "hello"}
    )

    assert response.status_code == 404


async def test_stream_workspace_run_message_persists_message_updates_status_and_completes(
    workspace_db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    current_user = _workspace_user()
    flow = _workspace_flow(current_user)
    await _persist_workspace_records(workspace_db, current_user, flow)
    run = _workspace_run(
        flow_id=flow.id,
        created_by=current_user.id,
        title="Streamed run",
        status=WorkspaceRunStatus.PENDING,
        session_id="stream-session",
        updated_at=datetime(2026, 1, 3, tzinfo=timezone.utc),
    )
    await _persist_workspace_records(workspace_db, run)
    started_builds: list[dict] = []
    _patch_workspace_stream_queue_service(monkeypatch)

    async def fake_start_workspace_flow_build(**kwargs):
        started_builds.append(kwargs)
        return "workspace-job-1"

    async def fake_workspace_envelopes_from_build_queue(**_kwargs):
        yield {
            "event": "message.delta",
            "run_id": str(run.id),
            "timestamp": "2026-01-03T12:04:00Z",
            "payload": {"delta": "ok"},
        }

    monkeypatch.setattr(workspace_service_module, "_start_workspace_flow_build", fake_start_workspace_flow_build)
    monkeypatch.setattr(
        WorkspaceRunService, "_workspace_envelopes_from_build_queue", fake_workspace_envelopes_from_build_queue
    )

    envelopes = await _collect_stream_envelopes(
        WorkspaceRunService.stream_run_message(
            session=workspace_db,
            current_user=current_user,
            run=run,
            payload=WorkspaceRunMessageCreate(text="Persist me"),
        )
    )

    persisted_messages = (
        await workspace_db.exec(select(MessageTable).where(MessageTable.session_id == "stream-session"))
    ).all()
    persisted_events = (
        await workspace_db.exec(
            select(WorkspaceRunEvent).where(WorkspaceRunEvent.run_id == run.id).order_by(WorkspaceRunEvent.sequence)
        )
    ).all()
    await workspace_db.refresh(run)

    assert [envelope["event"] for envelope in envelopes] == [
        "run.status.updated",
        "message.created",
        "message.delta",
        "run.status.updated",
    ]
    assert run.status == WorkspaceRunStatus.COMPLETED
    assert run.started_at is not None
    assert run.completed_at is not None
    assert len(persisted_messages) == 1
    assert persisted_messages[0].text == "Persist me"
    assert persisted_messages[0].flow_id == flow.id
    assert persisted_events[0].event_type == "run.status.updated"
    assert persisted_events[1].event_type == "message.created"
    assert persisted_events[2].event_type == "run.status.updated"
    assert started_builds[0]["flow_id"] == flow.id
    assert started_builds[0]["source_flow_id"] is None


async def test_stream_workspace_run_message_agent_steps_payload_stays_trace_only(
    workspace_db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    current_user = _workspace_user()
    flow = _workspace_flow(current_user)
    await _persist_workspace_records(workspace_db, current_user, flow)
    run = _workspace_run(
        flow_id=flow.id,
        created_by=current_user.id,
        title="Agent steps API stream",
        status=WorkspaceRunStatus.PENDING,
        session_id="agent-steps-api-session",
        updated_at=datetime(2026, 1, 3, tzinfo=timezone.utc),
    )
    await _persist_workspace_records(workspace_db, run)
    agent_steps_payload = {
        "event": "add_message",
        "data": {
            "id": str(uuid4()),
            "message": {"type": "agent_steps", "steps": [{"tool": "search", "status": "started"}]},
            "content": [{"type": "tool_call", "name": "search"}],
            "properties": {"source": "agent_steps"},
            "rawToolOutput": {"password": "pw-test", "result": "private"},
        },
    }

    class FakeQueueEventManager:
        def on_end(self, data):
            self.ended_with = data

    class FakeQueueService:
        def __init__(self):
            self.queue = asyncio.Queue()
            self.queue.put_nowait(("event-1", json.dumps(agent_steps_payload).encode("utf-8"), 0.0))
            # "end" is the graph-level terminal event. This fixture previously sent "build_end",
            # which is component-as-tool scoped and no longer terminates the workspace stream.
            self.queue.put_nowait(("event-2", json.dumps({"event": "end", "data": {}}).encode("utf-8"), 0.0))
            self.queue_manager = FakeQueueEventManager()

        def get_queue_data(self, _job_id):
            return self.queue, self.queue_manager, None, None

    fake_queue_service = FakeQueueService()

    async def fake_start_workspace_flow_build(**_kwargs):
        return "workspace-agent-steps-job"

    monkeypatch.setattr(workspace_service_module, "get_queue_service", lambda: fake_queue_service)
    monkeypatch.setattr(workspace_service_module, "_start_workspace_flow_build", fake_start_workspace_flow_build)

    envelopes = await _collect_stream_envelopes(
        WorkspaceRunService.stream_run_message(
            session=workspace_db,
            current_user=current_user,
            run=run,
            payload=WorkspaceRunMessageCreate(text="Run the agent"),
        )
    )
    persisted_events = (
        await workspace_db.exec(
            select(WorkspaceRunEvent).where(WorkspaceRunEvent.run_id == run.id).order_by(WorkspaceRunEvent.sequence)
        )
    ).all()
    persisted_messages = (
        await workspace_db.exec(select(MessageTable).where(MessageTable.session_id == "agent-steps-api-session"))
    ).all()

    assert [envelope["event"] for envelope in envelopes] == [
        "run.status.updated",
        "message.created",
        "trace.event.created",
        "run.status.updated",
    ]
    assert [message.text for message in persisted_messages] == ["Run the agent"]
    assert [event.event_type for event in persisted_events] == [
        "run.status.updated",
        "message.created",
        "trace.event.created",
        "run.status.updated",
    ]
    trace_payload = next(
        envelope["payload"]["payload"] for envelope in envelopes if envelope["event"] == "trace.event.created"
    )
    assert trace_payload["raw_event"]["message"] == agent_steps_payload["data"]["message"]
    assert trace_payload["raw_event"]["rawToolOutput"] == "[REDACTED]"


async def test_stream_workspace_run_message_uses_public_virtual_flow_identity(
    workspace_db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    current_user = _workspace_user()
    source_owner = _workspace_user("public-source-owner")
    public_flow = _workspace_flow(source_owner, access_type=AccessTypeEnum.PUBLIC)
    await _persist_workspace_records(workspace_db, current_user, source_owner, public_flow)
    virtual_flow_id = compute_virtual_flow_id(current_user.id, public_flow.id)
    run = _workspace_run(
        flow_id=virtual_flow_id,
        created_by=current_user.id,
        title="Virtual shared run",
        status=WorkspaceRunStatus.PENDING,
        session_id="virtual-stream-session",
        updated_at=datetime(2026, 1, 3, tzinfo=timezone.utc),
        metadata_json={"source_flow_id": str(public_flow.id)},
    )
    await _persist_workspace_records(workspace_db, run)
    started_builds: list[dict] = []
    _patch_workspace_stream_queue_service(monkeypatch)

    async def fake_start_workspace_flow_build(**kwargs):
        started_builds.append(kwargs)
        return "workspace-job-virtual"

    async def fake_workspace_envelopes_from_build_queue(**_kwargs):
        return
        yield

    monkeypatch.setattr(workspace_service_module, "_start_workspace_flow_build", fake_start_workspace_flow_build)
    monkeypatch.setattr(
        WorkspaceRunService, "_workspace_envelopes_from_build_queue", fake_workspace_envelopes_from_build_queue
    )

    await _collect_stream_envelopes(
        WorkspaceRunService.stream_run_message(
            session=workspace_db,
            current_user=current_user,
            run=run,
            payload=WorkspaceRunMessageCreate(text="Shared prompt"),
        )
    )

    persisted_message = (
        await workspace_db.exec(select(MessageTable).where(MessageTable.session_id == "virtual-stream-session"))
    ).one()
    assert persisted_message.flow_id == virtual_flow_id
    assert started_builds[0]["flow_id"] == virtual_flow_id
    assert started_builds[0]["source_flow_id"] == public_flow.id


async def test_stream_workspace_run_message_error_marks_run_failed(
    workspace_db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    current_user = _workspace_user()
    flow = _workspace_flow(current_user)
    await _persist_workspace_records(workspace_db, current_user, flow)
    run = _workspace_run(
        flow_id=flow.id,
        created_by=current_user.id,
        title="Error stream run",
        status=WorkspaceRunStatus.PENDING,
        session_id="error-stream-session",
        updated_at=datetime(2026, 1, 3, tzinfo=timezone.utc),
    )
    await _persist_workspace_records(workspace_db, run)
    _patch_workspace_stream_queue_service(monkeypatch)

    async def fake_start_workspace_flow_build(**_kwargs):
        return "workspace-job-error"

    async def fake_workspace_envelopes_from_build_queue(**_kwargs):
        message = "build exploded"
        raise RuntimeError(message)
        yield

    monkeypatch.setattr(workspace_service_module, "_start_workspace_flow_build", fake_start_workspace_flow_build)
    monkeypatch.setattr(
        WorkspaceRunService, "_workspace_envelopes_from_build_queue", fake_workspace_envelopes_from_build_queue
    )

    envelopes = await _collect_stream_envelopes(
        WorkspaceRunService.stream_run_message(
            session=workspace_db,
            current_user=current_user,
            run=run,
            payload=WorkspaceRunMessageCreate(text="Trigger error"),
        )
    )
    await workspace_db.refresh(run)

    assert run.status == WorkspaceRunStatus.FAILED
    assert envelopes[-2]["event"] == "workspace.error"
    assert envelopes[-2]["payload"]["error"] == "build exploded"
    assert envelopes[-1]["event"] == "run.status.updated"
    assert envelopes[-1]["payload"]["payload"]["status"] == "FAILED"


async def test_stream_workspace_run_message_abort_marks_run_failed_and_reraises_cancelled(
    workspace_db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    current_user = _workspace_user()
    flow = _workspace_flow(current_user)
    await _persist_workspace_records(workspace_db, current_user, flow)
    run = _workspace_run(
        flow_id=flow.id,
        created_by=current_user.id,
        title="Abort stream run",
        status=WorkspaceRunStatus.RUNNING,
        session_id="abort-stream-session",
        updated_at=datetime(2026, 1, 3, tzinfo=timezone.utc),
    )
    await _persist_workspace_records(workspace_db, run)
    _patch_workspace_stream_queue_service(monkeypatch)

    async def fake_start_workspace_flow_build(**_kwargs):
        return "workspace-job-abort"

    async def fake_workspace_envelopes_from_build_queue(**_kwargs):
        raise asyncio.CancelledError
        yield

    monkeypatch.setattr(workspace_service_module, "_start_workspace_flow_build", fake_start_workspace_flow_build)
    monkeypatch.setattr(
        WorkspaceRunService, "_workspace_envelopes_from_build_queue", fake_workspace_envelopes_from_build_queue
    )

    with pytest.raises(asyncio.CancelledError):
        await _collect_stream_envelopes(
            WorkspaceRunService.stream_run_message(
                session=workspace_db,
                current_user=current_user,
                run=run,
                payload=WorkspaceRunMessageCreate(text="Abort me"),
            )
        )
    await workspace_db.refresh(run)
    failed_event = (
        await workspace_db.exec(
            select(WorkspaceRunEvent)
            .where(WorkspaceRunEvent.run_id == run.id)
            .where(WorkspaceRunEvent.event_type == "run.status.updated")
            .order_by(col(WorkspaceRunEvent.sequence).desc())
        )
    ).first()

    assert run.status == WorkspaceRunStatus.FAILED
    assert failed_event is not None
    assert failed_event.summary == "Workspace run message stream aborted"


async def test_get_workspace_run_messages_hides_duplicate_legacy_prompt_row(workspace_db: AsyncSession) -> None:
    current_user = _workspace_user()
    flow = _workspace_flow(current_user)
    await _persist_workspace_records(workspace_db, current_user, flow)
    run = _workspace_run(
        flow_id=flow.id,
        created_by=current_user.id,
        title="GET dedup run",
        status=WorkspaceRunStatus.RUNNING,
        session_id="get-dedup-session",
        updated_at=datetime(2026, 1, 3, tzinfo=timezone.utc),
    )
    await _persist_workspace_records(workspace_db, run)
    base_time = datetime(2026, 1, 3, 12, 0, tzinfo=timezone.utc)
    legacy = MessageTable(
        flow_id=flow.id,
        session_id=run.session_id,
        sender="User",
        sender_name="User",
        text="Duplicate prompt",
        timestamp=base_time,
        files=[],
        content_blocks=[],
        category="message",
        session_metadata={"user_id": str(current_user.id)},
    )
    retained = MessageTable(
        flow_id=flow.id,
        session_id=run.session_id,
        sender="User",
        sender_name="User",
        text="Duplicate prompt",
        timestamp=base_time + timedelta(seconds=1),
        files=[],
        content_blocks=[],
        category="message",
        session_metadata={
            "workspace_run_id": str(run.id),
            "user_id": str(current_user.id),
            "agent_name": "agent-a",
        },
    )
    await _persist_workspace_records(workspace_db, legacy, retained)

    response = TestClient(_workspace_api_test_app(current_user=current_user, session=workspace_db)).get(
        f"/api/v1/workspace/runs/{run.id}/messages"
    )

    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["id"] for item in items] == [str(retained.id)]
    assert items[0]["sessionMetadata"]["workspace_run_id"] == str(run.id)


async def test_stream_workspace_run_message_api_suppresses_duplicate_prompt_message_created(
    workspace_db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    current_user = _workspace_user()
    flow = _workspace_flow(current_user)
    await _persist_workspace_records(workspace_db, current_user, flow)
    run = _workspace_run(
        flow_id=flow.id,
        created_by=current_user.id,
        title="Stream duplicate run",
        status=WorkspaceRunStatus.PENDING,
        session_id="api-stream-dedup-session",
        updated_at=datetime(2026, 1, 3, tzinfo=timezone.utc),
    )
    await _persist_workspace_records(workspace_db, run)

    class FakeQueueEventManager:
        def on_end(self, data):
            self.ended_with = data

    class FakeQueueService:
        def __init__(self):
            self.queue = asyncio.Queue()
            self.event_manager = FakeQueueEventManager()

        def get_queue_data(self, _job_id):
            return self.queue, self.event_manager, None, None

    fake_queue_service = FakeQueueService()
    await fake_queue_service.queue.put(
        (
            "event-1",
            json.dumps({"event": "add_message", "data": {"text": "Hello once", "sender": "User"}}).encode("utf-8"),
            0,
        )
    )
    await fake_queue_service.queue.put(("event-2", None, 0))

    async def fake_start_workspace_flow_build(**_kwargs):
        return "api-stream-dedup-job"

    monkeypatch.setattr(workspace_service_module, "get_queue_service", lambda: fake_queue_service)
    monkeypatch.setattr(workspace_service_module, "_start_workspace_flow_build", fake_start_workspace_flow_build)

    response = TestClient(_workspace_api_test_app(current_user=current_user, session=workspace_db)).post(
        f"/api/v1/workspace/runs/{run.id}/messages/stream", json={"text": "Hello once"}
    )

    assert response.status_code == 200
    assert response.text.count('"event":"message.created"') == 1
    messages = (
        await workspace_db.exec(
            select(MessageTable)
            .where(MessageTable.flow_id == flow.id)
            .where(MessageTable.session_id == run.session_id)
            .where(MessageTable.sender == "User")
        )
    ).all()
    assert [message.text for message in messages] == ["Hello once"]
