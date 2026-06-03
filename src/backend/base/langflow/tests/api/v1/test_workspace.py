from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from urllib.parse import urlencode
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.responses import Response
from fastapi.testclient import TestClient
from langflow.api.router import router as api_router
from langflow.api.v1.workspace import router as workspace_router
from langflow.services.auth.utils import get_current_active_user
from langflow.services.workspace.schemas import (
    WorkspaceApprovalRequestListResponse,
    WorkspaceApprovalRequestRead,
    WorkspaceRunDetail,
    WorkspaceRunListResponse,
    WorkspaceRunStatus,
    WorkspaceSessionListItem,
)
from langflow.services.workspace.service import WorkspaceRunService
from lfx.services.deps import injectable_session_scope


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
    captured: dict[str, object] = {}

    async def fake_rename_shared_session(**kwargs):
        captured.update(kwargs)
        return WorkspaceSessionListItem(id=kwargs["session_id"], title=kwargs["payload"].title, has_messages=True)

    async def fake_delete_shared_session(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(WorkspaceRunService, service_name, locals()[f"fake_{service_name}"])

    response = workspace_client.request(
        method.upper(),
        path_template.format(source_flow_id=source_flow_id),
        headers={"Authorization": "Bearer explicit-token"},
        json=json_body,
    )

    assert response.status_code == (200 if method == "patch" else 204)
    assert captured["source_flow_id"] == source_flow_id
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

    async def fake_list_shared_sessions(**kwargs):
        captured.update(kwargs)
        return {"items": [], "nextCursor": None}

    monkeypatch.setattr(WorkspaceRunService, "list_shared_sessions", fake_list_shared_sessions)
    source_flow_id = uuid4()

    response = workspace_client.get(
        f"/workspace/shared/flows/{source_flow_id}/sessions",
        headers={"Authorization": "Bearer explicit-token"},
    )

    assert response.status_code == 200
    assert response.json() == {"items": [], "nextCursor": None}
    assert captured["source_flow_id"] == source_flow_id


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
