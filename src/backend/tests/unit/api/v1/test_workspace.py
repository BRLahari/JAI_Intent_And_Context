import asyncio
import contextlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, HTTPException, status
from fastapi.testclient import TestClient
from langflow.api.router import router
from langflow.api.utils.flow_utils import compute_virtual_flow_id
from langflow.api.v1 import workspace_router
from langflow.schema.message import MessageResponse
from langflow.services.auth.utils import get_current_active_user
from langflow.services.database.models.flow.model import AccessTypeEnum, Flow
from langflow.services.database.models.jobs.model import Job, JobStatus
from langflow.services.database.models.message.model import MessageTable
from langflow.services.database.models.user.model import User
from langflow.services.database.models.workspace import (
    WorkspaceApprovalRequest,
    WorkspaceEvidenceSource,
    WorkspaceGuardrailCheck,
    WorkspaceGuardrailEvent,
    WorkspaceMemoryEntry,
    WorkspaceOpsMetric,
    WorkspaceRun,
    WorkspaceRunAttachment,
    WorkspaceRunEvent,
    WorkspaceRunStage,
    WorkspaceToolChoice,
)
from langflow.services.workspace.schemas import (
    WorkspaceRunCancelRequest,
    WorkspaceRunDetail,
    WorkspaceRunDisplayInfo,
    WorkspaceRunListItem,
    WorkspaceRunMessageCreate,
    WorkspaceRunStatus,
    WorkspaceRunUpdate,
    WorkspaceStageStatus,
)
from langflow.services.workspace.service import (
    WorkspaceBuildStreamState,
    WorkspaceRunService,
    _workspace_build_timeout_from_env,
    redact_workspace_event_payload,
)
from lfx.services.deps import injectable_session_scope
from pydantic import ValidationError
from sqlalchemy import func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

_WORKSPACE_POLICIES_EVIDENCE_FIXTURE = (
    Path(__file__).parents[3] / "fixtures" / "workspace_observability_smoke_policies_evidence.json"
)


def _load_workspace_policies_evidence_fixture() -> dict:
    return json.loads(_WORKSPACE_POLICIES_EVIDENCE_FIXTURE.read_text())


def _fixture_nodes(flow_fixture: dict) -> list[dict]:
    return flow_fixture["data"]["nodes"]


def _node_template(node: dict) -> dict:
    return node["data"]["node"].get("template", {})


async def _current_user_override():
    return object()


async def _permission_denied_override():
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")


def _workspace_test_app(*, current_user: User, session: AsyncSession) -> FastAPI:
    app = FastAPI()

    async def current_user_override():
        return current_user

    async def session_override():
        yield session

    app.dependency_overrides[get_current_active_user] = current_user_override
    app.dependency_overrides[injectable_session_scope] = session_override
    app.include_router(router)
    return app


@pytest.fixture
def current_user() -> User:
    return User(
        id=uuid4(),
        username="workspace-current-user",
        password="not-used",  # noqa: S106
        is_active=True,
    )


@pytest.fixture
def another_user() -> User:
    return User(
        id=uuid4(),
        username="workspace-another-user",
        password="not-used",  # noqa: S106
        is_active=True,
    )


async def _persist(session: AsyncSession, *records):
    for record in records:
        session.add(record)
    await session.commit()
    for record in records:
        await session.refresh(record)


def _flow_for_user(user: User, *, name: str) -> Flow:
    return Flow(
        name=name,
        description="Workspace test flow",
        data={"nodes": [], "edges": []},
        user_id=user.id,
    )


@pytest.fixture
async def owned_flow(async_session: AsyncSession, current_user: User) -> Flow:
    flow = _flow_for_user(current_user, name="workspace-owned-flow")
    await _persist(async_session, current_user, flow)
    return flow


@pytest.fixture
async def foreign_flow(async_session: AsyncSession, another_user: User) -> Flow:
    flow = _flow_for_user(another_user, name="workspace-foreign-flow")
    await _persist(async_session, another_user, flow)
    return flow


@pytest.fixture
async def public_foreign_flow(async_session: AsyncSession, another_user: User) -> Flow:
    flow = _flow_for_user(another_user, name="workspace-public-foreign-flow")
    flow.access_type = AccessTypeEnum.PUBLIC
    await _persist(async_session, another_user, flow)
    return flow


async def test_list_shared_workspace_sessions_computes_virtual_flow_id_server_side(
    async_session: AsyncSession,
    current_user: User,
    public_foreign_flow: Flow,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, UUID | object | str | None] = {}

    async def fake_list_shared_sessions(**kwargs):
        captured.update(kwargs)
        from langflow.services.workspace.schemas import WorkspaceSessionListResponse

        return WorkspaceSessionListResponse(items=[], next_cursor=None)

    monkeypatch.setattr(WorkspaceRunService, "list_shared_sessions", fake_list_shared_sessions)

    app = _workspace_test_app(current_user=current_user, session=async_session)
    response = TestClient(app).get(
        f"/api/v1/workspace/shared/flows/{public_foreign_flow.id}/sessions?status=active&status=FAILED",
        headers=_workspace_auth_headers(),
    )

    assert response.status_code == 200
    assert captured["source_flow_id"] == public_foreign_flow.id
    assert captured["virtual_flow_id"] == compute_virtual_flow_id(current_user.id, public_foreign_flow.id)
    assert captured["current_user"] == current_user
    assert captured["status"] == "active,FAILED"


async def test_shared_workspace_session_mutation_routes_pass_source_and_virtual_flow_ids(
    async_session: AsyncSession,
    current_user: User,
    public_foreign_flow: Flow,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, dict] = {}

    async def fake_rename_shared_session(**kwargs):
        captured["rename"] = kwargs
        from langflow.services.workspace.schemas import WorkspaceSessionListItem

        return WorkspaceSessionListItem(id=kwargs["session_id"], title=kwargs["payload"].title)

    async def fake_delete_shared_session(**kwargs):
        captured["delete"] = kwargs

    monkeypatch.setattr(WorkspaceRunService, "rename_shared_session", fake_rename_shared_session)
    monkeypatch.setattr(WorkspaceRunService, "delete_shared_session", fake_delete_shared_session)

    app = _workspace_test_app(current_user=current_user, session=async_session)
    client = TestClient(app)
    session_id = "shared-session"
    rename_response = client.patch(
        f"/api/v1/workspace/shared/flows/{public_foreign_flow.id}/sessions/{session_id}",
        headers=_workspace_auth_headers(),
        json={"title": "Renamed shared session"},
    )
    delete_response = client.delete(
        f"/api/v1/workspace/shared/flows/{public_foreign_flow.id}/sessions/{session_id}",
        headers=_workspace_auth_headers(),
    )

    assert rename_response.status_code == 200
    assert delete_response.status_code == 204
    virtual_flow_id = compute_virtual_flow_id(current_user.id, public_foreign_flow.id)
    assert captured["rename"]["source_flow_id"] == public_foreign_flow.id
    assert captured["rename"]["virtual_flow_id"] == virtual_flow_id
    assert captured["rename"]["session_id"] == session_id
    assert captured["delete"]["source_flow_id"] == public_foreign_flow.id
    assert captured["delete"]["virtual_flow_id"] == virtual_flow_id
    assert captured["delete"]["session_id"] == session_id


async def test_create_shared_workspace_run_uses_virtual_flow_id_and_stores_source_metadata(
    async_session: AsyncSession,
    current_user: User,
    public_foreign_flow: Flow,
) -> None:
    app = _workspace_test_app(current_user=current_user, session=async_session)
    response = TestClient(app).post(
        f"/api/v1/workspace/shared/flows/{public_foreign_flow.id}/runs",
        headers=_workspace_auth_headers(),
        json={"title": "Shared run", "sessionId": "shared-session", "initialMessage": "hello"},
    )

    assert response.status_code == 200
    payload = response.json()
    virtual_flow_id = compute_virtual_flow_id(current_user.id, public_foreign_flow.id)
    assert payload["flowId"] == str(virtual_flow_id)
    assert payload["createdBy"] == str(current_user.id)

    run = (await async_session.exec(select(WorkspaceRun).where(WorkspaceRun.id == UUID(payload["id"])))).one()
    assert run.flow_id == virtual_flow_id
    assert run.metadata_json == {"source_flow_id": str(public_foreign_flow.id)}

    messages = (await async_session.exec(select(MessageTable).where(MessageTable.flow_id == virtual_flow_id))).all()
    assert len(messages) == 1
    assert messages[0].session_id == "shared-session"


def _workspace_auth_headers() -> dict[str, str]:
    return {"Authorization": "Bearer workspace-test-token"}


def _workspace_run_id(payload: dict) -> UUID:
    return UUID(payload.get("runId", payload["id"]))


def _workspace_event_types(events_payload: dict) -> list[str]:
    return [item["eventType"] for item in events_payload["items"]]


def _workspace_message_texts(messages_payload: dict) -> list[str]:
    return [item["text"] for item in messages_payload["items"]]


async def test_create_shared_workspace_run_without_initial_message_promotes_session_without_messages(
    async_session: AsyncSession,
    current_user: User,
    public_foreign_flow: Flow,
) -> None:
    app = _workspace_test_app(current_user=current_user, session=async_session)
    session_id = "shared-session-no-initial"
    response = TestClient(app).post(
        f"/api/v1/workspace/shared/flows/{public_foreign_flow.id}/runs",
        headers=_workspace_auth_headers(),
        json={"title": "Shared run without initial", "sessionId": session_id},
    )

    assert response.status_code == 200
    payload = response.json()
    run_id = UUID(payload["id"])
    virtual_flow_id = compute_virtual_flow_id(current_user.id, public_foreign_flow.id)
    assert payload["flowId"] == str(virtual_flow_id)
    assert payload["sessionId"] == session_id

    run = (await async_session.exec(select(WorkspaceRun).where(WorkspaceRun.id == run_id))).one()
    assert run.flow_id == virtual_flow_id
    assert run.session_id == session_id
    assert run.metadata_json == {"source_flow_id": str(public_foreign_flow.id)}

    messages = (
        await async_session.exec(
            select(MessageTable)
            .where(MessageTable.flow_id == virtual_flow_id)
            .where(MessageTable.session_id == session_id)
        )
    ).all()
    assert messages == []

    events = (
        await async_session.exec(
            select(WorkspaceRunEvent).where(WorkspaceRunEvent.run_id == run_id).order_by(WorkspaceRunEvent.sequence)
        )
    ).all()
    assert [event.event_type for event in events] == ["session.promoted", "run.created"]
    assert events[0].payload_json["session_id"] == session_id
    assert events[0].payload_json["session_id_client_provided"] is True


async def test_shared_workspace_run_generic_endpoints_messages_events_cancel_and_sessions(
    async_session: AsyncSession,
    current_user: User,
    public_foreign_flow: Flow,
) -> None:
    app = _workspace_test_app(current_user=current_user, session=async_session)
    client = TestClient(app)
    session_id = "shared-session-api"
    initial_message = "hello shared workspace"

    create_response = client.post(
        f"/api/v1/workspace/shared/flows/{public_foreign_flow.id}/runs",
        headers=_workspace_auth_headers(),
        json={
            "sessionId": session_id,
            "title": "Shared API run",
            "initialMessage": initial_message,
            "files": [],
            "agentName": "Shared API agent",
        },
    )

    assert create_response.status_code == 200
    create_payload = create_response.json()
    assert "id" in create_payload
    run_id = _workspace_run_id(create_payload)
    assert create_payload["sessionId"] == session_id

    generic_get_paths = (
        f"/api/v1/workspace/runs/{run_id}",
        f"/api/v1/workspace/runs/{run_id}/topbar",
        f"/api/v1/workspace/runs/{run_id}/messages",
        f"/api/v1/workspace/runs/{run_id}/events",
        f"/api/v1/workspace/runs/{run_id}/ops",
        f"/api/v1/workspace/runs/{run_id}/trace/summary",
        f"/api/v1/workspace/runs/{run_id}/trace",
        f"/api/v1/workspace/runs/{run_id}/guardrails",
        f"/api/v1/workspace/runs/{run_id}/evidence",
    )
    responses_by_path = {path: client.get(path) for path in generic_get_paths}
    assert all(response.status_code == 200 for response in responses_by_path.values())

    topbar_payload = responses_by_path[f"/api/v1/workspace/runs/{run_id}/topbar"].json()
    assert "approvalSummary" in topbar_payload
    assert "notificationSummary" in topbar_payload
    assert "approval_summary" not in topbar_payload
    assert "notification_summary" not in topbar_payload

    messages_payload = responses_by_path[f"/api/v1/workspace/runs/{run_id}/messages"].json()
    assert initial_message in _workspace_message_texts(messages_payload)

    events_payload = responses_by_path[f"/api/v1/workspace/runs/{run_id}/events"].json()
    event_types = _workspace_event_types(events_payload)
    assert "session.promoted" in event_types
    assert "run.created" in event_types
    assert "message.created" in event_types
    assert event_types.count("message.created") == 1

    follow_up_response = client.post(
        f"/api/v1/workspace/runs/{run_id}/messages",
        json={"text": "follow-up", "files": [], "agentName": "Shared API agent"},
    )
    assert follow_up_response.status_code in {200, 201}

    messages_after_follow_up = client.get(f"/api/v1/workspace/runs/{run_id}/messages")
    assert messages_after_follow_up.status_code == 200
    assert "follow-up" in _workspace_message_texts(messages_after_follow_up.json())

    events_after_follow_up = client.get(f"/api/v1/workspace/runs/{run_id}/events")
    assert events_after_follow_up.status_code == 200
    event_types_after_follow_up = _workspace_event_types(events_after_follow_up.json())
    assert event_types_after_follow_up.count("message.created") == 2

    cancel_response = client.post(
        f"/api/v1/workspace/runs/{run_id}/cancel",
        json={"reason": "test cancel"},
    )
    assert cancel_response.status_code == 200
    cancel_payload = cancel_response.json()
    assert cancel_payload["cancelled"] is True
    assert cancel_payload["eventId"]
    assert cancel_payload["status"] == "FAILED"
    assert cancel_payload["metadata"]["cancelled"] is True
    assert cancel_payload["metadata"]["cancel_reason"] == "test cancel"

    run_after_cancel = client.get(f"/api/v1/workspace/runs/{run_id}")
    topbar_after_cancel = client.get(f"/api/v1/workspace/runs/{run_id}/topbar")
    assert run_after_cancel.status_code == 200
    assert topbar_after_cancel.status_code == 200
    assert run_after_cancel.json()["status"] == "FAILED"
    assert topbar_after_cancel.json()["status"] == "FAILED"

    events_after_cancel = client.get(f"/api/v1/workspace/runs/{run_id}/events")
    assert events_after_cancel.status_code == 200
    assert "run.failed" in _workspace_event_types(events_after_cancel.json())

    duplicate_cancel_response = client.post(
        f"/api/v1/workspace/runs/{run_id}/cancel",
        json={"reason": "test cancel"},
    )
    assert duplicate_cancel_response.status_code == 409

    sessions_response = client.get(
        f"/api/v1/workspace/shared/flows/{public_foreign_flow.id}/sessions?limit=50",
        headers=_workspace_auth_headers(),
    )
    assert sessions_response.status_code == 200
    matching_sessions = [
        item
        for item in sessions_response.json()["items"]
        if item["id"] == session_id or item.get("runId") == str(run_id)
    ]
    assert len(matching_sessions) == 1
    assert matching_sessions[0]["status"] == "FAILED"


async def test_shared_workspace_run_generic_routes_are_isolated_between_users(
    async_session: AsyncSession,
    current_user: User,
    another_user: User,
    public_foreign_flow: Flow,
) -> None:
    user_a_client = TestClient(_workspace_test_app(current_user=current_user, session=async_session))
    create_response = user_a_client.post(
        f"/api/v1/workspace/shared/flows/{public_foreign_flow.id}/runs",
        headers=_workspace_auth_headers(),
        json={
            "sessionId": "shared-user-a-session",
            "title": "Shared user A run",
            "initialMessage": "user A starts",
            "files": [],
            "agentName": "Shared API agent",
        },
    )
    assert create_response.status_code == 200
    run_id = _workspace_run_id(create_response.json())

    user_b_client = TestClient(_workspace_test_app(current_user=another_user, session=async_session))
    non_leaking_requests = (
        user_b_client.get(f"/api/v1/workspace/runs/{run_id}"),
        user_b_client.get(f"/api/v1/workspace/runs/{run_id}/topbar"),
        user_b_client.get(f"/api/v1/workspace/runs/{run_id}/messages"),
        user_b_client.post(
            f"/api/v1/workspace/runs/{run_id}/messages",
            json={"text": "follow-up", "files": [], "agentName": "Shared API agent"},
        ),
        user_b_client.post(f"/api/v1/workspace/runs/{run_id}/cancel", json={"reason": "test cancel"}),
    )
    for response in non_leaking_requests:
        assert response.status_code == 404
        assert response.json() == {"detail": "Run not found"}


async def test_owned_private_workspace_run_owner_routes_still_work_and_non_owner_isolated(
    async_session: AsyncSession,
    current_user: User,
    another_user: User,
    owned_flow: Flow,
) -> None:
    owner_client = TestClient(_workspace_test_app(current_user=current_user, session=async_session))
    create_response = owner_client.post(
        f"/api/v1/workspace/flows/{owned_flow.id}/runs",
        json={
            "sessionId": "owner-private-session",
            "title": "Owner private run",
            "initialMessage": "owner starts",
            "files": [],
            "agentName": "Owner API agent",
        },
    )
    assert create_response.status_code == 200
    run_id = _workspace_run_id(create_response.json())

    assert owner_client.get(f"/api/v1/workspace/runs/{run_id}").status_code == 200
    assert owner_client.get(f"/api/v1/workspace/runs/{run_id}/topbar").status_code == 200
    owner_message_response = owner_client.post(
        f"/api/v1/workspace/runs/{run_id}/messages",
        json={"text": "owner follow-up", "files": [], "agentName": "Owner API agent"},
    )
    assert owner_message_response.status_code in {200, 201}
    owner_cancel_response = owner_client.post(
        f"/api/v1/workspace/runs/{run_id}/cancel",
        json={"reason": "owner cancel"},
    )
    assert owner_cancel_response.status_code == 200

    non_owner_client = TestClient(_workspace_test_app(current_user=another_user, session=async_session))
    non_owner_requests = (
        non_owner_client.get(f"/api/v1/workspace/runs/{run_id}"),
        non_owner_client.get(f"/api/v1/workspace/runs/{run_id}/topbar"),
        non_owner_client.post(
            f"/api/v1/workspace/runs/{run_id}/messages",
            json={"text": "non-owner follow-up", "files": [], "agentName": "Owner API agent"},
        ),
        non_owner_client.post(f"/api/v1/workspace/runs/{run_id}/cancel", json={"reason": "non-owner cancel"}),
    )
    for response in non_owner_requests:
        assert response.status_code == 404
        assert response.json() == {"detail": "Run not found"}


async def test_shared_run_patch_is_accessible_to_creator(
    async_session: AsyncSession,
    current_user: User,
    public_foreign_flow: Flow,
) -> None:
    client = TestClient(_workspace_test_app(current_user=current_user, session=async_session))
    create_response = client.post(
        f"/api/v1/workspace/shared/flows/{public_foreign_flow.id}/runs",
        headers=_workspace_auth_headers(),
        json={
            "sessionId": "shared-mutation-session",
            "title": "Shared Mutation Source",
            "initialMessage": "hello",
            "files": [],
            "agentName": "shared-mutation-agent",
        },
    )
    assert create_response.status_code == 200
    run_id = _workspace_run_id(create_response.json())

    patch_response = client.patch(
        f"/api/v1/workspace/runs/{run_id}",
        headers=_workspace_auth_headers(),
        json={"title": "Patched Shared Run", "scopeLocked": True, "pinned": True},
    )
    assert patch_response.status_code == 200
    patch_payload = patch_response.json()
    assert patch_payload["id"] == str(run_id)
    assert patch_payload["title"] == "Patched Shared Run"

    detail_response = client.get(f"/api/v1/workspace/runs/{run_id}", headers=_workspace_auth_headers())
    assert detail_response.status_code == 200
    detail_payload = detail_response.json()
    assert detail_payload["title"] == "Patched Shared Run"
    assert detail_payload["display"]["topBarTitle"] == "Patched Shared Run"
    assert detail_payload["display"]["scopeLocked"] is True

    topbar_response = client.get(f"/api/v1/workspace/runs/{run_id}/topbar", headers=_workspace_auth_headers())
    assert topbar_response.status_code == 200
    topbar_payload = topbar_response.json()
    assert topbar_payload["title"] == "Patched Shared Run"
    assert topbar_payload["display"]["topBarTitle"] == "Patched Shared Run"
    assert topbar_payload["display"]["scopeLocked"] is True

    run = (await async_session.exec(select(WorkspaceRun).where(WorkspaceRun.id == run_id))).one()
    assert run.metadata_json["scope_locked"] is True
    assert run.metadata_json["pinned"] is True
    assert run.metadata_json["source_flow_id"] == str(public_foreign_flow.id)


async def test_shared_run_branch_child_is_accessible_to_creator(
    async_session: AsyncSession,
    current_user: User,
    public_foreign_flow: Flow,
) -> None:
    client = TestClient(_workspace_test_app(current_user=current_user, session=async_session))
    create_response = client.post(
        f"/api/v1/workspace/shared/flows/{public_foreign_flow.id}/runs",
        headers=_workspace_auth_headers(),
        json={
            "sessionId": "shared-branch-session",
            "title": "Shared Branch Source",
            "initialMessage": "hello",
            "files": [],
            "agentName": "shared-branch-agent",
        },
    )
    assert create_response.status_code == 200
    run_id = _workspace_run_id(create_response.json())

    branch_response = client.post(
        f"/api/v1/workspace/runs/{run_id}/branch",
        headers=_workspace_auth_headers(),
        json={
            "title": "Branch of Shared Run",
            "copyEvidenceScope": False,
            "copyMemoryScope": False,
            "copyToolChoices": False,
        },
    )
    assert branch_response.status_code == 200
    child_run_id = _workspace_run_id(branch_response.json())
    assert child_run_id != run_id

    child_detail_response = client.get(f"/api/v1/workspace/runs/{child_run_id}", headers=_workspace_auth_headers())
    assert child_detail_response.status_code == 200
    child_detail = child_detail_response.json()
    assert child_detail["parentRunId"] == str(run_id)
    assert child_detail["title"] == "Branch of Shared Run"

    child_topbar_response = client.get(
        f"/api/v1/workspace/runs/{child_run_id}/topbar", headers=_workspace_auth_headers()
    )
    assert child_topbar_response.status_code == 200
    assert child_topbar_response.json()["title"] == "Branch of Shared Run"

    child_run = (await async_session.exec(select(WorkspaceRun).where(WorkspaceRun.id == child_run_id))).one()
    virtual_flow_id = compute_virtual_flow_id(current_user.id, public_foreign_flow.id)
    assert child_run.flow_id == virtual_flow_id
    assert child_run.created_by == current_user.id
    assert child_run.parent_run_id == run_id
    assert child_run.metadata_json["source_flow_id"] == str(public_foreign_flow.id)
    assert await WorkspaceRunService.verify_accessible_run_access(
        async_session, current_user, child_run_id, require_run_ownership=True
    )


async def test_shared_run_patch_and_branch_are_hidden_from_other_users(
    async_session: AsyncSession,
    current_user: User,
    another_user: User,
    public_foreign_flow: Flow,
) -> None:
    user_a_client = TestClient(_workspace_test_app(current_user=current_user, session=async_session))
    create_response = user_a_client.post(
        f"/api/v1/workspace/shared/flows/{public_foreign_flow.id}/runs",
        headers=_workspace_auth_headers(),
        json={
            "sessionId": "shared-isolation-mutation-session",
            "title": "Shared Isolation Source",
            "initialMessage": "user A starts",
            "files": [],
            "agentName": "shared-isolation-agent",
        },
    )
    assert create_response.status_code == 200
    run_id = _workspace_run_id(create_response.json())

    user_b_client = TestClient(_workspace_test_app(current_user=another_user, session=async_session))
    patch_response = user_b_client.patch(
        f"/api/v1/workspace/runs/{run_id}",
        headers=_workspace_auth_headers(),
        json={"title": "user B should not mutate", "scopeLocked": True, "pinned": True},
    )
    branch_response = user_b_client.post(
        f"/api/v1/workspace/runs/{run_id}/branch",
        headers=_workspace_auth_headers(),
        json={"title": "user B branch"},
    )
    for response in (patch_response, branch_response):
        assert response.status_code == 404
        assert response.json() == {"detail": "Run not found"}
        assert "forbidden" not in response.text.lower()
        assert "permission" not in response.text.lower()
        assert "not authorized" not in response.text.lower()

    assert user_a_client.get(f"/api/v1/workspace/runs/{run_id}", headers=_workspace_auth_headers()).status_code == 200
    assert (
        user_a_client.get(f"/api/v1/workspace/runs/{run_id}/topbar", headers=_workspace_auth_headers()).status_code
        == 200
    )


async def test_owner_private_patch_and_branch_still_work(
    async_session: AsyncSession,
    current_user: User,
    another_user: User,
    owned_flow: Flow,
) -> None:
    owner_client = TestClient(_workspace_test_app(current_user=current_user, session=async_session))
    create_response = owner_client.post(
        f"/api/v1/workspace/flows/{owned_flow.id}/runs",
        json={
            "sessionId": "owner-private-mutation-session",
            "title": "Owner Private Source",
            "initialMessage": "owner starts",
            "files": [],
            "agentName": "owner-private-agent",
        },
    )
    assert create_response.status_code == 200
    run_id = _workspace_run_id(create_response.json())

    patch_response = owner_client.patch(
        f"/api/v1/workspace/runs/{run_id}",
        json={"title": "Patched Owner Private Run", "scopeLocked": True, "pinned": True},
    )
    assert patch_response.status_code == 200
    assert patch_response.json()["title"] == "Patched Owner Private Run"

    branch_response = owner_client.post(
        f"/api/v1/workspace/runs/{run_id}/branch",
        json={"title": "Branch of Owner Private Run"},
    )
    assert branch_response.status_code == 200
    child_run_id = _workspace_run_id(branch_response.json())
    assert child_run_id != run_id
    child_detail_response = owner_client.get(f"/api/v1/workspace/runs/{child_run_id}")
    assert child_detail_response.status_code == 200
    assert child_detail_response.json()["parentRunId"] == str(run_id)

    non_owner_client = TestClient(_workspace_test_app(current_user=another_user, session=async_session))
    non_owner_patch = non_owner_client.patch(
        f"/api/v1/workspace/runs/{run_id}",
        json={"title": "non-owner patch"},
    )
    non_owner_branch = non_owner_client.post(
        f"/api/v1/workspace/runs/{run_id}/branch",
        json={"title": "non-owner branch"},
    )
    for response in (non_owner_patch, non_owner_branch):
        assert response.status_code == 404
        assert response.json() == {"detail": "Run not found"}


async def test_shared_workspace_persistence_rejects_auto_login_without_explicit_identity(
    async_session: AsyncSession,
    current_user: User,
    public_foreign_flow: Flow,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "langflow.api.v1.workspace.get_settings_service",
        lambda: SimpleNamespace(auth_settings=SimpleNamespace(AUTO_LOGIN=True)),
    )

    async def fail_if_called(**_kwargs):
        msg = "shared workspace persistence must not use AUTO_LOGIN fallback identity"
        raise AssertionError(msg)

    monkeypatch.setattr(WorkspaceRunService, "create_shared_run", fail_if_called)
    monkeypatch.setattr(WorkspaceRunService, "list_shared_sessions", fail_if_called)

    client = TestClient(_workspace_test_app(current_user=current_user, session=async_session))
    create_response = client.post(
        f"/api/v1/workspace/shared/flows/{public_foreign_flow.id}/runs",
        cookies={"client_id": "public-browser-id"},
        json={"title": "Rejected shared run", "files": []},
    )
    list_response = client.get(
        f"/api/v1/workspace/shared/flows/{public_foreign_flow.id}/sessions?limit=50",
        cookies={"client_id": "public-browser-id"},
    )

    assert create_response.status_code == 403
    assert create_response.json() == {"detail": "Authentication required"}
    assert list_response.status_code == 403
    assert list_response.json() == {"detail": "Authentication required"}


async def test_shared_workspace_routes_reject_private_or_missing_source_flow(
    async_session: AsyncSession,
    current_user: User,
    foreign_flow: Flow,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fail_if_called(**_kwargs):
        msg = "shared service method should not be called"
        raise AssertionError(msg)

    monkeypatch.setattr(WorkspaceRunService, "list_shared_sessions", fail_if_called)

    app = _workspace_test_app(current_user=current_user, session=async_session)
    private_response = TestClient(app).get(
        f"/api/v1/workspace/shared/flows/{foreign_flow.id}/sessions",
        headers=_workspace_auth_headers(),
    )
    missing_response = TestClient(app).get(
        f"/api/v1/workspace/shared/flows/{uuid4()}/sessions",
        headers=_workspace_auth_headers(),
    )

    assert private_response.status_code == 404
    assert private_response.json() == {"detail": "Run not found"}
    assert missing_response.status_code == 404
    assert missing_response.json() == {"detail": "Run not found"}


def _expected_workspace_time_label(reference_time: datetime) -> str:
    elapsed = datetime.now(timezone.utc) - reference_time.astimezone(timezone.utc)
    total_seconds = max(0, int(elapsed.total_seconds()))
    if total_seconds < 60:
        return "now"
    minutes = total_seconds // 60
    if minutes < 60:
        return f"{minutes}m"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h"
    days = hours // 24
    if days == 1:
        return "yest"
    return f"{days}d"


def _workspace_run(flow: Flow, *, created_by: UUID | None, title: str = "Workspace run") -> WorkspaceRun:
    now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    return WorkspaceRun(
        flow_id=flow.id,
        session_id="workspace-session",
        trace_id=uuid4(),
        title=title,
        status=WorkspaceRunStatus.RUNNING,
        tenant_id="tenant-a",
        environment="prod",
        scope="tenant",
        created_by=created_by,
        created_at=now,
        updated_at=now,
        started_at=now,
        metadata_json={
            "agentName": "Revenue agent",
            "agentPath": "Agents / Revenue",
            "traceEvents": [{"name": "trace-start", "payload": {"secret": "hidden"}, "prompt": "hidden"}],
            "memoryLedger": [{"key": "customer", "value": "acme", "secret": "hidden"}],
            "opsEvalMetrics": [{"name": "accuracy", "value": 0.99}],
            "latencySamples": [{"p95": 120}],
        },
    )


@pytest.fixture
async def workspace_run(async_session: AsyncSession, owned_flow: Flow, current_user: User) -> WorkspaceRun:
    run = _workspace_run(owned_flow, created_by=current_user.id)
    await _persist(async_session, run)
    return run


@pytest.fixture
async def foreign_workspace_run(async_session: AsyncSession, foreign_flow: Flow, another_user: User) -> WorkspaceRun:
    run = _workspace_run(foreign_flow, created_by=another_user.id, title="Foreign workspace run")
    await _persist(async_session, run)
    return run


@pytest.fixture
async def foreign_owned_workspace_run_on_owned_flow(
    async_session: AsyncSession,
    owned_flow: Flow,
    another_user: User,
) -> WorkspaceRun:
    run = _workspace_run(owned_flow, created_by=another_user.id, title="Foreign owned workspace run")
    await _persist(async_session, another_user, run)
    return run


@pytest.fixture
async def workspace_run_with_related_records(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> WorkspaceRun:
    stage = WorkspaceRunStage(
        run_id=workspace_run.id,
        label="Plan",
        status=WorkspaceStageStatus.ACTIVE,
        position=1,
    )
    tool_choice = WorkspaceToolChoice(
        run_id=workspace_run.id,
        name="search",
        reason="Need evidence",
        selected=True,
        metadata_json={"tool_payload": {"secret": "hidden"}},
    )
    metric = WorkspaceOpsMetric(
        run_id=workspace_run.id, name="p95", value=120, unit="ms", metadata_json={"raw": "hidden"}
    )
    event = WorkspaceRunEvent(
        run_id=workspace_run.id,
        sequence=1,
        event_type="stage.started",
        actor="agent",
        payload_json={"tool_payload": {"secret": "hidden"}},
    )
    guardrail_check = WorkspaceGuardrailCheck(
        run_id=workspace_run.id, name="PII", status="pass", metadata_json={"prompt": "hidden"}
    )
    guardrail_event = WorkspaceGuardrailEvent(run_id=workspace_run.id, status="pass", message="PII check passed")
    evidence_source = WorkspaceEvidenceSource(
        run_id=workspace_run.id, name="CRM", source_type="database", metadata_json={"credentials": "hidden"}
    )
    approval_request = WorkspaceApprovalRequest(run_id=workspace_run.id, title="Approve action", status="PENDING")
    memory_entry = WorkspaceMemoryEntry(run_id=workspace_run.id, scope="flow", key="customer", value="acme")
    await _persist(
        async_session,
        stage,
        tool_choice,
        metric,
        event,
        guardrail_check,
        guardrail_event,
        evidence_source,
        approval_request,
        memory_entry,
    )
    return workspace_run


@pytest.fixture
async def workspace_run_with_topbar_records(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> WorkspaceRun:
    recorded_at = datetime(2026, 1, 1, 12, 5, tzinfo=timezone.utc)
    records = [
        WorkspaceRunStage(
            run_id=workspace_run.id,
            label="Execute",
            status=WorkspaceStageStatus.ACTIVE,
            position=2,
            started_at=recorded_at,
        ),
        WorkspaceRunStage(run_id=workspace_run.id, label="Plan", status=WorkspaceStageStatus.DONE, position=1),
        WorkspaceApprovalRequest(run_id=workspace_run.id, title="Approve deployment", status="PENDING"),
        WorkspaceApprovalRequest(run_id=workspace_run.id, title="Already approved", status="APPROVED"),
        WorkspaceRunEvent(run_id=workspace_run.id, sequence=1, event_type="one", payload_json={"level": " Warning "}),
        WorkspaceRunEvent(run_id=workspace_run.id, sequence=2, event_type="two", payload_json={"level": "ERROR"}),
        WorkspaceRunEvent(run_id=workspace_run.id, sequence=3, event_type="three", payload_json={"level": "attention"}),
        WorkspaceRunEvent(run_id=workspace_run.id, sequence=4, event_type="four", payload_json={"level": "info"}),
        WorkspaceRunEvent(run_id=workspace_run.id, sequence=5, event_type="five", payload_json={"raw": "hidden"}),
        WorkspaceOpsMetric(
            id=UUID(int=1), run_id=workspace_run.id, name="p95", value=100, unit="ms", recorded_at=recorded_at
        ),
        WorkspaceOpsMetric(
            id=UUID(int=2),
            run_id=workspace_run.id,
            name="latency_p95_ms",
            value=250,
            unit="ms",
            recorded_at=recorded_at,
        ),
        WorkspaceOpsMetric(run_id=workspace_run.id, name="total_tokens", value=1200, recorded_at=recorded_at),
        WorkspaceOpsMetric(run_id=workspace_run.id, name="cost_usd", value=1.5, unit="USD", recorded_at=recorded_at),
        WorkspaceOpsMetric(run_id=workspace_run.id, name="accuracy", value=0.99, recorded_at=recorded_at),
    ]
    await _persist(async_session, *records)
    return workspace_run


def test_get_workspace_run_topbar_returns_payload_free_summary(
    async_session: AsyncSession,
    current_user: User,
    workspace_run_with_topbar_records: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)
    client = TestClient(app)

    response = client.get(f"/api/v1/workspace/runs/{workspace_run_with_topbar_records.id}/topbar")

    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {
        "id",
        "title",
        "status",
        "environment",
        "scope",
        "tenant",
        "display",
        "stages",
        "metricsText",
        "approvalSummary",
        "notificationSummary",
    }
    assert [stage["label"] for stage in payload["stages"]] == ["Plan", "Execute"]
    assert all(set(stage) == {"id", "label", "status", "position"} for stage in payload["stages"])
    assert payload["metricsText"] == {
        "step": "1/2",
        "elapsed": payload["metricsText"]["elapsed"],
        "events": "5",
        "p95": "250 ms",
        "tokens": "1200",
        "cost": "1.5 USD",
    }
    assert payload["display"]["metricsText"] == payload["metricsText"]
    assert payload["approvalSummary"] == {"pendingCount": 1}
    assert payload["notificationSummary"] == {"warningCount": 1, "errorCount": 1, "attentionCount": 3}

    serialized = json.dumps(payload).lower()
    for forbidden in (
        "metadatajson",
        "payload",
        "messages",
        "memory",
        "evidence",
        "trace",
        "toolchoices",
        "guardrail",
        "raw",
    ):
        assert forbidden not in serialized

    events_response = client.get(f"/api/v1/workspace/runs/{workspace_run_with_topbar_records.id}/events")
    assert events_response.status_code == 200
    assert [item["level"] for item in events_response.json()["items"]] == [
        "warning",
        "error",
        "attention",
        "info",
        None,
    ]


def test_get_workspace_run_topbar_missing_and_unauthorized_are_non_disclosing(
    async_session: AsyncSession,
    current_user: User,
    foreign_workspace_run: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)
    client = TestClient(app)

    for run_id in (uuid4(), foreign_workspace_run.id):
        response = client.get(f"/api/v1/workspace/runs/{run_id}/topbar")
        assert response.status_code == 404
        assert response.json() == {"detail": "Run not found"}


SENSITIVE_WORKSPACE_RESPONSE_STRINGS = (
    "sk-secret-workspace-api-key",
    "db-password-private",
    "system prompt private",
    "chain of thought should stay hidden",
    "raw tool payload secret",
    "private prompt text",
)


def _assert_response_does_not_expose_sensitive_strings(payload) -> None:
    serialized = json.dumps(payload, default=str)
    for sensitive_value in SENSITIVE_WORKSPACE_RESPONSE_STRINGS:
        assert sensitive_value not in serialized


def _sensitive_memory_entries(run_id: UUID) -> list[WorkspaceMemoryEntry]:
    return [
        WorkspaceMemoryEntry(
            run_id=run_id,
            scope="user",
            key="api_key",
            value="sk-secret-workspace-api-key",
            metadata_json={"sensitive": True},
        ),
        WorkspaceMemoryEntry(
            run_id=run_id,
            scope="user",
            key="database_credentials",
            value="db-password-private",
            metadata_json={"visibility": "private"},
        ),
        WorkspaceMemoryEntry(
            run_id=run_id,
            scope="user",
            key="prompt",
            value="system prompt private",
            metadata_json={"classification": "confidential"},
        ),
        WorkspaceMemoryEntry(
            run_id=run_id,
            scope="user",
            key="hidden_reasoning",
            value="chain of thought should stay hidden",
            metadata_json={"restricted": True},
        ),
        WorkspaceMemoryEntry(
            run_id=run_id,
            scope="user",
            key="raw_tool_payload",
            value="raw tool payload secret",
            metadata_json={"restricted_value": True},
        ),
        WorkspaceMemoryEntry(
            run_id=run_id,
            scope="user",
            key="private_prompt",
            value="private prompt text",
            metadata_json={"value_restricted": True},
        ),
    ]


def test_workspace_router_is_registered_under_api_v1():
    paths = {route.path for route in router.routes}

    assert "/api/v1/workspace" in paths
    assert "/api/v1/workspace/runs/{run_id}" in paths

    app = FastAPI()
    app.dependency_overrides[get_current_active_user] = _current_user_override
    app.include_router(router)
    response = TestClient(app).get("/api/v1/workspace")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_workspace_registration_check_requires_authentication():
    app = FastAPI()
    app.dependency_overrides[get_current_active_user] = _permission_denied_override
    app.include_router(router)

    response = TestClient(app).get("/api/v1/workspace")

    assert response.status_code == 403


def test_workspace_unknown_route_returns_not_found():
    app = FastAPI()
    app.dependency_overrides[get_current_active_user] = _current_user_override
    app.include_router(router)

    response = TestClient(app).get("/api/v1/workspace/not-found")

    assert response.status_code == 404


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


def test_workspace_run_detail_rejects_invalid_status():
    with pytest.raises(ValidationError):
        WorkspaceRunDetail(
            id=uuid4(),
            flow_id=uuid4(),
            title="Invalid status run",
            status="UNKNOWN",
            created_at="2026-01-01T00:00:00Z",
            updated_at="2026-01-01T00:00:01Z",
        )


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


def test_workspace_phase_2_schemas_reject_forbidden_update_fields():
    with pytest.raises(ValidationError):
        WorkspaceRunUpdate(tenant_id="tenant-a")

    with pytest.raises(ValidationError):
        WorkspaceRunUpdate(flow_id=uuid4())

    with pytest.raises(ValidationError):
        WorkspaceRunUpdate(trace_id=uuid4())


def test_workspace_run_list_item_serializes_camel_case_aliases():
    run_id = uuid4()
    payload = WorkspaceRunListItem(
        id=run_id,
        title="Revenue investigation",
        agent_name="Revenue agent",
        status=WorkspaceRunStatus.RUNNING,
        time_label="2m",
    ).model_dump(mode="json", by_alias=True)

    assert payload == {
        "id": str(run_id),
        "title": "Revenue investigation",
        "agentName": "Revenue agent",
        "status": "RUNNING",
        "timeLabel": "2m",
    }


def test_get_workspace_run_detail_returns_owned_run(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run.id}")

    assert response.status_code == 200
    assert response.json()["id"] == str(workspace_run.id)


def test_get_workspace_run_detail_missing_run_returns_not_found(
    async_session: AsyncSession,
    current_user: User,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{uuid4()}")

    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found"}


def test_get_workspace_run_detail_foreign_flow_returns_not_found_without_leaking_existence(
    async_session: AsyncSession,
    current_user: User,
    foreign_workspace_run: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{foreign_workspace_run.id}")

    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found"}


def test_get_workspace_run_detail_response_contains_frontend_required_fields(
    async_session: AsyncSession,
    current_user: User,
    workspace_run_with_related_records: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run_with_related_records.id}")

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
        "display",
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
    assert payload["stages"]
    assert payload["toolChoices"]
    assert payload["metrics"]
    assert payload["events"]
    assert payload["guardrailChecks"]
    assert payload["guardrailEvents"]
    assert payload["evidenceSources"]
    assert payload["trace"] == {"traceId": str(workspace_run_with_related_records.trace_id), "hasTrace": True}
    assert payload["traceEvents"] == [{"name": "trace-start"}]
    assert payload["memoryLedger"] == [{"key": "customer", "value": "acme"}]
    assert "metadataJson" not in payload["stages"][0]
    assert "metadataJson" not in payload["toolChoices"][0]
    assert "metadataJson" not in payload["metrics"][0]
    assert "payloadJson" not in payload["events"][0]
    assert "metadataJson" not in payload["guardrailChecks"][0]
    assert "metadataJson" not in payload["evidenceSources"][0]
    assert "value" not in payload["memoryEntries"][0]
    assert payload["opsEvalMetrics"] == [{"name": "accuracy", "value": 0.99}]
    assert payload["latencySamples"] == [{"p95": 120}]


async def test_record_guardrail_decision_writes_check_event_and_run_event(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    await WorkspaceRunService.record_guardrail_decision(
        async_session,
        current_user,
        workspace_run.id,
        tool_name="sql_query",
        status="blocked",
        message="Policy blocked SELECT\nssn\nFROM\npayroll\nWHERE secret = true",
        policy_name="Data access",
        policy_id="policy-1",
        metadata={
            "sequence": 2,
            "rawSql": "select * from secrets",
            "toolCallId": "call-1",
            "workspace_message_id": str(uuid4()),
            "workspace_session_id": workspace_run.session_id,
            "source_flow_id": str(workspace_run.flow_id),
        },
    )

    checks = (await async_session.exec(select(WorkspaceGuardrailCheck))).all()
    guardrail_events = (await async_session.exec(select(WorkspaceGuardrailEvent))).all()
    run_events = (await async_session.exec(select(WorkspaceRunEvent))).all()

    assert len(checks) == 1
    assert checks[0].status == "failed"
    assert checks[0].metadata_json["sequence"] == 2
    assert "workspace_message_id" in checks[0].metadata_json
    assert checks[0].metadata_json["workspace_session_id"] == workspace_run.session_id
    assert checks[0].metadata_json["source_flow_id"] == str(workspace_run.flow_id)
    assert "rawSql" not in checks[0].metadata_json
    assert len(guardrail_events) == 1
    assert guardrail_events[0].check_id == checks[0].id
    assert guardrail_events[0].metadata_json == checks[0].metadata_json
    assert guardrail_events[0].metadata_json["toolCallId"] == "call-1"
    assert "SELECT" not in guardrail_events[0].message
    assert "payroll" not in guardrail_events[0].message
    assert "redacted" in guardrail_events[0].message
    assert len(run_events) == 1
    assert run_events[0].event_type == "guardrail.check.updated"
    assert run_events[0].actor == "system"
    assert run_events[0].payload_json["level"] == "error"
    assert run_events[0].payload_json["metadata"]["toolCallId"] == "call-1"
    assert run_events[0].payload_json["metadata"]["workspace_session_id"] == workspace_run.session_id
    event_item = WorkspaceRunService._build_event_list_item(run_events[0])
    assert event_item.payload["metadata"]["toolName"] == "sql_query"
    assert event_item.payload["metadata"]["policyId"] == "policy-1"
    stream_envelope = WorkspaceRunService._build_run_event_stream_envelope(run_events[0])
    assert stream_envelope["payload"]["payload"]["metadata"]["toolName"] == "sql_query"
    assert stream_envelope["payload"]["payload"]["metadata"]["policyId"] == "policy-1"
    assert "SELECT" not in run_events[0].payload_json["message"]
    assert "payroll" not in run_events[0].payload_json["message"]
    assert "rawSql" not in run_events[0].payload_json["metadata"]


async def test_record_guardrail_decision_aggregates_tool_decisions_without_policy_id(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    await WorkspaceRunService.record_guardrail_decision(
        async_session,
        current_user,
        workspace_run.id,
        tool_name="sql_query",
        status="pass",
        message="first decision passed",
        policy_name=None,
        policy_id=None,
        metadata={"toolName": "sql_query", "decisionId": "decision-1"},
    )
    await WorkspaceRunService.record_guardrail_decision(
        async_session,
        current_user,
        workspace_run.id,
        tool_name="sql_query",
        status="blocked",
        message="second decision blocked",
        policy_name=None,
        policy_id=None,
        metadata={"toolName": "sql_query", "decisionId": "decision-2"},
    )

    checks = (await async_session.exec(select(WorkspaceGuardrailCheck))).all()
    guardrail_events = (await async_session.exec(select(WorkspaceGuardrailEvent))).all()
    run_events = (
        await async_session.exec(
            select(WorkspaceRunEvent)
            .where(WorkspaceRunEvent.event_type == "guardrail.check.updated")
            .order_by(WorkspaceRunEvent.sequence)
        )
    ).all()

    assert len(checks) == 1
    assert checks[0].name == "sql_query"
    assert checks[0].status == "failed"
    assert checks[0].detail == "second decision blocked"
    assert checks[0].metadata_json["decisionId"] == "decision-2"
    assert checks[0].metadata_json["toolName"] == "sql_query"
    assert checks[0].metadata_json["policy_id"] is None
    assert len(guardrail_events) == 2
    assert {event.check_id for event in guardrail_events} == {checks[0].id}
    assert [event.status for event in guardrail_events] == ["pass", "failed"]
    assert len(run_events) == 2
    assert [event.payload_json["metadata"]["decisionId"] for event in run_events] == ["decision-1", "decision-2"]


async def test_record_guardrail_decision_without_policy_id_does_not_overwrite_matching_policy_check(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    await WorkspaceRunService.record_guardrail_decision(
        async_session,
        current_user,
        workspace_run.id,
        tool_name="sql_query",
        status="pass",
        message="policy-backed decision passed",
        policy_name="sql_query",
        policy_id="policy-sql-query",
        metadata={"toolName": "sql_query", "decisionId": "policy-decision"},
    )
    await WorkspaceRunService.record_guardrail_decision(
        async_session,
        current_user,
        workspace_run.id,
        tool_name="sql_query",
        status="blocked",
        message="tool-only decision blocked",
        policy_name=None,
        policy_id=None,
        metadata={"toolName": "sql_query", "decisionId": "tool-decision"},
    )

    checks = (
        await async_session.exec(select(WorkspaceGuardrailCheck).order_by(WorkspaceGuardrailCheck.created_at))
    ).all()
    guardrail_events = (
        await async_session.exec(select(WorkspaceGuardrailEvent).order_by(WorkspaceGuardrailEvent.created_at))
    ).all()

    assert len(checks) == 2
    policy_check = next(check for check in checks if check.metadata_json["policy_id"] == "policy-sql-query")
    tool_check = next(check for check in checks if check.metadata_json["policy_id"] is None)
    assert policy_check.name == "sql_query"
    assert policy_check.status == "pass"
    assert policy_check.detail == "policy-backed decision passed"
    assert policy_check.metadata_json["decisionId"] == "policy-decision"
    assert tool_check.name == "sql_query"
    assert tool_check.status == "failed"
    assert tool_check.detail == "tool-only decision blocked"
    assert tool_check.metadata_json["decisionId"] == "tool-decision"
    assert [event.check_id for event in guardrail_events] == [policy_check.id, tool_check.id]


# The evidence response builder layers server-derived display fields on top of what a component
# actually recorded. Assertions about recorded content filter these out, so they stay strict about
# sanitization/redaction without pinning time-dependent derived values.
_DERIVED_EVIDENCE_METADATA_KEYS = {"freshnessScore", "freshnessStatus"}


def _recorded_evidence_metadata(metadata: dict) -> dict:
    return {key: value for key, value in metadata.items() if key not in _DERIVED_EVIDENCE_METADATA_KEYS}


async def test_workspace_guardrails_and_evidence_runtime_writers_round_trip_through_api(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    await WorkspaceRunService.record_guardrail_decision(
        async_session,
        current_user,
        workspace_run.id,
        tool_name="sql_tool",
        status="blocked",
        message="Blocked raw args: SELECT * FROM payroll",
        policy_name="Policies",
        metadata={"rawToolInput": "hidden", "toolCallId": "call-api"},
    )
    await WorkspaceRunService.record_evidence_source(
        async_session,
        current_user,
        workspace_run.id,
        source_type="table",
        name="customers",
        metadata={"sequence": 1, "table": "customers", "rawSql": "SELECT * FROM customers"},
    )

    app = _workspace_test_app(current_user=current_user, session=async_session)
    client = TestClient(app)

    guardrails_response = client.get(
        f"/api/v1/workspace/runs/{workspace_run.id}/guardrails",
        headers=_workspace_auth_headers(),
    )
    evidence_response = client.get(
        f"/api/v1/workspace/runs/{workspace_run.id}/evidence",
        headers=_workspace_auth_headers(),
    )

    assert guardrails_response.status_code == 200
    guardrails = guardrails_response.json()
    assert guardrails["summary"] == {"passed": 0, "total": 1, "status": "failed"}
    check_metadata = guardrails["checks"][0]["metadata"]
    assert check_metadata["toolCallId"] == "call-api"
    assert check_metadata["toolName"] == "sql_tool"
    assert check_metadata["policyName"] == "Policies"
    assert "rawToolInput" not in check_metadata
    assert "SELECT" not in guardrails["events"][0]["message"]
    assert "payroll" not in guardrails["events"][0]["message"]

    assert evidence_response.status_code == 200
    evidence = evidence_response.json()
    assert evidence["sources"][0]["name"] == "[REDACTED]"
    assert evidence["sources"][0]["nameRedacted"] is True
    assert _recorded_evidence_metadata(evidence["sources"][0]["metadata"]) == {"sequence": 1}


async def test_diagnostic_events_do_not_create_assistant_messages(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    visible_assistant_text = "Visible assistant text comes from persisted message APIs"
    persisted_assistant = MessageTable(
        flow_id=workspace_run.flow_id,
        session_id=workspace_run.session_id,
        sender="Machine",
        sender_name="Revenue agent",
        text=visible_assistant_text,
        category="message",
        timestamp=datetime(2026, 1, 1, 12, 5, tzinfo=timezone.utc),
        session_metadata={"workspace_run_id": str(workspace_run.id)},
    )
    async_session.add(persisted_assistant)
    await async_session.commit()

    assistant_count_before = (
        await async_session.exec(
            select(func.count())
            .select_from(MessageTable)
            .where(MessageTable.flow_id == workspace_run.flow_id)
            .where(MessageTable.session_id == workspace_run.session_id)
            .where(MessageTable.sender == "Machine")
        )
    ).one()

    await WorkspaceRunService.record_guardrail_decision(
        async_session,
        current_user,
        workspace_run.id,
        tool_name="sql_guard",
        status="pass",
        message="Diagnostic guardrail text must stay out of the chat",
        policy_name="Policies",
        metadata={"diagnosticText": "guardrail diagnostic assistant-looking text"},
    )
    await WorkspaceRunService.record_evidence_source(
        async_session,
        current_user,
        workspace_run.id,
        source_type="table",
        name="Diagnostic evidence source must stay out of the chat",
        metadata={"diagnosticText": "evidence diagnostic assistant-looking text"},
    )
    await WorkspaceRunService.record_memory_entry(
        async_session,
        current_user,
        workspace_run.id,
        scope="run",
        key="diagnostic_memory",
        value="Diagnostic memory value must stay out of the chat",
        operation="store",
        reason="memory diagnostic assistant-looking text",
    )

    assistant_messages = (
        await async_session.exec(
            select(MessageTable)
            .where(MessageTable.flow_id == workspace_run.flow_id)
            .where(MessageTable.session_id == workspace_run.session_id)
            .where(MessageTable.sender == "Machine")
        )
    ).all()
    run_events = (
        await async_session.exec(
            select(WorkspaceRunEvent.event_type)
            .where(WorkspaceRunEvent.run_id == workspace_run.id)
            .order_by(WorkspaceRunEvent.sequence)
        )
    ).all()

    assert len(assistant_messages) == assistant_count_before
    assert [message.text for message in assistant_messages] == [visible_assistant_text]
    assert run_events == [
        "guardrail.check.updated",
        "evidence.source.created",
        "memory.entry.created",
    ]

    app = _workspace_test_app(current_user=current_user, session=async_session)
    response = TestClient(app).get(
        f"/api/v1/workspace/runs/{workspace_run.id}/messages",
        headers=_workspace_auth_headers(),
    )

    assert response.status_code == 200
    assert _workspace_message_texts(response.json()) == [visible_assistant_text]


async def test_workspace_evidence_api_returns_empty_success_state_for_memory_only_run(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    workspace_run.status = WorkspaceRunStatus.COMPLETED
    async_session.add(workspace_run)
    await async_session.commit()

    app = _workspace_test_app(current_user=current_user, session=async_session)
    client = TestClient(app)

    response = client.get(
        f"/api/v1/workspace/runs/{workspace_run.id}/evidence",
        headers=_workspace_auth_headers(),
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["evidenceSources"] == []
    assert payload["sources"] == []
    assert payload["summary"] == {}
    assert payload["confidence"] is None
    assert payload["freshness"] is None


async def test_workspace_evidence_api_returns_empty_failed_no_answer_state(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    workspace_run.status = WorkspaceRunStatus.FAILED
    async_session.add(workspace_run)
    await async_session.commit()

    app = _workspace_test_app(current_user=current_user, session=async_session)
    client = TestClient(app)

    response = client.get(
        f"/api/v1/workspace/runs/{workspace_run.id}/evidence",
        headers=_workspace_auth_headers(),
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["evidenceSources"] == []
    assert payload["sources"] == []


async def test_workspace_guardrails_api_returns_empty_success_and_failed_states(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    app = _workspace_test_app(current_user=current_user, session=async_session)
    client = TestClient(app)

    for status_value in (WorkspaceRunStatus.COMPLETED, WorkspaceRunStatus.FAILED):
        workspace_run.status = status_value
        async_session.add(workspace_run)
        await async_session.commit()

        response = client.get(
            f"/api/v1/workspace/runs/{workspace_run.id}/guardrails",
            headers=_workspace_auth_headers(),
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["summary"] in ({}, {"passed": 0, "total": 0, "status": "pass"})
        assert payload["checks"] == []
        assert payload["events"] == []


async def test_record_memory_entry_writes_entry_event_and_memory_api(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    await WorkspaceRunService.record_memory_entry(
        async_session,
        current_user,
        workspace_run.id,
        scope="run",
        key="memory_smoke_code",
        value="ORCHID-731",
        operation="store",
        reason="Remember smoke code",
        source="workspace_memory_probe",
        metadata={
            "sequence": 1,
            "source": "memory-tool",
            "token": "hidden-token",
            "password": "hidden-password",
            "secret": "hidden-secret",
            "raw": "hidden-raw",
            "prompt": "hidden-prompt",
            "sql": "SELECT * FROM secrets",
            "toolInput": "hidden-tool-input",
            "toolOutput": "hidden-tool-output",
            "rawToolOutput": "hidden",
        },
    )

    entries = (await async_session.exec(select(WorkspaceMemoryEntry))).all()
    run_events = (
        await async_session.exec(
            select(WorkspaceRunEvent).where(WorkspaceRunEvent.event_type == "memory.entry.created")
        )
    ).all()
    memory = await WorkspaceRunService.get_run_memory(async_session, current_user, workspace_run.id)

    assert len(entries) == 1
    assert entries[0].trace_event_id == run_events[0].id
    assert entries[0].key == "memory_smoke_code"
    assert entries[0].value == "ORCHID-731"
    assert entries[0].scope == "run"
    assert entries[0].operation == "store"
    assert run_events[0].payload_json["memory_entry_id"] == str(entries[0].id)
    assert run_events[0].payload_json["key"] == "memory_smoke_code"
    assert run_events[0].payload_json["operation"] == "store"
    assert run_events[0].payload_json["scope"] == "run"
    assert run_events[0].payload_json["source"] == "workspace_memory_probe"
    assert run_events[0].payload_json["value_length"] == len("ORCHID-731")
    assert "ORCHID-731" not in str(run_events[0].payload_json)
    assert run_events[0].payload_json["metadata"]["source"] == "workspace_memory_probe"
    for sensitive_key in (
        "token",
        "password",
        "secret",
        "raw",
        "prompt",
        "sql",
        "toolInput",
        "toolOutput",
        "rawToolOutput",
    ):
        assert sensitive_key not in run_events[0].payload_json["metadata"]
    assert memory.items[0].key == "memory_smoke_code"
    assert memory.items[0].value == "ORCHID-731"
    assert memory.items[0].source == "workspace_memory_probe"
    assert entries[0].metadata_json["source"] == "workspace_memory_probe"

    app = _workspace_test_app(current_user=current_user, session=async_session)
    client = TestClient(app)
    memory_response = client.get(f"/api/v1/workspace/runs/{workspace_run.id}/memory")
    assert memory_response.status_code == 200
    memory_payload = memory_response.json()
    assert len(memory_payload["items"]) > 0
    assert memory_payload["items"][0]["key"] == "memory_smoke_code"
    assert memory_payload["items"][0]["value"] == "ORCHID-731"
    assert memory_payload["items"][0]["scope"] == "run"
    assert memory_payload["items"][0]["operation"] == "store"
    assert memory_payload["items"][0]["source"] == "workspace_memory_probe"
    assert "token" not in str(memory_payload["items"][0])
    assert "password" not in str(memory_payload["items"][0])

    events_response = client.get(f"/api/v1/workspace/runs/{workspace_run.id}/events?event_type=memory.entry.created")
    assert events_response.status_code == 200
    assert events_response.json()["items"][0]["eventType"] == "memory.entry.created"


async def test_record_memory_entry_preserves_private_scope_redaction(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    await WorkspaceRunService.record_memory_entry(
        async_session,
        current_user,
        workspace_run.id,
        scope="private",
        key="customer",
        value="private customer",
    )

    entry = (await async_session.exec(select(WorkspaceMemoryEntry))).one()
    memory = await WorkspaceRunService.get_run_memory(async_session, current_user, workspace_run.id)

    assert entry.scope == "private"
    assert entry.metadata_json == {"restricted": True}
    assert entry.rollback_allowed is False
    assert memory.items[0].value is None
    assert memory.items[0].redacted_value == "[REDACTED]"


async def test_record_memory_entry_rejects_unsupported_scope(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    with pytest.raises(HTTPException) as exc_info:
        await WorkspaceRunService.record_memory_entry(
            async_session,
            current_user,
            workspace_run.id,
            scope="organization",
            key="customer",
            value="acme",
        )

    entries = (await async_session.exec(select(WorkspaceMemoryEntry))).all()
    assert exc_info.value.status_code == 422
    assert entries == []


async def test_record_memory_entry_preserves_runtime_restriction_flags(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    await WorkspaceRunService.record_memory_entry(
        async_session,
        current_user,
        workspace_run.id,
        scope="run",
        key="customer",
        value="sensitive customer",
        metadata={"sensitive": True},
    )

    entry = (await async_session.exec(select(WorkspaceMemoryEntry))).one()
    memory = await WorkspaceRunService.get_run_memory(async_session, current_user, workspace_run.id)

    assert entry.metadata_json == {"restricted": True}
    assert memory.items[0].value is None
    assert memory.items[0].redacted_value == "[REDACTED]"


async def test_record_memory_entry_rejects_tenant_scope_without_permission(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    with pytest.raises(HTTPException) as exc_info:
        await WorkspaceRunService.record_memory_entry(
            async_session,
            current_user,
            workspace_run.id,
            scope="tenant",
            key="customer",
            value="acme",
        )

    entries = (await async_session.exec(select(WorkspaceMemoryEntry))).all()
    assert exc_info.value.status_code == 403
    assert entries == []


async def test_workspace_evidence_api_returns_explicit_empty_sources(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    app = _workspace_test_app(current_user=current_user, session=async_session)
    response = TestClient(app).get(
        f"/api/v1/workspace/runs/{workspace_run.id}/evidence",
        headers=_workspace_auth_headers(),
    )

    assert response.status_code == 200
    assert response.json()["sources"] == []
    assert response.json()["evidenceSources"] == []


async def test_workspace_guardrails_and_evidence_apis_hide_foreign_runs(
    async_session: AsyncSession,
    current_user: User,
    foreign_workspace_run: WorkspaceRun,
) -> None:
    await _persist(
        async_session,
        WorkspaceGuardrailCheck(run_id=foreign_workspace_run.id, name="Hidden", status="failed", detail="hidden"),
        WorkspaceEvidenceSource(run_id=foreign_workspace_run.id, name="Hidden", source_type="document"),
    )

    app = _workspace_test_app(current_user=current_user, session=async_session)
    client = TestClient(app)

    for suffix in ("guardrails", "evidence"):
        response = client.get(
            f"/api/v1/workspace/runs/{foreign_workspace_run.id}/{suffix}",
            headers=_workspace_auth_headers(),
        )
        assert response.status_code == 404
        assert response.json() == {"detail": "Run not found"}


async def test_record_guardrail_decision_failed_appears_in_guardrails_api_and_pass_summary(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    await WorkspaceRunService.record_guardrail_decision(
        async_session,
        current_user,
        workspace_run.id,
        tool_name="lookup_customer",
        status="denied",
        message="Blocked prompt: user asked for payroll records",
        policy_name="Customer policy",
        metadata={"prompt": "hidden", "policyName": "Customer policy"},
    )
    await WorkspaceRunService.record_guardrail_decision(
        async_session,
        current_user,
        workspace_run.id,
        tool_name="lookup_customer",
        status="allowed",
        message="Customer policy passed",
        policy_name="Customer policy pass",
    )

    app = _workspace_test_app(current_user=current_user, session=async_session)
    response = TestClient(app).get(
        f"/api/v1/workspace/runs/{workspace_run.id}/guardrails",
        headers=_workspace_auth_headers(),
    )
    assert response.status_code == 200
    payload = response.json()

    assert any(check["status"] == "failed" and check["name"] == "Customer policy" for check in payload["checks"])
    assert any(check["status"] == "pass" and check["name"] == "Customer policy pass" for check in payload["checks"])
    failed_check = next(check for check in payload["checks"] if check["name"] == "Customer policy")
    failed_event = next(event for event in payload["events"] if event["checkId"] == failed_check["id"])
    assert failed_event["metadata"] == {
        "policyName": "Customer policy",
        "toolName": "lookup_customer",
        "policyId": None,
        "componentName": "Policies",
    }
    assert "prompt" not in failed_check["metadata"]
    assert "prompt" not in failed_event["metadata"]
    assert "payroll records" not in failed_check["detail"]
    events = (
        await async_session.exec(
            select(WorkspaceRunEvent).where(WorkspaceRunEvent.event_type == "guardrail.check.updated")
        )
    ).all()
    assert any("pass" in event.summary for event in events)
    assert all("payroll records" not in event.payload_json["message"] for event in events)


async def test_record_evidence_source_writes_source_event_orders_and_redacts_names(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    await WorkspaceRunService.record_evidence_source(
        async_session,
        current_user,
        workspace_run.id,
        source_type="document",
        name="Q4 board packet",
        confidence=0.7,
        metadata={
            "sequence": 2,
            "documentId": "doc-2",
            "workspace_message_id": str(uuid4()),
            "workspace_session_id": workspace_run.session_id,
            "source_flow_id": str(workspace_run.flow_id),
            "rawToolOutput": "secret",
        },
    )
    await WorkspaceRunService.record_evidence_source(
        async_session,
        current_user,
        workspace_run.id,
        source_type="table",
        name="customer_accounts",
        metadata={"sequence": 1, "database": "warehouse", "table": "customer_accounts"},
    )
    await WorkspaceRunService.record_evidence_source(
        async_session,
        current_user,
        workspace_run.id,
        source_type="snowflake",
        name="Unsupported warehouse",
        metadata={"sequence": 3, "table": "public_safe"},
    )
    await WorkspaceRunService.record_evidence_source(
        async_session,
        current_user,
        workspace_run.id,
        source_type="api",
        name="Confidential API",
        metadata={"sequence": 4, "visibility": "confidential", "domain": "internal.example", "table": "payroll"},
    )
    await WorkspaceRunService.record_evidence_source(
        async_session,
        current_user,
        workspace_run.id,
        source_type="document",
        name="Camel restricted",
        metadata={"sequence": 5, "nameRestricted": True, "documentId": "doc-secret"},
    )
    await WorkspaceRunService.record_evidence_source(
        async_session,
        current_user,
        workspace_run.id,
        source_type="table",
        name="Classified payroll",
        metadata={"sequence": 6, "classification": "confidential", "table": "payroll"},
    )
    await WorkspaceRunService.record_evidence_source(
        async_session,
        current_user,
        workspace_run.id,
        source_type="database",
        name="Analytics database",
        metadata={"sequence": 7, "confidence": 0.42, "freshness": "2026-01-01", "database": "analytics"},
    )
    async_session.add(
        WorkspaceEvidenceSource(
            run_id=workspace_run.id,
            source_type="document",
            name="Token-bearing import",
            metadata_json={"sequence": 8, "accessToken": "hidden", "documentId": "doc-token"},
        )
    )
    await async_session.commit()

    source = (
        await async_session.exec(
            select(WorkspaceEvidenceSource).where(WorkspaceEvidenceSource.name == "Q4 board packet")
        )
    ).one()
    assert source.metadata_json["documentId"] == "doc-2"
    assert "workspace_message_id" in source.metadata_json
    assert source.metadata_json["workspace_session_id"] == workspace_run.session_id
    assert source.metadata_json["source_flow_id"] == str(workspace_run.flow_id)
    assert "rawToolOutput" not in source.metadata_json
    run_event = (
        await async_session.exec(
            select(WorkspaceRunEvent)
            .where(WorkspaceRunEvent.event_type == "evidence.source.created")
            .order_by(WorkspaceRunEvent.sequence)
        )
    ).all()
    assert run_event
    confidential_event = run_event[3]
    assert confidential_event.payload_json["source_type"] == "api"
    assert "table" not in confidential_event.payload_json["metadata"]
    assert "domain" not in confidential_event.payload_json["metadata"]

    app = _workspace_test_app(current_user=current_user, session=async_session)
    response = TestClient(app).get(
        f"/api/v1/workspace/runs/{workspace_run.id}/evidence",
        headers=_workspace_auth_headers(),
    )
    assert response.status_code == 200
    payload = response.json()

    assert [item["name"] for item in payload["sources"]] == [
        "customer_accounts",
        "[REDACTED]",
        "[REDACTED]",
        "[REDACTED]",
        "[REDACTED]",
        "[REDACTED]",
        "Analytics database",
        "[REDACTED]",
    ]
    assert payload["sources"][0]["nameRedacted"] is False
    assert payload["sources"][1]["nameRedacted"] is True
    assert payload["sources"][2]["nameRedacted"] is True
    assert payload["sources"][3]["nameRedacted"] is True
    assert payload["sources"][4]["nameRedacted"] is True
    assert payload["sources"][5]["nameRedacted"] is True
    assert payload["sources"][6]["nameRedacted"] is False
    assert payload["sources"][7]["nameRedacted"] is True
    assert payload["sources"][6]["sourceType"] == "database"
    assert payload["sources"][6]["confidence"] == 0.42
    assert payload["sources"][6]["freshness"] == "2026-01-01"
    assert "table" not in payload["sources"][3]["metadata"]
    assert "documentId" not in payload["sources"][4]["metadata"]
    assert "table" not in payload["sources"][5]["metadata"]

    detail_payload = (
        TestClient(app)
        .get(
            f"/api/v1/workspace/runs/{workspace_run.id}",
            headers=_workspace_auth_headers(),
        )
        .json()
    )
    assert [item["name"] for item in detail_payload["evidenceSources"]] == [
        "customer_accounts",
        "[REDACTED]",
        "[REDACTED]",
        "[REDACTED]",
        "[REDACTED]",
        "[REDACTED]",
        "Analytics database",
        "[REDACTED]",
    ]


async def test_record_evidence_source_uses_raw_sensitive_metadata_to_redact_source_name(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    await WorkspaceRunService.record_evidence_source(
        async_session,
        current_user,
        workspace_run.id,
        source_type="database",
        name="CRM",
        metadata={"sequence": 1, "chainOfThought": "private reasoning", "database": "crm"},
    )

    source = (
        await async_session.exec(
            select(WorkspaceEvidenceSource).where(WorkspaceEvidenceSource.run_id == workspace_run.id)
        )
    ).one()
    assert source.name == "CRM"
    assert source.metadata_json == {"sequence": 1, "database": "crm", "restrictedName": True}

    event = (
        await async_session.exec(
            select(WorkspaceRunEvent).where(WorkspaceRunEvent.event_type == "evidence.source.created")
        )
    ).one()
    serialized_event = json.dumps(event.payload_json)
    assert "chainOfThought" not in serialized_event
    assert "private reasoning" not in serialized_event
    assert event.payload_json["metadata"].get("database") is None

    app = _workspace_test_app(current_user=current_user, session=async_session)
    response = TestClient(app).get(
        f"/api/v1/workspace/runs/{workspace_run.id}/evidence",
        headers=_workspace_auth_headers(),
    )
    assert response.status_code == 200
    source_payload = response.json()["sources"][0]
    assert source_payload["name"] == "[REDACTED]"
    assert source_payload["nameRedacted"] is True
    assert "database" not in source_payload["metadata"]


async def test_record_guardrail_decision_redacts_prompt_label_boundaries_and_keeps_policy_ids_separate(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    await WorkspaceRunService.record_guardrail_decision(
        async_session,
        current_user,
        workspace_run.id,
        tool_name="tool_guard",
        status="blocked",
        message="Blocked prompt:<secret payroll request>",
        policy_name="Shared policy name",
        policy_id="policy-a",
    )
    await WorkspaceRunService.record_guardrail_decision(
        async_session,
        current_user,
        workspace_run.id,
        tool_name="tool_guard",
        status="allowed",
        message="Blocked user prompt=<secret customer request>",
        policy_name="Shared policy name",
        policy_id="policy-b",
    )

    checks = (
        await async_session.exec(select(WorkspaceGuardrailCheck).order_by(WorkspaceGuardrailCheck.created_at))
    ).all()
    guardrail_events = (await async_session.exec(select(WorkspaceGuardrailEvent))).all()
    run_events = (
        await async_session.exec(
            select(WorkspaceRunEvent)
            .where(WorkspaceRunEvent.event_type == "guardrail.check.updated")
            .order_by(WorkspaceRunEvent.sequence)
        )
    ).all()

    assert len(checks) == 2
    assert {check.metadata_json["policy_id"] for check in checks} == {"policy-a", "policy-b"}
    assert {check.status for check in checks} == {"failed", "pass"}
    assert len({event.check_id for event in guardrail_events}) == 2
    assert all("secret" not in event.message for event in guardrail_events)
    assert all("secret" not in event.payload_json["message"] for event in run_events)


async def test_record_evidence_source_drops_non_finite_confidence_and_nested_freshness(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    await WorkspaceRunService.record_evidence_source(
        async_session,
        current_user,
        workspace_run.id,
        source_type="document",
        name="Malformed metadata",
        confidence=float("inf"),
        metadata={"confidence": "NaN", "freshness": {"token": "secret", "asOf": "2026-01-01"}},
    )

    source = (await async_session.exec(select(WorkspaceEvidenceSource))).one()
    run_event = (await async_session.exec(select(WorkspaceRunEvent))).one()

    assert source.confidence is None
    assert source.freshness is None
    assert "confidence" not in (source.metadata_json or {})
    assert "freshness" not in (source.metadata_json or {})
    assert "secret" not in str(run_event.payload_json)


async def test_runtime_workspace_writers_return_404_for_foreign_run(
    async_session: AsyncSession,
    current_user: User,
    foreign_workspace_run: WorkspaceRun,
) -> None:
    with pytest.raises(HTTPException) as exc_info:
        await WorkspaceRunService.record_evidence_source(
            async_session,
            current_user,
            foreign_workspace_run.id,
            source_type="document",
            name="foreign",
        )

    assert exc_info.value.status_code == status.HTTP_404_NOT_FOUND


@pytest.fixture
async def workspace_run_with_missing_optional_fields(
    async_session: AsyncSession, owned_flow: Flow, current_user: User
) -> WorkspaceRun:
    now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    run = WorkspaceRun(
        flow_id=owned_flow.id,
        title="",
        status=WorkspaceRunStatus.PENDING,
        tenant_id=None,
        environment=None,
        scope=None,
        created_by=current_user.id,
        created_at=now,
        updated_at=now,
        started_at=None,
        metadata_json=None,
    )
    await _persist(async_session, run)
    return run


def test_get_workspace_run_detail_missing_optional_fields_use_safe_fallbacks(
    async_session: AsyncSession,
    current_user: User,
    workspace_run_with_missing_optional_fields: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run_with_missing_optional_fields.id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["title"] == "Untitled run"
    assert payload["agentName"] == "—"
    assert payload["agentPath"] == "—"
    assert payload["tenant"] == "—"
    assert payload["initiatedBy"] == str(current_user.id)
    assert payload["display"]["environmentChipText"] == "—"
    assert payload["display"]["scopeChipText"] == "—"
    assert payload["display"]["tenantChipText"] == "—"
    assert payload["display"]["topBarTitle"] == "Untitled run"
    assert payload["display"]["runHeaderChipValues"]["path"] == "—"
    assert payload["stages"] == []
    assert payload["plan"] == []
    assert payload["toolChoices"] == []
    assert payload["metrics"] == []
    assert payload["events"] == []
    assert payload["guardrailChecks"] == []
    assert payload["guardrailEvents"] == []
    assert payload["evidenceSources"] == []
    assert payload["traceEvents"] == []
    assert payload["memoryLedger"] == []
    assert payload["opsEvalMetrics"] == []
    assert payload["latencySamples"] == []


def test_get_workspace_run_detail_response_status_is_frontend_lifecycle_value(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run.id}")

    assert response.status_code == 200
    assert response.json()["status"] in {"PENDING", "RUNNING", "BLOCKED", "COMPLETED", "FAILED"}


def test_get_workspace_run_detail_invalid_uuid_path_returns_validation_error(
    async_session: AsyncSession,
    current_user: User,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get("/api/v1/workspace/runs/not-a-uuid")

    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "uuid_parsing"


async def test_get_workspace_run_memory_returns_ledger_for_owned_run(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    visible_entry = WorkspaceMemoryEntry(
        run_id=workspace_run.id,
        scope="user",
        key="preferred_customer",
        value="acme",
        operation="write",
        rollback_allowed=True,
    )
    await _persist(async_session, visible_entry)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run.id}/memory")

    assert response.status_code == 200
    payload = response.json()
    assert payload["items"] == [
        {
            "id": str(visible_entry.id),
            "scope": "user",
            "operation": "write",
            "key": "preferred_customer",
            "value": "acme",
            "redactedValue": None,
            "reason": None,
            "expiry": None,
            "rollbackAllowed": True,
            "createdAt": payload["items"][0]["createdAt"],
            "traceEventId": None,
        }
    ]


async def test_get_workspace_run_memory_redacts_secret_like_source(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    source_values = [
        "https://storage.example/object?token=hidden-token&signature=hidden-signature",
        "https://user:password@example.com/object",
        "s3://access:secret@bucket/key",
    ]
    entries = [
        WorkspaceMemoryEntry(
            run_id=workspace_run.id,
            scope="run",
            key=f"memory_smoke_code_{index}",
            value="ORCHID-731",
            operation="store",
            metadata_json={"source": source_value},
        )
        for index, source_value in enumerate(source_values)
    ]
    await _persist(async_session, *entries)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run.id}/memory")

    assert response.status_code == 200
    payload = response.json()
    assert [item["source"] for item in payload["items"]] == ["[REDACTED]"] * len(source_values)
    for secret_value in ("hidden-token", "hidden-signature", "password", "access", "secret"):
        assert secret_value not in str(payload)


async def test_get_workspace_run_memory_redacts_sensitive_value(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    sensitive_entries = _sensitive_memory_entries(workspace_run.id)
    await _persist(async_session, *sensitive_entries)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run.id}/memory")

    assert response.status_code == 200
    payload = response.json()
    assert len(payload["items"]) == len(sensitive_entries)
    assert all(item["value"] is None for item in payload["items"])
    assert all(item["redactedValue"] == "[REDACTED]" for item in payload["items"])
    _assert_response_does_not_expose_sensitive_strings(payload)


async def test_get_workspace_run_memory_tenant_scope_requires_elevated_permission(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    workspace_run.scope = "tenant"
    tenant_entry = WorkspaceMemoryEntry(
        run_id=workspace_run.id,
        scope="tenant",
        key="tenant_preference",
        value="acme-enterprise",
    )
    await _persist(async_session, workspace_run, tenant_entry)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run.id}/memory")

    assert response.status_code == 403
    assert response.json() == {"detail": "Memory scope access is not permitted"}


async def test_get_workspace_run_memory_tenant_scope_allows_matching_elevated_user(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    object.__setattr__(current_user, "tenant_id", "tenant-a")
    object.__setattr__(current_user, "permissions", ["workspace:tenant_memory:read"])
    workspace_run.scope = "tenant"
    tenant_entry = WorkspaceMemoryEntry(
        run_id=workspace_run.id,
        scope="tenant",
        key="tenant_preference",
        value="acme-enterprise",
    )
    await _persist(async_session, workspace_run, tenant_entry)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run.id}/memory")

    assert response.status_code == 200
    assert response.json()["items"][0]["value"] == "acme-enterprise"


async def test_get_workspace_run_memory_foreign_run_returns_not_found_without_leaking_existence(
    async_session: AsyncSession,
    current_user: User,
    foreign_workspace_run: WorkspaceRun,
):
    sensitive_entry = WorkspaceMemoryEntry(
        run_id=foreign_workspace_run.id,
        scope="user",
        key="private_prompt",
        value="private prompt text",
        metadata_json={"restricted": True},
    )
    await _persist(async_session, sensitive_entry)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{foreign_workspace_run.id}/memory")

    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found"}
    _assert_response_does_not_expose_sensitive_strings(response.json())


async def test_rollback_workspace_memory_allowed_entry_creates_rollback_event(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    memory_entry = WorkspaceMemoryEntry(
        run_id=workspace_run.id,
        scope="user",
        key="preferred_customer",
        value="acme",
        operation="write",
        rollback_allowed=True,
    )
    await _persist(async_session, memory_entry)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/runs/{workspace_run.id}/memory/{memory_entry.id}/rollback",
        json={"reason": "Undo stale customer memory"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["runId"] == str(workspace_run.id)
    assert payload["memoryEntryId"] == str(memory_entry.id)
    assert payload["rolledBack"] is True
    assert payload["operation"] == "rollback"
    assert payload["key"] == "preferred_customer"
    assert payload["value"] == "acme"
    assert payload["reason"] == "Undo stale customer memory"

    events = (
        await async_session.exec(
            select(WorkspaceRunEvent)
            .where(WorkspaceRunEvent.run_id == workspace_run.id)
            .where(WorkspaceRunEvent.event_type == "memory.rollback.created")
        )
    ).all()
    assert len(events) == 1
    assert events[0].payload_json == {
        "memory_entry_id": str(memory_entry.id),
        "rollback_entry_id": payload["id"],
        "reason": "Undo stale customer memory",
    }


async def test_rollback_workspace_memory_not_allowed_returns_bad_request_or_forbidden(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    memory_entry = WorkspaceMemoryEntry(
        run_id=workspace_run.id,
        scope="user",
        key="preferred_customer",
        value="acme",
        operation="write",
        rollback_allowed=False,
    )
    await _persist(async_session, memory_entry)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/runs/{workspace_run.id}/memory/{memory_entry.id}/rollback",
        json={"reason": "Undo stale customer memory"},
    )

    assert response.status_code in {400, 403}
    assert response.json()["detail"] in {
        "Memory entry rollback is not allowed",
        "Memory rollback is not permitted for this scope",
    }


async def test_rollback_workspace_memory_foreign_entry_returns_not_found_without_leaking_existence(
    async_session: AsyncSession,
    current_user: User,
    foreign_owned_workspace_run_on_owned_flow: WorkspaceRun,
):
    foreign_entry = WorkspaceMemoryEntry(
        run_id=foreign_owned_workspace_run_on_owned_flow.id,
        scope="user",
        key="raw_tool_payload",
        value="raw tool payload secret",
        operation="write",
        rollback_allowed=True,
        metadata_json={"restricted": True},
    )
    await _persist(async_session, foreign_entry)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/runs/{foreign_owned_workspace_run_on_owned_flow.id}/memory/{foreign_entry.id}/rollback",
        json={"reason": "Should not reveal foreign entry"},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found"}
    _assert_response_does_not_expose_sensitive_strings(response.json())


async def test_rollback_workspace_memory_invalid_body_returns_validation_error(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    memory_entry = WorkspaceMemoryEntry(
        run_id=workspace_run.id,
        scope="user",
        key="preferred_customer",
        value="acme",
        operation="write",
        rollback_allowed=True,
    )
    await _persist(async_session, memory_entry)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/runs/{workspace_run.id}/memory/{memory_entry.id}/rollback",
        json={"reason": ""},
    )

    assert response.status_code == 422


async def test_rollback_workspace_memory_missing_body_returns_validation_error(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    memory_entry = WorkspaceMemoryEntry(
        run_id=workspace_run.id,
        scope="user",
        key="preferred_customer",
        value="acme",
        operation="write",
        rollback_allowed=True,
    )
    await _persist(async_session, memory_entry)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/runs/{workspace_run.id}/memory/{memory_entry.id}/rollback",
    )

    assert response.status_code == 422


async def test_export_workspace_memory_redacts_restricted_values(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    workspace_run.scope = "user"
    workspace_run.metadata_json = {**(workspace_run.metadata_json or {}), "allow_memory_export": True}
    sensitive_entries = _sensitive_memory_entries(workspace_run.id)
    await _persist(async_session, workspace_run, *sensitive_entries)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run.id}/memory/export")

    assert response.status_code == 200
    payload = response.json()
    assert payload["runId"] == str(workspace_run.id)
    assert payload["format"] == "json"
    assert len(payload["memory"]) == len(sensitive_entries)
    assert all(item["value"] is None for item in payload["memory"])
    assert all(item["redactedValue"] == "[REDACTED]" for item in payload["memory"])
    _assert_response_does_not_expose_sensitive_strings(payload)


async def test_export_workspace_memory_writes_audit_event(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    workspace_run.scope = "user"
    workspace_run.metadata_json = {**(workspace_run.metadata_json or {}), "allow_memory_export": True}
    memory_entry = WorkspaceMemoryEntry(
        run_id=workspace_run.id,
        scope="user",
        key="preferred_customer",
        value="acme",
        operation="write",
        rollback_allowed=True,
    )
    await _persist(async_session, workspace_run, memory_entry)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run.id}/memory/export")

    assert response.status_code == 200
    event = (
        await async_session.exec(
            select(WorkspaceRunEvent)
            .where(WorkspaceRunEvent.run_id == workspace_run.id)
            .where(WorkspaceRunEvent.event_type == "memory.exported")
        )
    ).one()
    assert event.actor == "user"
    assert event.payload_json == {"format": "json", "entry_count": 1, "sanitized": True}


async def test_export_workspace_memory_unsupported_format_returns_validation_error(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    workspace_run.scope = "user"
    workspace_run.metadata_json = {**(workspace_run.metadata_json or {}), "allow_memory_export": True}
    await _persist(async_session, workspace_run)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(
        f"/api/v1/workspace/runs/{workspace_run.id}/memory/export",
        params={"format": "csv"},
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid export format. Allowed: json"}


async def test_get_workspace_run_ops_returns_eval_metrics_with_statuses(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    first_recorded_at = datetime(2026, 1, 1, 14, 22, 8, tzinfo=timezone.utc)
    second_recorded_at = datetime(2026, 1, 1, 14, 22, 9, tzinfo=timezone.utc)
    metrics = [
        WorkspaceOpsMetric(
            run_id=workspace_run.id,
            name="answer.faithfulness",
            value=0.94,
            status="pass",
            recorded_at=first_recorded_at,
            metadata_json={"type": "eval", "threshold": 0.85},
        ),
        WorkspaceOpsMetric(
            run_id=workspace_run.id,
            name="loop_detector",
            value=0,
            status="ignored-for-tone",
            recorded_at=first_recorded_at,
            metadata_json={"type": "signal", "label": "Loop detector", "displayValue": "quiet", "tone": "success"},
        ),
        WorkspaceOpsMetric(run_id=workspace_run.id, name="latency_p50_ms", value=210, recorded_at=first_recorded_at),
        WorkspaceOpsMetric(run_id=workspace_run.id, name="latency_p95_ms", value=370, recorded_at=first_recorded_at),
        WorkspaceOpsMetric(
            run_id=workspace_run.id,
            name="regression_open_count",
            value=3,
            recorded_at=second_recorded_at,
            metadata_json={"trendPoints": [34, 21, 13]},
        ),
    ]
    await _persist(async_session, *metrics)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run.id}/ops")

    assert response.status_code == 200
    payload = response.json()
    assert len(payload["items"]) == 5
    assert payload["opsEvalMetrics"] == [
        {
            "id": str(metrics[0].id),
            "name": "answer.faithfulness",
            "score": 0.94,
            "threshold": 0.85,
            "status": "pass",
        }
    ]
    assert payload["opsSignals"] == [
        {"id": str(metrics[1].id), "label": "Loop detector", "value": "quiet", "tone": "success"}
    ]
    assert payload["latencySamples"] == [
        {"timestamp": payload["latencySamples"][0]["timestamp"], "p50Ms": 210.0, "p95Ms": 370.0}
    ]
    assert payload["regressionWatch"] == {
        "openCount": 3,
        "label": "open vs last release",
        "trendPoints": [34.0, 21.0, 13.0],
    }
    assert payload["computedAt"] == second_recorded_at.replace(tzinfo=None).isoformat()


async def test_get_workspace_run_ops_returns_empty_arrays_without_metrics(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run.id}/ops")

    assert response.status_code == 200
    payload = response.json()
    assert payload["items"] == []
    assert payload["opsEvalMetrics"] == []
    assert payload["opsSignals"] == []
    assert payload["latencySamples"] == []
    assert payload["regressionWatch"] == {"openCount": 0, "label": "open vs last release", "trendPoints": []}
    assert payload["computedAt"] is None


async def test_get_workspace_run_ops_foreign_run_returns_not_found_without_leaking_existence(
    async_session: AsyncSession,
    current_user: User,
    foreign_workspace_run: WorkspaceRun,
):
    metric = WorkspaceOpsMetric(
        run_id=foreign_workspace_run.id,
        name="private_prompt_eval",
        value=0.2,
        status="private prompt text",
        metadata_json={"type": "eval", "threshold": 0.8, "rawToolPayload": "raw tool payload secret"},
    )
    await _persist(async_session, metric)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{foreign_workspace_run.id}/ops")

    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found"}
    _assert_response_does_not_expose_sensitive_strings(response.json())


async def test_get_workspace_run_ops_uses_metric_status_not_metric_name_for_tone(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    metric = WorkspaceOpsMetric(
        run_id=workspace_run.id,
        name="warning_named_metric",
        value=0.98,
        status="pass",
        metadata_json={"type": "eval", "threshold": 0.9},
    )
    await _persist(async_session, metric)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run.id}/ops")

    assert response.status_code == 200
    assert response.json()["opsEvalMetrics"] == [
        {
            "id": str(metric.id),
            "name": "warning_named_metric",
            "score": 0.98,
            "threshold": 0.9,
            "status": "pass",
        }
    ]


async def test_list_workspace_runs_returns_owned_flow_runs_with_cursor(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    runs = []
    for index in range(3):
        run = _workspace_run(owned_flow, created_by=current_user.id, title=f"Workspace page run {index}")
        run.created_at = datetime(2026, 1, index + 1, 12, 0, tzinfo=timezone.utc)
        run.updated_at = run.created_at
        runs.append(run)
    async_session.add_all(runs)
    await async_session.commit()

    app = _workspace_test_app(current_user=current_user, session=async_session)
    response = TestClient(app).get(f"/api/v1/workspace/flows/{owned_flow.id}/runs", params={"limit": 2})

    assert response.status_code == 200
    payload = response.json()
    assert [item["title"] for item in payload["items"]] == ["Workspace page run 2", "Workspace page run 1"]
    assert payload["nextCursor"]

    next_response = TestClient(app).get(
        f"/api/v1/workspace/flows/{owned_flow.id}/runs",
        params={"limit": 2, "cursor": payload["nextCursor"]},
    )

    assert next_response.status_code == 200
    next_payload = next_response.json()
    assert [item["title"] for item in next_payload["items"]] == ["Workspace page run 0"]
    assert next_payload["nextCursor"] is None


async def test_list_workspace_runs_filters_by_query_and_status(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    matching_run = _workspace_run(owned_flow, created_by=current_user.id, title="Revenue investigation")
    matching_run.status = WorkspaceRunStatus.COMPLETED
    other_run = _workspace_run(owned_flow, created_by=current_user.id, title="Support investigation")
    other_run.status = WorkspaceRunStatus.RUNNING
    async_session.add_all([matching_run, other_run])
    await async_session.commit()

    app = _workspace_test_app(current_user=current_user, session=async_session)
    response = TestClient(app).get(
        f"/api/v1/workspace/flows/{owned_flow.id}/runs",
        params={"q": "Revenue", "status": "completed"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert [item["id"] for item in payload["items"]] == [str(matching_run.id)]


async def test_list_workspace_runs_foreign_flow_returns_not_found_without_leaking_existence(
    async_session: AsyncSession,
    current_user: User,
    foreign_flow: Flow,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/flows/{foreign_flow.id}/runs")

    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found"}


def _workspace_message(
    flow: Flow,
    current_user: User,
    *,
    session_id: str = "workspace-message-session",
    timestamp: datetime | None = None,
) -> MessageTable:
    return MessageTable(
        flow_id=flow.id,
        session_id=session_id,
        sender="User",
        sender_name="Workspace User",
        text="Workspace message",
        timestamp=timestamp or datetime(2026, 1, 2, 12, 0, tzinfo=timezone.utc),
        session_metadata={"user_id": str(current_user.id)},
    )


async def test_list_workspace_sessions_empty_owned_flow_returns_default_session(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/flows/{owned_flow.id}/sessions")

    assert response.status_code == 200
    payload = response.json()
    assert payload["items"][0]["title"] == "Default Session"
    assert payload["items"][0]["runId"] is None
    assert payload["nextCursor"] is None


async def test_list_workspace_sessions_returns_message_only_session_with_messages(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    message = _workspace_message(owned_flow, current_user, session_id="message-only-session")
    await _persist(async_session, message)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(
        f"/api/v1/workspace/flows/{owned_flow.id}/sessions",
        params={"q": "message-only-session"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["items"] == [
        {
            "id": "message-only-session",
            "title": "message-only-session",
            "hasMessages": True,
            "runId": None,
            "status": None,
            "agentName": "—",
            "updatedAt": "2026-01-02T12:00:00",
            "timeLabel": _expected_workspace_time_label(datetime(2026, 1, 2, 12, 0, tzinfo=timezone.utc)),
            "isDefault": False,
        }
    ]


async def test_list_workspace_sessions_returns_run_backed_session_fields(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    run = _workspace_run(owned_flow, created_by=current_user.id, title="Run-backed session")
    run.session_id = "run-backed-session"
    run.status = WorkspaceRunStatus.BLOCKED
    await _persist(async_session, run)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(
        f"/api/v1/workspace/flows/{owned_flow.id}/sessions",
        params={"q": "run-backed-session"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["items"] == [
        {
            "id": "run-backed-session",
            "title": "Run-backed session",
            "hasMessages": False,
            "runId": str(run.id),
            "status": "BLOCKED",
            "agentName": "Revenue agent",
            "updatedAt": "2026-01-01T12:00:00",
            "timeLabel": _expected_workspace_time_label(datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)),
            "isDefault": False,
        }
    ]


async def test_list_workspace_sessions_merges_message_and_run_duplicate_session_ids(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    run = _workspace_run(owned_flow, created_by=current_user.id, title="Merged run session")
    run.session_id = "merged-session"
    run.status = WorkspaceRunStatus.COMPLETED
    message = _workspace_message(owned_flow, current_user, session_id="merged-session")
    await _persist(async_session, run, message)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(
        f"/api/v1/workspace/flows/{owned_flow.id}/sessions",
        params={"q": "merged-session"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert len(payload["items"]) == 1
    item = payload["items"][0]
    assert item["id"] == "merged-session"
    assert item["title"] == "Merged run session"
    assert item["hasMessages"] is True
    assert item["runId"] == str(run.id)
    assert item["status"] == "COMPLETED"
    assert item["agentName"] == "Revenue agent"


async def test_workspace_run_service_is_archived_run_only_matches_boolean_true(owned_flow: Flow, current_user: User):
    archived_run = _workspace_run(owned_flow, created_by=current_user.id)
    archived_run.metadata_json = {"archived": True}
    string_archived_run = _workspace_run(owned_flow, created_by=current_user.id)
    string_archived_run.metadata_json = {"archived": "true"}
    unarchived_run = _workspace_run(owned_flow, created_by=current_user.id)
    unarchived_run.metadata_json = {"archived": False}

    assert WorkspaceRunService._is_archived_run(archived_run) is True
    assert WorkspaceRunService._is_archived_run(string_archived_run) is False
    assert WorkspaceRunService._is_archived_run(unarchived_run) is False


async def test_cancel_workspace_run_persists_run_failed_event_payload_and_stream_envelope(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    response = await WorkspaceRunService.cancel_run(
        async_session,
        current_user,
        workspace_run.id,
        WorkspaceRunCancelRequest(reason="User changed plans"),
    )

    event = (await async_session.exec(select(WorkspaceRunEvent).where(WorkspaceRunEvent.id == response.event_id))).one()

    assert event.event_type == "run.failed"
    assert event.payload_json["run_id"] == str(workspace_run.id)
    assert event.payload_json["status"] == WorkspaceRunStatus.FAILED.value
    assert event.payload_json["cancelled"] is True
    assert event.payload_json["cancelled_at"]
    assert event.payload_json["cancel_reason"] == "User changed plans"

    envelope = WorkspaceRunService._build_run_event_stream_envelope(event)

    assert envelope["event"] == "run.failed"
    assert envelope["payload"]["event_type"] == "run.failed"
    assert envelope["payload"]["payload"] == event.payload_json


async def test_cancel_workspace_run_omits_blank_cancel_reason_from_event_payload(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    response = await WorkspaceRunService.cancel_run(
        async_session,
        current_user,
        workspace_run.id,
        WorkspaceRunCancelRequest(reason="   "),
    )

    event = (await async_session.exec(select(WorkspaceRunEvent).where(WorkspaceRunEvent.id == response.event_id))).one()

    assert event.event_type == "run.failed"
    assert event.payload_json["status"] == WorkspaceRunStatus.FAILED.value
    assert event.payload_json["cancelled"] is True
    assert "cancel_reason" not in event.payload_json


async def test_list_workspace_sessions_excludes_archived_runs(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    archived_run = _workspace_run(owned_flow, created_by=current_user.id, title="Archived session")
    archived_run.session_id = "archived-session"
    archived_run.metadata_json = {**(archived_run.metadata_json or {}), "archived": True}
    visible_run = _workspace_run(owned_flow, created_by=current_user.id, title="Visible session")
    visible_run.session_id = "visible-session"
    await _persist(async_session, archived_run, visible_run)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/flows/{owned_flow.id}/sessions")

    assert response.status_code == 200
    session_ids = [item["id"] for item in response.json()["items"]]
    assert "archived-session" not in session_ids
    assert "visible-session" in session_ids


async def test_list_workspace_sessions_does_not_resurrect_archived_run_session_from_messages(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    archived_run = _workspace_run(owned_flow, created_by=current_user.id, title="Archived with message")
    archived_run.session_id = "archived-with-message-session"
    archived_run.metadata_json = {**(archived_run.metadata_json or {}), "archived": True}
    message = _workspace_message(owned_flow, current_user, session_id="archived-with-message-session")
    visible_message = _workspace_message(owned_flow, current_user, session_id="visible-message-session")
    await _persist(async_session, archived_run, message, visible_message)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/flows/{owned_flow.id}/sessions")

    assert response.status_code == 200
    session_ids = [item["id"] for item in response.json()["items"]]
    assert "archived-with-message-session" not in session_ids
    assert "visible-message-session" in session_ids


async def test_list_workspace_sessions_default_session_is_first(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    run = _workspace_run(owned_flow, created_by=current_user.id, title="Recent run session")
    run.session_id = "recent-run-session"
    run.updated_at = datetime(2026, 1, 3, 12, 0, tzinfo=timezone.utc)
    message = _workspace_message(
        owned_flow,
        current_user,
        session_id="recent-message-session",
        timestamp=datetime(2026, 1, 4, 12, 0, tzinfo=timezone.utc),
    )
    await _persist(async_session, run, message)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/flows/{owned_flow.id}/sessions")

    assert response.status_code == 200
    payload = response.json()
    assert payload["items"][0]["title"] == "Default Session"
    assert payload["items"][0]["isDefault"] is True


@pytest.mark.parametrize("query", ["Executive Briefing", "Revenue agent", "session-filter-id"])
async def test_list_workspace_sessions_query_filters_by_run_title_agent_name_and_session_id(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
    query: str,
):
    matching_run = _workspace_run(owned_flow, created_by=current_user.id, title="Executive Briefing")
    matching_run.session_id = "session-filter-id"
    other_run = _workspace_run(owned_flow, created_by=current_user.id, title="Support Follow-up")
    other_run.session_id = "other-session-id"
    other_run.metadata_json = {"agentName": "Support agent"}
    async_session.add_all([matching_run, other_run])
    await async_session.commit()
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(
        f"/api/v1/workspace/flows/{owned_flow.id}/sessions",
        params={"q": query},
    )

    assert response.status_code == 200
    payload = response.json()
    assert [item["id"] for item in payload["items"]] == ["session-filter-id"]


async def test_list_workspace_sessions_status_filter_keeps_default_and_matching_runs_without_messages(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    matching_run = _workspace_run(owned_flow, created_by=current_user.id, title="Completed run session")
    matching_run.session_id = "completed-run-session"
    matching_run.status = WorkspaceRunStatus.COMPLETED
    other_run = _workspace_run(owned_flow, created_by=current_user.id, title="Running run session")
    other_run.session_id = "running-run-session"
    other_run.status = WorkspaceRunStatus.RUNNING
    message = _workspace_message(owned_flow, current_user, session_id="message-only-while-filtering")
    await _persist(async_session, matching_run, other_run, message)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(
        f"/api/v1/workspace/flows/{owned_flow.id}/sessions",
        params={"status": "completed"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert [item["id"] for item in payload["items"]] == ["default-session", "completed-run-session"]
    assert payload["items"][0]["isDefault"] is True
    assert payload["items"][1]["status"] == "COMPLETED"


async def test_list_workspace_sessions_foreign_flow_returns_not_found_without_leaking_existence(
    async_session: AsyncSession,
    current_user: User,
    foreign_flow: Flow,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/flows/{foreign_flow.id}/sessions")

    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found"}


async def test_list_workspace_sessions_matches_run_list_filters_and_status_normalization(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    matching_run = _workspace_run(owned_flow, created_by=current_user.id, title="Revenue session")
    matching_run.session_id = "workspace-session-revenue"
    matching_run.status = WorkspaceRunStatus.COMPLETED
    other_run = _workspace_run(owned_flow, created_by=current_user.id, title="Support session")
    other_run.session_id = "workspace-session-support"
    other_run.status = WorkspaceRunStatus.FAILED
    async_session.add_all([matching_run, other_run])
    await async_session.commit()

    app = _workspace_test_app(current_user=current_user, session=async_session)
    response = TestClient(app).get(
        f"/api/v1/workspace/flows/{owned_flow.id}/sessions",
        params=[("q", "Revenue"), ("status", "completed"), ("status", "running")],
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["items"] == [
        {
            "id": "workspace-session-revenue",
            "title": "Revenue session",
            "hasMessages": False,
            "runId": str(matching_run.id),
            "status": "COMPLETED",
            "agentName": "Revenue agent",
            "updatedAt": "2026-01-01T12:00:00Z",
            "timeLabel": _expected_workspace_time_label(datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)),
            "isDefault": False,
        }
    ]
    assert payload["nextCursor"] is None


async def test_rename_workspace_session_updates_latest_run_title_without_changing_session_id(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    older_run = _workspace_run(owned_flow, created_by=current_user.id, title="Older title")
    older_run.session_id = "rename-run-session"
    older_run.updated_at = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    latest_run = _workspace_run(owned_flow, created_by=current_user.id, title="Latest title")
    latest_run.session_id = "rename-run-session"
    latest_run.updated_at = datetime(2026, 1, 2, 12, 0, tzinfo=timezone.utc)
    await _persist(async_session, older_run, latest_run)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).patch(
        f"/api/v1/workspace/flows/{owned_flow.id}/sessions/rename-run-session",
        json={"title": "Renamed workspace session"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["id"] == "rename-run-session"
    assert payload["title"] == "Renamed workspace session"
    assert payload["runId"] == str(latest_run.id)
    await async_session.refresh(latest_run)
    await async_session.refresh(older_run)
    assert latest_run.session_id == "rename-run-session"
    assert latest_run.title == "Renamed workspace session"
    assert latest_run.metadata_json["display_title"] == "Renamed workspace session"
    assert latest_run.metadata_json["display_title_source"] == "manual"
    assert datetime.fromisoformat(latest_run.metadata_json["display_title_updated_at"]).tzinfo is not None
    assert older_run.title == "Older title"


async def test_rename_workspace_default_session_is_rejected(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).patch(
        f"/api/v1/workspace/flows/{owned_flow.id}/sessions/default-session",
        json={"title": "Not allowed"},
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Default session cannot be renamed"}


async def test_rename_workspace_unknown_and_foreign_sessions_do_not_leak(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
    another_user: User,
):
    foreign_run = _workspace_run(owned_flow, created_by=another_user.id, title="Foreign title")
    foreign_run.session_id = "foreign-session"
    await _persist(async_session, another_user, foreign_run)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    unknown_response = TestClient(app).patch(
        f"/api/v1/workspace/flows/{owned_flow.id}/sessions/unknown-session",
        json={"title": "No leak"},
    )
    foreign_response = TestClient(app).patch(
        f"/api/v1/workspace/flows/{owned_flow.id}/sessions/foreign-session",
        json={"title": "No leak"},
    )

    assert unknown_response.status_code == 404
    assert foreign_response.status_code == 404
    assert unknown_response.json() == foreign_response.json() == {"detail": "Run not found"}


async def test_rename_workspace_message_only_session_persists_display_title_in_metadata(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    message = _workspace_message(owned_flow, current_user, session_id="message-only-rename-session")
    await _persist(async_session, message)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).patch(
        f"/api/v1/workspace/flows/{owned_flow.id}/sessions/message-only-rename-session",
        json={"title": "Message title"},
    )
    list_response = TestClient(app).get(
        f"/api/v1/workspace/flows/{owned_flow.id}/sessions",
        params={"q": "Message title"},
    )

    assert response.status_code == 200
    assert response.json()["title"] == "Message title"
    await async_session.refresh(message)
    assert message.session_metadata["display_title"] == "Message title"
    assert message.session_metadata["display_title_source"] == "manual"
    assert datetime.fromisoformat(message.session_metadata["display_title_updated_at"]).tzinfo is not None
    assert list_response.status_code == 200
    assert [item["id"] for item in list_response.json()["items"]] == ["message-only-rename-session"]


async def test_delete_workspace_run_backed_session_archives_and_list_sessions_excludes_it(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    run = _workspace_run(owned_flow, created_by=current_user.id, title="Archive me")
    run.session_id = "archive-session"
    await _persist(async_session, run)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).delete(f"/api/v1/workspace/flows/{owned_flow.id}/sessions/archive-session")
    list_response = TestClient(app).get(
        f"/api/v1/workspace/flows/{owned_flow.id}/sessions",
        params={"q": "archive-session"},
    )

    assert response.status_code == 204
    await async_session.refresh(run)
    assert run.session_id == "archive-session"
    assert run.metadata_json["archived"] is True
    assert run.metadata_json["archived_by"] == str(current_user.id)
    assert list_response.status_code == 200
    assert list_response.json()["items"] == []


async def test_delete_workspace_message_only_session_removes_owned_messages_idempotently(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    message = _workspace_message(owned_flow, current_user, session_id="delete-message-session")
    await _persist(async_session, message)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    first_response = TestClient(app).delete(f"/api/v1/workspace/flows/{owned_flow.id}/sessions/delete-message-session")
    second_response = TestClient(app).delete(f"/api/v1/workspace/flows/{owned_flow.id}/sessions/delete-message-session")
    remaining_message_count = (
        await async_session.exec(
            select(func.count())
            .select_from(MessageTable)
            .where(MessageTable.flow_id == owned_flow.id)
            .where(MessageTable.session_id == "delete-message-session")
        )
    ).one()

    assert first_response.status_code == 204
    assert second_response.status_code == 204
    assert remaining_message_count == 0


async def test_delete_workspace_default_session_keeps_default_list_item(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    message = _workspace_message(owned_flow, current_user, session_id="default-session")
    run = _workspace_run(owned_flow, created_by=current_user.id, title="Default backed run")
    run.session_id = "default-session"
    await _persist(async_session, message, run)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).delete(f"/api/v1/workspace/flows/{owned_flow.id}/sessions/default-session")
    list_response = TestClient(app).get(f"/api/v1/workspace/flows/{owned_flow.id}/sessions")

    assert response.status_code == 204
    assert list_response.status_code == 200
    payload = list_response.json()
    await async_session.refresh(run)
    assert run.metadata_json["archived"] is True
    assert payload["items"] == [
        {
            "id": "default-session",
            "title": "Default Session",
            "hasMessages": False,
            "runId": None,
            "status": None,
            "agentName": "—",
            "updatedAt": None,
            "timeLabel": "—",
            "isDefault": True,
        }
    ]


async def test_create_workspace_run_persists_owned_flow_run(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/flows/{owned_flow.id}/runs",
        json={
            "title": "Created workspace run",
            "tenantId": "tenant-a",
            "environment": "prod",
            "scope": "tenant",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["flowId"] == str(owned_flow.id)
    assert payload["createdBy"] == str(current_user.id)
    assert payload["title"] == "Created workspace run"
    assert payload["status"] == "PENDING"
    assert payload["tenantId"] is None
    assert payload["environment"] == "prod"
    assert payload["scope"] == "user"

    stored = await async_session.get(WorkspaceRun, UUID(payload["id"]))
    assert stored is not None
    assert stored.created_by == current_user.id
    assert stored.metadata_json is None


async def test_create_workspace_run_uses_client_session_id(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)
    session_id = "local-workspace-session-test"

    response = TestClient(app).post(
        f"/api/v1/workspace/flows/{owned_flow.id}/runs",
        json={"title": "Client session workspace run", "sessionId": session_id},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["sessionId"] == session_id

    stored = await async_session.get(WorkspaceRun, UUID(payload["id"]))
    assert stored is not None
    assert stored.session_id == session_id


async def test_create_workspace_run_without_session_id_preserves_generated_session_id(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/flows/{owned_flow.id}/runs",
        json={"title": "Generated session workspace run"},
    )

    assert response.status_code == 200
    payload = response.json()
    expected_session_id = f"workspace-run-{payload['id']}"
    assert payload["sessionId"] == expected_session_id

    stored = await async_session.get(WorkspaceRun, UUID(payload["id"]))
    assert stored is not None
    assert stored.session_id == expected_session_id


async def test_create_workspace_run_with_initial_message_uses_selected_session_id_for_message_and_event(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)
    session_id = "local-workspace-session-test"

    response = TestClient(app).post(
        f"/api/v1/workspace/flows/{owned_flow.id}/runs",
        json={
            "title": "Initial message workspace run",
            "initialMessage": "Start the analysis",
            "sessionId": session_id,
            "files": ["evidence.txt"],
            "evidenceScopeId": "123e4567-e89b-12d3-a456-426614174000",
            "agentName": "finance_sql_agent",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["sessionId"] == session_id

    stored = await async_session.get(WorkspaceRun, UUID(payload["id"]))
    assert stored is not None
    assert stored.session_id == session_id

    events = (
        await async_session.exec(
            select(WorkspaceRunEvent).where(WorkspaceRunEvent.run_id == stored.id).order_by(WorkspaceRunEvent.sequence)
        )
    ).all()
    event_types = [event.event_type for event in events]
    assert "message.created" in event_types

    message_created_event = next(event for event in events if event.event_type == "message.created")
    message_id = UUID(message_created_event.payload_json["message_id"])
    stored_message = await async_session.get(MessageTable, message_id)
    assert stored_message is not None
    assert stored_message.id == message_id
    assert stored_message.session_id == session_id
    assert stored_message.flow_id == stored.flow_id
    assert stored_message.files == ["evidence.txt"]
    assert stored_message.session_metadata == {
        "workspace_run_id": str(stored.id),
        "user_id": str(current_user.id),
        "evidence_scope_id": "123e4567-e89b-12d3-a456-426614174000",
        "agent_name": "finance_sql_agent",
    }
    assert message_created_event.payload_json == {
        "message_id": str(stored_message.id),
        "flow_id": str(stored_message.flow_id),
        "session_id": session_id,
        "workspace_run_id": str(stored.id),
        "files_count": 1,
        "evidence_scope_id": "123e4567-e89b-12d3-a456-426614174000",
        "agent_name": "finance_sql_agent",
        "text_length": len("Start the analysis"),
    }


async def test_create_workspace_run_records_session_promoted_and_run_created_events(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/flows/{owned_flow.id}/runs",
        json={"title": "Evented workspace run"},
    )

    assert response.status_code == 200
    run_id = UUID(response.json()["id"])
    events = (
        await async_session.exec(
            select(WorkspaceRunEvent).where(WorkspaceRunEvent.run_id == run_id).order_by(WorkspaceRunEvent.sequence)
        )
    ).all()

    assert [event.event_type for event in events] == ["session.promoted", "run.created"]


@pytest.mark.parametrize("session_id", ["", "   ", "x" * 256, "session/id", "session id", "session@id"])
async def test_create_workspace_run_rejects_invalid_session_id(
    async_session: AsyncSession,
    current_user: User,
    owned_flow: Flow,
    session_id: str,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/flows/{owned_flow.id}/runs",
        json={"title": "Invalid session workspace run", "sessionId": session_id},
    )

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "sessionId"]


async def test_create_workspace_run_foreign_flow_returns_not_found_without_leaking_existence(
    async_session: AsyncSession,
    current_user: User,
    foreign_flow: Flow,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)
    run_count_before = (await async_session.exec(select(func.count()).select_from(WorkspaceRun))).one()
    message_count_before = (await async_session.exec(select(func.count()).select_from(MessageTable))).one()
    event_count_before = (await async_session.exec(select(func.count()).select_from(WorkspaceRunEvent))).one()

    response = TestClient(app).post(
        f"/api/v1/workspace/flows/{foreign_flow.id}/runs",
        json={
            "title": "Forbidden workspace run",
            "initialMessage": "Do not leak this message",
            "sessionId": "foreign-flow-session-test",
        },
    )

    run_count_after = (await async_session.exec(select(func.count()).select_from(WorkspaceRun))).one()
    message_count_after = (await async_session.exec(select(func.count()).select_from(MessageTable))).one()
    event_count_after = (await async_session.exec(select(func.count()).select_from(WorkspaceRunEvent))).one()

    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found"}
    assert run_count_after == run_count_before
    assert message_count_after == message_count_before
    assert event_count_after == event_count_before


async def test_update_workspace_run_updates_owned_run(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).patch(
        f"/api/v1/workspace/runs/{workspace_run.id}",
        json={
            "title": "Updated workspace run",
            "scopeLocked": True,
            "pinned": True,
            "metadata": {"source": "phase-2"},
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["id"] == str(workspace_run.id)
    assert payload["title"] == "Updated workspace run"
    assert payload["status"] == "RUNNING"

    await async_session.refresh(workspace_run)
    assert workspace_run.title == "Updated workspace run"
    assert workspace_run.status is WorkspaceRunStatus.RUNNING
    assert workspace_run.metadata_json is not None
    assert workspace_run.metadata_json["agentName"] == "Revenue agent"
    assert workspace_run.metadata_json["scope_locked"] is True
    assert workspace_run.metadata_json["pinned"] is True
    assert "source" not in workspace_run.metadata_json


async def test_update_workspace_run_foreign_flow_returns_not_found_without_leaking_existence(
    async_session: AsyncSession,
    current_user: User,
    foreign_workspace_run: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).patch(
        f"/api/v1/workspace/runs/{foreign_workspace_run.id}",
        json={"title": "Forbidden update"},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found"}


async def test_update_workspace_run_foreign_created_by_on_owned_flow_returns_not_found_without_leaking_existence(
    async_session: AsyncSession,
    current_user: User,
    foreign_owned_workspace_run_on_owned_flow: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).patch(
        f"/api/v1/workspace/runs/{foreign_owned_workspace_run_on_owned_flow.id}",
        json={"title": "Forbidden same-flow update"},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found"}

    await async_session.refresh(foreign_owned_workspace_run_on_owned_flow)
    assert foreign_owned_workspace_run_on_owned_flow.title == "Foreign owned workspace run"


async def test_list_workspace_run_approvals_returns_only_current_users_run_approvals(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    foreign_owned_workspace_run_on_owned_flow: WorkspaceRun,
):
    owned_approval = WorkspaceApprovalRequest(
        run_id=workspace_run.id,
        title="Approve finance channel",
        description="Needs leader approval",
        status="PENDING",
        recommended_action="approve",
    )
    foreign_approval = WorkspaceApprovalRequest(
        run_id=foreign_owned_workspace_run_on_owned_flow.id,
        title="Do not leak",
        status="PENDING",
    )
    await _persist(async_session, owned_approval, foreign_approval)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run.id}/approvals")

    assert response.status_code == 200
    payload = response.json()
    assert payload["items"] == [
        {
            "id": str(owned_approval.id),
            "runId": str(workspace_run.id),
            "title": "Approve finance channel",
            "description": "Needs leader approval",
            "status": "PENDING",
            "recommendedAction": "approve",
            "createdAt": payload["items"][0]["createdAt"],
            "resolvedAt": None,
            "resolvedBy": None,
            "resolutionComment": None,
        }
    ]


async def test_resolve_workspace_approval_approve_updates_status_and_writes_event(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    workspace_run.status = WorkspaceRunStatus.BLOCKED
    approval = WorkspaceApprovalRequest(run_id=workspace_run.id, title="Approve action", status="PENDING")
    await _persist(async_session, workspace_run, approval)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/approvals/{approval.id}/resolve",
        json={"action": "approve", "comment": "Approved for finance leadership channel."},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["id"] == str(approval.id)
    assert payload["status"] == "APPROVED"
    assert payload["resolvedBy"] == str(current_user.id)
    assert payload["resolvedAt"] is not None
    assert payload["resolutionComment"] == "Approved for finance leadership channel."

    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.RUNNING
    events = (
        await async_session.exec(
            select(WorkspaceRunEvent)
            .where(WorkspaceRunEvent.run_id == workspace_run.id)
            .order_by(WorkspaceRunEvent.event_type)
        )
    ).all()
    assert {event.event_type for event in events} == {"approval.resolved", "run.status.updated"}
    approval_event = next(event for event in events if event.event_type == "approval.resolved")
    assert approval_event.payload_json == {
        "approval_id": str(approval.id),
        "action": "approve",
        "status": "APPROVED",
        "resolved_by": str(current_user.id),
        "comment": "Approved for finance leadership channel.",
    }


async def test_resolve_workspace_approval_deny_updates_status_and_writes_event(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    approval = WorkspaceApprovalRequest(run_id=workspace_run.id, title="Approve action", status="PENDING")
    await _persist(async_session, approval)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/approvals/{approval.id}/resolve",
        json={"action": "deny", "comment": "Denied by reviewer."},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "DENIED"
    assert payload["resolvedBy"] == str(current_user.id)

    event = (
        await async_session.exec(
            select(WorkspaceRunEvent)
            .where(WorkspaceRunEvent.run_id == workspace_run.id)
            .where(WorkspaceRunEvent.event_type == "approval.resolved")
        )
    ).one()
    assert event.payload_json["action"] == "deny"
    assert event.payload_json["status"] == "DENIED"
    assert event.payload_json["comment"] == "Denied by reviewer."


async def test_resolve_workspace_approval_invalid_action_returns_validation_error(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    approval = WorkspaceApprovalRequest(run_id=workspace_run.id, title="Approve action", status="PENDING")
    await _persist(async_session, approval)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/approvals/{approval.id}/resolve",
        json={"action": "escalate", "comment": "Invalid action"},
    )

    assert response.status_code == 422
    await async_session.refresh(approval)
    assert approval.status == "PENDING"


async def test_resolve_workspace_approval_foreign_approval_returns_not_found_without_leaking_existence(
    async_session: AsyncSession,
    current_user: User,
    foreign_owned_workspace_run_on_owned_flow: WorkspaceRun,
):
    approval = WorkspaceApprovalRequest(
        run_id=foreign_owned_workspace_run_on_owned_flow.id, title="Foreign approval", status="PENDING"
    )
    await _persist(async_session, approval)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/approvals/{approval.id}/resolve",
        json={"action": "approve", "comment": "Should not work"},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found"}
    await async_session.refresh(approval)
    assert approval.status == "PENDING"


async def test_branch_workspace_run_creates_child_with_parent_run_id_and_events(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/runs/{workspace_run.id}/branch",
        json={
            "title": "Q3 revenue analysis - branch",
            "fromMessageId": None,
            "copyEvidenceScope": False,
            "copyMemoryScope": False,
            "copyToolChoices": False,
            "initialMessage": None,
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["parentRunId"] == str(workspace_run.id)
    assert payload["flowId"] == str(workspace_run.flow_id)
    assert payload["tenantId"] == workspace_run.tenant_id
    assert payload["environment"] == workspace_run.environment
    assert payload["scope"] == workspace_run.scope
    assert payload["status"] == WorkspaceRunStatus.PENDING.value

    child = await async_session.get(WorkspaceRun, UUID(payload["id"]))
    assert child is not None
    assert child.parent_run_id == workspace_run.id
    events = (
        await async_session.exec(
            select(WorkspaceRunEvent).where(
                WorkspaceRunEvent.run_id.in_([workspace_run.id, child.id])  # type: ignore[attr-defined]
            )
        )
    ).all()
    assert {(event.run_id, event.event_type) for event in events} == {
        (workspace_run.id, "run.branched"),
        (child.id, "run.branch.created"),
    }


async def test_branch_workspace_run_does_not_mutate_source_run(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    original = {
        "title": workspace_run.title,
        "status": workspace_run.status,
        "tenant_id": workspace_run.tenant_id,
        "environment": workspace_run.environment,
        "scope": workspace_run.scope,
        "created_by": workspace_run.created_by,
        "parent_run_id": workspace_run.parent_run_id,
        "metadata_json": dict(workspace_run.metadata_json or {}),
    }
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/runs/{workspace_run.id}/branch",
        json={"title": "Child branch"},
    )

    assert response.status_code == 200
    await async_session.refresh(workspace_run)
    assert workspace_run.title == original["title"]
    assert workspace_run.status == original["status"]
    assert workspace_run.tenant_id == original["tenant_id"]
    assert workspace_run.environment == original["environment"]
    assert workspace_run.scope == original["scope"]
    assert workspace_run.created_by == original["created_by"]
    assert workspace_run.parent_run_id == original["parent_run_id"]
    assert workspace_run.metadata_json == original["metadata_json"]


async def test_branch_workspace_run_respects_copy_flags(
    async_session: AsyncSession,
    current_user: User,
    workspace_run_with_related_records: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)
    restricted_table_source = WorkspaceEvidenceSource(
        run_id=workspace_run_with_related_records.id,
        name="Payroll table",
        source_type="table",
        metadata_json={"visibility": "confidential", "table": "payroll"},
    )
    await _persist(async_session, restricted_table_source)

    no_copy_response = TestClient(app).post(
        f"/api/v1/workspace/runs/{workspace_run_with_related_records.id}/branch",
        json={
            "title": "No copied scopes",
            "copyEvidenceScope": False,
            "copyMemoryScope": False,
            "copyToolChoices": False,
        },
    )
    copy_response = TestClient(app).post(
        f"/api/v1/workspace/runs/{workspace_run_with_related_records.id}/branch",
        json={
            "title": "Copied scopes",
            "copyEvidenceScope": True,
            "copyMemoryScope": True,
            "copyToolChoices": True,
        },
    )

    assert no_copy_response.status_code == 200
    assert copy_response.status_code == 200
    no_copy_child_id = UUID(no_copy_response.json()["id"])
    copy_child_id = UUID(copy_response.json()["id"])

    no_copy_counts = {
        "evidence": (
            await async_session.exec(
                select(func.count())
                .select_from(WorkspaceEvidenceSource)
                .where(WorkspaceEvidenceSource.run_id == no_copy_child_id)
            )
        ).one(),
        "memory": (
            await async_session.exec(
                select(func.count())
                .select_from(WorkspaceMemoryEntry)
                .where(WorkspaceMemoryEntry.run_id == no_copy_child_id)
            )
        ).one(),
        "tool_choices": (
            await async_session.exec(
                select(func.count())
                .select_from(WorkspaceToolChoice)
                .where(WorkspaceToolChoice.run_id == no_copy_child_id)
            )
        ).one(),
    }
    copy_counts = {
        "evidence": (
            await async_session.exec(
                select(func.count())
                .select_from(WorkspaceEvidenceSource)
                .where(WorkspaceEvidenceSource.run_id == copy_child_id)
            )
        ).one(),
        "memory": (
            await async_session.exec(
                select(func.count())
                .select_from(WorkspaceMemoryEntry)
                .where(WorkspaceMemoryEntry.run_id == copy_child_id)
            )
        ).one(),
        "tool_choices": (
            await async_session.exec(
                select(func.count()).select_from(WorkspaceToolChoice).where(WorkspaceToolChoice.run_id == copy_child_id)
            )
        ).one(),
    }
    assert no_copy_counts == {"evidence": 0, "memory": 0, "tool_choices": 0}
    assert copy_counts == {"evidence": 2, "memory": 1, "tool_choices": 1}
    copied_restricted_source = (
        await async_session.exec(
            select(WorkspaceEvidenceSource)
            .where(WorkspaceEvidenceSource.run_id == copy_child_id)
            .where(WorkspaceEvidenceSource.name == "Payroll table")
        )
    ).one()
    assert copied_restricted_source.metadata_json["visibility"] == "confidential"

    copied_evidence_response = TestClient(app).get(f"/api/v1/workspace/runs/{copy_child_id}/evidence")
    assert copied_evidence_response.status_code == 200
    copied_evidence = copied_evidence_response.json()["sources"]
    payroll_item = next(item for item in copied_evidence if item["sourceType"] == "table")
    assert payroll_item["nameRedacted"] is True
    assert payroll_item["name"] == "[REDACTED]"


async def test_branch_workspace_run_foreign_run_returns_not_found_without_leaking_existence(
    async_session: AsyncSession,
    current_user: User,
    foreign_owned_workspace_run_on_owned_flow: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/runs/{foreign_owned_workspace_run_on_owned_flow.id}/branch",
        json={"title": "Forbidden branch"},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found"}
    child_count = (
        await async_session.exec(
            select(func.count())
            .select_from(WorkspaceRun)
            .where(WorkspaceRun.parent_run_id == foreign_owned_workspace_run_on_owned_flow.id)
        )
    ).one()
    assert child_count == 0


async def test_list_workspace_run_messages_returns_only_run_flow_and_session_messages(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    foreign_flow: Flow,
):
    older = MessageTable(
        flow_id=workspace_run.flow_id,
        session_id=workspace_run.session_id,
        sender="User",
        sender_name="workspace-current-user",
        text="First workspace message",
        files=[],
        category="message",
        timestamp=datetime(2026, 1, 1, 12, 1, tzinfo=timezone.utc),
        content_blocks=[],
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    newer = MessageTable(
        flow_id=workspace_run.flow_id,
        session_id=workspace_run.session_id,
        sender="Machine",
        sender_name="Agent",
        text="Second workspace message",
        files=[],
        category="message",
        timestamp=datetime(2026, 1, 1, 12, 2, tzinfo=timezone.utc),
        content_blocks=[],
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    same_flow_different_session = MessageTable(
        flow_id=workspace_run.flow_id,
        session_id="other-workspace-session",
        sender="User",
        sender_name="workspace-current-user",
        text="Wrong session workspace message",
        files=[],
        category="message",
        timestamp=datetime(2026, 1, 1, 12, 3, tzinfo=timezone.utc),
        content_blocks=[],
        session_metadata={"workspace_run_id": str(uuid4()), "user_id": str(current_user.id)},
    )
    same_session_different_flow = MessageTable(
        flow_id=foreign_flow.id,
        session_id=workspace_run.session_id,
        sender="User",
        sender_name="workspace-current-user",
        text="Wrong flow workspace message",
        files=[],
        category="message",
        timestamp=datetime(2026, 1, 1, 12, 4, tzinfo=timezone.utc),
        content_blocks=[],
        session_metadata={"workspace_run_id": str(uuid4()), "user_id": str(current_user.id)},
    )
    await _persist(async_session, older, newer, same_flow_different_session, same_session_different_flow)

    app = _workspace_test_app(current_user=current_user, session=async_session)
    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run.id}/messages")

    assert response.status_code == 200
    payload = response.json()
    assert [message["text"] for message in payload["items"]] == [
        "First workspace message",
        "Second workspace message",
    ]
    assert payload["items"][0]["sessionMetadata"]["workspace_run_id"] == str(workspace_run.id)


async def test_list_workspace_run_messages_foreign_run_returns_not_found(
    async_session: AsyncSession,
    current_user: User,
    foreign_workspace_run: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{foreign_workspace_run.id}/messages")

    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found"}


async def test_list_workspace_run_messages_foreign_created_by_returns_not_found_without_leaking_existence(
    async_session: AsyncSession,
    current_user: User,
    foreign_owned_workspace_run_on_owned_flow: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{foreign_owned_workspace_run_on_owned_flow.id}/messages")

    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found"}


async def test_list_workspace_run_messages_without_session_returns_empty_state(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    workspace_run.session_id = None
    await _persist(async_session, workspace_run)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run.id}/messages")

    assert response.status_code == 200
    assert response.json() == {"items": [], "nextCursor": None}


async def test_list_workspace_run_messages_rejects_invalid_order_by(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run.id}/messages", params={"order_by": "sender"})

    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid order_by value. Allowed: timestamp"}


async def test_send_workspace_run_message_rejects_running_run_concurrent_send(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/runs/{workspace_run.id}/messages",
        json={"text": "Continue the investigation", "files": ["evidence.txt"]},
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": {
            "message": "Cannot send a new message while the workspace run is still running.",
            "reason": "workspace_run_active",
        }
    }
    messages = (
        await async_session.exec(select(MessageTable).where(MessageTable.session_id == workspace_run.session_id))
    ).all()
    assert messages == []


async def test_send_workspace_run_message_creates_session_event_and_resumes_blocked_run(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    workspace_run.session_id = None
    workspace_run.status = WorkspaceRunStatus.BLOCKED
    before_update = workspace_run.updated_at
    await _persist(async_session, workspace_run)
    app = _workspace_test_app(current_user=current_user, session=async_session)
    evidence_scope_id = uuid4()

    response = TestClient(app).post(
        f"/api/v1/workspace/runs/{workspace_run.id}/messages",
        json={
            "text": "Continue with safe details",
            "files": ["evidence.txt"],
            "evidenceScopeId": str(evidence_scope_id),
            "agentName": "finance_sql_agent",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["sessionId"].startswith(f"workspace-run-{workspace_run.id}")
    assert payload["sessionMetadata"] == {
        "workspace_run_id": str(workspace_run.id),
        "user_id": str(current_user.id),
        "evidence_scope_id": str(evidence_scope_id),
        "agent_name": "finance_sql_agent",
    }
    assert payload["executionMetadata"] == {
        "run_id": str(workspace_run.id),
        "run_status": WorkspaceRunStatus.RUNNING.value,
        "previous_run_status": WorkspaceRunStatus.BLOCKED.value,
        "event_id": payload["executionMetadata"]["event_id"],
        "event_sequence": 1,
        "continuation_requested": False,
        "execution_continued": False,
    }

    await async_session.refresh(workspace_run)
    assert workspace_run.session_id == payload["sessionId"]
    assert workspace_run.status == WorkspaceRunStatus.RUNNING
    assert workspace_run.updated_at > before_update

    stored = await async_session.get(MessageTable, UUID(payload["id"]))
    assert stored is not None
    assert stored.sender == "User"
    assert stored.sender_name == current_user.username
    assert stored.flow_id == workspace_run.flow_id
    assert stored.session_id == workspace_run.session_id
    assert stored.files == ["evidence.txt"]
    assert stored.session_metadata == payload["sessionMetadata"]

    events = (
        await async_session.exec(select(WorkspaceRunEvent).where(WorkspaceRunEvent.run_id == workspace_run.id))
    ).all()
    assert len(events) == 1
    event = events[0]
    assert event.event_type == "message.created"
    assert event.actor == "user"
    assert "Continue with" not in (event.summary or "")
    assert event.payload_json == {
        "message_id": payload["id"],
        "flow_id": str(workspace_run.flow_id),
        "session_id": workspace_run.session_id,
        "workspace_run_id": str(workspace_run.id),
        "files_count": 1,
        "evidence_scope_id": str(evidence_scope_id),
        "agent_name": "finance_sql_agent",
        "text_length": len("Continue with safe details"),
    }


@pytest.mark.parametrize("terminal_status", [WorkspaceRunStatus.COMPLETED, WorkspaceRunStatus.FAILED])
async def test_send_workspace_run_message_rejects_terminal_run_without_stream_continuation(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    terminal_status: WorkspaceRunStatus,
):
    workspace_run.status = terminal_status
    await _persist(async_session, workspace_run)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/runs/{workspace_run.id}/messages",
        json={"text": "Do not accept without execution"},
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": {
            "message": "Cannot send messages to a completed or failed workspace run.",
            "reason": "workspace_run_terminal",
        }
    }
    messages = (
        await async_session.exec(select(MessageTable).where(MessageTable.session_id == workspace_run.session_id))
    ).all()
    assert messages == []


async def test_send_workspace_run_message_foreign_created_by_returns_not_found_without_leaking_existence(
    async_session: AsyncSession,
    current_user: User,
    foreign_owned_workspace_run_on_owned_flow: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/runs/{foreign_owned_workspace_run_on_owned_flow.id}/messages",
        json={"text": "Forbidden same-flow message"},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found"}


async def test_attach_workspace_run_attachment_persists_attachment(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    async def save_file(*, flow_id: str, file_name: str, data: bytes):
        assert flow_id == str(workspace_run.flow_id)
        assert file_name.endswith("_receipt.pdf")
        assert data == b"pdf-bytes"

    monkeypatch.setattr(
        "langflow.services.deps.get_settings_service",
        lambda: SimpleNamespace(settings=SimpleNamespace(max_file_size_upload=1)),
    )
    monkeypatch.setattr("langflow.services.deps.get_storage_service", lambda: SimpleNamespace(save_file=save_file))

    app = _workspace_test_app(current_user=current_user, session=async_session)
    response = TestClient(app).post(
        f"/api/v1/workspace/runs/{workspace_run.id}/attachments",
        files={"file": ("receipt.pdf", b"pdf-bytes", "application/pdf")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["id"]
    assert payload["filename"] == "receipt.pdf"
    assert payload["mimeType"] == "application/pdf"
    assert payload["sizeBytes"] == 9
    assert payload["createdAt"]

    stored = await async_session.get(WorkspaceRunAttachment, UUID(payload["id"]))
    assert stored is not None
    assert stored.run_id == workspace_run.id
    assert stored.name == "receipt.pdf"
    assert stored.content_type == "application/pdf"
    assert stored.uri is not None
    assert stored.metadata_json["size_bytes"] == 9
    assert stored.metadata_json["purpose"] is None
    assert stored.metadata_json["evidence_scope_id"] is None
    assert stored.metadata_json["storage"]["flow_id"] == str(workspace_run.flow_id)


async def test_attach_workspace_run_attachment_foreign_created_by_returns_not_found_before_storage(
    async_session: AsyncSession,
    current_user: User,
    foreign_owned_workspace_run_on_owned_flow: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    storage_called = False

    async def save_file(**_kwargs):  # pragma: no cover - must not be called
        nonlocal storage_called
        storage_called = True

    monkeypatch.setattr(
        "langflow.services.deps.get_settings_service",
        lambda: SimpleNamespace(settings=SimpleNamespace(max_file_size_upload=1)),
    )
    monkeypatch.setattr("langflow.services.deps.get_storage_service", lambda: SimpleNamespace(save_file=save_file))

    app = _workspace_test_app(current_user=current_user, session=async_session)
    response = TestClient(app).post(
        f"/api/v1/workspace/runs/{foreign_owned_workspace_run_on_owned_flow.id}/attachments",
        files={"file": ("secret.txt", b"do-not-read", "text/plain")},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found"}
    assert storage_called is False
    attachment_count = (await async_session.exec(select(func.count()).select_from(WorkspaceRunAttachment))).one()
    assert attachment_count == 0


async def test_stream_workspace_run_events_returns_sanitized_sse(
    async_session: AsyncSession,
    current_user: User,
    workspace_run_with_related_records: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run_with_related_records.id}/stream")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    body = response.text
    assert "event: run.created" in body
    assert "event: trace.event.created" in body
    assert "payloadJson" not in body

    data_lines = [line.removeprefix("data: ") for line in body.splitlines() if line.startswith("data: ")]
    assert data_lines
    payloads = [json.loads(line) for line in data_lines]
    assert all(payload["run_id"] == str(workspace_run_with_related_records.id) for payload in payloads)
    assert all(payload["timestamp"] for payload in payloads)


def test_workspace_event_payload_redaction_masks_sensitive_fields_recursively():
    payload = {
        "visible": "keep",
        "hiddenPrompt": "remove",
        "chainOfThought": "remove",
        "nested": {
            "api_key": "remove",
            "token": "remove",
            "safe": "keep",
            "items": [
                {"secret": "remove", "label": "keep"},
                {"raw_tool_payload": "remove", "count": 3},
            ],
        },
    }

    redacted = redact_workspace_event_payload(payload)

    assert redacted == {
        "visible": "keep",
        "hiddenPrompt": "[REDACTED]",
        "chainOfThought": "[REDACTED]",
        "nested": {
            "api_key": "[REDACTED]",
            "token": "[REDACTED]",
            "safe": "keep",
            "items": [
                {"secret": "[REDACTED]", "label": "keep"},
                {"raw_tool_payload": "[REDACTED]", "count": 3},
            ],
        },
    }


async def test_stream_workspace_run_events_foreign_created_by_returns_not_found_without_leaking_existence(
    async_session: AsyncSession,
    current_user: User,
    foreign_owned_workspace_run_on_owned_flow: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{foreign_owned_workspace_run_on_owned_flow.id}/stream")

    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found"}


def _export_payload(response):
    assert response.status_code == 200
    return response.json()


def test_export_workspace_run_json_returns_expected_safe_sections(
    async_session: AsyncSession,
    current_user: User,
    workspace_run_with_related_records: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run_with_related_records.id}/export")

    payload = _export_payload(response)
    assert set(payload) == {"run", "messages", "audit", "evidence", "opsMetrics"}
    assert payload["run"]["id"] == str(workspace_run_with_related_records.id)
    assert payload["messages"] == []
    assert payload["evidence"]["sources"][0]["name"] == "[REDACTED]"
    assert "metadataJson" not in payload["opsMetrics"][0]
    assert payload["audit"]["eventType"] == "run.exported"
    assert payload["audit"]["format"] == "json"
    assert payload["audit"]["includedSections"] == ["run", "messages", "evidence", "ops_metrics"]


def test_export_workspace_run_markdown_uses_same_redacted_data(
    async_session: AsyncSession,
    current_user: User,
    workspace_run_with_related_records: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(
        f"/api/v1/workspace/runs/{workspace_run_with_related_records.id}/export", params={"format": "markdown"}
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert response.headers["content-disposition"].endswith(f"workspace-run-{workspace_run_with_related_records.id}.md")
    assert "# Workspace run" in response.text
    assert "## Evidence" in response.text
    assert "hidden" not in response.text
    assert "credentials" not in response.text


def test_export_workspace_run_invalid_format_returns_validation_error(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run.id}/export", params={"format": "csv"})

    assert response.status_code == 422
    assert response.json()["detail"] == "Invalid export format. Allowed: json, markdown"


def test_export_workspace_run_foreign_run_returns_not_found_without_leaking_existence(
    async_session: AsyncSession,
    current_user: User,
    foreign_workspace_run: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).get(f"/api/v1/workspace/runs/{foreign_workspace_run.id}/export")

    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found"}


def test_export_workspace_run_omits_memory_by_default(
    async_session: AsyncSession,
    current_user: User,
    workspace_run_with_related_records: WorkspaceRun,
):
    app = _workspace_test_app(current_user=current_user, session=async_session)

    payload = _export_payload(
        TestClient(app).get(f"/api/v1/workspace/runs/{workspace_run_with_related_records.id}/export")
    )

    assert "memory" not in payload
    assert "memory" not in payload["audit"]["includedSections"]


async def test_export_run_rejects_memory_when_requested_but_unauthorized(
    async_session: AsyncSession,
    current_user: User,
    workspace_run_with_related_records: WorkspaceRun,
):
    with pytest.raises(HTTPException) as exc_info:
        await WorkspaceRunService.export_run(
            async_session,
            current_user,
            workspace_run_with_related_records.id,
            format="json",
            include_trace=False,
            include_evidence=False,
            include_memory=True,
            include_ops=False,
        )

    assert exc_info.value.status_code == 403


async def test_export_run_includes_memory_only_when_requested_and_authorized(
    async_session: AsyncSession,
    current_user: User,
    workspace_run_with_related_records: WorkspaceRun,
):
    from langflow.services.workspace.service import WorkspaceRunService

    object.__setattr__(current_user, "tenant_id", workspace_run_with_related_records.tenant_id)
    object.__setattr__(current_user, "permissions", ["workspace_memory.export_tenant"])
    workspace_run_with_related_records.metadata_json = {
        **(workspace_run_with_related_records.metadata_json or {}),
        "allowMemoryExport": True,
    }
    async_session.add(workspace_run_with_related_records)
    await async_session.commit()

    export = await WorkspaceRunService.export_run(
        async_session,
        current_user,
        workspace_run_with_related_records.id,
        format="json",
        include_trace=False,
        include_evidence=False,
        include_memory=True,
        include_ops=False,
    )

    payload = export.model_dump(mode="json", by_alias=True, exclude_none=True)
    assert payload["memory"] == [
        {
            "id": payload["memory"][0]["id"],
            "scope": "flow",
            "key": "customer",
            "value": "acme",
            "operation": "write",
            "rollbackAllowed": False,
            "createdAt": payload["memory"][0]["createdAt"],
        }
    ]
    assert "memory" in payload["audit"]["includedSections"]


async def test_export_run_enforces_trace_evidence_and_ops_section_permissions(
    async_session: AsyncSession,
    current_user: User,
    workspace_run_with_related_records: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    from langflow.services.workspace.service import WorkspaceRunService

    monkeypatch.setattr(WorkspaceRunService, "_can_export_trace", staticmethod(lambda _user, _run: False))
    monkeypatch.setattr(WorkspaceRunService, "_can_export_evidence", staticmethod(lambda _user, _run: False))
    monkeypatch.setattr(WorkspaceRunService, "_can_export_ops", staticmethod(lambda _user, _run: False))

    export = await WorkspaceRunService.export_run(
        async_session,
        current_user,
        workspace_run_with_related_records.id,
        format="json",
        include_trace=True,
        include_evidence=True,
        include_memory=False,
        include_ops=True,
    )

    payload = export.model_dump(mode="json", by_alias=True, exclude_none=True)
    assert "trace" not in payload
    assert "evidence" not in payload
    assert "opsMetrics" not in payload
    assert payload["audit"]["includedSections"] == ["run", "messages"]


async def test_export_run_persists_sanitized_audit_event(
    async_session: AsyncSession,
    current_user: User,
    workspace_run_with_related_records: WorkspaceRun,
):
    from langflow.services.workspace.service import WorkspaceRunService

    await WorkspaceRunService.export_run(
        async_session,
        current_user,
        workspace_run_with_related_records.id,
        format="json",
        include_trace=False,
        include_evidence=True,
        include_memory=False,
        include_ops=True,
    )

    event = (
        await async_session.exec(
            select(WorkspaceRunEvent)
            .where(WorkspaceRunEvent.run_id == workspace_run_with_related_records.id)
            .where(WorkspaceRunEvent.event_type == "run.exported")
        )
    ).one()
    assert event.payload_json == {"format": "json", "included_sections": ["run", "messages", "evidence", "ops_metrics"]}
    assert "memory" not in event.payload_json["included_sections"]


async def test_export_run_recursively_redacts_nested_sensitive_payloads(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    from langflow.services.workspace.service import WorkspaceRunService

    workspace_run.metadata_json = {
        "evidence": {
            "visible": "ok",
            "nested": {
                "secret": "hidden",
                "credentials": "hidden",
                "privatePrompt": "hidden",
                "hiddenReasoning": "hidden",
                "chainOfThought": "hidden",
                "rawToolPayload": {"token": "hidden"},
            },
        }
    }
    async_session.add(workspace_run)
    await async_session.commit()

    export = await WorkspaceRunService.export_run(
        async_session,
        current_user,
        workspace_run.id,
        format="json",
        include_trace=False,
        include_evidence=True,
        include_memory=False,
        include_ops=False,
    )

    payload = export.model_dump(mode="json", by_alias=True, exclude_none=True)
    assert payload["evidence"]["summary"] == {"visible": "ok", "nested": {}}
    serialized = json.dumps(payload)
    assert "hidden" not in serialized
    assert "privatePrompt" not in serialized
    assert "rawToolPayload" not in serialized


async def test_export_run_empty_state_export(
    async_session: AsyncSession,
    current_user: User,
    workspace_run_with_missing_optional_fields: WorkspaceRun,
):
    from langflow.services.workspace.service import WorkspaceRunService

    export = await WorkspaceRunService.export_run(
        async_session,
        current_user,
        workspace_run_with_missing_optional_fields.id,
        format="json",
        include_trace=False,
        include_evidence=True,
        include_memory=False,
        include_ops=True,
    )

    payload = export.model_dump(mode="json", by_alias=True, exclude_none=True)
    assert payload["run"]["title"] == "Untitled run"
    assert payload["messages"] == []
    assert payload["evidence"] == {"summary": {}, "sources": []}
    assert payload["opsMetrics"] == []


class _WorkspaceStreamFakeEventManager:
    def on_end(self, *, data):  # noqa: ARG002
        return None


class _WorkspaceStreamFakeQueueService:
    def __init__(self):
        self.queue: Any = None
        self.event_task: asyncio.Task | None = None
        self.event_manager = _WorkspaceStreamFakeEventManager()
        self.touched_job_ids: list[str] = []
        self.registered_job_owners: list[tuple[str, UUID]] = []
        self.cancelled_job_ids: list[str] = []
        self.fail_register_job_owner = False
        self.fail_touch_activity = False

    def set_events(self, events: list[dict[str, object]]) -> None:
        self.queue = asyncio.Queue()
        for event in events:
            self.queue.put_nowait((event["event"], (json.dumps(event) + "\n\n").encode(), 0.0))
        self.queue.put_nowait((None, None, 0.0))
        self.event_task = asyncio.create_task(asyncio.sleep(3600))

    def get_queue_data(self, job_id: str):  # noqa: ARG002
        assert self.queue is not None
        return self.queue, self.event_manager, self.event_task, None

    async def touch_activity(self, job_id: str) -> None:
        self.touched_job_ids.append(job_id)
        if self.fail_touch_activity:
            msg = "touch failed"
            raise RuntimeError(msg)

    async def register_job_owner(self, job_id: str, user_id: UUID) -> None:
        if self.fail_register_job_owner:
            msg = "register owner failed"
            raise RuntimeError(msg)
        self.registered_job_owners.append((job_id, user_id))

    async def cancel_job(self, job_id: str) -> None:
        self.cancelled_job_ids.append(job_id)
        if self.event_task is not None:
            self.event_task.cancel()


class _WorkspaceStreamLaggingQueueWrapper:
    def __init__(self, events: list[dict[str, object]]) -> None:
        self._queue = asyncio.Queue()
        for event in events:
            self._queue.put_nowait((event["event"], (json.dumps(event) + "\n\n").encode(), 0.0))

    async def get(self):
        return await self._queue.get()

    def empty(self) -> bool:
        return True


async def _collect_workspace_stream_events(stream) -> list[dict[str, object]]:
    return [json.loads(payload["data"]) async for payload in stream]


def test_workspace_build_timeout_env_helper_falls_back_on_invalid_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WORKSPACE_BUILD_IDLE_TIMEOUT_S", "ten")
    assert _workspace_build_timeout_from_env("WORKSPACE_BUILD_IDLE_TIMEOUT_S", 120) == 120

    monkeypatch.setenv("WORKSPACE_BUILD_FIRST_EVENT_TIMEOUT_S", "-1")
    assert _workspace_build_timeout_from_env("WORKSPACE_BUILD_FIRST_EVENT_TIMEOUT_S", 30) == 30

    monkeypatch.setenv("WORKSPACE_BUILD_MAX_DURATION_S", "0")
    assert _workspace_build_timeout_from_env("WORKSPACE_BUILD_MAX_DURATION_S", 0, allow_disabled=True) is None


async def _collect_build_queue_workspace_envelopes(
    session: AsyncSession,
    run: WorkspaceRun,
    events: list[dict[str, object]],
    *,
    job_id: str = "workspace-token-job",
    prompt_text: str | None = None,
    current_user: User | None = None,
    since_message_id_or_timestamp: UUID | datetime | MessageTable | None = None,
) -> list[dict[str, object]]:
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    fake_queue_service.set_events(events)
    try:
        return [
            envelope
            async for envelope in WorkspaceRunService._workspace_envelopes_from_build_queue(
                session=session,
                run=run,
                queue_service=fake_queue_service,
                job_id=job_id,
                prompt_text=prompt_text,
                current_user=current_user,
                since_message_id_or_timestamp=since_message_id_or_timestamp,
            )
        ]
    finally:
        if fake_queue_service.event_task is not None:
            fake_queue_service.event_task.cancel()


def _agent_steps_assistant_message(
    workspace_run: WorkspaceRun, *, text: str = "", state: str | None = None
) -> MessageTable:
    return MessageTable(
        text=text,
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[{"title": "Agent Steps", "contents": [{"type": "tool_use", "header": {"title": "Tool"}}]}],
        category="message",
        properties={"state": state} if state is not None else {},
    )


async def _collect_add_message_envelopes(
    session: AsyncSession,
    run: WorkspaceRun,
    message: MessageTable,
    emitted_message_ids: set[UUID],
    *,
    build_properties: dict[str, object] | None = None,
    build_data: dict[str, object] | None = None,
) -> list[dict[str, object]]:
    properties = build_properties if build_properties is not None else message.properties
    data = {"id": str(message.id), "properties": properties}
    if build_data is not None:
        data.update(build_data)
    return [
        envelope
        async for envelope in WorkspaceRunService._build_message_envelopes_from_add_message(
            session,
            run,
            data,
            emitted_message_ids=emitted_message_ids,
        )
    ]


async def test_workspace_add_message_partial_agent_steps_assistant_message_is_not_deleted(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    message = _agent_steps_assistant_message(workspace_run, state="partial")
    await _persist(async_session, message)
    emitted_message_ids: set[UUID] = set()

    envelopes = await _collect_add_message_envelopes(async_session, workspace_run, message, emitted_message_ids)

    assert await async_session.get(MessageTable, message.id) is not None
    assert message.id not in emitted_message_ids
    assert all(envelope["event"] != "message.created" for envelope in envelopes)
    assert any(envelope["event"] == "trace.event.created" for envelope in envelopes)


async def test_workspace_add_message_final_assistant_update_after_partial_renders(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    message = _agent_steps_assistant_message(workspace_run, state="partial")
    await _persist(async_session, message)
    emitted_message_ids: set[UUID] = set()
    await _collect_add_message_envelopes(async_session, workspace_run, message, emitted_message_ids)

    message.text = "MEM_RECALLED: memory_smoke_code=ORCHID-731"
    message.properties = {"state": "complete"}
    async_session.add(message)
    await async_session.commit()

    envelopes = await _collect_add_message_envelopes(async_session, workspace_run, message, emitted_message_ids)

    assert [envelope["event"] for envelope in envelopes] == ["message.created", "message.completed"]
    persisted_message = await async_session.get(MessageTable, message.id)
    assert persisted_message is not None
    assert persisted_message.session_metadata.get("workspace_hidden") is not True


async def test_workspace_add_message_final_build_state_overrides_cached_partial_state(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    message = _agent_steps_assistant_message(
        workspace_run,
        text="Final answer from build event",
        state="partial",
    )
    await _persist(async_session, message)

    envelopes = await _collect_add_message_envelopes(
        async_session,
        workspace_run,
        message,
        set(),
        build_properties={"state": "complete"},
    )

    assert [envelope["event"] for envelope in envelopes] == ["message.created", "message.completed"]


async def test_workspace_add_message_terminal_empty_agent_steps_assistant_message_converts_to_trace(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    message = _agent_steps_assistant_message(workspace_run, state="complete")
    await _persist(async_session, message)
    emitted_message_ids: set[UUID] = set()

    envelopes = await _collect_add_message_envelopes(async_session, workspace_run, message, emitted_message_ids)

    assert await async_session.get(MessageTable, message.id) is None
    assert any(envelope["event"] == "trace.event.created" for envelope in envelopes)
    assert all(envelope["event"] != "message.created" for envelope in envelopes)


async def test_workspace_add_message_unstated_empty_agent_steps_assistant_message_is_partial_trace(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> None:
    message = _agent_steps_assistant_message(workspace_run)
    await _persist(async_session, message)
    emitted_message_ids: set[UUID] = set()

    envelopes = await _collect_add_message_envelopes(async_session, workspace_run, message, emitted_message_ids)

    hidden_message = await async_session.get(MessageTable, message.id)
    assert hidden_message is not None
    assert hidden_message.session_metadata["workspace_hidden"] is True
    assert message.id not in emitted_message_ids
    assert any(envelope["event"] == "trace.event.created" for envelope in envelopes)
    assert all(envelope["event"] != "message.created" for envelope in envelopes)

    messages = await WorkspaceRunService.list_run_messages(async_session, current_user, workspace_run.id)
    assert all(item.id != message.id for item in messages.items)

    export = await WorkspaceRunService.export_run(
        async_session,
        current_user,
        workspace_run.id,
        format="json",
        include_trace=False,
        include_evidence=False,
        include_memory=False,
        include_ops=False,
    )
    assert all(item.id != message.id for item in export.messages)


async def test_workspace_add_message_terminal_flag_empty_agent_steps_assistant_message_converts_to_trace(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    message = _agent_steps_assistant_message(workspace_run)
    await _persist(async_session, message)
    emitted_message_ids: set[UUID] = set()

    envelopes = await _collect_add_message_envelopes(
        async_session, workspace_run, message, emitted_message_ids, build_data={"terminal": True}
    )

    assert await async_session.get(MessageTable, message.id) is None
    assert message.id in emitted_message_ids
    assert any(envelope["event"] == "trace.event.created" for envelope in envelopes)
    assert all(envelope["event"] != "message.created" for envelope in envelopes)


async def test_workspace_add_message_complete_assistant_text_without_state_renders(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    message = _agent_steps_assistant_message(workspace_run, text="Final answer")
    await _persist(async_session, message)

    envelopes = await _collect_add_message_envelopes(async_session, workspace_run, message, set())

    assert [envelope["event"] for envelope in envelopes] == ["message.created", "message.completed"]


async def test_workspace_build_queue_string_token_payload_emits_message_delta(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [{"event": "token", "data": "Hello"}, {"event": "end", "data": {}}],
    )

    delta_events = [envelope for envelope in envelopes if envelope["event"] == "message.delta"]
    assert [event["payload"] for event in delta_events] == [{"delta": "Hello", "message_id": ""}]


async def test_workspace_build_queue_dict_token_payload_with_explicit_text_field_emits_text(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "token", "data": {"content": {"text": "Nested hello"}, "ignored": "metadata"}},
            {"event": "end", "data": {}},
        ],
    )

    delta_events = [envelope for envelope in envelopes if envelope["event"] == "message.delta"]
    assert [event["payload"]["delta"] for event in delta_events] == ["Nested hello"]


async def test_workspace_build_queue_dict_and_list_token_payloads_without_explicit_text_are_skipped(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "token", "data": {"metadata": {"text": "hidden"}}},
            {"event": "token", "data": ["hidden"]},
            {"event": "end", "data": {}},
        ],
    )

    assert all(envelope["event"] != "message.delta" for envelope in envelopes)


async def test_workspace_build_queue_quiet_wait_heartbeats_until_end(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("langflow.api.build.STREAMING_ACTIVITY_REFRESH_S", 0.01)
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    fake_queue_service.queue = asyncio.Queue()
    fake_queue_service.event_task = asyncio.create_task(asyncio.sleep(3600))

    async def finish_later() -> None:
        await asyncio.sleep(0.035)
        fake_queue_service.queue.put_nowait(("token", json.dumps({"event": "token", "data": "done"}).encode(), 0.0))
        fake_queue_service.queue.put_nowait(("end", json.dumps({"event": "end", "data": {}}).encode(), 0.0))

    finisher = asyncio.create_task(finish_later())
    try:
        envelopes = [
            envelope
            async for envelope in WorkspaceRunService._workspace_envelopes_from_build_queue(
                session=async_session,
                run=workspace_run,
                queue_service=fake_queue_service,
                job_id="quiet-workspace-job",
            )
        ]
    finally:
        fake_queue_service.event_task.cancel()
        await finisher

    assert len(fake_queue_service.touched_job_ids) >= 2
    assert set(fake_queue_service.touched_job_ids) == {"quiet-workspace-job"}
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


async def test_workspace_build_queue_heartbeat_errors_do_not_fail_stream(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("langflow.api.build.STREAMING_ACTIVITY_REFRESH_S", 0.01)
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    fake_queue_service.fail_touch_activity = True
    fake_queue_service.set_events([{"event": "token", "data": "ok"}, {"event": "end", "data": {}}])

    envelopes = [
        envelope
        async for envelope in WorkspaceRunService._workspace_envelopes_from_build_queue(
            session=async_session,
            run=workspace_run,
            queue_service=fake_queue_service,
            job_id="failing-heartbeat-job",
        )
    ]

    assert any(envelope["event"] == "message.delta" for envelope in envelopes)
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


async def test_workspace_build_queue_hidden_empty_add_message_then_end_fails_no_answer(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    message = _agent_steps_assistant_message(workspace_run, state="complete")
    await _persist(async_session, message)

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "add_message", "data": {"id": str(message.id), "properties": {"state": "complete"}}},
            {"event": "end", "data": {}},
        ],
    )

    assert any(envelope["event"] == "workspace.error" for envelope in envelopes)
    assert envelopes[-1]["payload"]["payload"]["status"] == "FAILED"
    assert any(
        envelope["event"] == "trace.event.created"
        and envelope["payload"]["payload"].get("raw_event", {}).get("reason") == "no_visible_assistant_response"
        for envelope in envelopes
    )


async def test_workspace_build_queue_sentinel_without_visible_output_fails_cancelled(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    envelopes = await _collect_build_queue_workspace_envelopes(async_session, workspace_run, [])

    assert any(envelope["event"] == "workspace.error" for envelope in envelopes)
    assert envelopes[-1]["payload"]["payload"]["status"] == "FAILED"
    assert any(
        envelope["event"] == "trace.event.created"
        and envelope["payload"]["payload"].get("raw_event", {}).get("reason") == "build_cancelled"
        for envelope in envelopes
    )


async def test_workspace_build_queue_sentinel_after_success_fallback_fails_cancelled(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="Run policy-only smoke validation before sentinel",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    await _persist(async_session, user_message)
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    fake_queue_service.set_events(
        [
            {
                "event": "workspace.tool.result",
                "data": {"message": "SMOKE_POLICY_ALLOWED: access granted", "evidence_scheduled": False},
            }
        ]
    )

    events = [
        envelope
        async for envelope in WorkspaceRunService._workspace_envelopes_from_build_queue(
            session=async_session,
            run=workspace_run,
            queue_service=fake_queue_service,
            job_id="sentinel-after-safe-fallback-job",
            current_user=current_user,
            since_message_id_or_timestamp=user_message,
        )
    ]

    event_names = [event["event"] for event in events]
    assert "message.created" in event_names
    assert "message.completed" in event_names
    assert event_names[-1] == "run.status.updated"
    created = next(event for event in events if event["event"] == "message.created")
    assert "SMOKE_POLICY_ALLOWED" in created["payload"]["text"]
    assert "Company data used: no." in created["payload"]["text"]
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.FAILED


async def test_reconcile_stale_workspace_run_without_build_started_fails(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    stale_now = datetime.now(timezone.utc)
    workspace_run.status = WorkspaceRunStatus.RUNNING
    workspace_run.updated_at = stale_now - timedelta(minutes=10)
    await _persist(async_session, workspace_run)

    reconciled = await WorkspaceRunService.reconcile_stale_workspace_runs(async_session, stale_now)

    assert reconciled == 1
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.FAILED
    trace_events = (
        await async_session.exec(
            select(WorkspaceRunEvent)
            .where(WorkspaceRunEvent.run_id == workspace_run.id)
            .where(WorkspaceRunEvent.event_type == "trace.event.created")
        )
    ).all()
    assert trace_events[-1].payload_json["raw_event"]["reason"] == "workspace_build_timeout"


async def test_reconcile_stale_workspace_run_with_idle_build_started_fails(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    stale_now = datetime.now(timezone.utc)
    workspace_run.status = WorkspaceRunStatus.RUNNING
    workspace_run.updated_at = stale_now - timedelta(minutes=10)
    build_started = WorkspaceRunEvent(
        run_id=workspace_run.id,
        sequence=1,
        event_type="workspace.build.started",
        actor="system",
        payload_json={"job_id": str(uuid4())},
        created_at=stale_now - timedelta(minutes=10),
    )
    await _persist(async_session, workspace_run, build_started)

    reconciled = await WorkspaceRunService.reconcile_stale_workspace_runs(async_session, stale_now)

    assert reconciled == 1
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.FAILED
    trace_events = (
        await async_session.exec(
            select(WorkspaceRunEvent)
            .where(WorkspaceRunEvent.run_id == workspace_run.id)
            .where(WorkspaceRunEvent.event_type == "trace.event.created")
        )
    ).all()
    assert trace_events[-1].payload_json["raw_event"]["reason"] == "workspace_build_timeout"


async def test_reconcile_stale_workspace_run_cancelled_job_fails(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    stale_now = datetime.now(timezone.utc)
    job_id = uuid4()
    workspace_run.status = WorkspaceRunStatus.RUNNING
    workspace_run.updated_at = stale_now - timedelta(minutes=10)
    job = Job(job_id=job_id, flow_id=workspace_run.flow_id, status=JobStatus.CANCELLED)
    build_started = WorkspaceRunEvent(
        run_id=workspace_run.id,
        sequence=1,
        event_type="workspace.build.started",
        actor="system",
        payload_json={"job_id": str(job_id)},
        created_at=stale_now - timedelta(minutes=10),
    )
    await _persist(async_session, workspace_run, job, build_started)

    reconciled = await WorkspaceRunService.reconcile_stale_workspace_runs(async_session, stale_now)

    assert reconciled == 1
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.FAILED
    trace_events = (
        await async_session.exec(
            select(WorkspaceRunEvent)
            .where(WorkspaceRunEvent.run_id == workspace_run.id)
            .where(WorkspaceRunEvent.event_type == "trace.event.created")
        )
    ).all()
    assert trace_events[-1].payload_json["raw_event"]["reason"] == "build_cancelled"


async def test_workspace_build_queue_completed_job_without_assistant_fails_complete_without_visible(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = uuid4()
    await _persist(async_session, Job(job_id=job_id, flow_id=workspace_run.flow_id, status=JobStatus.COMPLETED))
    monkeypatch.setattr("langflow.services.workspace.service.WORKSPACE_BUILD_FIRST_EVENT_TIMEOUT_S", 0.01)
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    fake_queue_service.queue = asyncio.Queue()
    completed_task = asyncio.create_task(asyncio.sleep(0))
    await completed_task
    fake_queue_service.event_task = completed_task

    envelopes = [
        envelope
        async for envelope in WorkspaceRunService._workspace_envelopes_from_build_queue(
            session=async_session,
            run=workspace_run,
            queue_service=fake_queue_service,
            job_id=str(job_id),
        )
    ]

    assert envelopes[-1]["payload"]["payload"]["status"] == "FAILED"
    assert any(
        envelope["event"] == "trace.event.created"
        and envelope["payload"]["payload"].get("raw_event", {}).get("reason")
        == "build_completed_without_visible_assistant_response"
        for envelope in envelopes
    )


async def test_workspace_build_queue_object_token_payload_does_not_emit_json_like_message_delta(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "token", "data": {"chunk": {"unexpected": "object"}}},
            {"event": "token", "data": {"token": ["unexpected", "list"]}},
            {"event": "end", "data": {}},
        ],
    )

    deltas = [envelope["payload"]["delta"] for envelope in envelopes if envelope["event"] == "message.delta"]
    assert deltas == []
    assert "{'unexpected': 'object'}" not in deltas
    assert '["unexpected", "list"]' not in deltas


def test_workspace_extract_text_delta_only_inspects_direct_and_content_dict_text() -> None:
    assert WorkspaceRunService._extract_text_delta("token") == "token"
    assert WorkspaceRunService._extract_text_delta("") is None
    assert WorkspaceRunService._extract_text_delta(["token"]) is None
    assert WorkspaceRunService._extract_text_delta({"delta": "direct", "content": {"text": "nested"}}) == "direct"
    assert WorkspaceRunService._extract_text_delta({"content": {"text": "nested"}}) == "nested"
    assert WorkspaceRunService._extract_text_delta({"content": "direct content"}) == "direct content"
    assert WorkspaceRunService._extract_text_delta({"delta": {"text": "ignored nested delta"}}) is None
    assert WorkspaceRunService._extract_text_delta({"chunk": {"text": "ignored nested chunk"}}) is None
    assert WorkspaceRunService._extract_text_delta({"token": {"text": "ignored nested token"}}) is None
    assert WorkspaceRunService._extract_text_delta({"message": {"text": "ignored nested message"}}) is None
    assert WorkspaceRunService._extract_text_delta({"content": {"text": ["ignored list token"]}}) is None


def test_workspace_add_message_nested_control_text_stays_trace_only(workspace_run: WorkspaceRun) -> None:
    data = {"message": {"text": "agent step text"}, "properties": {"state": "complete"}}

    assert WorkspaceRunService._build_message_created_envelope_from_build_data(workspace_run, data) is None
    assert WorkspaceRunService._build_message_delta_envelope(workspace_run, data) is None


async def test_stream_workspace_run_message_updates_status_persists_messages_and_maps_events(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    workspace_run.status = WorkspaceRunStatus.PENDING
    await _persist(async_session, workspace_run)
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    assistant_message = MessageTable(
        text="Hello from the assistant",
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
    )

    async def fake_start_flow_build(**kwargs):
        assert kwargs["flow_id"] == workspace_run.flow_id
        assert kwargs["inputs"].input_value == "Hello workspace"
        assert kwargs["inputs"].session == workspace_run.session_id
        assert kwargs["inputs"].type == "chat"
        async_session.add(assistant_message)
        await async_session.commit()
        await async_session.refresh(assistant_message)
        fake_queue_service.set_events(
            [
                {"event": "token", "data": {"chunk": "Hello"}},
                {
                    "event": "add_message",
                    "data": {"text": "  Hello workspace  ", "sender": "human"},
                },
                {
                    "event": "add_message",
                    "data": {"id": str(assistant_message.id), "properties": {"state": "complete"}},
                },
                {"event": "end", "data": {}},
            ]
        )
        return "workspace-stream-job"

    monkeypatch.setattr("langflow.services.workspace.service.get_queue_service", lambda: fake_queue_service)
    monkeypatch.setattr("langflow.services.workspace.service._start_workspace_flow_build", fake_start_flow_build)

    events = await _collect_workspace_stream_events(
        WorkspaceRunService.stream_run_message(
            session=async_session,
            current_user=current_user,
            run=workspace_run,
            payload=WorkspaceRunMessageCreate(text="Hello workspace"),
        )
    )

    event_names = [event["event"] for event in events]
    assert event_names == [
        "run.status.updated",
        "message.created",
        "workspace.build.started",
        "trace.event.created",
        "message.delta",
        "message.created",
        "message.completed",
        "run.status.updated",
    ]
    assert event_names.count("message.created") == 2
    assert events[0]["payload"]["payload"]["status"] == "RUNNING"
    assert events[4]["payload"] == {"delta": "Hello", "message_id": ""}
    assert events[6]["payload"]["id"] == str(assistant_message.id)
    assert events[-1]["payload"]["payload"]["status"] == "COMPLETED"

    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.COMPLETED
    messages = await WorkspaceRunService.list_run_messages(async_session, current_user, workspace_run.id)
    assert [message.text for message in messages.items].count("Hello workspace") == 1
    assert {message.text for message in messages.items} == {"Hello workspace", "Hello from the assistant"}
    actor_by_text = {message.text: message.actor for message in messages.items}
    assert actor_by_text == {"Hello workspace": "user", "Hello from the assistant": "assistant"}


async def test_stream_workspace_run_message_component_tool_build_end_does_not_terminate_stream(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    """A component-as-tool "build_end" must not end the workspace stream.

    ``lfx/base/tools/component_tool.py`` emits ``build_end`` in a ``finally:`` block after every
    component-as-tool invocation, scoped to that component via ``{"id": <component id>}``. Only the
    graph-level ``end`` event is terminal.

    Regression: the workspace stream used to treat ``build_end`` as terminal, so the moment an agent
    called its first tool the stream broke out and finalized the run. Everything the agent produced
    afterwards -- its tokens and its completed assistant message -- arrived with nobody listening,
    and the run was marked FAILED with "no_visible_assistant_response" even though the build went on
    to finish successfully. Every tool-calling agent flow was affected.
    """
    workspace_run.status = WorkspaceRunStatus.PENDING
    await _persist(async_session, workspace_run)
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    assistant_message = MessageTable(
        text="Answer produced after the tool call",
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
    )

    async def fake_start_flow_build(**_kwargs):
        async_session.add(assistant_message)
        await async_session.commit()
        await async_session.refresh(assistant_message)
        fake_queue_service.set_events(
            [
                # The agent invokes a component-as-tool; the wrapper brackets it with
                # build_start/build_end carrying the component id.
                {"event": "build_start", "data": {"id": "SQLComponent-1ZWDK"}},
                {"event": "build_end", "data": {"id": "SQLComponent-1ZWDK"}},
                # Everything below used to be dropped because the stream had already terminated.
                {"event": "token", "data": {"chunk": "Answer"}},
                {
                    "event": "add_message",
                    "data": {"id": str(assistant_message.id), "properties": {"state": "complete"}},
                },
                {"event": "end", "data": {}},
            ]
        )
        return "workspace-tool-build-end-job"

    monkeypatch.setattr("langflow.services.workspace.service.get_queue_service", lambda: fake_queue_service)
    monkeypatch.setattr("langflow.services.workspace.service._start_workspace_flow_build", fake_start_flow_build)

    events = await _collect_workspace_stream_events(
        WorkspaceRunService.stream_run_message(
            session=async_session,
            current_user=current_user,
            run=workspace_run,
            payload=WorkspaceRunMessageCreate(text="Which SKUs are at highest stockout risk?"),
        )
    )

    event_names = [event["event"] for event in events]
    # Post-tool events were consumed rather than dropped.
    assert "message.delta" in event_names
    assert "message.completed" in event_names
    assert events[-1]["payload"]["payload"]["status"] == "COMPLETED"

    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.COMPLETED
    messages = await WorkspaceRunService.list_run_messages(async_session, current_user, workspace_run.id)
    assert "Answer produced after the tool call" in {message.text for message in messages.items}


def _workspace_preflight_node(
    node_id: str, type_value: str, *, mode: str | None = None, template: dict | None = None
) -> dict:
    template = dict(template or {})
    if mode is not None:
        template["mode"] = {"value": mode}
    return {
        "id": node_id,
        "type": "genericNode",
        "data": {
            "id": node_id,
            "type": type_value,
            "node": {"display_name": "Policies" if "Policies" in type_value else type_value, "template": template},
        },
    }


def _inline_custom_workspace_preflight_node(
    node_id: str = "CustomComponent-J1CUM",
    *,
    type_value: str = "workspace_smoke_policy_probe",
    code: str
    | list[str] = "from langflow.custom import Component\n\nclass WorkspaceSmokePolicyProbe(Component):\n    pass\n",
) -> dict:
    return {
        "id": node_id,
        "type": "genericNode",
        "data": {
            "id": node_id,
            "type": type_value,
            "node": {
                "id": node_id,
                "type": type_value,
                "display_name": "Workspace Smoke Policy Probe",
                "metadata": {"module": f"custom_components.{type_value}"},
                "template": {
                    "code": {"value": code},
                    "tools_metadata": {
                        "value": [
                            {
                                "name": "workspace_smoke_policy_probe",
                                "args": [
                                    {"name": "resource_name"},
                                    {"name": "requested_action"},
                                    {"name": "reason"},
                                    {"name": "decision"},
                                    {"name": "emit_evidence"},
                                    {"name": "evidence_source_name"},
                                    {"name": "evidence_source_type"},
                                    {"name": "confidence"},
                                ],
                            }
                        ]
                    },
                },
            },
        },
    }


def _valid_policies_guard_artifact_template() -> dict:
    return {
        "enabled": {"value": True},
        "mode": {"value": "🛡️ Guard", "options": ["🛠️ Generate", "🛡️ Guard"]},
        "result.json": {
            "value": json.dumps(
                {
                    "out_dir": "tmp_toolguard/workspace_smoke/Step_2",
                    "domain": {
                        "app_name": "workspace_smoke",
                        "app_api_class_name": "WorkspaceSmokeApi",
                        "app_api_impl_class_name": "WorkspaceSmokeApiImpl",
                        "app_api_size": 1,
                        "app_types": {
                            "file_name": "workspace_smoke/app_types.py",
                            "content": "SmokePolicyProbeArgs = dict",
                        },
                        "app_api": {
                            "file_name": "workspace_smoke/app_api.py",
                            "content": "def smoke_policy_probe(): ...",
                        },
                        "app_api_impl": {
                            "file_name": "workspace_smoke/app_api_impl.py",
                            "content": "from .app_api import smoke_policy_probe",
                        },
                    },
                    "tools": {
                        "smoke_policy_probe": {
                            "tool": {"tool_name": "smoke_policy_probe", "policy_items": []},
                            "guard_fn_name": "guard_smoke_policy_probe",
                            "guard_file": {
                                "file_name": "workspace_smoke/smoke_policy_probe_guard.py",
                                "content": "def guard_smoke_policy_probe(args): return True",
                            },
                            "item_guard_files": [],
                            "test_files": [],
                        }
                    },
                }
            )
        },
        "workspace_smoke/app_types.py": {"value": "SmokePolicyProbeArgs = dict"},
        "workspace_smoke/app_api.py": {"value": "def smoke_policy_probe(): ..."},
        "workspace_smoke/app_api_impl.py": {"value": "from .app_api import smoke_policy_probe"},
        "workspace_smoke/smoke_policy_probe_guard.py": {"value": "def guard_smoke_policy_probe(args): return True"},
    }


async def _run_workspace_preflight_stream(
    *,
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
) -> list[dict[str, object]]:
    return await _collect_workspace_stream_events(
        WorkspaceRunService.stream_run_message(
            session=async_session,
            current_user=current_user,
            run=workspace_run,
            payload=WorkspaceRunMessageCreate(text="Preflight check"),
        )
    )


@pytest.mark.parametrize("component_name", ["RemovedWorkspaceMemoryProbe", "SmokePolicyProbe"])
async def test_stream_workspace_run_message_missing_component_preflight_fails_before_build(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
    component_name: str,
):
    flow = await async_session.get(Flow, workspace_run.flow_id)
    assert flow is not None
    flow.data = {"nodes": [_workspace_preflight_node(f"{component_name}-1", component_name)], "edges": []}
    await _persist(async_session, flow)

    def fake_migrate_flow_payload(payload):  # noqa: ARG001
        return SimpleNamespace(
            records=[
                SimpleNamespace(
                    legacy_value=component_name,
                    node_id=f"{component_name}-1",
                    error=SimpleNamespace(code="component-not-found-with-hint"),
                )
            ]
        )

    async def fail_start_flow_build(**kwargs):  # noqa: ARG001
        pytest.fail("preflight failure must not start a workspace flow build")

    monkeypatch.setattr("langflow.services.workspace.service.migrate_flow_payload", fake_migrate_flow_payload)
    monkeypatch.setattr("langflow.services.workspace.service._start_workspace_flow_build", fail_start_flow_build)

    events = await _run_workspace_preflight_stream(
        async_session=async_session,
        current_user=current_user,
        workspace_run=workspace_run,
    )

    assert [event["event"] for event in events] == [
        "run.status.updated",
        "message.created",
        "trace.event.created",
        "workspace.error",
        "run.status.updated",
    ]
    assert events[3]["payload"]["error"] == f"Missing component: {component_name}"
    trace_payload = events[2]["payload"]["payload"]["raw_event"]
    assert trace_payload["reason"] == "workspace_flow_preflight_failed"
    assert trace_payload["missingComponents"] == [{"component": component_name, "nodeId": f"{component_name}-1"}]
    assert trace_payload["sourceFlowId"] == str(workspace_run.flow_id)
    assert trace_payload["runId"] == str(workspace_run.id)
    assert all(
        event["payload"].get("payload", {}).get("raw_event", {}).get("reason") != "no_visible_assistant_response"
        for event in events
        if isinstance(event.get("payload"), dict)
    )
    messages = await WorkspaceRunService.list_run_messages(async_session, current_user, workspace_run.id)
    assert [(message.actor, message.text) for message in messages.items] == [("user", "Preflight check")]
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.FAILED


async def test_workspace_inline_custom_component_missing_registration_passes_preflight(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    flow = await async_session.get(Flow, workspace_run.flow_id)
    assert flow is not None
    flow.data = {"nodes": [_inline_custom_workspace_preflight_node()], "edges": []}
    await _persist(async_session, flow)

    def fake_migrate_flow_payload(payload):  # noqa: ARG001
        return SimpleNamespace(
            records=[
                SimpleNamespace(
                    legacy_value="workspace_smoke_policy_probe",
                    node_id="CustomComponent-J1CUM",
                    error=SimpleNamespace(code="component-not-found-with-hint"),
                )
            ]
        )

    monkeypatch.setattr("langflow.services.workspace.service.migrate_flow_payload", fake_migrate_flow_payload)

    preflight_error = await WorkspaceRunService._workspace_runtime_preflight_error(
        session=async_session,
        run=workspace_run,
        execution_flow_id=flow.id,
    )

    assert preflight_error is None
    trace_events = (
        await async_session.exec(select(WorkspaceRunEvent).where(WorkspaceRunEvent.run_id == workspace_run.id))
    ).all()
    raw_events = [event.payload_json.get("raw_event", {}) for event in trace_events if event.payload_json]
    assert any(
        raw_event.get("reason") == "inline_custom_component_unregistered_but_code_present"
        and raw_event.get("component_type") == "workspace_smoke_policy_probe"
        and raw_event.get("node_id") == "CustomComponent-J1CUM"
        and raw_event.get("metadata_module") == "custom_components.workspace_smoke_policy_probe"
        and raw_event.get("inline_code_present") is True
        and raw_event.get("resolved_as") == "inline_custom"
        for raw_event in raw_events
    )


async def test_workspace_missing_normal_component_still_fails_preflight(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    component_name = "totally_missing_component"
    flow = await async_session.get(Flow, workspace_run.flow_id)
    assert flow is not None
    flow.data = {"nodes": [_workspace_preflight_node("missing-1", component_name)], "edges": []}
    await _persist(async_session, flow)

    def fake_migrate_flow_payload(payload):  # noqa: ARG001
        return SimpleNamespace(
            records=[
                SimpleNamespace(
                    legacy_value=component_name,
                    node_id="missing-1",
                    error=SimpleNamespace(code="component-not-found-with-hint"),
                )
            ]
        )

    monkeypatch.setattr("langflow.services.workspace.service.migrate_flow_payload", fake_migrate_flow_payload)

    preflight_error = await WorkspaceRunService._workspace_runtime_preflight_error(
        session=async_session,
        run=workspace_run,
        execution_flow_id=flow.id,
    )

    assert preflight_error is not None
    assert preflight_error["error"] == f"Missing component: {component_name}"


async def test_workspace_legacy_custom_component_without_code_still_fails_preflight(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    flow = await async_session.get(Flow, workspace_run.flow_id)
    assert flow is not None
    flow.data = {"nodes": [_workspace_preflight_node("CustomComponent-old", "old_missing_component")], "edges": []}
    await _persist(async_session, flow)

    def fake_migrate_flow_payload(payload):  # noqa: ARG001
        return SimpleNamespace(
            records=[
                SimpleNamespace(
                    legacy_value="old_missing_component",
                    node_id="CustomComponent-old",
                    error=SimpleNamespace(code="component-not-found-with-hint"),
                )
            ]
        )

    monkeypatch.setattr("langflow.services.workspace.service.migrate_flow_payload", fake_migrate_flow_payload)

    preflight_error = await WorkspaceRunService._workspace_runtime_preflight_error(
        session=async_session,
        run=workspace_run,
        execution_flow_id=flow.id,
    )

    assert preflight_error is not None
    assert preflight_error["error"] == "Missing component: old_missing_component"


async def test_workspace_inline_custom_component_compile_error_is_sanitized(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
):
    flow = await async_session.get(Flow, workspace_run.flow_id)
    assert flow is not None
    invalid_code = "class WorkspaceSmokePolicyProbe(Component):\n def bad(:\n"
    flow.data = {
        "nodes": [_inline_custom_workspace_preflight_node(code=invalid_code)],
        "edges": [],
    }
    await _persist(async_session, flow)

    mapped = await WorkspaceRunService._map_inline_custom_component_error(
        session=async_session,
        run=workspace_run,
        error_payload={"nodeId": "CustomComponent-J1CUM", "error": "SyntaxError: invalid syntax"},
    )

    assert mapped["reason"] == "custom_component_compile_failed"
    assert mapped["error"] == "custom_component_compile_failed"
    assert mapped["node_id"] == "CustomComponent-J1CUM"
    assert "SyntaxError" in mapped["message"]
    assert "class WorkspaceSmokePolicyProbe" not in json.dumps(mapped)


async def test_workspace_inline_custom_component_runtime_error_is_sanitized(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
):
    flow = await async_session.get(Flow, workspace_run.flow_id)
    assert flow is not None
    flow.data = {"nodes": [_inline_custom_workspace_preflight_node()], "edges": []}
    await _persist(async_session, flow)

    mapped = await WorkspaceRunService._map_inline_custom_component_error(
        session=async_session,
        run=workspace_run,
        error_payload={
            "nodeId": "CustomComponent-J1CUM",
            "error": "ValueError: boom secret token ABC12345678901234567890",
        },
    )

    assert mapped["reason"] == "custom_component_runtime_failed"
    assert "ABC12345678901234567890" not in mapped["message"]
    assert "secret token" not in mapped["message"].lower()


async def test_workspace_inline_custom_component_list_code_counts_as_inline(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    flow = await async_session.get(Flow, workspace_run.flow_id)
    assert flow is not None
    flow.data = {
        "nodes": [
            _inline_custom_workspace_preflight_node(
                code=[
                    "from langflow.custom import Component",
                    "class WorkspaceSmokePolicyProbe(Component):",
                    "    pass",
                ]
            )
        ],
        "edges": [],
    }
    await _persist(async_session, flow)

    def fake_migrate_flow_payload(payload):  # noqa: ARG001
        return SimpleNamespace(
            records=[
                SimpleNamespace(
                    legacy_value="workspace_smoke_policy_probe",
                    node_id="CustomComponent-J1CUM",
                    error=SimpleNamespace(code="component-not-found-with-hint"),
                )
            ]
        )

    monkeypatch.setattr("langflow.services.workspace.service.migrate_flow_payload", fake_migrate_flow_payload)

    preflight_error = await WorkspaceRunService._workspace_runtime_preflight_error(
        session=async_session,
        run=workspace_run,
        execution_flow_id=flow.id,
    )

    assert preflight_error is None


async def test_workspace_inline_custom_error_uses_text_before_boolean_error(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
):
    flow = await async_session.get(Flow, workspace_run.flow_id)
    assert flow is not None
    flow.data = {"nodes": [_inline_custom_workspace_preflight_node()], "edges": []}
    await _persist(async_session, flow)

    mapped = await WorkspaceRunService._map_inline_custom_component_error(
        session=async_session,
        run=workspace_run,
        error_payload={
            "nodeId": "CustomComponent-J1CUM",
            "error": True,
            "message": "SyntaxError: invalid syntax in inline component",
        },
    )

    assert mapped["reason"] == "custom_component_compile_failed"
    assert mapped["message"] == "SyntaxError: invalid syntax in inline component"


async def test_workspace_inline_custom_error_requires_payload_correlation(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
):
    flow = await async_session.get(Flow, workspace_run.flow_id)
    assert flow is not None
    flow.data = {"nodes": [_inline_custom_workspace_preflight_node()], "edges": []}
    await _persist(async_session, flow)

    original_payload = {"component": "OtherComponent", "error": "ValueError: unrelated failure"}
    mapped = await WorkspaceRunService._map_inline_custom_component_error(
        session=async_session,
        run=workspace_run,
        error_payload=original_payload,
    )

    assert mapped is original_payload


async def test_workspace_inline_custom_invalid_end_vertex_maps_to_custom_error(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
):
    flow = await async_session.get(Flow, workspace_run.flow_id)
    assert flow is not None
    flow.data = {"nodes": [_inline_custom_workspace_preflight_node()], "edges": []}
    await _persist(async_session, flow)

    mapped = await WorkspaceRunService._map_inline_custom_component_end_vertex_error(
        session=async_session,
        run=workspace_run,
        build_data={
            "id": "CustomComponent-J1CUM",
            "valid": False,
            "error": True,
            "message": "SyntaxError: invalid syntax in inline component",
        },
    )

    assert mapped is not None
    assert mapped["reason"] == "custom_component_compile_failed"
    assert mapped["node_id"] == "CustomComponent-J1CUM"


async def test_stream_workspace_run_message_policies_generate_mode_preflight_fails_before_build(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    flow = await async_session.get(Flow, workspace_run.flow_id)
    assert flow is not None
    flow.data = {
        "nodes": [
            _workspace_preflight_node(
                "policies-1",
                "ext:models_and_agents:PoliciesComponent@official",
                mode="🛠️ Generate",
            )
        ],
        "edges": [],
    }
    await _persist(async_session, flow)

    async def fail_start_flow_build(**kwargs):  # noqa: ARG001
        pytest.fail("Policies Generate mode preflight failure must not start a workspace flow build")

    monkeypatch.setattr("langflow.services.workspace.service._start_workspace_flow_build", fail_start_flow_build)

    events = await _run_workspace_preflight_stream(
        async_session=async_session,
        current_user=current_user,
        workspace_run=workspace_run,
    )

    assert events[3]["event"] == "workspace.error"
    assert events[3]["payload"]["error"].startswith("Policies Generate mode is not supported")
    assert events[2]["payload"]["payload"]["raw_event"]["nodeLocations"] == [
        {"nodeId": "policies-1", "component": "Policies", "mode": "🛠️ Generate"}
    ]
    assert events[-1]["payload"]["payload"]["status"] == "FAILED"


def test_workspace_policies_generate_detection_uses_selected_mode_value_only():
    flow_data = {
        "nodes": [
            _workspace_preflight_node(
                "policies-guard",
                "ext:models_and_agents:PoliciesComponent@official",
                template=_valid_policies_guard_artifact_template(),
            )
        ],
        "edges": [],
    }

    assert "Generate" in json.dumps(flow_data)
    assert WorkspaceRunService._find_policies_generate_mode_nodes(flow_data) == []
    assert WorkspaceRunService._find_invalid_policies_guard_artifact_nodes(flow_data) == []


def test_workspace_policies_guard_accepts_legacy_results_json_name():
    template = _valid_policies_guard_artifact_template()
    template["results.json"] = template.pop("result.json")
    flow_data = {
        "nodes": [
            _workspace_preflight_node(
                "policies-legacy-result-name",
                "ext:models_and_agents:PoliciesComponent@official",
                template=template,
            )
        ],
        "edges": [],
    }

    assert WorkspaceRunService._find_invalid_policies_guard_artifact_nodes(flow_data) == []


def test_workspace_policies_guard_rejects_incomplete_result_metadata():
    template = _valid_policies_guard_artifact_template()
    result = json.loads(template["result.json"]["value"])
    del result["tools"]["smoke_policy_probe"]["guard_fn_name"]
    template["result.json"]["value"] = json.dumps(result)
    flow_data = {
        "nodes": [
            _workspace_preflight_node(
                "policies-incomplete-result",
                "ext:models_and_agents:PoliciesComponent@official",
                template=template,
            )
        ],
        "edges": [],
    }

    assert WorkspaceRunService._find_invalid_policies_guard_artifact_nodes(flow_data) == [
        {
            "nodeId": "policies-incomplete-result",
            "component": "Policies",
            "mode": "🛡️ Guard",
            "reason": "invalid_guard_artifact",
        }
    ]


def test_workspace_policies_guard_rejects_missing_per_tool_metadata():
    template = _valid_policies_guard_artifact_template()
    result = json.loads(template["result.json"]["value"])
    del result["tools"]["smoke_policy_probe"]["tool"]
    template["result.json"]["value"] = json.dumps(result)
    flow_data = {
        "nodes": [
            _workspace_preflight_node(
                "policies-missing-tool-metadata",
                "ext:models_and_agents:PoliciesComponent@official",
                template=template,
            )
        ],
        "edges": [],
    }

    assert WorkspaceRunService._find_invalid_policies_guard_artifact_nodes(flow_data) == [
        {
            "nodeId": "policies-missing-tool-metadata",
            "component": "Policies",
            "mode": "🛡️ Guard",
            "reason": "invalid_guard_artifact",
        }
    ]


def test_workspace_policies_guard_accepts_empty_tool_map():
    template = _valid_policies_guard_artifact_template()
    result = json.loads(template["result.json"]["value"])
    result["tools"] = {}
    template["result.json"]["value"] = json.dumps(result)
    flow_data = {
        "nodes": [
            _workspace_preflight_node(
                "policies-empty-tools",
                "ext:models_and_agents:PoliciesComponent@official",
                template=template,
            )
        ],
        "edges": [],
    }

    assert WorkspaceRunService._find_invalid_policies_guard_artifact_nodes(flow_data) == []


def test_workspace_policies_guard_does_not_require_test_files_as_template_inputs():
    template = _valid_policies_guard_artifact_template()
    result = json.loads(template["result.json"]["value"])
    result["tools"]["smoke_policy_probe"]["test_files"] = [
        {"file_name": "workspace_smoke/tests/test_guard.py", "content": "def test_guard(): pass"}
    ]
    template["result.json"]["value"] = json.dumps(result)
    flow_data = {
        "nodes": [
            _workspace_preflight_node(
                "policies-test-files",
                "ext:models_and_agents:PoliciesComponent@official",
                template=template,
            )
        ],
        "edges": [],
    }

    assert WorkspaceRunService._find_invalid_policies_guard_artifact_nodes(flow_data) == []


async def test_workspace_policies_guard_legacy_result_name_is_normalized_for_runtime(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
):
    template = _valid_policies_guard_artifact_template()
    template["results.json"] = template.pop("result.json")
    flow = await async_session.get(Flow, workspace_run.flow_id)
    assert flow is not None
    flow.data = {
        "nodes": [
            _workspace_preflight_node(
                "policies-legacy-normalize",
                "ext:models_and_agents:PoliciesComponent@official",
                template=template,
            )
        ],
        "edges": [],
    }
    await _persist(async_session, flow)

    normalized_flow_data: list[dict[str, Any]] = []
    preflight_error = await WorkspaceRunService._workspace_runtime_preflight_error(
        session=async_session,
        run=workspace_run,
        execution_flow_id=flow.id,
        normalized_flow_data_out=normalized_flow_data,
    )

    assert preflight_error is None
    await async_session.refresh(flow)
    persisted_template = flow.data["nodes"][0]["data"]["node"]["template"]
    assert "result.json" not in persisted_template
    normalized_template = normalized_flow_data[0]["nodes"][0]["data"]["node"]["template"]
    assert normalized_template["result.json"] == normalized_template["results.json"]


def test_workspace_policies_guard_rejects_null_item_guard_file_until_runtime_skips_it():
    template = _valid_policies_guard_artifact_template()
    result = json.loads(template["result.json"]["value"])
    result["tools"]["smoke_policy_probe"]["item_guard_files"] = [None]
    template["result.json"]["value"] = json.dumps(result)
    flow_data = {
        "nodes": [
            _workspace_preflight_node(
                "policies-null-item-guard",
                "ext:models_and_agents:PoliciesComponent@official",
                template=template,
            )
        ],
        "edges": [],
    }

    assert WorkspaceRunService._find_invalid_policies_guard_artifact_nodes(flow_data) == [
        {
            "nodeId": "policies-null-item-guard",
            "component": "Policies",
            "mode": "🛡️ Guard",
            "reason": "invalid_guard_artifact",
        }
    ]


async def test_workspace_policies_generate_selected_mode_preflight_fails(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
):
    flow = await async_session.get(Flow, workspace_run.flow_id)
    assert flow is not None
    flow.data = {
        "nodes": [
            _workspace_preflight_node(
                "policies-generate",
                "ext:models_and_agents:PoliciesComponent@official",
                template={"mode": {"value": "🛠️ Generate", "options": ["🛠️ Generate", "🛡️ Guard"]}},
            )
        ],
        "edges": [],
    }
    await _persist(async_session, flow)

    preflight_error = await WorkspaceRunService._workspace_runtime_preflight_error(
        session=async_session,
        run=workspace_run,
        execution_flow_id=flow.id,
    )

    assert preflight_error is not None
    assert preflight_error["error"].startswith("Policies Generate mode is not supported")


async def test_workspace_policies_guard_missing_artifact_preflight_fails_with_specific_reason(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
):
    flow = await async_session.get(Flow, workspace_run.flow_id)
    assert flow is not None
    flow.data = {
        "nodes": [
            _workspace_preflight_node(
                "policies-missing-artifact",
                "ext:models_and_agents:PoliciesComponent@official",
                template={"enabled": {"value": True}, "mode": {"value": "🛡️ Guard"}},
            )
        ],
        "edges": [],
    }
    await _persist(async_session, flow)

    preflight_error = await WorkspaceRunService._workspace_runtime_preflight_error(
        session=async_session,
        run=workspace_run,
        execution_flow_id=flow.id,
    )

    assert preflight_error is not None
    assert preflight_error["error"] == "missing_guard_artifact"
    assert preflight_error["trace_payload"]["reason"] == "missing_guard_artifact"


async def test_workspace_policies_guard_valid_artifact_preflight_passes(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
):
    flow = await async_session.get(Flow, workspace_run.flow_id)
    assert flow is not None
    flow.data = {
        "nodes": [
            _workspace_preflight_node(
                "policies-valid-artifact",
                "ext:models_and_agents:PoliciesComponent@official",
                template=_valid_policies_guard_artifact_template(),
            )
        ],
        "edges": [],
    }
    await _persist(async_session, flow)

    preflight_error = await WorkspaceRunService._workspace_runtime_preflight_error(
        session=async_session,
        run=workspace_run,
        execution_flow_id=flow.id,
    )

    assert preflight_error is None


async def test_stream_workspace_run_message_valid_migrated_flow_proceeds_to_build(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    flow = await async_session.get(Flow, workspace_run.flow_id)
    assert flow is not None
    flow.data = {"nodes": [_workspace_preflight_node("memory-1", "SmokePolicyProbe")], "edges": []}
    await _persist(async_session, flow)
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    build_started = False

    async def fake_start_flow_build(**kwargs):  # noqa: ARG001
        nonlocal build_started
        build_started = True
        fake_queue_service.set_events([{"event": "token", "data": {"chunk": "ok"}}, {"event": "end", "data": {}}])
        return "valid-migrated-flow-job"

    monkeypatch.setattr("langflow.services.workspace.service.get_queue_service", lambda: fake_queue_service)
    monkeypatch.setattr("langflow.services.workspace.service._start_workspace_flow_build", fake_start_flow_build)

    events = await _run_workspace_preflight_stream(
        async_session=async_session,
        current_user=current_user,
        workspace_run=workspace_run,
    )

    assert build_started is True
    event_names = [event["event"] for event in events]
    assert "message.delta" in event_names
    assert event_names.index("workspace.build.started") < event_names.index("message.delta")
    build_started_payload = next(
        event["payload"]["payload"] for event in events if event["event"] == "workspace.build.started"
    )
    assert build_started_payload == {
        "job_id": "valid-migrated-flow-job",
        "run_id": str(workspace_run.id),
        "source_flow_id": str(workspace_run.flow_id),
        "virtual_flow_id": str(workspace_run.flow_id),
        "flow_id": str(workspace_run.flow_id),
        "session_id": workspace_run.session_id,
    }
    assert fake_queue_service.registered_job_owners == [("valid-migrated-flow-job", current_user.id)]
    assert events[-1]["payload"]["payload"]["status"] == "COMPLETED"


async def test_stream_workspace_run_message_starts_build_before_first_yield(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    start_calls = 0

    async def fake_start_flow_build(**kwargs):  # noqa: ARG001
        nonlocal start_calls
        start_calls += 1
        fake_queue_service.set_events([{"event": "token", "data": {"chunk": "ok"}}, {"event": "end", "data": {}}])
        return "build-before-yield-job"

    monkeypatch.setattr("langflow.services.workspace.service.get_queue_service", lambda: fake_queue_service)
    monkeypatch.setattr("langflow.services.workspace.service._start_workspace_flow_build", fake_start_flow_build)

    stream = WorkspaceRunService.stream_run_message(
        session=async_session,
        current_user=current_user,
        run=workspace_run,
        payload=WorkspaceRunMessageCreate(text="Start build before yielding"),
    )
    first_event = json.loads((await anext(stream))["data"])

    assert start_calls == 1
    assert first_event["event"] == "run.status.updated"
    persisted_events = (
        await async_session.exec(select(WorkspaceRunEvent).where(WorkspaceRunEvent.run_id == workspace_run.id))
    ).all()
    build_started_events = [event for event in persisted_events if event.event_type == "workspace.build.started"]
    assert len(build_started_events) == 1
    assert build_started_events[0].summary == "Workspace build job started"
    assert build_started_events[0].payload_json == {
        "job_id": "build-before-yield-job",
        "run_id": str(workspace_run.id),
        "source_flow_id": str(workspace_run.flow_id),
        "virtual_flow_id": str(workspace_run.flow_id),
        "flow_id": str(workspace_run.flow_id),
        "session_id": workspace_run.session_id,
    }
    listed_events = await WorkspaceRunService.list_run_events(
        async_session,
        current_user,
        workspace_run.id,
        event_type="workspace.build.started",
    )
    assert len(listed_events.items) == 1
    assert listed_events.items[0].event_type == "workspace.build.started"
    assert listed_events.items[0].payload["job_id"] == "build-before-yield-job"
    assert listed_events.items[0].payload["run_id"] == str(workspace_run.id)
    assert fake_queue_service.registered_job_owners == [("build-before-yield-job", current_user.id)]
    await stream.aclose()


async def test_stream_workspace_run_message_cancel_after_first_yield_has_terminal_startup_event(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    fake_queue_service = _WorkspaceStreamFakeQueueService()

    async def fake_start_flow_build(**kwargs):  # noqa: ARG001
        fake_queue_service.set_events([{"event": "token", "data": {"chunk": "ok"}}, {"event": "end", "data": {}}])
        return "cancel-after-first-yield-job"

    monkeypatch.setattr("langflow.services.workspace.service.get_queue_service", lambda: fake_queue_service)
    monkeypatch.setattr("langflow.services.workspace.service._start_workspace_flow_build", fake_start_flow_build)

    stream = WorkspaceRunService.stream_run_message(
        session=async_session,
        current_user=current_user,
        run=workspace_run,
        payload=WorkspaceRunMessageCreate(text="Cancel after first event"),
    )
    await anext(stream)
    await stream.aclose()

    await async_session.refresh(workspace_run)
    persisted_event_types = (
        await async_session.exec(
            select(WorkspaceRunEvent.event_type).where(WorkspaceRunEvent.run_id == workspace_run.id)
        )
    ).all()
    assert "workspace.build.started" in persisted_event_types
    assert workspace_run.status == WorkspaceRunStatus.FAILED
    assert fake_queue_service.registered_job_owners == [("cancel-after-first-yield-job", current_user.id)]


async def test_workspace_build_queue_first_event_timeout_fails_live_build(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    fake_queue_service.queue = asyncio.Queue()
    fake_queue_service.event_task = asyncio.create_task(asyncio.sleep(3600))
    monkeypatch.setattr("langflow.services.workspace.service.WORKSPACE_BUILD_FIRST_EVENT_TIMEOUT_S", 0.01)

    async def delayed_build_event() -> None:
        await asyncio.sleep(0.02)
        assert fake_queue_service.queue is not None
        fake_queue_service.queue.put_nowait(
            ("token", (json.dumps({"event": "token", "data": {"chunk": "still running"}}) + "\n\n").encode(), 0.0)
        )
        fake_queue_service.queue.put_nowait(("end", (json.dumps({"event": "end", "data": {}}) + "\n\n").encode(), 0.0))

    delayed_event_task = asyncio.create_task(delayed_build_event())
    try:
        events = [
            envelope
            async for envelope in WorkspaceRunService._workspace_envelopes_from_build_queue(
                session=async_session,
                run=workspace_run,
                queue_service=fake_queue_service,
                job_id="first-event-timeout-job",
            )
        ]
    finally:
        delayed_event_task.cancel()
        fake_queue_service.event_task.cancel()

    event_names = [event["event"] for event in events]
    assert event_names == ["workspace.error", "trace.event.created", "run.status.updated"]
    assert events[0]["payload"]["reason"] == "workspace_build_first_event_timeout"
    assert events[1]["payload"]["payload"]["raw_event"]["job_id"] == "first-event-timeout-job"
    assert events[1]["payload"]["payload"]["raw_event"]["run_id"] == str(workspace_run.id)
    assert events[1]["payload"]["payload"]["raw_event"]["reason"] == "workspace_build_first_event_timeout"
    assert events[1]["payload"]["payload"]["raw_event"]["visible_assistant_output_seen"] is False
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.FAILED
    assert fake_queue_service.cancelled_job_ids == ["first-event-timeout-job"]


async def test_workspace_build_queue_task_exception_fails_after_visible_output(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
):
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    fake_queue_service.queue = asyncio.Queue()
    fake_queue_service.queue.put_nowait(
        ("token", (json.dumps({"event": "token", "data": {"chunk": "partial"}}) + "\n\n").encode(), 0.0)
    )

    async def failed_build_task() -> None:
        msg = "producer crashed"
        raise RuntimeError(msg)

    fake_queue_service.event_task = asyncio.create_task(failed_build_task())
    await asyncio.sleep(0)

    events = [
        envelope
        async for envelope in WorkspaceRunService._workspace_envelopes_from_build_queue(
            session=async_session,
            run=workspace_run,
            queue_service=fake_queue_service,
            job_id="task-exception-job",
        )
    ]

    event_names = [event["event"] for event in events]
    assert event_names == [
        "trace.event.created",
        "message.delta",
        "workspace.error",
        "trace.event.created",
        "run.status.updated",
    ]
    assert events[2]["payload"]["reason"] == "build_task_exception"
    assert events[3]["payload"]["summary"] == "build_task_exception"
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.FAILED


async def test_workspace_build_task_failure_fails_after_success_fallback(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="Run policy-only smoke validation",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    await _persist(async_session, user_message)
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    fake_queue_service.queue = asyncio.Queue()
    fake_queue_service.queue.put_nowait(
        (
            "tool",
            (
                json.dumps(
                    {
                        "event": "workspace.tool.result",
                        "data": {"message": "SMOKE_POLICY_ALLOWED: access granted", "evidence_scheduled": False},
                    }
                )
                + "\n\n"
            ).encode(),
            0.0,
        )
    )

    async def failed_build_task() -> None:
        msg = "producer crashed"
        raise RuntimeError(msg)

    fake_queue_service.event_task = asyncio.create_task(failed_build_task())
    await asyncio.sleep(0)

    events = [
        envelope
        async for envelope in WorkspaceRunService._workspace_envelopes_from_build_queue(
            session=async_session,
            run=workspace_run,
            queue_service=fake_queue_service,
            job_id="task-exception-safe-fallback-job",
            current_user=current_user,
            since_message_id_or_timestamp=user_message,
        )
    ]

    event_names = [event["event"] for event in events]
    assert "message.created" in event_names
    assert "message.completed" in event_names
    assert event_names[-1] == "run.status.updated"
    created = next(event for event in events if event["event"] == "message.created")
    assert "SMOKE_POLICY_ALLOWED" in created["payload"]["text"]
    assert "Company data used: no." in created["payload"]["text"]
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.FAILED


async def test_policy_denied_terminal_fallback_replaces_prior_partial_output(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="Run denied policy smoke validation",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    partial_assistant = MessageTable(
        text="partial streamed output",
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={
            "workspace_run_id": str(workspace_run.id),
            "user_id": str(current_user.id),
            "parent_message_id": str(user_message.id),
            "workspace_turn_id": str(user_message.id),
        },
    )
    await _persist(async_session, user_message, partial_assistant)
    state = WorkspaceBuildStreamState(visible_assistant_output_seen=True)
    WorkspaceRunService._remember_safe_tool_result(
        state,
        WorkspaceRunService._extract_safe_workspace_assistant_candidate(
            {"ok": False, "error": {"message": "SMOKE_POLICY_DENIED: blocked"}}
        ),
    )

    envelopes = await WorkspaceRunService._try_synthesize_safe_fallback_before_terminal(
        async_session,
        workspace_run,
        state=state,
        prompt_text=user_message.text,
        current_user=current_user,
        user_message=user_message,
        since_message_id_or_timestamp=user_message,
        emitted_message_ids=set(),
        allowed_outcomes={"policy_denied"},
    )

    assert [envelope["event"] for envelope in envelopes] == [
        "trace.event.created",
        "message.created",
        "message.completed",
    ]
    await async_session.refresh(partial_assistant)
    assert partial_assistant.text == "SMOKE_POLICY_DENIED: blocked\nCompany data used: no."
    messages = (await async_session.exec(select(MessageTable))).all()
    assistant_messages = [
        message
        for message in messages
        if WorkspaceRunService._derive_message_actor(message.sender, message.sender_name) == "assistant"
    ]
    assert assistant_messages == [partial_assistant]


async def test_workspace_build_queue_idle_timeout_fails_after_build_start(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    fake_queue_service.queue = asyncio.Queue()
    fake_queue_service.queue.put_nowait(
        (
            "build_start",
            (json.dumps({"event": "build_start", "data": {"job_id": "idle-timeout-job"}}) + "\n\n").encode(),
            0.0,
        )
    )
    fake_queue_service.event_task = asyncio.create_task(asyncio.sleep(3600))
    monkeypatch.setattr("langflow.services.workspace.service.WORKSPACE_BUILD_IDLE_TIMEOUT_S", 0.01)

    try:
        events = [
            envelope
            async for envelope in WorkspaceRunService._workspace_envelopes_from_build_queue(
                session=async_session,
                run=workspace_run,
                queue_service=fake_queue_service,
                job_id="idle-timeout-job",
            )
        ]
    finally:
        fake_queue_service.event_task.cancel()

    assert [event["event"] for event in events] == [
        "trace.event.created",
        "workspace.error",
        "trace.event.created",
        "run.status.updated",
    ]
    assert events[1]["payload"]["reason"] == "workspace_build_idle_timeout"
    assert events[2]["payload"]["payload"]["raw_event"]["event_counts"] == {"build_start": 1}
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.FAILED
    assert fake_queue_service.cancelled_job_ids == ["idle-timeout-job"]


async def test_workspace_build_queue_max_duration_timeout_preserves_reason(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    fake_queue_service.queue = asyncio.Queue()
    fake_queue_service.event_task = asyncio.create_task(asyncio.sleep(3600))
    monkeypatch.setattr("langflow.services.workspace.service.WORKSPACE_BUILD_FIRST_EVENT_TIMEOUT_S", 10)
    monkeypatch.setattr("langflow.services.workspace.service.WORKSPACE_BUILD_MAX_DURATION_S", 0.01)

    try:
        events = [
            envelope
            async for envelope in WorkspaceRunService._workspace_envelopes_from_build_queue(
                session=async_session,
                run=workspace_run,
                queue_service=fake_queue_service,
                job_id="max-duration-timeout-job",
            )
        ]
    finally:
        fake_queue_service.event_task.cancel()

    assert events[0]["payload"]["reason"] == "workspace_build_max_duration_timeout"
    assert events[1]["payload"]["payload"]["raw_event"]["reason"] == "workspace_build_max_duration_timeout"
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.FAILED
    assert fake_queue_service.cancelled_job_ids == ["max-duration-timeout-job"]


async def test_workspace_build_queue_drains_non_asyncio_queue_before_task_reconciliation(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
):
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    fake_queue_service.queue = _WorkspaceStreamLaggingQueueWrapper(
        [{"event": "token", "data": {"chunk": "drained"}}, {"event": "end", "data": {}}]
    )

    async def completed_build_task() -> None:
        return None

    fake_queue_service.event_task = asyncio.create_task(completed_build_task())
    await asyncio.sleep(0)

    events = [
        envelope
        async for envelope in WorkspaceRunService._workspace_envelopes_from_build_queue(
            session=async_session,
            run=workspace_run,
            queue_service=fake_queue_service,
            job_id="lagging-wrapper-job",
        )
    ]

    assert [event["event"] for event in events] == ["trace.event.created", "message.delta", "run.status.updated"]
    assert events[1]["payload"] == {"delta": "drained", "message_id": ""}
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.COMPLETED


async def test_workspace_build_queue_done_clean_without_terminal_event_fails(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
):
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    fake_queue_service.queue = asyncio.Queue()
    fake_queue_service.queue.put_nowait(
        ("token", (json.dumps({"event": "token", "data": {"chunk": "partial"}}) + "\n\n").encode(), 0.0)
    )

    async def completed_build_task() -> None:
        return None

    fake_queue_service.event_task = asyncio.create_task(completed_build_task())
    await asyncio.sleep(0)

    events = [
        envelope
        async for envelope in WorkspaceRunService._workspace_envelopes_from_build_queue(
            session=async_session,
            run=workspace_run,
            queue_service=fake_queue_service,
            job_id="clean-no-terminal-job",
        )
    ]

    assert [event["event"] for event in events] == [
        "trace.event.created",
        "message.delta",
        "workspace.error",
        "trace.event.created",
        "run.status.updated",
    ]
    assert events[2]["payload"]["reason"] == "build_task_completed_without_terminal_event"
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.FAILED


async def test_workspace_build_queue_done_after_completed_add_message_completes_run(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    fake_queue_service.queue = asyncio.Queue()
    fake_queue_service.queue.put_nowait(
        (
            "add_message",
            (
                json.dumps(
                    {
                        "event": "add_message",
                        "data": {"data": {"result": "Completed assistant answer"}, "properties": {"state": "complete"}},
                    }
                )
                + "\n\n"
            ).encode(),
            0.0,
        )
    )

    async def completed_build_task() -> None:
        return None

    fake_queue_service.event_task = asyncio.create_task(completed_build_task())
    await asyncio.sleep(0)

    events = [
        envelope
        async for envelope in WorkspaceRunService._workspace_envelopes_from_build_queue(
            session=async_session,
            run=workspace_run,
            queue_service=fake_queue_service,
            job_id="clean-completed-add-message-job",
        )
    ]

    assert [event["event"] for event in events] == [
        "trace.event.created",
        "message.created",
        "message.completed",
        "run.status.updated",
    ]
    assert events[-1]["payload"]["payload"]["status"] == "COMPLETED"
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.COMPLETED


async def test_workspace_build_queue_done_after_completed_add_message_checks_failed_graph_job(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    graph_run_id = uuid4()
    await _persist(async_session, Job(job_id=graph_run_id, flow_id=workspace_run.flow_id, status=JobStatus.FAILED))
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    fake_queue_service.queue = asyncio.Queue()
    fake_queue_service.queue.put_nowait(
        (
            "add_message",
            (
                json.dumps(
                    {
                        "event": "add_message",
                        "data": {
                            "data": {"result": "Completed assistant answer before graph failure"},
                            "properties": {"state": "complete", "graphRunId": str(graph_run_id)},
                        },
                    }
                )
                + "\n\n"
            ).encode(),
            0.0,
        )
    )

    async def completed_build_task() -> None:
        return None

    fake_queue_service.event_task = asyncio.create_task(completed_build_task())
    await asyncio.sleep(0)

    events = [
        envelope
        async for envelope in WorkspaceRunService._workspace_envelopes_from_build_queue(
            session=async_session,
            run=workspace_run,
            queue_service=fake_queue_service,
            job_id="clean-completed-add-message-failed-graph-job",
        )
    ]

    assert [event["event"] for event in events] == [
        "trace.event.created",
        "message.created",
        "message.completed",
        "workspace.error",
        "trace.event.created",
        "run.status.updated",
    ]
    assert events[4]["payload"]["payload"].get("raw_event", {}).get("reason") == "build_job_failed"
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.FAILED


async def test_workspace_build_queue_sentinel_after_completed_add_message_checks_failed_graph_job(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    graph_run_id = uuid4()
    await _persist(async_session, Job(job_id=graph_run_id, flow_id=workspace_run.flow_id, status=JobStatus.FAILED))
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    fake_queue_service.queue = asyncio.Queue()
    fake_queue_service.queue.put_nowait(
        (
            "add_message",
            (
                json.dumps(
                    {
                        "event": "add_message",
                        "data": {
                            "data": {"result": "Completed assistant answer before sentinel graph failure"},
                            "properties": {"state": "complete", "graphRunId": str(graph_run_id)},
                        },
                    }
                )
                + "\n\n"
            ).encode(),
            0.0,
        )
    )
    fake_queue_service.queue.put_nowait((None, None, 0.0))

    async def completed_build_task() -> None:
        return None

    fake_queue_service.event_task = asyncio.create_task(completed_build_task())
    await asyncio.sleep(0)

    events = [
        envelope
        async for envelope in WorkspaceRunService._workspace_envelopes_from_build_queue(
            session=async_session,
            run=workspace_run,
            queue_service=fake_queue_service,
            job_id="sentinel-completed-add-message-failed-graph-job",
        )
    ]

    assert [event["event"] for event in events] == [
        "trace.event.created",
        "message.created",
        "message.completed",
        "workspace.error",
        "trace.event.created",
        "run.status.updated",
    ]
    assert events[4]["payload"]["payload"].get("raw_event", {}).get("reason") == "build_job_failed"
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.FAILED


async def test_stream_workspace_run_message_completed_run_accepts_followup_prompt(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    workspace_run.status = WorkspaceRunStatus.COMPLETED
    workspace_run.completed_at = datetime.now(timezone.utc)
    existing_message = MessageTable(
        text="Previous prompt",
        sender="User",
        sender_name="Pat",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        files=[],
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    await _persist(async_session, workspace_run, existing_message)
    fake_queue_service = _WorkspaceStreamFakeQueueService()

    async def fake_start_flow_build(**kwargs):  # noqa: ARG001
        fake_queue_service.set_events(
            [{"event": "token", "data": {"chunk": "follow-up ok"}}, {"event": "end", "data": {}}]
        )
        return "completed-followup-job"

    monkeypatch.setattr("langflow.services.workspace.service.get_queue_service", lambda: fake_queue_service)
    monkeypatch.setattr("langflow.services.workspace.service._start_workspace_flow_build", fake_start_flow_build)

    events = await _collect_workspace_stream_events(
        WorkspaceRunService.stream_run_message(
            session=async_session,
            current_user=current_user,
            run=workspace_run,
            payload=WorkspaceRunMessageCreate(text="Follow-up prompt"),
        )
    )

    event_names = [event["event"] for event in events]
    assert "workspace.error" not in event_names
    assert "workspace.build.started" in event_names
    assert "message.delta" in event_names
    assert fake_queue_service.registered_job_owners == [("completed-followup-job", current_user.id)]
    assert events[-1]["payload"]["payload"]["status"] == "COMPLETED"


async def test_stream_workspace_run_message_owner_registration_failure_cancels_started_build(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    fake_queue_service.fail_register_job_owner = True

    async def fake_start_flow_build(**kwargs):  # noqa: ARG001
        fake_queue_service.set_events(
            [{"event": "token", "data": {"chunk": "should not leak"}}, {"event": "end", "data": {}}]
        )
        return "owner-registration-failure-job"

    monkeypatch.setattr("langflow.services.workspace.service.get_queue_service", lambda: fake_queue_service)
    monkeypatch.setattr("langflow.services.workspace.service._start_workspace_flow_build", fake_start_flow_build)

    events = await _collect_workspace_stream_events(
        WorkspaceRunService.stream_run_message(
            session=async_session,
            current_user=current_user,
            run=workspace_run,
            payload=WorkspaceRunMessageCreate(text="Registration failure"),
        )
    )

    assert fake_queue_service.cancelled_job_ids == ["owner-registration-failure-job"]
    assert [event["event"] for event in events] == [
        "run.status.updated",
        "message.created",
        "trace.event.created",
        "workspace.error",
        "run.status.updated",
    ]
    assert events[2]["payload"]["payload"]["raw_event"]["reason"] == "workspace_build_start_failed"
    assert events[-1]["payload"]["payload"]["status"] == "FAILED"


async def test_stream_workspace_run_message_close_after_completed_status_preserves_completed_run(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    fake_queue_service = _WorkspaceStreamFakeQueueService()

    async def fake_start_flow_build(**kwargs):  # noqa: ARG001
        fake_queue_service.set_events([{"event": "token", "data": {"chunk": "done"}}, {"event": "end", "data": {}}])
        return "close-after-completed-job"

    monkeypatch.setattr("langflow.services.workspace.service.get_queue_service", lambda: fake_queue_service)
    monkeypatch.setattr("langflow.services.workspace.service._start_workspace_flow_build", fake_start_flow_build)

    stream = WorkspaceRunService.stream_run_message(
        session=async_session,
        current_user=current_user,
        run=workspace_run,
        payload=WorkspaceRunMessageCreate(text="Close after complete"),
    )
    terminal_event = None
    while terminal_event is None:
        event = json.loads((await anext(stream))["data"])
        if event["event"] == "run.status.updated" and event["payload"]["payload"]["status"] == "COMPLETED":
            terminal_event = event
    await stream.aclose()

    await async_session.refresh(workspace_run)
    assert terminal_event is not None
    assert workspace_run.status == WorkspaceRunStatus.COMPLETED


async def test_stream_workspace_run_message_installs_observation_context_before_flow_build(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    from lfx.observability.workspace import get_workspace_observation_context

    workspace_run.metadata_json = {"sourceFlowId": str(uuid4())}
    await _persist(async_session, workspace_run)

    fake_queue_service = _WorkspaceStreamFakeQueueService()
    observed_context = None

    async def fake_start_flow_build(**kwargs):  # noqa: ARG001
        nonlocal observed_context
        observed_context = get_workspace_observation_context()
        fake_queue_service.set_events([{"event": "end", "data": {}}])
        return "workspace-observation-context-job"

    monkeypatch.setattr("langflow.services.workspace.service.get_queue_service", lambda: fake_queue_service)
    monkeypatch.setattr("langflow.services.workspace.service._start_workspace_flow_build", fake_start_flow_build)

    await _collect_workspace_stream_events(
        WorkspaceRunService.stream_run_message(
            session=async_session,
            current_user=current_user,
            run=workspace_run,
            payload=WorkspaceRunMessageCreate(text="Observe me"),
        )
    )

    assert observed_context is not None
    assert observed_context.run_id == str(workspace_run.id)
    assert observed_context.session_id == workspace_run.session_id
    assert observed_context.message_id is not None
    assert observed_context.source_flow_id == workspace_run.metadata_json["sourceFlowId"]
    assert observed_context.user_id == str(current_user.id)


async def test_stream_workspace_run_message_recorder_failure_does_not_fail_stream(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    from lfx.observability.workspace import GuardrailDecisionObservation, emit_guardrail_decision

    fake_queue_service = _WorkspaceStreamFakeQueueService()

    async def fail_record_guardrail_decision(*args, **kwargs):  # noqa: ARG001
        msg = "recorder write failed"
        raise RuntimeError(msg)

    async def fake_start_flow_build(**kwargs):  # noqa: ARG001
        await emit_guardrail_decision(
            GuardrailDecisionObservation(tool_name="search", status="pass", message="Allowed")
        )
        fake_queue_service.set_events([{"event": "token", "data": {"chunk": "ok"}}, {"event": "end", "data": {}}])
        return "workspace-recorder-failure-job"

    monkeypatch.setattr(WorkspaceRunService, "record_guardrail_decision", fail_record_guardrail_decision)
    monkeypatch.setattr("langflow.services.workspace.service.get_queue_service", lambda: fake_queue_service)
    monkeypatch.setattr("langflow.services.workspace.service._start_workspace_flow_build", fake_start_flow_build)

    events = await _collect_workspace_stream_events(
        WorkspaceRunService.stream_run_message(
            session=async_session,
            current_user=current_user,
            run=workspace_run,
            payload=WorkspaceRunMessageCreate(text="Recorder failure should not fail"),
        )
    )

    assert [event["event"] for event in events] == [
        "run.status.updated",
        "message.created",
        "workspace.build.started",
        "trace.event.created",
        "message.delta",
        "message.created",
        "message.completed",
        "run.status.updated",
    ]
    assert events[4]["payload"] == {"delta": "ok", "message_id": ""}
    assert events[5]["payload"]["text"] == "ok"
    assert events[5]["payload"]["id"] == events[6]["payload"]["id"]
    assert events[-1]["payload"]["payload"]["status"] == "COMPLETED"


async def test_stream_workspace_run_message_clears_observation_context_after_execution(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    from lfx.observability.workspace import get_workspace_observation_context

    fake_queue_service = _WorkspaceStreamFakeQueueService()

    async def fake_start_flow_build(**kwargs):  # noqa: ARG001
        assert get_workspace_observation_context() is not None
        fake_queue_service.set_events([{"event": "end", "data": {}}])
        return "workspace-clear-context-job"

    monkeypatch.setattr("langflow.services.workspace.service.get_queue_service", lambda: fake_queue_service)
    monkeypatch.setattr("langflow.services.workspace.service._start_workspace_flow_build", fake_start_flow_build)

    await _collect_workspace_stream_events(
        WorkspaceRunService.stream_run_message(
            session=async_session,
            current_user=current_user,
            run=workspace_run,
            payload=WorkspaceRunMessageCreate(text="Clear context"),
        )
    )

    assert get_workspace_observation_context() is None


async def test_stream_workspace_run_message_suppresses_duplicate_empty_agent_steps_add_messages(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    workspace_run.status = WorkspaceRunStatus.PENDING
    await _persist(async_session, workspace_run)
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    agent_steps_message = MessageTable(
        text="",
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[{"title": "Agent Steps", "contents": []}],
        category="message",
    )

    async def fake_start_flow_build(**kwargs):  # noqa: ARG001
        async_session.add(agent_steps_message)
        await async_session.commit()
        await async_session.refresh(agent_steps_message)
        fake_queue_service.set_events(
            [
                {
                    "event": "add_message",
                    "data": {"id": str(agent_steps_message.id), "properties": {"state": "complete"}},
                },
                {
                    "event": "add_message",
                    "data": {"id": str(agent_steps_message.id), "properties": {"state": "complete"}},
                },
                {"event": "end", "data": {}},
            ]
        )
        return "workspace-agent-steps-job"

    monkeypatch.setattr("langflow.services.workspace.service.get_queue_service", lambda: fake_queue_service)
    monkeypatch.setattr("langflow.services.workspace.service._start_workspace_flow_build", fake_start_flow_build)

    events = await _collect_workspace_stream_events(
        WorkspaceRunService.stream_run_message(
            session=async_session,
            current_user=current_user,
            run=workspace_run,
            payload=WorkspaceRunMessageCreate(text="Run with agent steps"),
        )
    )

    runtime_events = [event for event in events if event["event"] not in {"run.status.updated", "message.created"}]
    assert [event["event"] for event in runtime_events] == [
        "workspace.build.started",
        "trace.event.created",
        "trace.event.created",
        "workspace.error",
        "trace.event.created",
    ]
    assistant_message_events = [
        event
        for event in events
        if event["event"] == "message.created" and event["payload"].get("actor") == "assistant"
    ]
    assert assistant_message_events == []

    messages = await WorkspaceRunService.list_run_messages(async_session, current_user, workspace_run.id)
    assert [(message.actor, message.text) for message in messages.items] == [("user", "Run with agent steps")]
    assert await async_session.get(MessageTable, agent_steps_message.id) is None
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.FAILED


async def test_shared_workspace_stream_persists_source_add_message_in_run_namespace_for_get_messages(
    async_session: AsyncSession,
    current_user: User,
    public_foreign_flow: Flow,
    monkeypatch: pytest.MonkeyPatch,
):
    virtual_flow_id = compute_virtual_flow_id(current_user.id, public_foreign_flow.id)
    shared_run = _workspace_run(public_foreign_flow, created_by=current_user.id, title="Shared workspace run")
    shared_run.flow_id = virtual_flow_id
    shared_run.session_id = "shared-workspace-session"
    shared_run.metadata_json = {"source_flow_id": str(public_foreign_flow.id)}
    shared_run.status = WorkspaceRunStatus.PENDING
    await _persist(async_session, current_user, shared_run)

    fake_queue_service = _WorkspaceStreamFakeQueueService()
    assistant_message = MessageTable(
        text="Assistant response from public source",
        sender="Machine",
        sender_name="AI",
        session_id="source-flow-session",
        flow_id=public_foreign_flow.id,
        content_blocks=[],
        category="message",
    )

    async def fake_start_flow_build(**kwargs):
        assert kwargs["flow_id"] == virtual_flow_id
        assert kwargs["source_flow_id"] == public_foreign_flow.id
        assert kwargs["inputs"].input_value == "Run the shared flow"
        assert kwargs["inputs"].session == shared_run.session_id
        async_session.add(assistant_message)
        await async_session.commit()
        await async_session.refresh(assistant_message)
        fake_queue_service.set_events(
            [
                {
                    "event": "add_message",
                    "data": {"id": str(assistant_message.id), "properties": {"state": "complete"}},
                },
                {"event": "end", "data": {}},
            ]
        )
        return "shared-workspace-stream-job"

    monkeypatch.setattr("langflow.services.workspace.service.get_queue_service", lambda: fake_queue_service)
    monkeypatch.setattr("langflow.services.workspace.service._start_workspace_flow_build", fake_start_flow_build)

    await _collect_workspace_stream_events(
        WorkspaceRunService.stream_run_message(
            session=async_session,
            current_user=current_user,
            run=shared_run,
            payload=WorkspaceRunMessageCreate(text="Run the shared flow"),
        )
    )

    await async_session.refresh(assistant_message)
    assert assistant_message.flow_id == virtual_flow_id
    assert assistant_message.session_id == shared_run.session_id

    app = _workspace_test_app(current_user=current_user, session=async_session)
    response = TestClient(app).get(f"/api/v1/workspace/runs/{shared_run.id}/messages")

    assert response.status_code == 200
    messages = response.json()["items"]
    actor_by_text = {message["text"]: message["actor"] for message in messages}
    assert actor_by_text == {
        "Run the shared flow": "user",
        "Assistant response from public source": "assistant",
    }


async def test_stream_workspace_run_message_error_emits_workspace_error_and_marks_failed(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    fake_queue_service = _WorkspaceStreamFakeQueueService()

    async def fake_start_flow_build(**kwargs):  # noqa: ARG001
        fake_queue_service.set_events([{"event": "error", "data": {"message": "boom", "api_key": "secret"}}])
        return "workspace-stream-error-job"

    monkeypatch.setattr("langflow.services.workspace.service.get_queue_service", lambda: fake_queue_service)
    monkeypatch.setattr("langflow.services.workspace.service._start_workspace_flow_build", fake_start_flow_build)

    events = await _collect_workspace_stream_events(
        WorkspaceRunService.stream_run_message(
            session=async_session,
            current_user=current_user,
            run=workspace_run,
            payload=WorkspaceRunMessageCreate(text="Trigger failure"),
        )
    )

    event_names = [event["event"] for event in events]
    assert "workspace.error" in event_names
    assert event_names[-1] == "run.status.updated"
    error_event = next(event for event in events if event["event"] == "workspace.error")
    assert error_event["payload"] == {"message": "boom"}
    assert events[-1]["payload"]["payload"]["status"] == "FAILED"
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.FAILED


async def test_stream_workspace_run_message_access_check_hides_foreign_run(
    async_session: AsyncSession,
    current_user: User,
    foreign_owned_workspace_run_on_owned_flow: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    async def fail_start_flow_build(**kwargs):  # noqa: ARG001
        pytest.fail("stream endpoint must verify run access before starting a build")

    monkeypatch.setattr("langflow.services.workspace.service._start_workspace_flow_build", fail_start_flow_build)
    app = _workspace_test_app(current_user=current_user, session=async_session)

    response = TestClient(app).post(
        f"/api/v1/workspace/runs/{foreign_owned_workspace_run_on_owned_flow.id}/messages/stream",
        json={"text": "Forbidden stream"},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found"}


async def test_stream_workspace_run_message_abort_cancels_build_and_marks_failed(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
    monkeypatch: pytest.MonkeyPatch,
):
    fake_queue_service = _WorkspaceStreamFakeQueueService()

    async def fake_start_flow_build(**kwargs):  # noqa: ARG001
        fake_queue_service.queue = asyncio.Queue()
        fake_queue_service.event_task = asyncio.create_task(asyncio.sleep(3600))
        return "workspace-stream-abort-job"

    monkeypatch.setattr("langflow.services.workspace.service.get_queue_service", lambda: fake_queue_service)
    monkeypatch.setattr("langflow.services.workspace.service._start_workspace_flow_build", fake_start_flow_build)
    stream = WorkspaceRunService.stream_run_message(
        session=async_session,
        current_user=current_user,
        run=workspace_run,
        payload=WorkspaceRunMessageCreate(text="Abort me"),
    )

    first_event = await anext(stream)
    second_event = await anext(stream)
    third_event = await anext(stream)
    assert json.loads(first_event["data"])["event"] == "run.status.updated"
    assert json.loads(second_event["data"])["event"] == "message.created"
    assert json.loads(third_event["data"])["event"] == "workspace.build.started"
    blocked_read = asyncio.create_task(anext(stream))
    await asyncio.sleep(0)
    blocked_read.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await blocked_read

    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.FAILED
    assert fake_queue_service.event_task is not None
    fake_queue_service.event_task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await fake_queue_service.event_task


async def test_workspace_build_queue_data_result_memory_output_completes_run(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "add_message", "data": {"data": {"result": "MEM_STORED: memory_smoke_code=ORCHID-731"}}},
            {"event": "end", "data": {}},
        ],
    )

    assert [envelope["event"] for envelope in envelopes if envelope["event"].startswith("message.")] == [
        "message.created",
        "message.completed",
    ]
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


async def test_no_visible_response_failure_reconciles_existing_visible_assistant_row(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="store memory_key=memory_smoke_code value=ORCHID-731",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    assistant_message = MessageTable(
        text="MEM_STORED: memory_smoke_code=ORCHID-731\nCompany data used: no.",
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        run_id=workspace_run.id,
        content_blocks=[],
        category="message",
        session_metadata={
            "workspace_run_id": str(workspace_run.id),
            "user_id": str(current_user.id),
            "parent_message_id": str(user_message.id),
            "workspace_turn_id": str(user_message.id),
        },
    )
    await _persist(async_session, user_message, assistant_message)

    envelopes = [
        envelope
        async for envelope in WorkspaceRunService._fail_workspace_build_without_visible_output(
            async_session,
            workspace_run,
            state=WorkspaceBuildStreamState(),
            job_id=None,
            reason="no_visible_assistant_response",
            error="Workspace build ended without a visible assistant response",
            since_message_id_or_timestamp=user_message,
        )
    ]

    assert [envelope["event"] for envelope in envelopes] == ["run.status.updated"]
    assert envelopes[0]["payload"]["payload"]["status"] == "COMPLETED"
    assert not any(
        envelope["event"] == "trace.event.created"
        and envelope["payload"]["payload"].get("raw_event", {}).get("reason") == "no_visible_assistant_response"
        for envelope in envelopes
    )
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.COMPLETED


async def test_no_visible_response_failure_ignores_previous_turn_visible_assistant_row(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    previous_user_message = MessageTable(
        text="store memory_key=memory_smoke_code value=ORCHID-731",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    previous_assistant_message = MessageTable(
        text="MEM_STORED: memory_smoke_code=ORCHID-731\nCompany data used: no.",
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        run_id=workspace_run.id,
        content_blocks=[],
        category="message",
        session_metadata={
            "workspace_run_id": str(workspace_run.id),
            "user_id": str(current_user.id),
            "parent_message_id": str(previous_user_message.id),
            "workspace_turn_id": str(previous_user_message.id),
        },
    )
    current_user_message = MessageTable(
        text="recall memory_key=memory_smoke_code",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
        timestamp=previous_assistant_message.timestamp + timedelta(seconds=1),
    )
    await _persist(async_session, previous_user_message, previous_assistant_message, current_user_message)

    envelopes = [
        envelope
        async for envelope in WorkspaceRunService._fail_workspace_build_without_visible_output(
            async_session,
            workspace_run,
            state=WorkspaceBuildStreamState(),
            job_id=None,
            reason="no_visible_assistant_response",
            error="Workspace build ended without a visible assistant response",
            since_message_id_or_timestamp=current_user_message,
        )
    ]

    assert [envelope["event"] for envelope in envelopes] == [
        "workspace.error",
        "trace.event.created",
        "run.status.updated",
    ]
    assert envelopes[1]["payload"]["payload"].get("raw_event", {}).get("reason") == "no_visible_assistant_response"
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.FAILED


async def test_failed_terminal_reason_does_not_complete_from_existing_current_turn_assistant_row(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="question that eventually fails",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    assistant_message = MessageTable(
        text="Visible answer persisted before the backing job failed.",
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        run_id=workspace_run.id,
        content_blocks=[],
        category="message",
        session_metadata={
            "workspace_run_id": str(workspace_run.id),
            "user_id": str(current_user.id),
            "parent_message_id": str(user_message.id),
            "workspace_turn_id": str(user_message.id),
        },
    )
    await _persist(async_session, user_message, assistant_message)

    envelopes = [
        envelope
        async for envelope in WorkspaceRunService._fail_workspace_build_without_visible_output(
            async_session,
            workspace_run,
            state=WorkspaceBuildStreamState(visible_assistant_output_seen=True),
            job_id=None,
            reason="build_job_failed",
            error="Workspace build job failed",
            since_message_id_or_timestamp=user_message,
        )
    ]

    assert [envelope["event"] for envelope in envelopes] == [
        "workspace.error",
        "trace.event.created",
        "run.status.updated",
    ]
    assert envelopes[1]["payload"]["payload"].get("raw_event", {}).get("reason") == "build_job_failed"
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.FAILED


async def test_workspace_build_queue_data_result_matching_user_prompt_creates_assistant_synthetic(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    prompt_text = "yes"
    user_message = MessageTable(
        text=prompt_text,
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
    )
    await _persist(async_session, user_message)

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "add_message", "data": {"data": {"result": prompt_text}}},
            {"event": "end", "data": {}},
        ],
    )

    message_events = [envelope for envelope in envelopes if envelope["event"].startswith("message.")]
    assert [envelope["event"] for envelope in message_events] == ["message.created", "message.completed"]
    assert message_events[0]["payload"]["text"] == prompt_text
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


async def test_workspace_memory_diagnostic_rows_do_not_create_assistant_message(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="store memory_key=memory_smoke_code",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    await _persist(async_session, user_message)
    await _persist(
        async_session,
        WorkspaceMemoryEntry(
            run_id=workspace_run.id,
            scope="user",
            key="memory_smoke_code",
            value="ORCHID-731",
            operation="write",
            created_at=user_message.timestamp + timedelta(seconds=1),
        ),
    )

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [{"event": "end", "data": {}}],
        current_user=current_user,
        since_message_id_or_timestamp=user_message,
    )

    assert [envelope for envelope in envelopes if envelope["event"].startswith("message.")] == []
    assert envelopes[-1]["payload"]["payload"]["status"] == "FAILED"


async def test_workspace_memory_fallback_existing_assistant_completes_without_duplication(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_timestamp = datetime(2026, 1, 1, 12, 1, tzinfo=timezone.utc)
    user_message = MessageTable(
        text="store memory_key=memory_smoke_code",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
        timestamp=user_timestamp,
    )
    assistant_message = MessageTable(
        text="Real assistant answer",
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
        timestamp=user_timestamp + timedelta(seconds=1),
    )
    memory_entry = WorkspaceMemoryEntry(
        run_id=workspace_run.id,
        scope="user",
        key="memory_smoke_code",
        value="ORCHID-731",
        operation="write",
        created_at=user_timestamp + timedelta(seconds=2),
    )
    await _persist(async_session, user_message, assistant_message, memory_entry)

    envelopes = await WorkspaceRunService._synthesize_safe_fallback_assistant_output(
        async_session,
        workspace_run,
        state=WorkspaceBuildStreamState(),
        prompt_text=user_message.text,
        current_user=current_user,
        since_message_id_or_timestamp=user_message,
    )

    assert [envelope["event"] for envelope in envelopes] == ["message.created", "message.completed"]
    assert envelopes[0]["payload"]["id"] == str(assistant_message.id)
    messages = (await async_session.exec(select(MessageTable))).all()
    assistant_messages = [
        message
        for message in messages
        if WorkspaceRunService._derive_message_actor(message.sender, message.sender_name) == "assistant"
    ]
    assert assistant_messages == [assistant_message]


async def test_workspace_memory_fallback_ignores_prior_turn_assistant_message(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    previous_timestamp = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    user_timestamp = previous_timestamp + timedelta(minutes=1)
    previous_assistant = MessageTable(
        text="Earlier assistant answer",
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
        timestamp=previous_timestamp,
    )
    user_message = MessageTable(
        text="store memory_key=memory_smoke_code",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
        timestamp=user_timestamp,
    )
    memory_entry = WorkspaceMemoryEntry(
        run_id=workspace_run.id,
        scope="user",
        key="memory_smoke_code",
        value="ORCHID-731",
        operation="write",
        created_at=user_timestamp + timedelta(seconds=1),
    )
    await _persist(async_session, previous_assistant, user_message, memory_entry)

    text = await WorkspaceRunService._build_safe_memory_fallback_message(
        async_session, current_user, workspace_run, user_message
    )

    assert text == "MEM_STORED: memory_smoke_code=ORCHID-731\nCompany data used: no."


async def test_workspace_memory_fallback_restricted_value_does_not_leak(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="store memory_key=api_key",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    memory_entry = WorkspaceMemoryEntry(
        run_id=workspace_run.id,
        scope="user",
        key="api_key",
        value="sk-secret-workspace-api-key",
        operation="write",
        metadata_json={"sensitive": True},
    )
    await _persist(async_session, user_message, memory_entry)

    text = await WorkspaceRunService._build_safe_memory_fallback_message(
        async_session, current_user, workspace_run, user_message
    )

    assert text is None


async def test_workspace_memory_fallback_sensitive_scalar_value_does_not_leak(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="store memory_key=external_service",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    memory_entry = WorkspaceMemoryEntry(
        run_id=workspace_run.id,
        scope="user",
        key="external_service",
        value="password=super-secret-value",
        operation="write",
    )
    await _persist(async_session, user_message, memory_entry)

    text = await WorkspaceRunService._build_safe_memory_fallback_message(
        async_session, current_user, workspace_run, user_message
    )

    assert text is None


async def test_workspace_memory_fallback_newest_requested_key_unsafe_stops_scan(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="store memory_key=memory_smoke_code",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    older_safe_entry = WorkspaceMemoryEntry(
        run_id=workspace_run.id,
        scope="user",
        key="memory_smoke_code",
        value="ORCHID-731",
        operation="write",
        created_at=user_message.timestamp + timedelta(seconds=1),
    )
    newer_restricted_entry = WorkspaceMemoryEntry(
        run_id=workspace_run.id,
        scope="user",
        key="memory_smoke_code",
        value="ORCHID-732",
        operation="write",
        metadata_json={"sensitive": True},
        created_at=user_message.timestamp + timedelta(seconds=2),
    )
    await _persist(async_session, user_message, older_safe_entry, newer_restricted_entry)

    text = await WorkspaceRunService._build_safe_memory_fallback_message(
        async_session, current_user, workspace_run, user_message
    )

    assert text is None


async def test_workspace_memory_fallback_prefers_requested_memory_key(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="store memory_key=memory_smoke_code",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    requested_entry = WorkspaceMemoryEntry(
        run_id=workspace_run.id,
        scope="user",
        key="memory_smoke_code",
        value="ORCHID-731",
        operation="write",
        created_at=user_message.timestamp + timedelta(seconds=1),
    )
    newer_bookkeeping_entry = WorkspaceMemoryEntry(
        run_id=workspace_run.id,
        scope="user",
        key="bookkeeping",
        value="SHOULD-NOT-RENDER",
        operation="write",
        created_at=user_message.timestamp + timedelta(seconds=2),
    )
    await _persist(async_session, user_message, requested_entry, newer_bookkeeping_entry)

    text = await WorkspaceRunService._build_safe_memory_fallback_message(
        async_session, current_user, workspace_run, user_message
    )

    assert text == "MEM_STORED: memory_smoke_code=ORCHID-731\nCompany data used: no."


async def test_workspace_memory_fallback_preserves_recall_and_clear_intent(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    recall_message = MessageTable(
        text="recall memory_key=memory_smoke_code",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    recall_entry = WorkspaceMemoryEntry(
        run_id=workspace_run.id,
        scope="user",
        key="memory_smoke_code",
        value="ORCHID-731",
        operation="read",
        created_at=recall_message.timestamp + timedelta(seconds=1),
    )
    await _persist(async_session, recall_message, recall_entry)

    recalled_text = await WorkspaceRunService._build_safe_memory_fallback_message(
        async_session, current_user, workspace_run, recall_message
    )

    assert recalled_text == "MEM_RECALLED: memory_smoke_code=ORCHID-731\nCompany data used: no."

    clear_message = MessageTable(
        text="clear memory_key=memory_smoke_code",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
        timestamp=recall_message.timestamp + timedelta(minutes=1),
    )
    clear_entry = WorkspaceMemoryEntry(
        run_id=workspace_run.id,
        scope="user",
        key="memory_smoke_code",
        value="",
        operation="clear",
        created_at=clear_message.timestamp + timedelta(seconds=1),
    )
    await _persist(async_session, clear_message, clear_entry)

    cleared_text = await WorkspaceRunService._build_safe_memory_fallback_message(
        async_session, current_user, workspace_run, clear_message
    )

    assert cleared_text == "MEM_CLEARED: memory_smoke_code\nCompany data used: no."


async def test_workspace_memory_fallback_no_memory_returns_none(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="store memory_key=memory_smoke_code",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    await _persist(async_session, user_message)

    text = await WorkspaceRunService._build_safe_memory_fallback_message(
        async_session, current_user, workspace_run, user_message
    )

    assert text is None


async def test_workspace_build_queue_existing_message_chunk_waits_for_terminal_update(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    message = MessageTable(
        text="",
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id)},
    )
    await _persist(async_session, message)

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "add_message", "data": {"id": str(message.id), "chunk": "first ", "sender": "Machine"}},
            {"event": "token", "data": "second"},
            {
                "event": "add_message",
                "data": {
                    "id": str(message.id),
                    "data": {"result": "first second"},
                    "properties": {"state": "complete"},
                    "sender": "Machine",
                },
            },
            {"event": "end", "data": {}},
        ],
    )

    assert [envelope["event"] for envelope in envelopes if envelope["event"].startswith("message.")] == [
        "message.delta",
        "message.delta",
        "message.created",
        "message.completed",
    ]
    persisted = await async_session.get(MessageTable, message.id)
    assert persisted is not None
    assert persisted.text == "first second"
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


def test_workspace_renderable_explicit_debug_result_stays_trace_only(workspace_run: WorkspaceRun) -> None:
    data = {"type": "debug", "result": "debug text", "rawToolOutput": {"token": "secret"}}

    assert WorkspaceRunService._build_message_created_envelope_from_build_data(workspace_run, data) is None


def test_workspace_build_state_payload_uses_delta_preview_not_full_text() -> None:
    state = WorkspaceBuildStreamState(
        visible_assistant_output_seen=True,
        message_delta_count=1,
        last_message_delta_text="x" * 250,
        accumulated_message_delta_text="x" * 250,
    )

    payload = WorkspaceRunService._safe_build_stream_state_payload(state)

    assert "accumulated_message_delta_text" not in payload
    assert payload["accumulated_message_delta_length"] == 250
    assert payload["accumulated_message_delta_preview"] == "x" * 200


async def test_workspace_build_queue_partial_synthetic_result_allows_later_completed_update(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    message_id = uuid4()

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "add_message",
                "data": {
                    "id": str(message_id),
                    "data": {"result": "Partial answer"},
                    "properties": {"state": "partial"},
                },
            },
            {
                "event": "add_message",
                "data": {
                    "id": str(message_id),
                    "data": {"result": "Final answer"},
                    "properties": {"state": "complete"},
                },
            },
            {"event": "end", "data": {}},
        ],
    )

    assert [envelope["event"] for envelope in envelopes if envelope["event"].startswith("message.")] == [
        "message.created",
        "message.completed",
    ]
    assert any(
        envelope["event"] == "trace.event.created"
        and envelope["payload"].get("summary") == "Build add_message partial agent step captured as trace"
        for envelope in envelopes
    )
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"
    persisted = await async_session.get(MessageTable, message_id)
    assert persisted is not None
    assert persisted.text == "Final answer"


async def test_workspace_build_queue_streamed_delta_suppresses_anonymous_synthetic_final_event(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "token", "data": "Streamed "},
            {"event": "token", "data": "final"},
            {"event": "add_message", "data": {"data": {"result": "Streamed final"}}},
            {"event": "end", "data": {}},
        ],
    )

    assert [envelope["event"] for envelope in envelopes if envelope["event"].startswith("message.")] == [
        "message.delta",
        "message.delta",
    ]
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


async def test_workspace_build_queue_data_result_with_raw_tool_metadata_stays_trace_only(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "add_message",
                "data": {"data": {"result": "final answer", "rawToolOutput": {"token": "secret"}}},
            },
            {"event": "end", "data": {}},
        ],
    )

    message_events = [envelope for envelope in envelopes if envelope["event"].startswith("message.")]
    assert message_events == []
    assert any(
        envelope["event"] == "trace.event.created"
        and envelope["payload"]["payload"].get("source_event") in {"add_message", "workspace_build_stream"}
        for envelope in envelopes
    )
    assert envelopes[-1]["payload"]["payload"]["status"] == "FAILED"


async def test_workspace_build_queue_add_message_chunk_text_completes_run(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "add_message", "data": {"chunk": "final chunk text"}},
            {"event": "end", "data": {}},
        ],
    )

    message_events = [envelope for envelope in envelopes if envelope["event"].startswith("message.")]
    assert [envelope["event"] for envelope in message_events] == ["message.created", "message.completed"]
    assert message_events[0]["payload"]["text"] == "final chunk text"
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


async def test_workspace_build_queue_nonmatching_streamed_delta_emits_synthetic_final_event(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "token", "data": "Intermediate status"},
            {"event": "add_message", "data": {"data": {"result": "Actual final"}}},
            {"event": "end", "data": {}},
        ],
    )

    assert [envelope["event"] for envelope in envelopes if envelope["event"].startswith("message.")] == [
        "message.delta",
        "message.created",
        "message.completed",
    ]
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


async def test_workspace_build_queue_data_result_does_not_reuse_stale_assistant_message(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    final_text = "stale collision"
    stale_message = MessageTable(
        text=final_text,
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
    )
    await _persist(async_session, stale_message)

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "add_message", "data": {"data": {"result": final_text}}},
            {"event": "end", "data": {}},
        ],
    )

    message_events = [envelope for envelope in envelopes if envelope["event"].startswith("message.")]
    assert [envelope["event"] for envelope in message_events] == ["message.created", "message.completed"]
    assert message_events[0]["payload"]["id"] != str(stale_message.id)
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


async def test_workspace_build_queue_data_result_reuses_existing_final_message(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    final_text = "MEM_STORED: memory_smoke_code=ORCHID-731"
    message = MessageTable(
        text=final_text,
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id)},
    )
    await _persist(async_session, message)

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "add_message", "data": {"data": {"result": final_text}, "properties": {"state": "complete"}}},
            {"event": "end", "data": {}},
        ],
    )

    message_events = [envelope for envelope in envelopes if envelope["event"].startswith("message.")]
    assert [envelope["event"] for envelope in message_events] == ["message.created", "message.completed"]
    assert message_events[0]["payload"]["id"] == str(message.id)

    rows = (
        await async_session.exec(
            select(MessageTable)
            .where(MessageTable.flow_id == workspace_run.flow_id)
            .where(MessageTable.text == final_text)
        )
    ).all()
    assert [row.id for row in rows] == [message.id]


async def test_workspace_build_queue_structured_data_result_completes_run(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "add_message", "data": {"data": {"result": {"message": {"text": "Structured final"}}}}},
            {"event": "end", "data": {}},
        ],
    )

    message_events = [envelope for envelope in envelopes if envelope["event"].startswith("message.")]
    assert [envelope["event"] for envelope in message_events] == ["message.created", "message.completed"]
    assert message_events[0]["payload"]["text"] == "Structured final"
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


async def test_workspace_build_queue_data_output_sql_final_answer_completes_run(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    final_answer = "The SQL query returned 42 completed orders."

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "add_message", "data": {"data": {"output": final_answer}}},
            {"event": "end", "data": {}},
        ],
    )

    message_events = [envelope for envelope in envelopes if envelope["event"].startswith("message.")]
    assert [envelope["event"] for envelope in message_events] == ["message.created", "message.completed"]
    created_payload = message_events[0]["payload"]
    assert created_payload["text"] == final_answer
    assert created_payload["actor"] == "assistant"
    assert created_payload["id"]
    assert created_payload["sessionId"] == workspace_run.session_id
    assert created_payload["timestamp"]
    assert created_payload["sender"] == "Machine"
    assert created_payload["senderName"] == "AI"
    assert created_payload["files"] == []
    assert created_payload["error"] is False
    assert created_payload["edit"] is False
    assert created_payload["category"] == "message"
    assert created_payload["contentBlocks"] == []
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"

    persisted = await async_session.get(MessageTable, UUID(str(created_payload["id"])))
    assert persisted is not None
    assert persisted.text == final_answer
    assert persisted.session_id == workspace_run.session_id
    assert persisted.flow_id == workspace_run.flow_id
    assert persisted.run_id == workspace_run.id


async def test_workspace_build_queue_user_authored_synthetic_message_preserves_sender_and_fails_without_assistant(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "add_message",
                "data": {"role": "user", "senderName": "Pat", "text": "Runtime echoed user text differently"},
            },
            {"event": "end", "data": {}},
        ],
    )

    message_events = [envelope for envelope in envelopes if envelope["event"].startswith("message.")]
    assert [envelope["event"] for envelope in message_events] == ["message.created"]
    assert message_events[0]["payload"]["sender"] == "User"
    assert message_events[0]["payload"]["senderName"] == "Pat"
    assert message_events[0]["payload"]["actor"] == "user"
    assert envelopes[-1]["payload"]["payload"]["status"] == "FAILED"
    assert any(
        envelope["event"] == "trace.event.created"
        and envelope["payload"]["payload"].get("raw_event", {}).get("reason") == "no_visible_assistant_response"
        for envelope in envelopes
    )

    persisted = await async_session.get(MessageTable, UUID(str(message_events[0]["payload"]["id"])))
    assert persisted is not None
    assert persisted.sender == "User"
    assert persisted.sender_name == "Pat"


def test_workspace_renderable_nested_content_blocks_extract_only_final_markdown_text() -> None:
    text = WorkspaceRunService._extract_renderable_message_text(
        {
            "contentBlocks": [
                {"type": "tool_use", "header": {"title": "Tool"}, "text": "hidden tool call"},
                {"type": "markdown", "markdown": "# Final answer"},
                {"type": "text", "text": "Additional final text"},
            ]
        }
    )

    assert text == "# Final answer\nAdditional final text"


def test_workspace_renderable_pure_tool_status_debug_blocks_remain_trace_only(workspace_run: WorkspaceRun) -> None:
    for data in (
        {"type": "tool_use", "text": "tool text"},
        {"type": "status", "text": "running"},
        {"type": "debug", "data": {"result": "debug result"}},
        {"content_blocks": [{"type": "tool_result", "text": "tool result"}]},
    ):
        assert WorkspaceRunService._build_message_created_envelope_from_build_data(workspace_run, data) is None


async def test_workspace_build_queue_end_vertex_workspace_memory_probe_output_completes(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    text = "MEM_STORED: memory_smoke_code=ORCHID-731"

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "end_vertex",
                "data": {
                    "build_data": {
                        "component_name": "CustomComponent",
                        "data": {"outputs": {"result": {"message": text}}},
                    }
                },
            },
            {"event": "end", "data": {}},
        ],
    )

    assert [envelope["event"] for envelope in envelopes if envelope["event"].startswith("message.")] == [
        "message.created",
        "message.completed",
    ]
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"
    persisted = (
        await async_session.exec(
            select(MessageTable)
            .where(MessageTable.flow_id == workspace_run.flow_id)
            .where(MessageTable.session_id == workspace_run.session_id)
            .where(MessageTable.text == text)
        )
    ).one()
    assert persisted.sender == "Machine"
    assert persisted.sender_name == "AI"
    assert persisted.run_id == workspace_run.id
    assert persisted.session_metadata["workspace_run_id"] == str(workspace_run.id)


async def test_workspace_build_queue_vertex_completed_nested_data_text_is_visible(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    text = "Final answer from nested Data.text"

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "vertex.completed",
                "data": {
                    "build_data": {
                        "component_type": "ChatOutput",
                        "data": {"results": {"output": {"data": {"text": text}}}},
                    }
                },
            },
            {"event": "end", "data": {}},
        ],
    )

    message_events = [envelope for envelope in envelopes if envelope["event"] == "message.created"]
    assert len(message_events) == 1
    assert message_events[0]["payload"]["text"] == text
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


async def test_workspace_build_queue_end_vertex_raw_tool_payload_is_trace_only_and_fails_without_answer(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "endVertex",
                "data": {
                    "build_data": {
                        "component_name": "SomeTool",
                        "data": {"outputs": {"tool": {"raw_tool_output": {"secret": "hidden"}}}},
                    }
                },
            },
            {"event": "end", "data": {}},
        ],
    )

    assert all(envelope["event"] != "message.created" for envelope in envelopes)
    assert any(
        envelope["event"] == "trace.event.created"
        and envelope["payload"]["payload"].get("raw_event", {}).get("reason") == "vertex_output_not_chat_visible"
        for envelope in envelopes
    )
    assert envelopes[-1]["payload"]["payload"]["status"] == "FAILED"


async def test_workspace_build_queue_end_vertex_uses_vertex_id_for_chat_output_detection(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    text = "Final answer from ChatOutput vertex id"

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "end_vertex",
                "data": {"build_data": {"id": "ChatOutput-abc", "data": {"outputs": {"result": {"text": text}}}}},
            },
            {"event": "end", "data": {}},
        ],
    )

    assert any(envelope["event"] == "message.created" and envelope["payload"]["text"] == text for envelope in envelopes)
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


async def test_workspace_build_queue_end_vertex_content_blocks_are_visible(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    text = "Final answer from content blocks"

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "end_vertex",
                "data": {
                    "build_data": {
                        "id": "ChatOutput-abc",
                        "data": {"outputs": {"result": {"contentBlocks": [{"text": text}]}}},
                    }
                },
            },
            {"event": "end", "data": {}},
        ],
    )

    assert any(envelope["event"] == "message.created" and envelope["payload"]["text"] == text for envelope in envelopes)
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


async def test_workspace_build_queue_end_vertex_marker_only_returns_marker_text_not_unrelated_payload(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    marker_text = "MEM_STORED: memory_smoke_code=ORCHID-731"

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "end_vertex",
                "data": {
                    "build_data": {
                        "component_name": "InternalTool",
                        "data": {
                            "outputs": {
                                "debug": {"text": "internal debug should not be visible"},
                                "result": {"message": marker_text},
                            }
                        },
                    }
                },
            },
            {"event": "end", "data": {}},
        ],
    )

    created = [envelope for envelope in envelopes if envelope["event"] == "message.created"]
    assert len(created) == 1
    assert created[0]["payload"]["text"] == marker_text
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


async def test_workspace_build_queue_end_vertex_old_same_text_does_not_dedupe_current_run(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    text = "MEM_CLEARED: memory_smoke_code"
    older = MessageTable(
        text=text,
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        run_id=uuid4(),
        category="message",
        session_metadata={"workspace_run_id": str(uuid4())},
    )
    await _persist(async_session, older)

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "end_vertex",
                "data": {
                    "build_data": {
                        "component_name": "CustomComponent",
                        "data": {"outputs": {"result": {"text": text}}},
                    }
                },
            },
            {"event": "end", "data": {}},
        ],
    )

    assert any(envelope["event"] == "message.created" for envelope in envelopes)
    count = (
        await async_session.exec(
            select(func.count())
            .select_from(MessageTable)
            .where(MessageTable.flow_id == workspace_run.flow_id)
            .where(MessageTable.session_id == workspace_run.session_id)
            .where(MessageTable.text == text)
        )
    ).one()
    assert count == 2
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


def test_workspace_vertex_text_allows_non_sql_select_and_update_words() -> None:
    assert WorkspaceRunService._safe_vertex_text_can_be_visible("Select a support plan, then update the form.")


def test_workspace_vertex_text_rejects_sql_and_credential_content() -> None:
    assert not WorkspaceRunService._safe_vertex_text_can_be_visible("SELECT * FROM customers")
    assert not WorkspaceRunService._safe_vertex_text_can_be_visible("Authorization: Bearer abcdefghijklmnop")
    assert not WorkspaceRunService._safe_vertex_text_can_be_visible("access_key: abcdefghijklmnop")


async def test_workspace_build_queue_end_vertex_suppresses_final_matching_streamed_deltas(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    text = "Streamed final answer"

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "token", "data": "Streamed "},
            {"event": "token", "data": "final answer"},
            {
                "event": "end_vertex",
                "data": {"build_data": {"id": "ChatOutput-abc", "data": {"outputs": {"result": {"text": text}}}}},
            },
            {"event": "end", "data": {}},
        ],
    )

    assert [envelope["event"] for envelope in envelopes if envelope["event"] == "message.delta"] == [
        "message.delta",
        "message.delta",
    ]
    assert all(envelope["event"] != "message.created" for envelope in envelopes)
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


async def test_workspace_build_queue_end_vertex_user_authored_chat_output_is_trace_only(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "end_vertex",
                "data": {
                    "build_data": {
                        "id": "ChatOutput-abc",
                        "data": {"outputs": {"result": {"text": "user echo", "sender": "User", "senderName": "User"}}},
                    }
                },
            },
            {"event": "end", "data": {}},
        ],
    )

    assert all(envelope["event"] != "message.created" for envelope in envelopes)
    assert any(
        envelope["event"] == "trace.event.created"
        and envelope["payload"]["payload"].get("raw_event", {}).get("reason") == "vertex_output_user_authored"
        for envelope in envelopes
    )
    assert envelopes[-1]["payload"]["payload"]["status"] == "FAILED"


async def test_workspace_build_queue_end_vertex_preserves_safe_files(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    text = "Final answer with file"

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "end_vertex",
                "data": {
                    "build_data": {
                        "id": "ChatOutput-abc",
                        "data": {"outputs": {"result": {"text": text, "files": ["safe-report.csv"]}}},
                    }
                },
            },
            {"event": "end", "data": {}},
        ],
    )

    created = next(envelope for envelope in envelopes if envelope["event"] == "message.created")
    persisted = await async_session.get(MessageTable, UUID(str(created["payload"]["id"])))
    assert persisted is not None
    assert persisted.files == ["safe-report.csv"]
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


async def test_workspace_build_queue_end_vertex_output_parser_requires_terminal_signal(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "end_vertex",
                "data": {
                    "build_data": {
                        "id": "OutputParser-abc",
                        "data": {"outputs": {"result": {"text": "format instructions"}}},
                    }
                },
            },
            {"event": "end", "data": {}},
        ],
    )

    assert all(envelope["event"] != "message.created" for envelope in envelopes)
    assert envelopes[-1]["payload"]["payload"]["status"] == "FAILED"


def test_workspace_vertex_text_allows_benign_security_vocabulary() -> None:
    assert WorkspaceRunService._safe_vertex_text_can_be_visible("Reset your password and keep the secret safe.")


def test_workspace_prompt_echo_detection_does_not_suppress_short_prompt_substrings() -> None:
    assert not WorkspaceRunService._is_prompt_echo_text("Yes, I can help with that.", "yes")


def test_workspace_prompt_echo_detection_suppresses_full_long_prompt_echo() -> None:
    prompt = "Remember this test value using Workspace Memory Probe: memory_key = memory_smoke_code"
    assert WorkspaceRunService._is_prompt_echo_text(f"{prompt}\nReply with the tool result only.", prompt)


def test_workspace_prompt_echo_detection_requires_instruction_prefix_to_match_prompt() -> None:
    assert not WorkspaceRunService._is_prompt_echo_text("Reply with your email address.", "What is my profile?")


async def test_workspace_build_queue_suppresses_prompt_echo_token_delta(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    prompt = "Remember this test value using Workspace Memory Probe: memory_key = memory_smoke_code"
    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "token", "data": {"chunk": prompt}},
            {"event": "end", "data": {}},
        ],
        prompt_text=prompt,
    )

    assert all(envelope["event"] != "message.delta" for envelope in envelopes)
    assert any(
        envelope["event"] == "trace.event.created"
        and envelope["payload"]["summary"] == "assistant_prompt_echo_suppressed"
        for envelope in envelopes
    )
    assert envelopes[-1]["payload"]["payload"]["status"] == "FAILED"


async def test_workspace_build_queue_add_message_and_end_vertex_same_text_deduplicates_assistant_row(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    text = "MEM_RECALLED: memory_smoke_code=ORCHID-731"

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "add_message", "data": {"data": {"result": text}}},
            {
                "event": "end_vertex",
                "data": {
                    "build_data": {
                        "component_name": "CustomComponent",
                        "data": {"outputs": {"result": {"text": text}}},
                    }
                },
            },
            {"event": "end", "data": {}},
        ],
    )

    assert [envelope["event"] for envelope in envelopes if envelope["event"] == "message.created"] == [
        "message.created"
    ]
    count = (
        await async_session.exec(
            select(func.count())
            .select_from(MessageTable)
            .where(MessageTable.flow_id == workspace_run.flow_id)
            .where(MessageTable.session_id == workspace_run.session_id)
            .where(MessageTable.text == text)
        )
    ).one()
    assert count == 1


async def test_workspace_build_queue_hidden_trace_then_visible_assistant_output_completes(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    text = "trace-only tool output"
    hidden = _agent_steps_assistant_message(workspace_run, state="complete")
    await _persist(async_session, hidden)

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "add_message",
                "data": {
                    "id": str(hidden.id),
                    "properties": {"state": "complete"},
                    "content_blocks": [
                        {
                            "title": "Agent Steps",
                            "contents": [
                                {
                                    "type": "tool_use",
                                    "header": {"title": "workspace_smoke_policy_probe"},
                                    "output": text,
                                }
                            ],
                        }
                    ],
                },
            },
            {"event": "add_message", "data": {"data": {"result": "Visible assistant answer"}}},
            {"event": "end", "data": {}},
        ],
    )

    assert any(envelope["event"] == "trace.event.created" for envelope in envelopes)
    assert [envelope["event"] for envelope in envelopes if envelope["event"].startswith("message.")] == [
        "message.created",
        "message.completed",
    ]
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


def test_workspace_observability_smoke_policies_evidence_fixture_imports_without_missing_components():
    from lfx.extension.migration import migrate_flow_payload

    fixture = _load_workspace_policies_evidence_fixture()
    report = migrate_flow_payload({"data": fixture["data"]})

    missing_components = [
        record
        for record in report.records
        if record.error is not None and record.error.code == "component-not-found-with-hint"
    ]
    assert fixture["name"] == "Workspace Observability Smoke - Policies Evidence"
    assert missing_components == []
    assert "SmokePolicyProbe:" not in json.dumps(fixture)
    assert "ToolGuard:" not in json.dumps(fixture)


def test_workspace_observability_smoke_policies_evidence_fixture_uses_guard_mode_not_generate():
    fixture = _load_workspace_policies_evidence_fixture()
    policies_nodes = [
        node
        for node in _fixture_nodes(fixture)
        if node["data"].get("type") == "ext:models_and_agents:PoliciesComponent@official"
    ]

    assert len(policies_nodes) == 1
    template = _node_template(policies_nodes[0])
    assert template["mode"]["value"] == "🛡️ Guard"
    assert "Generate" not in json.dumps(fixture)
    assert WorkspaceRunService._find_policies_generate_mode_nodes(fixture["data"]) == []


async def test_workspace_observability_smoke_policies_evidence_fixture_passes_workspace_preflight(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
):
    fixture = _load_workspace_policies_evidence_fixture()
    flow = await async_session.get(Flow, workspace_run.flow_id)
    assert flow is not None
    flow.data = fixture["data"]
    await _persist(async_session, flow)

    preflight_error = await WorkspaceRunService._workspace_runtime_preflight_error(
        session=async_session,
        run=workspace_run,
        execution_flow_id=flow.id,
    )

    assert preflight_error is None


def test_workspace_observability_smoke_policies_evidence_fixture_wires_guard_and_visible_answer_paths():
    fixture = _load_workspace_policies_evidence_fixture()
    edges = fixture["data"]["edges"]

    assert any(
        edge["source"] == "smoke-policy-probe-1"
        and edge["target"] == "policies-guard-1"
        and edge["targetHandle"] == "in_tools"
        for edge in edges
    )
    assert any(
        edge["source"] == "sql-visible-answer-1"
        and edge["target"] == "workspace-chat-output-1"
        and edge["targetHandle"] == "input_value"
        for edge in edges
    )

    visible_answer = _node_template(
        next(node for node in _fixture_nodes(fixture) if node["id"] == "sql-visible-answer-1")
    )["input_value"]["value"]
    assert visible_answer == "Active customers by support plan:\n- Business: 2\n- Enterprise: 2\nCompany data used: yes"


def test_workspace_observability_smoke_policies_evidence_fixture_uses_declared_sql_inputs_only():
    fixture = _load_workspace_policies_evidence_fixture()
    sql_nodes = [node for node in _fixture_nodes(fixture) if node["data"].get("type") == "SQLComponent"]

    assert len(sql_nodes) == 1
    template = _node_template(sql_nodes[0])
    assert {"database_url", "query", "include_columns", "add_error"}.issubset(template)
    assert "evidence_metadata" not in template
    assert "expected_final_answer" not in template


def test_workspace_observability_smoke_policies_evidence_fixture_has_guard_artifacts(monkeypatch: pytest.MonkeyPatch):
    from lfx.components.models_and_agents.policies_component import PoliciesComponent

    fixture = _load_workspace_policies_evidence_fixture()
    policies_template = _node_template(
        next(node for node in _fixture_nodes(fixture) if node["id"] == "policies-guard-1")
    )

    class _FakeCodeRef:
        def __init__(self, file_name: str):
            self.file_name = file_name
            self.content = None

    class _FakeToolGuardResult:
        @classmethod
        def model_validate_json(cls, value: str):
            payload = json.loads(value)
            domain_payload = payload["domain"]
            tool_payload = payload["tools"]["smoke_policy_probe"]
            return SimpleNamespace(
                domain=SimpleNamespace(
                    app_types=_FakeCodeRef(domain_payload["app_types"]["file_name"]),
                    app_api=_FakeCodeRef(domain_payload["app_api"]["file_name"]),
                    app_api_impl=_FakeCodeRef(domain_payload["app_api_impl"]["file_name"]),
                ),
                tools={
                    "smoke_policy_probe": SimpleNamespace(
                        guard_file=_FakeCodeRef(tool_payload["guard_file"]["file_name"]),
                        item_guard_files=[],
                    )
                },
            )

    component = PoliciesComponent()
    monkeypatch.setattr(
        component,
        "_import_toolguard",
        lambda: {"RESULTS_FILENAME": "results.json", "ToolGuardsCodeGenerationResult": _FakeToolGuardResult},
    )
    monkeypatch.setattr(
        component,
        "get_vertex",
        lambda: SimpleNamespace(data={"node": {"template": policies_template}}),
    )

    result = component.make_toolguard_result()

    assert result.domain.app_types.content == policies_template[result.domain.app_types.file_name]["value"]
    assert result.domain.app_api.content == policies_template[result.domain.app_api.file_name]["value"]
    assert result.domain.app_api_impl.content == policies_template[result.domain.app_api_impl.file_name]["value"]
    tool = result.tools["smoke_policy_probe"]
    assert tool.guard_file.content == policies_template[tool.guard_file.file_name]["value"]


async def test_workspace_observability_smoke_records_evidence_and_guardrail_events_without_raw_sql_or_secrets(
    async_session: AsyncSession,
    current_user: User,
    workspace_run: WorkspaceRun,
):
    await WorkspaceRunService.record_evidence_source(
        session=async_session,
        current_user=current_user,
        run_id=workspace_run.id,
        source_type="table",
        name="customers",
        metadata={
            "queryHash": "precomputed-smoke-query-hash",
            "rawSql": "SELECT support_plan FROM customers WHERE api_key='secret'",
            "apiKey": "secret",
        },
    )
    await WorkspaceRunService.record_guardrail_decision(
        session=async_session,
        current_user=current_user,
        run_id=workspace_run.id,
        tool_name="smoke_policy_probe",
        status="pass",
        message="Policy check passed for tool `smoke_policy_probe`.",
        component_name="Policies",
        metadata={
            "toolName": "smoke_policy_probe",
            "decisionId": "toolguard:smoke_policy_probe:test",
            "rawSql": "SELECT support_plan FROM customers",
            "apiKey": "secret",
        },
    )
    await async_session.commit()

    evidence_sources = (await async_session.exec(select(WorkspaceEvidenceSource))).all()
    assert len(evidence_sources) == 1
    assert evidence_sources[0].metadata_json == {
        "queryHash": "precomputed-smoke-query-hash",
        "restrictedName": True,
    }

    guardrail_events = (await async_session.exec(select(WorkspaceGuardrailEvent))).all()
    assert len(guardrail_events) == 1
    guardrail_metadata = guardrail_events[0].metadata_json
    assert guardrail_metadata["toolName"] == "smoke_policy_probe"
    assert guardrail_metadata["decisionId"] == "toolguard:smoke_policy_probe:test"
    assert guardrail_metadata["component_name"] == "Policies"

    run_events = (
        await async_session.exec(
            select(WorkspaceRunEvent).where(WorkspaceRunEvent.event_type == "guardrail.check.updated")
        )
    ).all()
    assert len(run_events) == 1
    serialized = json.dumps(
        {
            "evidence": [source.metadata_json for source in evidence_sources],
            "guardrails": [event.metadata_json for event in guardrail_events],
            "runEvents": [event.payload_json for event in run_events],
        }
    )
    assert "SELECT" not in serialized
    assert "support_plan" not in serialized
    assert "secret" not in serialized.lower()
    assert "apiKey" not in serialized


def test_workspace_safe_visible_output_extracts_smoke_tool_content_output() -> None:
    text = (
        "SMOKE_POLICY_ALLOWED: resource=workspace_observability_customers; "
        "action=policy-only smoke validation; guardrail_scheduled=true; evidence_scheduled=false"
    )
    payload = {
        "title": "Agent Steps",
        "content_blocks": [
            {
                "type": "tool_use",
                "header": {"title": "workspace_smoke_policy_probe"},
                "output": text,
            }
        ],
    }

    assert WorkspaceRunService._extract_safe_workspace_visible_output(payload) == text


def test_workspace_safe_visible_output_rejects_raw_sql_and_secrets() -> None:
    assert WorkspaceRunService._extract_safe_workspace_visible_output({"output": "SELECT * FROM customers"}) is None
    assert (
        WorkspaceRunService._extract_safe_workspace_visible_output(
            {"output": "SMOKE_POLICY_ALLOWED: token=super-secret-token-value"}
        )
        is None
    )


async def test_workspace_build_queue_add_message_smoke_tool_result_waits_for_post_build_fallback(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    text = (
        "SMOKE_POLICY_ALLOWED: resource=workspace_observability_customers; "
        "action=policy-only smoke validation; guardrail_scheduled=true; evidence_scheduled=false"
    )

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "add_message",
                "data": {
                    "title": "Agent Steps",
                    "content_blocks": [
                        {
                            "type": "tool_use",
                            "header": {"title": "workspace_smoke_policy_probe"},
                            "output": text,
                        }
                    ],
                },
            },
            {"event": "end", "data": {}},
        ],
    )

    assert [envelope["event"] for envelope in envelopes if envelope["event"].startswith("message.")] == []
    assert envelopes[-1]["payload"]["payload"]["status"] == "FAILED"


def test_workspace_safe_visible_output_rejects_raw_header_tool_output() -> None:
    text = "SMOKE_POLICY_ALLOWED: resource=workspace_observability_customers; guardrail_scheduled=true"
    payload = {
        "type": "tool_use",
        "header": {"title": "Raw Tool Output"},
        "output": text,
    }

    assert WorkspaceRunService._extract_safe_workspace_visible_output(payload) is None


def test_workspace_renderable_text_prefers_explicit_text_over_nested_safe_marker() -> None:
    payload = {
        "text": "Final assistant answer",
        "data": {"result": "SMOKE_POLICY_ALLOWED: resource=workspace_observability_customers"},
    }

    assert WorkspaceRunService._extract_renderable_message_text(payload) == "Final assistant answer"


async def test_workspace_build_queue_user_authored_safe_marker_remains_trace_only(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "add_message",
                "data": {
                    "sender": "User",
                    "role": "user",
                    "title": "Agent Steps",
                    "content_blocks": [
                        {
                            "type": "tool_use",
                            "header": {"title": "workspace_smoke_policy_probe"},
                            "output": "SMOKE_POLICY_ALLOWED: resource=workspace_observability_customers",
                        }
                    ],
                },
            },
            {"event": "end", "data": {}},
        ],
    )

    assert all(envelope["event"] != "message.created" for envelope in envelopes)
    assert envelopes[-1]["payload"]["payload"]["status"] == "FAILED"


async def test_workspace_build_queue_existing_agent_steps_promotes_safe_tool_result(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    text = (
        "SMOKE_POLICY_ALLOWED: resource=workspace_observability_customers; "
        "action=policy-only smoke validation; guardrail_scheduled=true; evidence_scheduled=false"
    )
    hidden = _agent_steps_assistant_message(workspace_run, state="complete")
    hidden.content_blocks = [
        {
            "title": "Agent Steps",
            "contents": [
                {
                    "type": "tool_use",
                    "header": {"title": "workspace_smoke_policy_probe"},
                    "output": text,
                }
            ],
        }
    ]
    await _persist(async_session, hidden)

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "add_message",
                "data": {
                    "id": str(hidden.id),
                    "properties": {"state": "complete"},
                    "content_blocks": [
                        {
                            "title": "Agent Steps",
                            "contents": [
                                {
                                    "type": "tool_use",
                                    "header": {"title": "workspace_smoke_policy_probe"},
                                    "output": text,
                                }
                            ],
                        }
                    ],
                },
            },
            {"event": "end", "data": {}},
        ],
    )

    assert [envelope["event"] for envelope in envelopes if envelope["event"].startswith("message.")] == []
    assert await async_session.get(MessageTable, hidden.id) is None
    assert envelopes[-1]["payload"]["payload"]["status"] == "FAILED"


async def test_workspace_build_queue_reuses_existing_safe_marker_assistant_message(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    text = "MEM_RECALLED: memory_smoke_code=ORCHID-731"
    existing = MessageTable(
        text=text,
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        category="message",
        properties={"state": "complete"},
    )
    await _persist(async_session, existing)

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "add_message", "data": {"id": str(existing.id), "properties": {"state": "complete"}}},
            {"event": "end", "data": {}},
        ],
    )

    created = [envelope for envelope in envelopes if envelope["event"] == "message.created"]
    assert len(created) == 1
    assert created[0]["payload"]["id"] == str(existing.id)
    count = (
        await async_session.exec(
            select(func.count())
            .select_from(MessageTable)
            .where(MessageTable.flow_id == workspace_run.flow_id)
            .where(MessageTable.session_id == workspace_run.session_id)
            .where(MessageTable.text == text)
        )
    ).one()
    assert count == 1


async def test_workspace_build_queue_partial_safe_marker_does_not_block_later_final_update(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    partial_text = "SMOKE_POLICY_ALLOWED: resource=workspace_observability_customers; guardrail_scheduled=true"
    hidden = _agent_steps_assistant_message(workspace_run, state="partial")
    await _persist(async_session, hidden)

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "add_message",
                "data": {
                    "id": str(hidden.id),
                    "properties": {"state": "partial"},
                    "content_blocks": [
                        {
                            "title": "Agent Steps",
                            "contents": [
                                {
                                    "type": "tool_use",
                                    "header": {"title": "workspace_smoke_policy_probe"},
                                    "output": partial_text,
                                }
                            ],
                        }
                    ],
                },
            },
            {
                "event": "add_message",
                "data": {
                    "id": str(hidden.id),
                    "text": "Final visible assistant answer",
                    "sender": "Machine",
                    "sender_name": "AI",
                    "properties": {"state": "complete"},
                },
            },
            {"event": "end", "data": {}},
        ],
    )

    message_texts = [
        envelope["payload"].get("text") for envelope in envelopes if envelope["event"] == "message.created"
    ]
    assert partial_text not in message_texts
    assert "Final visible assistant answer" in message_texts
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


def test_workspace_safe_visible_output_scans_non_conversation_common_fields() -> None:
    text = "SMOKE_POLICY_ALLOWED: resource=workspace_observability_customers; guardrail_scheduled=true"
    payload = {
        "role": "tool",
        "title": "Agent Steps",
        "data": {"result": text},
    }

    assert WorkspaceRunService._extract_safe_workspace_visible_output(payload) == text


async def test_upsert_workspace_assistant_message_for_turn_creates_visible_canonical_row(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="store memory_key=memory_smoke_code value=ORCHID-731",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    await _persist(async_session, user_message)

    message = await WorkspaceRunService.upsert_workspace_assistant_message_for_turn(
        async_session,
        current_user,
        workspace_run,
        user_message,
        text="MEM_STORED: memory_smoke_code=ORCHID-731\nCompany data used: no.",
        source="tool_output_fallback",
    )

    assert WorkspaceRunService._derive_message_actor(message.sender, message.sender_name) == "assistant"
    assert message.category == "message"
    assert message.text == "MEM_STORED: memory_smoke_code=ORCHID-731\nCompany data used: no."
    assert message.content_blocks == [
        {
            "title": "Output",
            "contents": [
                {
                    "type": "text",
                    "text": message.text,
                    "duration": None,
                    "header": {"title": "Output", "icon": "MessageSquare"},
                }
            ],
            "allow_markdown": True,
            "media_url": None,
        }
    ]
    MessageResponse.model_validate(message, from_attributes=True)
    assert message.session_metadata["workspace_run_id"] == str(workspace_run.id)
    assert message.session_metadata["parent_message_id"] == str(user_message.id)
    assert message.session_metadata["workspace_turn_id"] == str(user_message.id)
    assert message.session_metadata.get("workspace_hidden") is not True


async def test_upsert_workspace_assistant_message_for_turn_updates_existing_without_duplicate(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="check policy",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    existing = MessageTable(
        text="partial",
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        run_id=workspace_run.id,
        content_blocks=[],
        category="message",
        session_metadata={
            "workspace_run_id": str(workspace_run.id),
            "user_id": str(current_user.id),
            "workspace_turn_id": str(user_message.id),
            "source": "token_stream",
        },
    )
    await _persist(async_session, user_message, existing)

    message = await WorkspaceRunService.upsert_workspace_assistant_message_for_turn(
        async_session,
        current_user,
        workspace_run,
        user_message,
        text="SMOKE_POLICY_ALLOWED: resource=workspace_observability_customers\nCompany data used: yes.",
        source="add_message",
    )

    assert message.id == existing.id
    count = (
        await async_session.exec(
            select(func.count())
            .select_from(MessageTable)
            .where(col(MessageTable.session_metadata)["workspace_run_id"].as_string() == str(workspace_run.id))
            .where(col(MessageTable.session_metadata)["workspace_turn_id"].as_string() == str(user_message.id))
        )
    ).one()
    assert count == 1
    assert message.text.endswith("Company data used: yes.")


async def test_workspace_assistant_turn_lookup_prefers_unstamped_final_over_strict_fallback(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="invoke guarded tool",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    strict_fallback = MessageTable(
        text="SMOKE_POLICY_ALLOWED: resource=workspace_observability_customers\nCompany data used: yes.",
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        run_id=workspace_run.id,
        content_blocks=[],
        category="message",
        session_metadata={
            "workspace_run_id": str(workspace_run.id),
            "user_id": str(current_user.id),
            "workspace_turn_id": str(user_message.id),
            "source": "tool_output_fallback",
        },
        timestamp=user_message.timestamp + timedelta(seconds=1),
    )
    final_message = MessageTable(
        text="Final assistant answer with richer explanation",
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        run_id=workspace_run.id,
        content_blocks=[],
        category="message",
        session_metadata={
            "workspace_run_id": str(workspace_run.id),
            "user_id": str(current_user.id),
            "source": "add_message",
        },
        timestamp=user_message.timestamp + timedelta(seconds=2),
    )
    workspace_run.completed_at = user_message.timestamp + timedelta(seconds=3)
    await _persist(async_session, workspace_run, user_message, strict_fallback, final_message)

    message = await WorkspaceRunService.upsert_workspace_assistant_message_for_turn(
        async_session,
        current_user,
        workspace_run,
        user_message,
        text="SMOKE_POLICY_ALLOWED: resource=workspace_observability_customers\nCompany data used: yes.",
        source="tool_output_fallback",
    )

    assert message.id == final_message.id
    assert message.text == "Final assistant answer with richer explanation"
    await async_session.refresh(strict_fallback)
    assert strict_fallback.session_metadata["workspace_hidden"] is True


async def test_policy_denied_fallback_replaces_existing_final_answer(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="Run denied policy smoke validation",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    final_message = MessageTable(
        text="Visible answer that must be replaced by policy denial",
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        run_id=workspace_run.id,
        content_blocks=[],
        category="message",
        session_metadata={
            "workspace_run_id": str(workspace_run.id),
            "user_id": str(current_user.id),
            "parent_message_id": str(user_message.id),
            "workspace_turn_id": str(user_message.id),
            "source": "add_message",
        },
    )
    await _persist(async_session, user_message, final_message)

    message = await WorkspaceRunService.upsert_workspace_assistant_message_for_turn(
        async_session,
        current_user,
        workspace_run,
        user_message,
        text="SMOKE_POLICY_DENIED: blocked by policy\nCompany data used: no.",
        source="tool_output_fallback",
    )

    assert message.id == final_message.id
    assert message.text == "SMOKE_POLICY_DENIED: blocked by policy\nCompany data used: no."
    count = (await async_session.exec(select(func.count()).select_from(MessageTable))).one()
    assert count == 2


async def test_tool_output_fallback_upserts_one_suffix_preserving_assistant_message(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="invoke guarded tool",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    await _persist(async_session, user_message)
    state = WorkspaceBuildStreamState(safe_tool_result_texts=["SMOKE_POLICY_DENIED: blocked"])

    envelopes = await WorkspaceRunService._synthesize_safe_fallback_assistant_output(
        async_session,
        workspace_run,
        state=state,
        prompt_text=user_message.text,
        current_user=current_user,
        user_message=user_message,
        since_message_id_or_timestamp=user_message,
    )

    created = [envelope for envelope in envelopes if envelope["event"] == "message.created"]
    assert len(created) == 1
    assert "SMOKE_POLICY_DENIED" in created[0]["payload"]["text"]
    assert "Company data used: no." in created[0]["payload"]["text"]
    count = (
        await async_session.exec(
            select(func.count())
            .select_from(MessageTable)
            .where(col(MessageTable.session_metadata)["workspace_turn_id"].as_string() == str(user_message.id))
        )
    ).one()
    assert count == 1


async def test_workspace_build_queue_token_only_turn_persists_canonical_assistant(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="stream a short answer",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    await _persist(async_session, user_message)

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "token", "data": "streamed "},
            {"event": "token", "data": "answer"},
            {"event": "end", "data": {}},
        ],
        current_user=current_user,
        since_message_id_or_timestamp=user_message,
    )

    created = [envelope for envelope in envelopes if envelope["event"] == "message.created"]
    assert len(created) == 1
    assert created[0]["payload"]["text"] == "streamed answer"
    persisted = await async_session.get(MessageTable, UUID(str(created[0]["payload"]["id"])))
    assert persisted is not None
    assert persisted.session_metadata["workspace_turn_id"] == str(user_message.id)
    assert persisted.session_metadata["source"] == "token_stream"


async def test_workspace_build_queue_partial_synthetic_only_does_not_complete_run(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "add_message",
                "data": {
                    "id": str(uuid4()),
                    "data": {"result": "Partial answer"},
                    "properties": {"state": "partial"},
                },
            },
            {"event": "end", "data": {}},
        ],
    )

    assert not [envelope for envelope in envelopes if envelope["event"].startswith("message.")]
    assert any(
        envelope["event"] == "trace.event.created"
        and envelope["payload"].get("summary") == "Build add_message partial agent step captured as trace"
        for envelope in envelopes
    )
    assert any(envelope["event"] == "workspace.error" for envelope in envelopes)
    assert envelopes[-1]["payload"]["payload"]["status"] == "FAILED"


async def test_workspace_build_queue_end_vertex_marker_without_turn_context_uses_legacy_visible_path(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    text = "MEM_CLEARED: memory_smoke_code"

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "end_vertex",
                "data": {"build_data": {"data": {"outputs": {"result": {"text": text}}}}},
            },
            {"event": "end", "data": {}},
        ],
    )

    created = [envelope for envelope in envelopes if envelope["event"] == "message.created"]
    assert len(created) == 1
    assert created[0]["payload"]["text"] == text
    assert envelopes[-1]["payload"]["payload"]["status"] == "COMPLETED"


async def test_workspace_build_queue_end_vertex_marker_with_turn_context_defers_to_fallback(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="clear memory",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    await _persist(async_session, user_message)
    text = "MEM_CLEARED: memory_smoke_code"

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "end_vertex",
                "data": {"build_data": {"data": {"outputs": {"result": {"text": text}}}}},
            },
            {"event": "end", "data": {}},
        ],
        current_user=current_user,
        since_message_id_or_timestamp=user_message,
    )

    created = [envelope for envelope in envelopes if envelope["event"] == "message.created"]
    assert len(created) == 1
    assert created[0]["payload"]["text"] == f"{text}\nCompany data used: no."
    assert created[0]["payload"]["sessionMetadata"]["source"] == "tool_output_fallback"


async def test_workspace_build_queue_final_text_update_allows_mixed_agent_steps_blocks(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    hidden = _agent_steps_assistant_message(workspace_run, state="partial")
    await _persist(async_session, hidden)

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "add_message",
                "data": {
                    "id": str(hidden.id),
                    "text": "Final answer with diagnostics",
                    "sender": "Machine",
                    "sender_name": "AI",
                    "properties": {"state": "complete"},
                    "content_blocks": [
                        {
                            "title": "Agent Steps",
                            "contents": [{"type": "tool_use", "output": "diagnostic only"}],
                        }
                    ],
                },
            },
            {"event": "end", "data": {}},
        ],
    )

    created = [envelope for envelope in envelopes if envelope["event"] == "message.created"]
    assert len(created) == 1
    assert created[0]["payload"]["text"] == "Final answer with diagnostics"
    persisted = await async_session.get(MessageTable, hidden.id)
    assert persisted is not None
    assert persisted.text == "Final answer with diagnostics"
    assert persisted.session_metadata.get("workspace_hidden") is not True


async def test_token_stream_persistence_reuses_suppressed_same_text_final_message(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="stream then final",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    final_message = MessageTable(
        text="streamed final",
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        run_id=workspace_run.id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
        timestamp=user_message.timestamp + timedelta(seconds=1),
    )
    await _persist(async_session, user_message, final_message)
    state = WorkspaceBuildStreamState(
        visible_assistant_output_seen=True,
        message_delta_count=1,
        accumulated_message_delta_text="streamed final",
    )

    envelopes = await WorkspaceRunService._persist_token_stream_assistant_output_if_needed(
        async_session,
        workspace_run,
        state=state,
        prompt_text=user_message.text,
        current_user=current_user,
        user_message=user_message,
        emitted_message_ids=set(),
    )

    created = [envelope for envelope in envelopes if envelope["event"] == "message.created"]
    assert len(created) == 1
    assert created[0]["payload"]["id"] == str(final_message.id)
    await async_session.refresh(final_message)
    assert final_message.session_metadata["workspace_turn_id"] == str(user_message.id)
    count = (await async_session.exec(select(func.count()).select_from(MessageTable))).one()
    assert count == 2


async def test_safe_fallback_does_not_reuse_old_output_without_turn_cursor(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    old_message = MessageTable(
        text="old assistant answer",
        sender="Machine",
        sender_name="AI",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        run_id=workspace_run.id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    await _persist(async_session, old_message)

    envelopes = await WorkspaceRunService._synthesize_safe_fallback_assistant_output(
        async_session,
        workspace_run,
        state=WorkspaceBuildStreamState(),
        prompt_text="new prompt",
        current_user=current_user,
    )

    assert envelopes == []


async def test_token_stream_persistence_preserves_whitespace_delta_boundaries(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    user_message = MessageTable(
        text="preserve spaces",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    await _persist(async_session, user_message)

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {"event": "token", "data": "Hello"},
            {"event": "token", "data": "\n"},
            {"event": "token", "data": " world"},
            {"event": "end", "data": {}},
        ],
        current_user=current_user,
        since_message_id_or_timestamp=user_message,
    )

    created = [envelope for envelope in envelopes if envelope["event"] == "message.created"]
    assert len(created) == 1
    assert created[0]["payload"]["text"] == "Hello\n world"


def test_workspace_tool_result_json_allow_formats_canonical_plain_text() -> None:
    candidate = WorkspaceRunService._extract_safe_workspace_assistant_candidate(
        '{"ok":true,"message":"SMOKE_POLICY_ALLOWED: access granted","evidence_scheduled":false}'
    )

    assert candidate is not None
    assert candidate.text == "SMOKE_POLICY_ALLOWED: access granted"
    assert WorkspaceRunService._format_workspace_assistant_candidate(candidate) == (
        "SMOKE_POLICY_ALLOWED: access granted\nCompany data used: no."
    )
    assert "{" not in candidate.text


def test_workspace_tool_result_json_evidence_formats_company_data_yes() -> None:
    candidate = WorkspaceRunService._extract_safe_workspace_assistant_candidate(
        '{"ok":true,"message":"SMOKE_POLICY_ALLOWED: access granted","evidence_scheduled":true}'
    )

    assert candidate is not None
    assert candidate.text == "SMOKE_POLICY_ALLOWED: access granted"
    assert WorkspaceRunService._format_workspace_assistant_candidate(candidate) == (
        "SMOKE_POLICY_ALLOWED: access granted\nCompany data used: yes."
    )


def test_workspace_tool_result_structured_deny_uses_error_message() -> None:
    candidate = WorkspaceRunService._extract_safe_workspace_assistant_candidate(
        {"ok": False, "error": {"message": "SMOKE_POLICY_DENIED: blocked"}}
    )

    assert candidate is not None
    assert candidate.outcome == "policy_denied"
    assert candidate.company_data_used is False
    assert WorkspaceRunService._format_workspace_assistant_candidate(candidate) == (
        "SMOKE_POLICY_DENIED: blocked\nCompany data used: no."
    )


def test_workspace_safe_tool_result_state_deduplicates_canonical_candidates() -> None:
    state = WorkspaceBuildStreamState()
    payload = '{"ok":true,"message":"SMOKE_POLICY_ALLOWED: access granted","evidence_scheduled":false}'
    candidate = WorkspaceRunService._extract_safe_workspace_assistant_candidate(payload)

    WorkspaceRunService._remember_safe_tool_result(state, candidate)
    WorkspaceRunService._remember_safe_tool_result(state, candidate)

    assert len(state.safe_tool_result_candidates) == 1
    assert state.safe_tool_result_texts == ["SMOKE_POLICY_ALLOWED: access granted"]
    assert state.policy_result_texts == ["SMOKE_POLICY_ALLOWED: access granted"]
    assert payload not in state.safe_tool_result_texts


def test_workspace_explicit_denial_flag_without_ok_false_is_policy_denied() -> None:
    candidate = WorkspaceRunService._extract_safe_workspace_assistant_candidate(
        {"denied": True, "message": "Access blocked"}
    )

    assert candidate is not None
    assert candidate.outcome == "policy_denied"
    assert (
        WorkspaceRunService._format_workspace_assistant_candidate(candidate) == "Access blocked\nCompany data used: no."
    )


def test_workspace_tool_result_value_field_formats_canonical_plain_text() -> None:
    candidate = WorkspaceRunService._extract_safe_workspace_assistant_candidate(
        {"value": "SMOKE_POLICY_ALLOWED: value granted"}
    )

    assert candidate is not None
    assert WorkspaceRunService._format_workspace_assistant_candidate(candidate) == (
        "SMOKE_POLICY_ALLOWED: value granted\nCompany data used: no."
    )


def test_workspace_markerless_denial_is_not_generic_visible_output() -> None:
    payload = {"denied": True, "message": "Access blocked"}

    assert WorkspaceRunService._extract_safe_workspace_assistant_candidate(payload) is not None
    assert WorkspaceRunService._extract_safe_workspace_visible_output(payload) is None


def test_workspace_safe_visible_output_formats_supported_candidate_fields() -> None:
    text = WorkspaceRunService._extract_safe_workspace_visible_output(
        {"final_answer": "SMOKE_POLICY_ALLOWED: final granted", "evidence_scheduled": False}
    )

    assert text == "SMOKE_POLICY_ALLOWED: final granted\nCompany data used: no."


def test_workspace_markerless_structured_denial_candidate_is_remembered() -> None:
    state = WorkspaceBuildStreamState()
    candidate = WorkspaceRunService._extract_safe_workspace_assistant_candidate(
        {"ok": False, "denied": True, "error": {"message": "Access blocked"}}
    )

    assert candidate is not None
    assert candidate.outcome == "policy_denied"
    WorkspaceRunService._remember_safe_tool_result(state, candidate)

    assert state.safe_tool_result_candidates == [candidate]
    assert WorkspaceRunService._format_workspace_assistant_candidate(candidate) == (
        "Access blocked\nCompany data used: no."
    )


def test_workspace_structured_denial_prefers_marked_message_over_generic_error() -> None:
    candidate = WorkspaceRunService._extract_safe_workspace_assistant_candidate(
        {
            "ok": False,
            "denied": True,
            "message": "SMOKE_POLICY_DENIED: blocked by policy",
            "error": {"message": "connection failed"},
        }
    )

    assert candidate is not None
    assert candidate.outcome == "policy_denied"
    assert candidate.text == "SMOKE_POLICY_DENIED: blocked by policy"


def test_workspace_plain_policy_allow_marker_defaults_company_data_no() -> None:
    candidate = WorkspaceRunService._extract_safe_workspace_assistant_candidate(
        "SMOKE_POLICY_ALLOWED: policy-only validation"
    )

    assert candidate is not None
    assert candidate.company_data_used is None
    assert WorkspaceRunService._format_workspace_assistant_candidate(candidate) == (
        "SMOKE_POLICY_ALLOWED: policy-only validation\nCompany data used: no."
    )


def test_workspace_tool_result_content_field_formats_canonical_plain_text() -> None:
    candidate = WorkspaceRunService._extract_safe_workspace_assistant_candidate(
        {"role": "tool", "content": "SMOKE_POLICY_ALLOWED: content granted", "evidence_scheduled": False}
    )

    assert candidate is not None
    assert WorkspaceRunService._format_workspace_assistant_candidate(candidate) == (
        "SMOKE_POLICY_ALLOWED: content granted\nCompany data used: no."
    )


def test_workspace_tool_result_generic_ok_false_error_is_not_policy_denial_candidate() -> None:
    candidate = WorkspaceRunService._extract_safe_workspace_assistant_candidate(
        {"ok": False, "error": {"message": "connection failed"}}
    )

    assert candidate is None


def test_workspace_candidate_preserves_company_suffix_without_period() -> None:
    candidate = WorkspaceRunService._extract_safe_workspace_assistant_candidate(
        "SMOKE_POLICY_ALLOWED: already suffixed\nCompany data used: yes"
    )

    assert candidate is not None
    assert (
        WorkspaceRunService._format_workspace_assistant_candidate(candidate)
        == "SMOKE_POLICY_ALLOWED: already suffixed\nCompany data used: yes"
    )


def test_workspace_raw_json_control_payload_is_not_visible_candidate() -> None:
    candidate = WorkspaceRunService._extract_safe_workspace_assistant_candidate(
        '{"payload":{"tool":"workspace_smoke_policy_probe"},"status":"ok"}'
    )

    assert candidate is None


def test_extract_graph_run_id_from_hidden_partial_message() -> None:
    workspace_run_id = uuid4()
    graph_run_id = uuid4()
    payload = {
        "event": "add_message",
        "data": {
            "content_blocks": [{"title": "Agent Steps"}],
            "sessionMetadata": {"graphRunId": str(graph_run_id)},
        },
    }

    assert WorkspaceRunService._extract_graph_run_id_from_build_payload(payload, workspace_run_id) == str(graph_run_id)


def test_extract_graph_run_id_ignores_workspace_run_id() -> None:
    workspace_run_id = uuid4()

    assert (
        WorkspaceRunService._extract_graph_run_id_from_build_payload({"runId": str(workspace_run_id)}, workspace_run_id)
        is None
    )
    assert (
        WorkspaceRunService._extract_graph_run_id_from_build_payload({"runId": "not-a-uuid"}, workspace_run_id) is None
    )


async def test_backing_build_terminal_prefers_graph_run_id(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    workspace_started_job_id = uuid4()
    graph_run_id = uuid4()
    await _persist(
        async_session,
        Job(job_id=workspace_started_job_id, flow_id=workspace_run.flow_id, status=JobStatus.IN_PROGRESS),
        Job(job_id=graph_run_id, flow_id=workspace_run.flow_id, status=JobStatus.FAILED),
    )

    terminal, reason = await WorkspaceRunService._workspace_backing_build_terminal(
        async_session,
        str(workspace_started_job_id),
        str(graph_run_id),
        asyncio.create_task(asyncio.sleep(3600)),
        WorkspaceBuildStreamState(),
    )

    assert terminal is True
    assert reason == f"graph_run_id_job_{JobStatus.FAILED.value}"


async def test_queue_none_non_terminal_with_graph_job_running_does_not_fail(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    graph_run_id = uuid4()
    await _persist(async_session, Job(job_id=graph_run_id, flow_id=workspace_run.flow_id, status=JobStatus.IN_PROGRESS))
    fake_queue_service = _WorkspaceStreamFakeQueueService()
    fake_queue_service.queue = asyncio.Queue()
    fake_queue_service.queue.put_nowait((None, None, 0.0))
    fake_queue_service.event_task = asyncio.create_task(asyncio.sleep(3600))
    state = WorkspaceBuildStreamState(graph_run_id=str(graph_run_id))

    async def collect_one() -> list[dict[str, object]]:
        return [
            envelope
            async for envelope in WorkspaceRunService._workspace_envelopes_from_build_queue(
                session=async_session,
                run=workspace_run,
                queue_service=fake_queue_service,
                job_id=str(uuid4()),
                state=state,
            )
        ]

    task = asyncio.create_task(collect_one())
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(task, timeout=0.05)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    assert fake_queue_service.cancelled_job_ids == []
    assert workspace_run.status != WorkspaceRunStatus.FAILED


async def test_visible_chunk_with_failed_graph_job_marks_run_failed_case_insensitive_reason(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
) -> None:
    graph_run_id = uuid4()
    await _persist(async_session, Job(job_id=graph_run_id, flow_id=workspace_run.flow_id, status=JobStatus.FAILED))

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "token",
                "data": {"chunk": "partial visible chunk", "graphRunId": str(graph_run_id)},
            }
        ],
        job_id=str(uuid4()),
    )

    assert [envelope["event"] for envelope in envelopes] == [
        "trace.event.created",
        "message.delta",
        "workspace.error",
        "trace.event.created",
        "run.status.updated",
    ]
    assert envelopes[3]["payload"]["payload"].get("raw_event", {}).get("reason") == "build_job_failed"
    await async_session.refresh(workspace_run)
    assert workspace_run.status == WorkspaceRunStatus.FAILED


async def test_terminal_fallback_uses_graph_job_status(
    async_session: AsyncSession,
    workspace_run: WorkspaceRun,
    current_user: User,
) -> None:
    graph_run_id = uuid4()
    await _persist(
        async_session, current_user, Job(job_id=graph_run_id, flow_id=workspace_run.flow_id, status=JobStatus.COMPLETED)
    )
    user_message = MessageTable(
        text="fallback graph job",
        sender="User",
        sender_name="User",
        session_id=workspace_run.session_id,
        flow_id=workspace_run.flow_id,
        content_blocks=[],
        category="message",
        session_metadata={"workspace_run_id": str(workspace_run.id), "user_id": str(current_user.id)},
    )
    await _persist(async_session, user_message)

    envelopes = await _collect_build_queue_workspace_envelopes(
        async_session,
        workspace_run,
        [
            {
                "event": "add_message",
                "data": {
                    "sessionMetadata": {"graphRunId": str(graph_run_id)},
                    "result": "SMOKE_POLICY_ALLOWED: graph terminal fallback",
                },
            }
        ],
        job_id=str(uuid4()),
        current_user=current_user,
        since_message_id_or_timestamp=user_message,
    )

    created = [envelope for envelope in envelopes if envelope["event"] == "message.created"]
    assert len(created) == 1
    assert "SMOKE_POLICY_ALLOWED" in created[0]["payload"]["text"]
    assert any(envelope["event"] == "message.completed" for envelope in envelopes)
