from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_DNS, UUID, uuid4, uuid5

import pytest
from fastapi import HTTPException
from langflow.api.utils.flow_utils import compute_virtual_flow_id as flow_utils_compute_virtual_flow_id
from langflow.services.database.models.flow.model import AccessTypeEnum, Flow
from langflow.services.database.models.message.model import MessageTable
from langflow.services.database.models.traces.model import SpanStatus, SpanTable, SpanType, TraceTable
from langflow.services.database.models.user.model import User
from langflow.services.database.models.workspace import (
    WorkspaceApprovalRequest,
    WorkspaceEvidenceScope,
    WorkspaceEvidenceSource,
    WorkspaceGuardrailCheck,
    WorkspaceGuardrailEvent,
    WorkspaceMemoryEntry,
    WorkspaceOpsMetric,
    WorkspaceRun,
    WorkspaceRunEvent,
    WorkspaceRunStage,
    WorkspaceToolChoice,
)
from langflow.services.workspace import service as workspace_service
from langflow.services.workspace.schemas import (
    WorkspaceApprovalRequestResolve,
    WorkspaceRunBranchCreate,
    WorkspaceRunCancelRequest,
    WorkspaceRunCreate,
    WorkspaceRunExport,
    WorkspaceRunMessageCreate,
    WorkspaceRunStatus,
    WorkspaceRunUpdate,
    WorkspaceSessionDisplayTitleGenerationRequest,
    WorkspaceSessionRenameRequest,
    WorkspaceStageStatus,
)
from langflow.services.workspace.service import (
    WorkspaceRunService,
    compute_virtual_flow_id,
    redact_workspace_event_payload,
)
from pydantic import ValidationError
from sqlalchemy import event
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncEngine

_TEST_PASSWORD = "hashed"  # noqa: S105  # pragma: allowlist secret


def test_shared_workspace_service_reexports_flow_utils_compute_virtual_flow_id() -> None:
    """Regression coverage for shared workspace imports used by callers/tests."""
    assert workspace_service.compute_virtual_flow_id is flow_utils_compute_virtual_flow_id
    assert compute_virtual_flow_id is flow_utils_compute_virtual_flow_id


@pytest.mark.parametrize(
    ("event_name", "expected"),
    [
        ("session.promoted", "session.promoted"),
        (" session.promoted ", "session.promoted"),
        ("workspace.session.promoted", "session.promoted"),
        ("session_promoted", "session.promoted"),
        ("session.renamed", "session.renamed"),
        ("session_renamed", "session.renamed"),
        ("session.deleted", "session.deleted"),
        ("session_deleted", "session.deleted"),
        ("session.archived", "session.archived"),
        ("session_archived", "session.archived"),
    ],
)
def test_normalize_workspace_stream_event_name_preserves_session_lifecycle_events(
    event_name: str, expected: str
) -> None:
    assert workspace_service._normalize_workspace_stream_event_name(event_name) == expected


def _create_sqlite_engine() -> AsyncEngine:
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


@pytest.fixture(name="db_engine")
def db_engine_fixture() -> AsyncEngine:
    return _create_sqlite_engine()


@pytest.fixture(name="db")
async def db_fixture(db_engine: AsyncEngine):
    async with db_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    async with AsyncSession(db_engine, expire_on_commit=False) as session:
        yield session
    async with db_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
    await db_engine.dispose()


async def _create_user(db: AsyncSession, username: str) -> User:
    user = User(username=username, password=_TEST_PASSWORD, is_active=True)
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@pytest.fixture
async def user(db: AsyncSession) -> User:
    return await _create_user(db, "workspace-user")


@pytest.fixture
async def foreign_user(db: AsyncSession) -> User:
    return await _create_user(db, "foreign-workspace-user")


async def _create_flow(
    db: AsyncSession, user: User, name: str = "workspace-flow", access_type: AccessTypeEnum = AccessTypeEnum.PRIVATE
) -> Flow:
    flow = Flow(name=name, user_id=user.id, data={"nodes": [], "edges": []}, access_type=access_type)
    db.add(flow)
    await db.commit()
    await db.refresh(flow)
    return flow


@pytest.fixture
async def flow(db: AsyncSession, user: User) -> Flow:
    return await _create_flow(db, user)


@pytest.fixture
async def foreign_flow(db: AsyncSession, foreign_user: User) -> Flow:
    return await _create_flow(db, foreign_user, name="foreign-workspace-flow")


@pytest.fixture
async def public_flow(db: AsyncSession, foreign_user: User) -> Flow:
    return await _create_flow(db, foreign_user, name="public-shared-workspace-flow", access_type=AccessTypeEnum.PUBLIC)


async def _create_run(
    db: AsyncSession,
    *,
    flow_id: UUID,
    created_by: UUID,
    title: str,
    status: WorkspaceRunStatus = WorkspaceRunStatus.PENDING,
    created_at: datetime | None = None,
    tenant_id: str | None = None,
    environment: str | None = None,
    scope: str | None = None,
    metadata_json: dict | None = None,
    session_id: str | None = None,
) -> WorkspaceRun:
    run = WorkspaceRun(
        flow_id=flow_id,
        session_id=f"session-{uuid4()}" if session_id is None else session_id,
        title=title,
        status=status,
        tenant_id=tenant_id,
        environment=environment,
        scope=scope,
        metadata_json=metadata_json,
        created_by=created_by,
        created_at=created_at or datetime.now(timezone.utc),
        updated_at=created_at or datetime.now(timezone.utc),
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)
    return run


async def _create_message(
    db: AsyncSession,
    *,
    flow_id: UUID,
    session_id: str,
    text: str,
    run_id: UUID | None = None,
    sender: str = "User",
    sender_name: str = "User",
    timestamp: datetime | None = None,
    properties: dict | None = None,
    session_metadata: dict | None = None,
) -> MessageTable:
    message = MessageTable(
        flow_id=flow_id,
        run_id=run_id,
        session_id=session_id,
        text=text,
        sender=sender,
        sender_name=sender_name,
        timestamp=timestamp or datetime.now(timezone.utc),
        files=[],
        properties=properties or {},
        content_blocks=[],
        category="message",
        session_metadata=session_metadata,
    )
    db.add(message)
    await db.commit()
    await db.refresh(message)
    return message


async def _collect_async(stream):
    return [item async for item in stream]


@pytest.mark.asyncio
async def test_usage_window_counts_same_session_message_without_user_metadata(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    now = datetime(2026, 1, 15, 12, tzinfo=timezone.utc)
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="usage message fallback",
        status=WorkspaceRunStatus.COMPLETED,
        created_at=now - timedelta(minutes=40),
        session_id="usage-session",
    )
    run.started_at = now - timedelta(minutes=30)
    run.completed_at = now - timedelta(minutes=20)
    db.add(run)
    await db.commit()

    await _create_message(
        db,
        flow_id=flow.id,
        session_id=run.session_id,
        text="inside window",
        sender="AI",
        sender_name="Assistant",
        timestamp=now - timedelta(minutes=25),
        properties={"usage": {"total_tokens": 123}},
    )
    await _create_message(
        db,
        flow_id=flow.id,
        session_id=run.session_id,
        text="outside window",
        sender="AI",
        sender_name="Assistant",
        timestamp=now - timedelta(hours=2),
        properties={"usage": {"total_tokens": 999}},
    )

    usage = await WorkspaceRunService.get_user_usage_window(db, user, flow_id=flow.id, window_hours=1, now=now)

    assert usage.total_tokens == 123
    assert usage.run_count == 1


@pytest.mark.asyncio
async def test_usage_window_does_not_fallback_to_run_interval_when_trace_spans_do_not_overlap(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    now = datetime(2026, 1, 15, 12, tzinfo=timezone.utc)
    trace_id = uuid4()
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="blocked traced run",
        status=WorkspaceRunStatus.BLOCKED,
        created_at=now - timedelta(hours=3),
        session_id="blocked-session",
    )
    run.started_at = now - timedelta(hours=3)
    run.trace_id = trace_id
    db.add(TraceTable(id=trace_id, name="Blocked trace", flow_id=flow.id, session_id=run.session_id))
    db.add(
        SpanTable(
            trace_id=trace_id,
            name="Earlier LLM",
            span_type=SpanType.LLM,
            status=SpanStatus.OK,
            start_time=now - timedelta(hours=3),
            end_time=now - timedelta(hours=2, minutes=30),
            attributes={"gen_ai.usage.input_tokens": 10, "gen_ai.usage.output_tokens": 5},
        )
    )
    db.add(run)
    await db.commit()

    usage = await WorkspaceRunService.get_user_usage_window(db, user, flow_id=flow.id, window_hours=1, now=now)

    assert usage.run_count == 1
    assert usage.active_run_count == 1
    assert usage.agent_working_time_ms == 0
    assert usage.total_tokens == 0


@pytest.mark.asyncio
async def test_usage_window_namespace_fallback_does_not_duplicate_exact_run_linkage(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    now = datetime(2026, 1, 15, 12, tzinfo=timezone.utc)
    session_id = "overlap-session"
    first_run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="first overlapping run",
        status=WorkspaceRunStatus.RUNNING,
        created_at=now - timedelta(minutes=40),
        session_id=session_id,
    )
    second_run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="second overlapping run",
        status=WorkspaceRunStatus.RUNNING,
        created_at=now - timedelta(minutes=30),
        session_id=session_id,
    )
    first_run.started_at = now - timedelta(minutes=40)
    second_run.started_at = now - timedelta(minutes=30)
    db.add(first_run)
    db.add(second_run)
    await db.commit()

    await _create_message(
        db,
        flow_id=flow.id,
        run_id=first_run.id,
        session_id=session_id,
        text="linked to first run",
        sender="AI",
        sender_name="Assistant",
        timestamp=now - timedelta(minutes=20),
        properties={"usage": {"total_tokens": 50}},
    )

    usage = await WorkspaceRunService.get_user_usage_window(db, user, flow_id=flow.id, window_hours=1, now=now)

    assert usage.run_count == 2
    assert usage.total_tokens == 50


@pytest.mark.asyncio
async def test_usage_window_message_fallback_prefers_aggregate_message(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    now = datetime(2026, 1, 15, 12, tzinfo=timezone.utc)
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="aggregate usage run",
        status=WorkspaceRunStatus.COMPLETED,
        created_at=now - timedelta(minutes=20),
        session_id="aggregate-session",
    )
    run.started_at = now - timedelta(minutes=20)
    run.completed_at = now - timedelta(minutes=5)
    db.add(run)
    await db.commit()

    await _create_message(
        db,
        flow_id=flow.id,
        session_id=run.session_id,
        text="child tool answer",
        sender="AI",
        sender_name="Assistant",
        timestamp=now - timedelta(minutes=15),
        properties={"usage": {"total_tokens": 40}},
    )
    await _create_message(
        db,
        flow_id=flow.id,
        session_id=run.session_id,
        text="parent aggregate answer",
        sender="AI",
        sender_name="Assistant",
        timestamp=now - timedelta(minutes=14),
        properties={"usage": {"total_tokens": 100}, "usage_includes_tool_usage": True},
    )

    usage = await WorkspaceRunService.get_user_usage_window(db, user, flow_id=flow.id, window_hours=1, now=now)

    assert usage.total_tokens == 100


@pytest.mark.asyncio
async def test_usage_window_message_fallback_treats_token_fields_as_aliases(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    now = datetime(2026, 1, 15, 12, tzinfo=timezone.utc)
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="alias usage run",
        status=WorkspaceRunStatus.COMPLETED,
        created_at=now - timedelta(minutes=20),
        session_id="alias-session",
    )
    run.started_at = now - timedelta(minutes=20)
    run.completed_at = now - timedelta(minutes=5)
    db.add(run)
    await db.commit()

    await _create_message(
        db,
        flow_id=flow.id,
        session_id=run.session_id,
        text="alias answer",
        sender="AI",
        sender_name="Assistant",
        timestamp=now - timedelta(minutes=10),
        properties={
            "usage": {
                "input_tokens": 10,
                "prompt_tokens": 999,
                "output_tokens": 5,
                "completion_tokens": 999,
            }
        },
    )

    usage = await WorkspaceRunService.get_user_usage_window(db, user, flow_id=flow.id, window_hours=1, now=now)

    assert usage.total_tokens == 15


@pytest.mark.asyncio
async def test_usage_window_falls_back_to_trace_total_tokens(db: AsyncSession, user: User, flow: Flow) -> None:
    now = datetime(2026, 1, 15, 12, tzinfo=timezone.utc)
    trace_id = uuid4()
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="trace total usage run",
        status=WorkspaceRunStatus.COMPLETED,
        created_at=now - timedelta(minutes=30),
        session_id="trace-total-session",
    )
    run.started_at = now - timedelta(minutes=30)
    run.completed_at = now - timedelta(minutes=10)
    run.trace_id = trace_id
    db.add(
        TraceTable(
            id=trace_id,
            name="Trace-level tokens",
            flow_id=flow.id,
            session_id=run.session_id,
            start_time=now - timedelta(minutes=30),
            end_time=now - timedelta(minutes=10),
            total_tokens=77,
        )
    )
    db.add(
        SpanTable(
            trace_id=trace_id,
            name="Span without token attrs",
            span_type=SpanType.LLM,
            status=SpanStatus.OK,
            start_time=now - timedelta(minutes=25),
            end_time=now - timedelta(minutes=15),
            attributes={},
        )
    )
    db.add(run)
    await db.commit()

    usage = await WorkspaceRunService.get_user_usage_window(db, user, flow_id=flow.id, window_hours=1, now=now)

    assert usage.total_tokens == 77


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


async def _create_topbar_fixture_run(db: AsyncSession, *, flow: Flow, user: User) -> WorkspaceRun:
    now = datetime(2026, 1, 5, 12, 0, tzinfo=timezone.utc)
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Escalation review",
        status=WorkspaceRunStatus.RUNNING,
        created_at=now,
        tenant_id="tenant-alpha",
        environment="prod",
        scope="customer-42",
        metadata_json={
            "agent_path": "agents/escalation",
            "scope_locked": False,
            "payload": {"secret": "must-not-leak"},
            "payloadJson": {"secret": "must-not-leak"},
            "events": [{"payload": "must-not-leak"}],
            "messages": ["must-not-leak"],
            "memory": {"private": "must-not-leak"},
            "evidence": {"private": "must-not-leak"},
            "trace": {"private": "must-not-leak"},
            "traceEvents": [{"private": "must-not-leak"}],
        },
    )
    run.started_at = now
    run.completed_at = now + timedelta(seconds=75)

    stage_records = [
        WorkspaceRunStage(
            run_id=run.id,
            label="Respond",
            status=WorkspaceStageStatus.PENDING,
            position=30,
            started_at=now + timedelta(seconds=3),
            metadata_json={"payload": "must-not-leak"},
        ),
        WorkspaceRunStage(
            run_id=run.id,
            label="Plan",
            status=WorkspaceStageStatus.DONE,
            position=10,
            started_at=now + timedelta(seconds=1),
        ),
        WorkspaceRunStage(
            run_id=run.id,
            label="Act",
            status=WorkspaceStageStatus.ACTIVE,
            position=20,
            started_at=now + timedelta(seconds=2),
        ),
    ]
    approval_records = [
        WorkspaceApprovalRequest(run_id=run.id, title="Pending approval", status="pending"),
        WorkspaceApprovalRequest(run_id=run.id, title="Resolved approval", status="APPROVED", resolved_at=now),
    ]
    event_records = [
        WorkspaceRunEvent(run_id=run.id, sequence=1, event_type="stage.updated", payload_json={"level": "warning"}),
        WorkspaceRunEvent(run_id=run.id, sequence=2, event_type="stage.updated", payload_json={"level": "error"}),
        WorkspaceRunEvent(
            run_id=run.id, sequence=3, event_type="approval.requested", payload_json={"level": "attention"}
        ),
        WorkspaceRunEvent(run_id=run.id, sequence=4, event_type="trace.event.created", payload_json={"level": "info"}),
        WorkspaceRunEvent(run_id=run.id, sequence=5, event_type="trace.event.created", payload_json={}),
    ]
    same_recorded_at = now + timedelta(seconds=20)
    metric_records = [
        WorkspaceOpsMetric(
            id=UUID("00000000-0000-0000-0000-000000000010"),
            run_id=run.id,
            name="p95_ms",
            value=111,
            unit="ms",
            recorded_at=now,
            metadata_json={"payload": "must-not-leak"},
        ),
        WorkspaceOpsMetric(
            id=UUID("00000000-0000-0000-0000-000000000011"),
            run_id=run.id,
            name="latency_p95_ms",
            value=222,
            unit="ms",
            recorded_at=now + timedelta(seconds=10),
        ),
        WorkspaceOpsMetric(
            id=UUID("00000000-0000-0000-0000-000000000020"),
            run_id=run.id,
            name="tokens",
            value=1000,
            recorded_at=same_recorded_at,
        ),
        WorkspaceOpsMetric(
            id=UUID("00000000-0000-0000-0000-000000000021"),
            run_id=run.id,
            name="tokens",
            value=1001,
            recorded_at=same_recorded_at,
        ),
        WorkspaceOpsMetric(
            id=UUID("00000000-0000-0000-0000-000000000030"),
            run_id=run.id,
            name="cost_usd",
            value=1.23,
            unit="USD",
            recorded_at=now + timedelta(seconds=5),
        ),
        WorkspaceOpsMetric(
            id=UUID("00000000-0000-0000-0000-000000000031"),
            run_id=run.id,
            name="cost",
            value=2.34,
            unit="USD",
            recorded_at=now + timedelta(seconds=30),
        ),
        WorkspaceOpsMetric(
            id=UUID("00000000-0000-0000-0000-000000000040"),
            run_id=run.id,
            name="event_count",
            value=500,
            recorded_at=now + timedelta(seconds=15),
        ),
        WorkspaceOpsMetric(
            id=UUID("00000000-0000-0000-0000-000000000041"),
            run_id=run.id,
            name="total_events",
            value=777,
            recorded_at=now + timedelta(seconds=40),
        ),
    ]
    db.add(run)
    db.add_all([*stage_records, *approval_records, *event_records, *metric_records])
    await db.commit()
    await db.refresh(run)
    return run


async def _assert_not_found(coro) -> None:
    with pytest.raises(HTTPException) as exc_info:
        await coro
    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Run not found"


@pytest.mark.asyncio
async def test_get_run_topbar_returns_payload_free_owned_run_summary(db: AsyncSession, flow: Flow, user: User) -> None:
    run = await _create_topbar_fixture_run(db, flow=flow, user=user)

    response = await WorkspaceRunService.get_run_topbar(db, user, run.id)

    assert response.title == "Escalation review"
    assert response.status == WorkspaceRunStatus.RUNNING
    assert response.environment == "prod"
    assert response.scope == "customer-42"
    assert response.display.scope_locked is False
    assert response.tenant == "tenant-alpha"
    assert [(stage.label, stage.status, stage.position) for stage in response.stages] == [
        ("Plan", WorkspaceStageStatus.DONE, 10),
        ("Act", WorkspaceStageStatus.ACTIVE, 20),
        ("Respond", WorkspaceStageStatus.PENDING, 30),
    ]
    assert response.display.progress_letters == ["P", "A", "R"]
    assert response.approval_summary.pending_count == 1
    assert response.display.approvals_text == "1 pending"
    assert response.notification_summary.warning_count == 1
    assert response.notification_summary.error_count == 1
    assert response.notification_summary.attention_count == 3
    assert response.display.notification_attention_count == 3
    assert response.display.unread_notifications_count == 3
    assert response.metrics_text.events == "777"
    assert response.display.metrics_text["events"] == "777"
    assert response.metrics_text.step == "1/3"
    assert response.metrics_text.elapsed == "1m 15s"
    assert response.metrics_text.p95 == "222 ms"
    assert response.metrics_text.tokens == "1001"
    assert response.metrics_text.cost == "2.34 USD"

    payload = response.model_dump(mode="json", by_alias=True)
    assert "metricsText" in payload
    assert "approvalSummary" in payload
    assert "notificationSummary" in payload
    assert "pendingCount" in payload["approvalSummary"]
    assert "warningCount" in payload["notificationSummary"]
    assert "topBarTitle" in payload["display"]
    assert not _raw_workspace_key_paths(payload)
    assert "must-not-leak" not in str(payload)


@pytest.mark.asyncio
async def test_get_run_topbar_missing_run_returns_not_found(db: AsyncSession, user: User) -> None:
    await _assert_not_found(WorkspaceRunService.get_run_topbar(db, user, uuid4()))


@pytest.mark.asyncio
async def test_get_run_topbar_foreign_flow_run_returns_not_found(
    db: AsyncSession, user: User, foreign_flow: Flow, foreign_user: User
) -> None:
    run = await _create_run(db, flow_id=foreign_flow.id, created_by=foreign_user.id, title="Foreign flow run")

    await _assert_not_found(WorkspaceRunService.get_run_topbar(db, user, run.id))


@pytest.mark.asyncio
async def test_get_run_topbar_owned_flow_run_created_by_other_user_returns_not_found(
    db: AsyncSession, flow: Flow, user: User, foreign_user: User
) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=foreign_user.id, title="Foreign creator run")

    await _assert_not_found(WorkspaceRunService.get_run_topbar(db, user, run.id))


@pytest.mark.asyncio
async def test_list_runs_returns_only_current_users_runs(
    db: AsyncSession, user: User, foreign_user: User, flow: Flow
) -> None:
    owned_run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Visible run")
    await _create_run(db, flow_id=flow.id, created_by=foreign_user.id, title="Hidden run")

    response = await WorkspaceRunService.list_runs(db, user, flow.id)

    assert [item.id for item in response.items] == [owned_run.id]
    assert response.next_cursor is None


@pytest.mark.asyncio
async def test_list_runs_q_filters_by_title(db: AsyncSession, user: User, flow: Flow) -> None:
    matching = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Quarterly research plan")
    await _create_run(db, flow_id=flow.id, created_by=user.id, title="Daily support triage")

    response = await WorkspaceRunService.list_runs(db, user, flow.id, q="research")

    assert [item.id for item in response.items] == [matching.id]


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (None, []),
        ("", []),
        ("all", []),
        ("active", [WorkspaceRunStatus.RUNNING]),
        ("pending", [WorkspaceRunStatus.PENDING, WorkspaceRunStatus.BLOCKED]),
        ("failed", [WorkspaceRunStatus.FAILED]),
        ("running, COMPLETED", [WorkspaceRunStatus.RUNNING, WorkspaceRunStatus.COMPLETED]),
    ],
)
def test_parse_status_filter_supports_frontend_aliases_and_exact_statuses(
    status: str | None, expected: list[WorkspaceRunStatus]
) -> None:
    assert WorkspaceRunService._parse_status_filter(status) == expected


def test_parse_status_filter_rejects_invalid_values() -> None:
    with pytest.raises(HTTPException) as exc_info:
        WorkspaceRunService._parse_status_filter("not-a-status")

    assert exc_info.value.status_code == 422


@pytest.mark.asyncio
async def test_list_runs_status_filters_comma_separated_statuses(db: AsyncSession, user: User, flow: Flow) -> None:
    now = datetime.now(timezone.utc)
    running = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Running run",
        status=WorkspaceRunStatus.RUNNING,
        created_at=now,
    )
    completed = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Completed run",
        status=WorkspaceRunStatus.COMPLETED,
        created_at=now - timedelta(minutes=1),
    )
    await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Failed run",
        status=WorkspaceRunStatus.FAILED,
        created_at=now - timedelta(minutes=2),
    )

    response = await WorkspaceRunService.list_runs(db, user, flow.id, status="RUNNING, COMPLETED")

    assert [item.id for item in response.items] == [running.id, completed.id]


@pytest.mark.asyncio
async def test_list_runs_pagination_fetches_limit_plus_one_and_returns_next_cursor(
    db: AsyncSession, user: User, flow: Flow, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(timezone.utc)
    newest = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Newest", created_at=now)
    middle = await _create_run(
        db, flow_id=flow.id, created_by=user.id, title="Middle", created_at=now - timedelta(minutes=1)
    )
    oldest = await _create_run(
        db, flow_id=flow.id, created_by=user.id, title="Oldest", created_at=now - timedelta(minutes=2)
    )
    original_exec = db.exec
    captured_statements = []

    async def exec_spy(statement, *args, **kwargs):
        captured_statements.append(statement)
        return await original_exec(statement, *args, **kwargs)

    monkeypatch.setattr(db, "exec", exec_spy)

    first_page = await WorkspaceRunService.list_runs(db, user, flow.id, limit=2)

    assert [item.id for item in first_page.items] == [newest.id, middle.id]
    assert first_page.next_cursor is not None
    list_sql = str(captured_statements[-1].compile(compile_kwargs={"literal_binds": True}))
    assert "LIMIT 3" in list_sql

    second_page = await WorkspaceRunService.list_runs(db, user, flow.id, limit=2, cursor=first_page.next_cursor)
    assert [item.id for item in second_page.items] == [oldest.id]
    assert second_page.next_cursor is None


@pytest.mark.asyncio
async def test_list_sessions_returns_current_user_sessions_with_run_ids(
    db: AsyncSession, user: User, foreign_user: User, flow: Flow
) -> None:
    visible = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Visible session",
        status=WorkspaceRunStatus.RUNNING,
        session_id="workspace-session-visible",
    )
    await _create_run(
        db,
        flow_id=flow.id,
        created_by=foreign_user.id,
        title="Hidden session",
        session_id="workspace-session-hidden",
    )

    response = await WorkspaceRunService.list_sessions(db, user, flow.id, status="RUNNING")

    assert [(item.id, item.run_id, item.title) for item in response.items] == [
        ("default-session", None, "Default Session"),
        ("workspace-session-visible", visible.id, "Visible session"),
    ]
    assert response.next_cursor is None


@pytest.mark.asyncio
async def test_list_sessions_includes_default_and_message_only_sessions(
    db: AsyncSession, user: User, foreign_user: User, flow: Flow
) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Run backed",
        status=WorkspaceRunStatus.RUNNING,
        session_id="run-backed",
        created_at=datetime(2024, 1, 2, tzinfo=timezone.utc),
    )
    await _create_message(
        db,
        flow_id=flow.id,
        session_id="message-only",
        text="Only message",
        timestamp=datetime(2024, 1, 3, tzinfo=timezone.utc),
        session_metadata={"user_id": str(user.id)},
    )
    await _create_message(
        db,
        flow_id=flow.id,
        session_id="foreign-message",
        text="Hidden message",
        timestamp=datetime(2024, 1, 4, tzinfo=timezone.utc),
        session_metadata={"user_id": str(foreign_user.id)},
    )

    response = await WorkspaceRunService.list_sessions(db, user, flow.id)

    assert [(item.id, item.title, item.has_messages, item.run_id, item.status) for item in response.items] == [
        ("default-session", "Default Session", False, None, None),
        ("message-only", "message-only", True, None, None),
        ("run-backed", "Run backed", False, run.id, WorkspaceRunStatus.RUNNING),
    ]
    assert response.items[0].is_default is True
    assert response.next_cursor is None


@pytest.mark.asyncio
async def test_list_shared_sessions_uses_public_source_virtual_namespace(
    db: AsyncSession, user: User, foreign_user: User, public_flow: Flow
) -> None:
    virtual_flow_id = uuid5(NAMESPACE_DNS, f"{user.id}_{public_flow.id}")
    foreign_virtual_flow_id = uuid5(NAMESPACE_DNS, f"{foreign_user.id}_{public_flow.id}")
    visible = await _create_run(
        db,
        flow_id=virtual_flow_id,
        created_by=user.id,
        title="Visible shared session",
        session_id="visible-shared-session",
        metadata_json={"source_flow_id": str(public_flow.id)},
    )
    await _create_run(
        db,
        flow_id=virtual_flow_id,
        created_by=foreign_user.id,
        title="Wrong user hidden",
        session_id="wrong-user-session",
        metadata_json={"source_flow_id": str(public_flow.id)},
    )
    await _create_run(
        db,
        flow_id=foreign_virtual_flow_id,
        created_by=user.id,
        title="Wrong namespace hidden",
        session_id="wrong-namespace-session",
        metadata_json={"source_flow_id": str(public_flow.id)},
    )
    await _create_message(
        db,
        flow_id=virtual_flow_id,
        session_id="message-only-shared",
        text="Current user shared message",
        session_metadata={"user_id": str(user.id)},
    )
    await _create_message(
        db,
        flow_id=virtual_flow_id,
        session_id="foreign-message-shared",
        text="Foreign user shared message",
        session_metadata={"user_id": str(foreign_user.id)},
    )

    response = await WorkspaceRunService.list_shared_sessions(db, user, public_flow.id)

    assert [(item.id, item.run_id, item.title, item.is_default) for item in response.items] == [
        (str(virtual_flow_id), None, "Default Session", True),
        ("message-only-shared", None, "message-only-shared", False),
        ("visible-shared-session", visible.id, "Visible shared session", False),
    ]


@pytest.mark.asyncio
async def test_create_shared_run_uses_virtual_flow_id_as_default_session_id(
    db: AsyncSession, user: User, public_flow: Flow
) -> None:
    virtual_flow_id = uuid5(NAMESPACE_DNS, f"{user.id}_{public_flow.id}")

    response = await WorkspaceRunService.create_shared_run(
        db,
        user,
        public_flow.id,
        WorkspaceRunCreate(title="Shared default run", initial_message="Hello", session_id="default-session"),
    )

    run = await db.get(WorkspaceRun, response.id)
    message = (
        await db.exec(
            select(MessageTable)
            .where(MessageTable.flow_id == virtual_flow_id)
            .where(MessageTable.session_id == str(virtual_flow_id))
        )
    ).first()
    sessions = await WorkspaceRunService.list_shared_sessions(db, user, public_flow.id)

    assert response.session_id == str(virtual_flow_id)
    assert run is not None
    assert run.session_id == str(virtual_flow_id)
    assert message is not None
    assert message.session_id == str(virtual_flow_id)
    assert [(item.id, item.title, item.run_id, item.is_default) for item in sessions.items] == [
        (str(virtual_flow_id), "Default Session", response.id, True)
    ]


@pytest.mark.asyncio
async def test_rename_shared_default_session_updates_display_title_only(
    db: AsyncSession, user: User, public_flow: Flow
) -> None:
    virtual_flow_id = uuid5(NAMESPACE_DNS, f"{user.id}_{public_flow.id}")
    created = await WorkspaceRunService.create_shared_run(
        db,
        user,
        public_flow.id,
        WorkspaceRunCreate(title="Shared default run", initial_message="Hello", session_id="default-session"),
    )

    renamed = await WorkspaceRunService.rename_shared_session(
        db, user, public_flow.id, str(virtual_flow_id), WorkspaceSessionRenameRequest(title="Renamed display")
    )
    messages = (
        await db.exec(
            select(MessageTable)
            .where(MessageTable.flow_id == virtual_flow_id)
            .where(MessageTable.session_id == str(virtual_flow_id))
        )
    ).all()
    run = await db.get(WorkspaceRun, created.id)

    assert renamed.id == str(virtual_flow_id)
    assert renamed.title == "Renamed display"
    assert run is not None
    assert run.session_id == str(virtual_flow_id)
    assert messages
    assert {message.session_id for message in messages} == {str(virtual_flow_id)}


@pytest.mark.asyncio
async def test_create_shared_run_derives_virtual_flow_id_and_source_metadata(
    db: AsyncSession, user: User, public_flow: Flow
) -> None:
    response = await WorkspaceRunService.create_shared_run(
        db,
        user,
        public_flow.id,
        WorkspaceRunCreate(title="Shared run", initial_message="Hello shared flow", session_id="shared-session"),
    )
    virtual_flow_id = uuid5(NAMESPACE_DNS, f"{user.id}_{public_flow.id}")

    run = await db.get(WorkspaceRun, response.id)
    message = (
        await db.exec(
            select(MessageTable)
            .where(MessageTable.flow_id == virtual_flow_id)
            .where(MessageTable.session_id == response.session_id)
        )
    ).first()

    assert response.flow_id == virtual_flow_id
    assert response.created_by == user.id
    assert run is not None
    assert run.flow_id == virtual_flow_id
    assert run.created_by == user.id
    assert run.metadata_json == {"source_flow_id": str(public_flow.id)}
    assert message is not None
    assert message.session_metadata == {"workspace_run_id": str(response.id), "user_id": str(user.id)}


@pytest.mark.asyncio
async def test_create_shared_run_without_initial_message_does_not_persist_user_message(
    db: AsyncSession, user: User, public_flow: Flow
) -> None:
    response = await WorkspaceRunService.create_shared_run(
        db,
        user,
        public_flow.id,
        WorkspaceRunCreate(title="Shared empty run", session_id="shared-empty-session"),
    )

    messages = (
        await db.exec(
            select(MessageTable)
            .where(MessageTable.flow_id == response.flow_id)
            .where(MessageTable.session_id == response.session_id)
            .where(MessageTable.sender == "User")
        )
    ).all()

    assert messages == []


@pytest.mark.asyncio
async def test_stream_workspace_run_message_deletes_runtime_prompt_echo_and_keeps_authoritative_metadata(
    db: AsyncSession, user: User, flow: Flow, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = await _create_run(
        db, flow_id=flow.id, created_by=user.id, title="Stream prompt run", session_id="prompt-session"
    )

    class FakeQueueEventManager:
        def on_end(self, _data):
            return None

    class FakeQueueService:
        def get_queue_data(self, _job_id):
            return None, FakeQueueEventManager(), None, None

    async def fake_start_workspace_flow_build(**_kwargs):
        return "prompt-job"

    async def fake_workspace_envelopes_from_build_queue(**kwargs):
        duplicate = await _create_message(
            db,
            flow_id=flow.id,
            session_id=run.session_id,
            text="First prompt",
            sender="User",
            sender_name="User",
        )
        await WorkspaceRunService._delete_duplicate_prompt_build_message(
            kwargs["session"],
            kwargs["run"],
            {"id": str(duplicate.id), "text": "First prompt", "sender": "User"},
            "First prompt",
        )
        if False:
            yield {}

    monkeypatch.setattr(workspace_service, "get_queue_service", lambda: FakeQueueService())
    monkeypatch.setattr(workspace_service, "_start_workspace_flow_build", fake_start_workspace_flow_build)
    monkeypatch.setattr(
        WorkspaceRunService, "_workspace_envelopes_from_build_queue", fake_workspace_envelopes_from_build_queue
    )

    await _collect_async(
        WorkspaceRunService.stream_run_message(
            session=db,
            current_user=user,
            run=run,
            payload=WorkspaceRunMessageCreate(text="First prompt", agent_name="agent-a"),
        )
    )

    messages = (
        await db.exec(
            select(MessageTable)
            .where(MessageTable.flow_id == flow.id)
            .where(MessageTable.session_id == run.session_id)
            .where(MessageTable.sender == "User")
        )
    ).all()

    assert [message.text for message in messages] == ["First prompt"]
    assert messages[0].session_metadata["workspace_run_id"] == str(run.id)
    assert messages[0].session_metadata["user_id"] == str(user.id)
    assert messages[0].session_metadata["agent_name"] == "agent-a"


@pytest.mark.asyncio
async def test_stream_workspace_run_message_followup_prompts_keep_one_user_message_each(
    db: AsyncSession, user: User, flow: Flow, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = await _create_run(
        db, flow_id=flow.id, created_by=user.id, title="Follow up run", session_id="followup-session"
    )

    class FakeQueueEventManager:
        def on_end(self, _data):
            return None

    class FakeQueueService:
        def get_queue_data(self, _job_id):
            return None, FakeQueueEventManager(), None, None

    async def fake_start_workspace_flow_build(**_kwargs):
        return "followup-job"

    async def fake_workspace_envelopes_from_build_queue(**kwargs):
        prompt_text = kwargs["prompt_text"]
        duplicate = await _create_message(
            db,
            flow_id=flow.id,
            session_id=run.session_id,
            text=prompt_text,
            sender="User",
            sender_name="User",
        )
        await WorkspaceRunService._delete_duplicate_prompt_build_message(
            kwargs["session"],
            kwargs["run"],
            {"id": str(duplicate.id), "text": prompt_text, "sender": "User"},
            prompt_text,
        )
        if False:
            yield {}

    monkeypatch.setattr(workspace_service, "get_queue_service", lambda: FakeQueueService())
    monkeypatch.setattr(workspace_service, "_start_workspace_flow_build", fake_start_workspace_flow_build)
    monkeypatch.setattr(
        WorkspaceRunService, "_workspace_envelopes_from_build_queue", fake_workspace_envelopes_from_build_queue
    )

    for prompt in ("First prompt", "Follow-up prompt"):
        await _collect_async(
            WorkspaceRunService.stream_run_message(
                session=db, current_user=user, run=run, payload=WorkspaceRunMessageCreate(text=prompt)
            )
        )

    messages = (
        await db.exec(
            select(MessageTable)
            .where(MessageTable.flow_id == flow.id)
            .where(MessageTable.session_id == run.session_id)
            .where(MessageTable.sender == "User")
            .order_by(MessageTable.timestamp)
        )
    ).all()

    assert [message.text for message in messages] == ["First prompt", "Follow-up prompt"]
    assert all(message.session_metadata["workspace_run_id"] == str(run.id) for message in messages)


@pytest.mark.asyncio
async def test_list_run_messages_hides_legacy_duplicate_prompt_row(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Dedup run", session_id="dedup-session")
    base_time = datetime.now(timezone.utc)
    legacy = await _create_message(
        db,
        flow_id=flow.id,
        session_id=run.session_id,
        text="Same prompt",
        sender="User",
        sender_name="User",
        timestamp=base_time,
        session_metadata={"user_id": str(user.id)},
    )
    retained = await _create_message(
        db,
        flow_id=flow.id,
        session_id=run.session_id,
        text="Same prompt",
        sender="User",
        sender_name="User",
        timestamp=base_time + timedelta(seconds=1),
        session_metadata={"workspace_run_id": str(run.id), "user_id": str(user.id), "agent_name": "agent-a"},
    )

    response = await WorkspaceRunService.list_run_messages(db, user, run.id)

    assert [message.id for message in response.items] == [retained.id]
    assert legacy.id not in [message.id for message in response.items]
    assert response.items[0].session_metadata["workspace_run_id"] == str(run.id)
    assert response.items[0].session_metadata["user_id"] == str(user.id)
    assert response.items[0].session_metadata["agent_name"] == "agent-a"


@pytest.mark.asyncio
async def test_create_shared_run_derives_tenant_and_user_scope_from_current_user(
    db: AsyncSession, user: User, public_flow: Flow
) -> None:
    object.__setattr__(user, "tenant_id", "trusted-tenant")

    response = await WorkspaceRunService.create_shared_run(
        db,
        user,
        public_flow.id,
        WorkspaceRunCreate(title="Shared tenant run", tenant_id="forged-tenant", scope="tenant"),
    )

    run = await db.get(WorkspaceRun, response.id)
    assert run is not None
    assert response.tenant_id == "trusted-tenant"
    assert run.tenant_id == "trusted-tenant"
    assert response.scope == "user"
    assert run.scope == "user"


@pytest.mark.asyncio
@pytest.mark.parametrize("trusted_attr", ["workspace_id", "organization_id"])
async def test_create_shared_run_uses_only_trusted_current_user_tenant_fallbacks(
    db: AsyncSession, user: User, public_flow: Flow, trusted_attr: str
) -> None:
    object.__setattr__(user, trusted_attr, f"trusted-{trusted_attr}")

    response = await WorkspaceRunService.create_shared_run(
        db,
        user,
        public_flow.id,
        WorkspaceRunCreate(title="Shared fallback tenant", tenant_id="client-supplied-tenant"),
    )

    run = await db.get(WorkspaceRun, response.id)
    assert run is not None
    assert run.tenant_id == f"trusted-{trusted_attr}"
    assert response.tenant_id == f"trusted-{trusted_attr}"


@pytest.mark.asyncio
async def test_create_shared_run_records_source_and_virtual_flow_ids_as_sanitized_event_metadata(
    db: AsyncSession, user: User, public_flow: Flow
) -> None:
    response = await WorkspaceRunService.create_shared_run(
        db,
        user,
        public_flow.id,
        WorkspaceRunCreate(title="Shared event run"),
    )
    virtual_flow_id = uuid5(NAMESPACE_DNS, f"{user.id}_{public_flow.id}")

    events = (
        await db.exec(
            select(WorkspaceRunEvent)
            .where(WorkspaceRunEvent.run_id == response.id)
            .order_by(WorkspaceRunEvent.sequence)
        )
    ).all()

    assert [workspace_event.event_type for workspace_event in events] == ["session.promoted", "run.created"]
    for workspace_event in events:
        assert workspace_event.payload_json["source_flow_id"] == str(public_flow.id)
        assert workspace_event.payload_json["virtual_flow_id"] == str(virtual_flow_id)
        assert workspace_event.payload_json["flow_id"] == str(virtual_flow_id)
        assert "tenant_id" not in workspace_event.payload_json
        assert "scope" not in workspace_event.payload_json


@pytest.mark.asyncio
async def test_shared_session_mutations_validate_public_source_and_virtual_namespace(
    db: AsyncSession, user: User, public_flow: Flow, flow: Flow
) -> None:
    virtual_flow_id = uuid5(NAMESPACE_DNS, f"{user.id}_{public_flow.id}")
    run = await _create_run(
        db,
        flow_id=virtual_flow_id,
        created_by=user.id,
        title="Original title",
        session_id="shared-session",
        metadata_json={"source_flow_id": str(public_flow.id)},
    )
    await _create_message(
        db,
        flow_id=virtual_flow_id,
        session_id="shared-session",
        text="Shared message",
        session_metadata={"user_id": str(user.id)},
    )

    renamed = await WorkspaceRunService.rename_shared_session(
        db, user, public_flow.id, "shared-session", WorkspaceSessionRenameRequest(title="Renamed shared")
    )
    await WorkspaceRunService.delete_shared_session(db, user, public_flow.id, "shared-session")

    refreshed_run = await db.get(WorkspaceRun, run.id)
    remaining_message = (
        await db.exec(
            select(MessageTable)
            .where(MessageTable.flow_id == virtual_flow_id)
            .where(MessageTable.session_id == "shared-session")
        )
    ).first()
    await _assert_not_found(
        WorkspaceRunService.create_shared_run(db, user, flow.id, WorkspaceRunCreate(title="Private source"))
    )

    assert renamed.title == "Renamed shared"
    assert refreshed_run is not None
    assert refreshed_run.metadata_json is not None
    assert refreshed_run.metadata_json["archived"] is True
    assert remaining_message is None


@pytest.mark.asyncio
async def test_verify_shared_run_access_requires_user_virtual_namespace(
    db: AsyncSession, user: User, foreign_user: User, public_flow: Flow
) -> None:
    virtual_flow_id = uuid5(NAMESPACE_DNS, f"{user.id}_{public_flow.id}")
    run = await _create_run(
        db,
        flow_id=virtual_flow_id,
        created_by=user.id,
        title="Shared run",
        metadata_json={"source_flow_id": str(public_flow.id)},
    )
    wrong_namespace_run = await _create_run(
        db,
        flow_id=public_flow.id,
        created_by=user.id,
        title="Wrong namespace",
        metadata_json={"source_flow_id": str(public_flow.id)},
    )

    verified = await WorkspaceRunService._verify_shared_run_access(db, user, run.id)

    assert verified.id == run.id
    await _assert_not_found(WorkspaceRunService._verify_shared_run_access(db, foreign_user, run.id))
    await _assert_not_found(WorkspaceRunService._verify_shared_run_access(db, user, wrong_namespace_run.id))


@pytest.mark.asyncio
async def test_verify_accessible_run_access_falls_back_to_current_user_shared_run(
    db: AsyncSession, user: User, public_flow: Flow
) -> None:
    shared_run = await WorkspaceRunService.create_shared_run(
        db,
        user,
        public_flow.id,
        WorkspaceRunCreate(title="Accessible shared runtime run", initial_message="Shared hello"),
    )

    verified = await WorkspaceRunService.verify_accessible_run_access(
        db, user, shared_run.id, require_run_ownership=True
    )
    detail = await WorkspaceRunService.get_run_detail(db, user, shared_run.id)
    messages = await WorkspaceRunService.list_run_messages(db, user, shared_run.id)

    assert verified.id == shared_run.id
    assert verified.flow_id == compute_virtual_flow_id(user.id, public_flow.id)
    assert detail.id == shared_run.id
    assert detail.title == "Accessible shared runtime run"
    assert [message.text for message in messages.items] == ["Shared hello"]


@pytest.mark.asyncio
async def test_verify_accessible_run_access_preserves_owned_private_run(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Owned private run")

    verified = await WorkspaceRunService.verify_accessible_run_access(db, user, run.id, require_run_ownership=True)

    assert verified.id == run.id
    assert verified.flow_id == flow.id


@pytest.mark.asyncio
async def test_verify_accessible_run_access_requires_public_source_metadata(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    forged_virtual_flow_id = compute_virtual_flow_id(user.id, flow.id)
    forged_run = await _create_run(
        db,
        flow_id=forged_virtual_flow_id,
        created_by=user.id,
        title="Forged private-source shared run",
        metadata_json={"sourceFlowId": str(flow.id)},
    )

    await _assert_not_found(
        WorkspaceRunService.verify_accessible_run_access(db, user, forged_run.id, require_run_ownership=True)
    )


@pytest.mark.asyncio
async def test_list_sessions_excludes_legacy_messages_without_user_id(db: AsyncSession, user: User, flow: Flow) -> None:
    await _create_message(
        db,
        flow_id=flow.id,
        session_id="legacy-message",
        text="Legacy message without user metadata",
        timestamp=datetime(2024, 1, 3, tzinfo=timezone.utc),
        session_metadata=None,
    )

    response = await WorkspaceRunService.list_sessions(db, user, flow.id)

    assert [(item.id, item.title) for item in response.items] == [("default-session", "Default Session")]
    assert response.next_cursor is None


@pytest.mark.asyncio
async def test_list_sessions_returns_404_for_foreign_flow(db: AsyncSession, user: User, foreign_flow: Flow) -> None:
    await _assert_not_found(WorkspaceRunService.list_sessions(db, user, foreign_flow.id))


@pytest.mark.asyncio
async def test_list_sessions_keeps_latest_run_per_session_and_merges_messages(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Older run",
        status=WorkspaceRunStatus.PENDING,
        session_id="shared-session",
        created_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
    )
    latest = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Latest run",
        status=WorkspaceRunStatus.COMPLETED,
        session_id="shared-session",
        created_at=datetime(2024, 1, 2, tzinfo=timezone.utc),
    )
    await _create_message(
        db,
        flow_id=flow.id,
        session_id="shared-session",
        text="Run has a message",
        session_metadata={"user_id": str(user.id)},
    )

    response = await WorkspaceRunService.list_sessions(db, user, flow.id, q="shared")

    assert [(item.id, item.title, item.has_messages, item.run_id, item.status) for item in response.items] == [
        ("shared-session", "Latest run", True, latest.id, WorkspaceRunStatus.COMPLETED)
    ]


@pytest.mark.asyncio
async def test_list_sessions_prefers_active_run_overlay_for_session(db: AsyncSession, user: User, flow: Flow) -> None:
    await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Newer completed",
        status=WorkspaceRunStatus.COMPLETED,
        session_id="overlay-session",
        created_at=datetime(2024, 1, 3, tzinfo=timezone.utc),
    )
    active = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Older active",
        status=WorkspaceRunStatus.BLOCKED,
        session_id="overlay-session",
        created_at=datetime(2024, 1, 2, tzinfo=timezone.utc),
    )

    response = await WorkspaceRunService.list_sessions(db, user, flow.id, q="overlay")

    assert [(item.id, item.title, item.run_id, item.status) for item in response.items] == [
        ("overlay-session", "Older active", active.id, WorkspaceRunStatus.BLOCKED)
    ]


@pytest.mark.asyncio
async def test_list_sessions_uses_latest_updated_at_when_no_active_run(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    older = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Older created but updated",
        status=WorkspaceRunStatus.COMPLETED,
        session_id="updated-overlay-session",
        created_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
    )
    await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Newer created",
        status=WorkspaceRunStatus.FAILED,
        session_id="updated-overlay-session",
        created_at=datetime(2024, 1, 2, tzinfo=timezone.utc),
    )
    older.updated_at = datetime(2024, 1, 4, tzinfo=timezone.utc)
    db.add(older)
    await db.commit()

    response = await WorkspaceRunService.list_sessions(db, user, flow.id, q="updated-overlay")

    assert [(item.id, item.title, item.run_id, item.status) for item in response.items] == [
        ("updated-overlay-session", "Older created but updated", older.id, WorkspaceRunStatus.COMPLETED)
    ]


@pytest.mark.asyncio
async def test_list_sessions_falls_back_to_latest_created_at_when_updated_at_missing(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Older created",
        status=WorkspaceRunStatus.COMPLETED,
        session_id="created-overlay-session",
        created_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
    )
    newer = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Newer created",
        status=WorkspaceRunStatus.FAILED,
        session_id="created-overlay-session",
        created_at=datetime(2024, 1, 3, tzinfo=timezone.utc),
    )
    await db.exec(
        update(WorkspaceRun).where(WorkspaceRun.session_id == "created-overlay-session").values(updated_at=None)
    )
    await db.commit()

    response = await WorkspaceRunService.list_sessions(db, user, flow.id, q="created-overlay")

    assert [(item.id, item.title, item.run_id, item.status) for item in response.items] == [
        ("created-overlay-session", "Newer created", newer.id, WorkspaceRunStatus.FAILED)
    ]


@pytest.mark.asyncio
async def test_list_sessions_status_filter_keeps_default_and_excludes_message_only_sessions(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Running run",
        status=WorkspaceRunStatus.RUNNING,
        session_id="running-session",
    )
    await _create_message(
        db,
        flow_id=flow.id,
        session_id="message-only",
        text="Only message",
        session_metadata={"user_id": str(user.id)},
    )

    response = await WorkspaceRunService.list_sessions(db, user, flow.id, status="active")

    assert [(item.id, item.run_id, item.status) for item in response.items] == [
        ("default-session", None, None),
        ("running-session", run.id, WorkspaceRunStatus.RUNNING),
    ]


@pytest.mark.asyncio
async def test_list_sessions_cursor_paginates_ordered_sessions(db: AsyncSession, user: User, flow: Flow) -> None:
    newest = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Newest",
        session_id="session-c",
        created_at=datetime(2024, 1, 3, tzinfo=timezone.utc),
    )
    middle = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Middle",
        session_id="session-b",
        created_at=datetime(2024, 1, 2, tzinfo=timezone.utc),
    )
    oldest = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Oldest",
        session_id="session-a",
        created_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
    )

    first_page = await WorkspaceRunService.list_sessions(db, user, flow.id, limit=3)

    assert [(item.id, item.run_id) for item in first_page.items] == [
        ("default-session", None),
        ("session-c", newest.id),
        ("session-b", middle.id),
    ]
    assert first_page.next_cursor is not None

    second_page = await WorkspaceRunService.list_sessions(db, user, flow.id, limit=3, cursor=first_page.next_cursor)

    assert [(item.id, item.run_id) for item in second_page.items] == [("session-a", oldest.id)]
    assert second_page.next_cursor is None


@pytest.mark.asyncio
async def test_list_sessions_cursor_can_continue_after_default_only_page(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Only run",
        session_id="session-after-default",
    )

    first_page = await WorkspaceRunService.list_sessions(db, user, flow.id, limit=1)

    assert [(item.id, item.run_id) for item in first_page.items] == [("default-session", None)]
    assert first_page.next_cursor is not None

    second_page = await WorkspaceRunService.list_sessions(db, user, flow.id, limit=1, cursor=first_page.next_cursor)

    assert [(item.id, item.run_id) for item in second_page.items] == [("session-after-default", run.id)]
    assert second_page.next_cursor is None


@pytest.mark.asyncio
async def test_rename_run_backed_session_updates_primary_run_title_and_preserves_session_id(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    session_id = "rename-run-backed"
    older = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Older title",
        session_id=session_id,
        created_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
    )
    primary = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Primary title",
        session_id=session_id,
        created_at=datetime(2024, 1, 2, tzinfo=timezone.utc),
    )

    response = await WorkspaceRunService.rename_session(
        db, user, flow.id, session_id, WorkspaceSessionRenameRequest(title="Renamed session")
    )
    await db.refresh(older)
    await db.refresh(primary)

    assert response.id == session_id
    assert response.title == "Renamed session"
    assert response.run_id == primary.id
    assert primary.title == "Renamed session"
    assert primary.session_id == session_id
    assert primary.metadata_json["display_title"] == "Renamed session"
    assert older.title == "Older title"
    assert older.session_id == session_id


@pytest.mark.asyncio
async def test_workspace_message_read_includes_properties(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Props", session_id="props-session")
    message = await _create_message(
        db,
        flow_id=flow.id,
        session_id="props-session",
        text="With properties",
        properties={"state": "complete", "source": "chat"},
        session_metadata={"user_id": str(user.id), "workspace_run_id": str(run.id)},
    )

    response = await WorkspaceRunService.list_run_messages(db, user, run.id)

    assert response.items[0].id == message.id
    assert response.items[0].properties == {"state": "complete", "source": "chat"}


@pytest.mark.asyncio
async def test_rename_default_session_returns_400(db: AsyncSession, user: User, flow: Flow) -> None:
    with pytest.raises(HTTPException) as exc_info:
        await WorkspaceRunService.rename_session(
            db, user, flow.id, "default-session", WorkspaceSessionRenameRequest(title="Not allowed")
        )

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "Default session cannot be renamed"


@pytest.mark.asyncio
async def test_rename_foreign_and_unknown_sessions_return_same_non_leaking_error(
    db: AsyncSession, user: User, foreign_user: User, flow: Flow
) -> None:
    foreign_run = await _create_run(
        db, flow_id=flow.id, created_by=foreign_user.id, title="Foreign title", session_id="foreign-session"
    )

    errors = []
    for session_id in ("foreign-session", "unknown-session"):
        with pytest.raises(HTTPException) as exc_info:
            await WorkspaceRunService.rename_session(
                db, user, flow.id, session_id, WorkspaceSessionRenameRequest(title="Leaked?")
            )
        errors.append((exc_info.value.status_code, exc_info.value.detail))

    await db.refresh(foreign_run)
    assert errors == [(404, "Run not found"), (404, "Run not found")]
    assert foreign_run.title == "Foreign title"
    assert foreign_run.session_id == "foreign-session"


@pytest.mark.asyncio
async def test_delete_message_only_non_default_session_removes_owned_messages_and_session(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    owned = await _create_message(
        db,
        flow_id=flow.id,
        session_id="message-only-delete",
        text="Owned message",
        session_metadata={"user_id": str(user.id)},
    )

    await WorkspaceRunService.delete_session(db, user, flow.id, "message-only-delete")

    assert await db.get(MessageTable, owned.id) is None
    response = await WorkspaceRunService.list_sessions(db, user, flow.id)
    assert [item.id for item in response.items] == ["default-session"]


@pytest.mark.asyncio
async def test_delete_run_backed_non_default_session_archives_run_and_removes_session(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Archive me",
        session_id="run-backed-delete",
        metadata_json={"display_title": "Archive me"},
    )

    await WorkspaceRunService.delete_session(db, user, flow.id, "run-backed-delete")
    await db.refresh(run)

    assert run.session_id == "run-backed-delete"
    assert run.metadata_json["archived"] is True
    assert run.metadata_json["archived_by"] == str(user.id)
    assert isinstance(run.metadata_json["archived_at"], str)
    response = await WorkspaceRunService.list_sessions(db, user, flow.id)
    assert [item.id for item in response.items] == ["default-session"]


@pytest.mark.asyncio
async def test_delete_default_session_clears_owned_visible_state_but_keeps_default_session(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Default run",
        session_id="default-session",
        metadata_json={"display_title": "Default run"},
    )
    message = await _create_message(
        db,
        flow_id=flow.id,
        session_id="default-session",
        text="Default message",
        session_metadata={"user_id": str(user.id)},
    )

    await WorkspaceRunService.delete_session(db, user, flow.id, "default-session")
    await db.refresh(run)

    assert await db.get(MessageTable, message.id) is None
    assert run.session_id == "default-session"
    assert run.metadata_json["archived"] is True
    assert run.metadata_json["archived_by"] == str(user.id)
    assert "display_title" not in run.metadata_json
    response = await WorkspaceRunService.list_sessions(db, user, flow.id)
    assert [(item.id, item.is_default) for item in response.items] == [("default-session", True)]


@pytest.mark.asyncio
async def test_delete_unknown_and_foreign_sessions_are_idempotent_and_non_leaking(
    db: AsyncSession, user: User, foreign_user: User, flow: Flow
) -> None:
    foreign_run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=foreign_user.id,
        title="Foreign run",
        session_id="foreign-delete-session",
        metadata_json={"display_title": "Foreign run"},
    )
    foreign_message = await _create_message(
        db,
        flow_id=flow.id,
        session_id="foreign-delete-session",
        text="Foreign message",
        session_metadata={"user_id": str(foreign_user.id)},
    )

    for session_id in ("unknown-delete-session", "foreign-delete-session"):
        await WorkspaceRunService.delete_session(db, user, flow.id, session_id)

    await db.refresh(foreign_run)
    await db.refresh(foreign_message)
    assert foreign_run.title == "Foreign run"
    assert foreign_run.session_id == "foreign-delete-session"
    assert foreign_run.metadata_json == {"display_title": "Foreign run"}
    assert foreign_message.text == "Foreign message"
    assert foreign_message.session_id == "foreign-delete-session"
    assert foreign_message.session_metadata == {"user_id": str(foreign_user.id)}


@pytest.mark.asyncio
async def test_user_cannot_rename_another_users_run_backed_session(
    db: AsyncSession, user: User, foreign_user: User, flow: Flow
) -> None:
    foreign_run = await _create_run(
        db, flow_id=flow.id, created_by=foreign_user.id, title="Do not rename", session_id="foreign-run-backed"
    )

    with pytest.raises(HTTPException) as exc_info:
        await WorkspaceRunService.rename_session(
            db, user, flow.id, "foreign-run-backed", WorkspaceSessionRenameRequest(title="Renamed")
        )

    await db.refresh(foreign_run)
    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Run not found"
    assert foreign_run.title == "Do not rename"
    assert foreign_run.session_id == "foreign-run-backed"


@pytest.mark.asyncio
async def test_user_cannot_delete_another_users_message_only_session(
    db: AsyncSession, user: User, foreign_user: User, flow: Flow
) -> None:
    foreign_message = await _create_message(
        db,
        flow_id=flow.id,
        session_id="foreign-message-only",
        text="Do not delete",
        session_metadata={"user_id": str(foreign_user.id)},
    )

    await WorkspaceRunService.delete_session(db, user, flow.id, "foreign-message-only")
    await db.refresh(foreign_message)

    assert foreign_message.text == "Do not delete"
    assert foreign_message.session_id == "foreign-message-only"
    assert foreign_message.session_metadata == {"user_id": str(foreign_user.id)}


@pytest.mark.asyncio
async def test_user_cannot_infer_whether_foreign_session_exists(
    db: AsyncSession, user: User, foreign_user: User, flow: Flow
) -> None:
    await _create_message(
        db,
        flow_id=flow.id,
        session_id="foreign-existing-session",
        text="Hidden",
        session_metadata={"user_id": str(foreign_user.id)},
    )

    rename_errors = []
    for session_id in ("foreign-existing-session", "never-created-session"):
        with pytest.raises(HTTPException) as exc_info:
            await WorkspaceRunService.rename_session(
                db, user, flow.id, session_id, WorkspaceSessionRenameRequest(title="Probe")
            )
        rename_errors.append((exc_info.value.status_code, exc_info.value.detail))

    for session_id in ("foreign-existing-session", "never-created-session"):
        await WorkspaceRunService.delete_session(db, user, flow.id, session_id)

    assert rename_errors == [(404, "Run not found"), (404, "Run not found")]


@pytest.mark.asyncio
async def test_create_run_succeeds_for_owned_flow(db: AsyncSession, user: User, flow: Flow) -> None:
    response = await WorkspaceRunService.create_run(
        db,
        user,
        flow.id,
        WorkspaceRunCreate(title="Owned flow run", initial_message=None, environment="dev", scope="global"),
    )

    assert response.flow_id == flow.id
    assert response.title == "Owned flow run"
    assert response.status is WorkspaceRunStatus.PENDING
    assert response.created_by == user.id
    assert response.scope == "user"
    assert response.session_id == f"workspace-run-{response.id}"


@pytest.mark.asyncio
async def test_create_run_persists_initial_message_with_generated_session(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    response = await WorkspaceRunService.create_run(
        db,
        user,
        flow.id,
        WorkspaceRunCreate(
            title="Initial message run",
            initial_message="Start the analysis",
            files=["file-1"],
            evidence_scope_id=uuid4(),
            agent_name="finance_sql_agent",
        ),
    )

    message = (
        await db.exec(
            select(MessageTable)
            .where(MessageTable.flow_id == flow.id)
            .where(MessageTable.session_id == response.session_id)
        )
    ).first()

    assert message is not None
    assert message.text == "Start the analysis"
    assert message.sender == "User"
    assert message.files == ["file-1"]
    assert message.session_metadata is not None
    assert message.session_metadata["workspace_run_id"] == str(response.id)
    assert message.session_metadata["user_id"] == str(user.id)
    assert message.session_metadata["evidence_scope_id"]
    assert message.session_metadata["agent_name"] == "finance_sql_agent"


@pytest.mark.asyncio
async def test_create_run_records_session_and_run_created_events(db: AsyncSession, user: User, flow: Flow) -> None:
    response = await WorkspaceRunService.create_run(
        db,
        user,
        flow.id,
        WorkspaceRunCreate(title="Evented run"),
    )

    events = (
        await db.exec(
            select(WorkspaceRunEvent)
            .where(WorkspaceRunEvent.run_id == response.id)
            .order_by(WorkspaceRunEvent.sequence)
        )
    ).all()

    assert [(event.sequence, event.event_type, event.actor) for event in events] == [
        (1, "session.promoted", "system"),
        (2, "run.created", "system"),
    ]
    assert events[0].payload_json == {
        "flow_id": str(flow.id),
        "run_id": str(response.id),
        "session_id": response.session_id,
        "session_id_client_provided": False,
    }
    assert events[1].payload_json == {
        "flow_id": str(flow.id),
        "run_id": str(response.id),
        "session_id": response.session_id,
        "status": WorkspaceRunStatus.PENDING.value,
        "title": "Evented run",
    }


@pytest.mark.asyncio
async def test_create_run_records_initial_message_event_with_sanitized_payload(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    response = await WorkspaceRunService.create_run(
        db,
        user,
        flow.id,
        WorkspaceRunCreate(
            title="Initial message event run",
            initial_message="Start the analysis",
            session_id="existing_session-123",
            files=["evidence.txt"],
            evidence_scope_id=UUID("123e4567-e89b-12d3-a456-426614174000"),
            agent_name="finance_sql_agent",
        ),
    )

    message = (
        await db.exec(
            select(MessageTable)
            .where(MessageTable.flow_id == flow.id)
            .where(MessageTable.session_id == "existing_session-123")
        )
    ).first()
    events = (
        await db.exec(
            select(WorkspaceRunEvent)
            .where(WorkspaceRunEvent.run_id == response.id)
            .order_by(WorkspaceRunEvent.sequence)
        )
    ).all()

    assert message is not None
    assert [(event.sequence, event.event_type, event.actor) for event in events] == [
        (1, "session.promoted", "system"),
        (2, "run.created", "system"),
        (3, "message.created", "user"),
    ]
    assert events[0].payload_json["session_id_client_provided"] is True
    assert events[2].payload_json == {
        "message_id": str(message.id),
        "flow_id": str(flow.id),
        "session_id": "existing_session-123",
        "workspace_run_id": str(response.id),
        "files_count": 1,
        "evidence_scope_id": "123e4567-e89b-12d3-a456-426614174000",
        "agent_name": "finance_sql_agent",
        "text_length": len("Start the analysis"),
    }


@pytest.mark.asyncio
async def test_create_run_persists_client_session_id(db: AsyncSession, user: User, flow: Flow) -> None:
    response = await WorkspaceRunService.create_run(
        db,
        user,
        flow.id,
        WorkspaceRunCreate(
            title="Existing session run",
            initial_message="Continue this session",
            session_id="existing_session-123",
        ),
    )

    run = await db.get(WorkspaceRun, response.id)
    message = (
        await db.exec(
            select(MessageTable)
            .where(MessageTable.flow_id == flow.id)
            .where(MessageTable.session_id == "existing_session-123")
        )
    ).first()

    assert response.session_id == "existing_session-123"
    assert run is not None
    assert run.session_id == "existing_session-123"
    assert message is not None
    assert message.text == "Continue this session"


@pytest.mark.asyncio
async def test_create_run_returns_404_for_foreign_flow(db: AsyncSession, user: User, foreign_flow: Flow) -> None:
    await _assert_not_found(
        WorkspaceRunService.create_run(db, user, foreign_flow.id, WorkspaceRunCreate(title="Foreign flow run"))
    )


@pytest.mark.asyncio
async def test_create_run_overrides_client_tenant_id_with_server_derived_tenant(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    object.__setattr__(user, "tenant_id", "server-tenant")

    response = await WorkspaceRunService.create_run(
        db,
        user,
        flow.id,
        WorkspaceRunCreate(title="Tenant test", tenant_id="client-tenant"),
    )

    assert response.tenant_id == "server-tenant"


@pytest.mark.asyncio
async def test_shared_public_source_flow_uses_per_user_virtual_flow_ids(
    db: AsyncSession, user: User, foreign_user: User, public_flow: Flow
) -> None:
    user_run = await WorkspaceRunService.create_shared_run(
        db,
        user,
        public_flow.id,
        WorkspaceRunCreate(title="User A shared run", initial_message="A starts"),
    )
    foreign_run = await WorkspaceRunService.create_shared_run(
        db,
        foreign_user,
        public_flow.id,
        WorkspaceRunCreate(title="User B shared run", initial_message="B starts"),
    )

    user_virtual_flow_id = compute_virtual_flow_id(user.id, public_flow.id)
    foreign_virtual_flow_id = compute_virtual_flow_id(foreign_user.id, public_flow.id)

    assert user_virtual_flow_id != foreign_virtual_flow_id
    assert user_run.flow_id == user_virtual_flow_id
    assert foreign_run.flow_id == foreign_virtual_flow_id
    assert user_run.flow_id != public_flow.id
    assert foreign_run.flow_id != public_flow.id

    persisted = (await db.exec(select(WorkspaceRun).where(WorkspaceRun.id.in_([user_run.id, foreign_run.id])))).all()
    assert {run.id: (run.flow_id, run.created_by, run.metadata_json) for run in persisted} == {
        user_run.id: (user_virtual_flow_id, user.id, {"source_flow_id": str(public_flow.id)}),
        foreign_run.id: (foreign_virtual_flow_id, foreign_user.id, {"source_flow_id": str(public_flow.id)}),
    }


@pytest.mark.asyncio
async def test_shared_public_source_flow_session_lists_are_isolated_per_user(
    db: AsyncSession, user: User, foreign_user: User, public_flow: Flow
) -> None:
    user_virtual_flow_id = compute_virtual_flow_id(user.id, public_flow.id)
    foreign_virtual_flow_id = compute_virtual_flow_id(foreign_user.id, public_flow.id)
    user_run = await _create_run(
        db,
        flow_id=user_virtual_flow_id,
        created_by=user.id,
        title="A run session",
        session_id="shared-run-session-a",
        metadata_json={"source_flow_id": str(public_flow.id)},
    )
    await _create_message(
        db,
        flow_id=user_virtual_flow_id,
        session_id="shared-message-session-a",
        text="A message-only session",
        session_metadata={"user_id": str(user.id)},
    )
    foreign_run = await _create_run(
        db,
        flow_id=foreign_virtual_flow_id,
        created_by=foreign_user.id,
        title="B run session",
        session_id="shared-run-session-b",
        metadata_json={"source_flow_id": str(public_flow.id)},
    )
    await _create_message(
        db,
        flow_id=foreign_virtual_flow_id,
        session_id="shared-message-session-b",
        text="B message-only session",
        session_metadata={"user_id": str(foreign_user.id)},
    )
    await _create_run(
        db,
        flow_id=user_virtual_flow_id,
        created_by=foreign_user.id,
        title="Wrong creator in A namespace",
        session_id="wrong-creator-in-a-namespace",
        metadata_json={"source_flow_id": str(public_flow.id)},
    )
    await _create_message(
        db,
        flow_id=user_virtual_flow_id,
        session_id="wrong-message-user-in-a-namespace",
        text="Wrong metadata user in A namespace",
        session_metadata={"user_id": str(foreign_user.id)},
    )

    user_sessions = await WorkspaceRunService.list_shared_sessions(db, user, public_flow.id)
    foreign_sessions = await WorkspaceRunService.list_shared_sessions(db, foreign_user, public_flow.id)

    assert {item.id for item in user_sessions.items} == {
        "default-session",
        "shared-run-session-a",
        "shared-message-session-a",
    }
    assert {item.id for item in foreign_sessions.items} == {
        "default-session",
        "shared-run-session-b",
        "shared-message-session-b",
    }
    assert next(item for item in user_sessions.items if item.id == "shared-run-session-a").run_id == user_run.id
    assert next(item for item in foreign_sessions.items if item.id == "shared-run-session-b").run_id == foreign_run.id


@pytest.mark.asyncio
async def test_user_cannot_read_update_bind_or_branch_another_users_shared_run(
    db: AsyncSession, user: User, foreign_user: User, public_flow: Flow
) -> None:
    foreign_run = await WorkspaceRunService.create_shared_run(
        db,
        foreign_user,
        public_flow.id,
        WorkspaceRunCreate(title="B shared run", initial_message="B private message"),
    )

    operations = [
        WorkspaceRunService.get_run_detail(db, user, foreign_run.id),
        WorkspaceRunService.update_run(db, user, foreign_run.id, WorkspaceRunUpdate(title="Stolen")),
        WorkspaceRunService.list_run_messages(db, user, foreign_run.id),
        WorkspaceRunService.send_run_message(db, user, foreign_run.id, WorkspaceRunMessageCreate(text="Bind me")),
        WorkspaceRunService.branch_run(db, user, foreign_run.id, WorkspaceRunBranchCreate(title="Forked")),
    ]

    for operation in operations:
        await _assert_not_found(operation)

    refreshed = await db.get(WorkspaceRun, foreign_run.id)
    assert refreshed is not None
    assert refreshed.title == "B shared run"
    messages = (
        await db.exec(
            select(MessageTable)
            .where(MessageTable.flow_id == foreign_run.flow_id)
            .where(MessageTable.session_id == foreign_run.session_id)
        )
    ).all()
    assert [message.text for message in messages] == ["B private message"]


@pytest.mark.asyncio
async def test_user_cannot_rename_or_delete_another_users_shared_sessions(
    db: AsyncSession, user: User, foreign_user: User, public_flow: Flow
) -> None:
    foreign_run = await WorkspaceRunService.create_shared_run(
        db,
        foreign_user,
        public_flow.id,
        WorkspaceRunCreate(title="B shared session", session_id="b-shared-session", initial_message="Keep me"),
    )

    with pytest.raises(HTTPException) as exc_info:
        await WorkspaceRunService.rename_shared_session(
            db, user, public_flow.id, "b-shared-session", WorkspaceSessionRenameRequest(title="A takeover")
        )
    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Run not found"

    await WorkspaceRunService.delete_shared_session(db, user, public_flow.id, "b-shared-session")

    refreshed = await db.get(WorkspaceRun, foreign_run.id)
    message = (
        await db.exec(
            select(MessageTable)
            .where(MessageTable.flow_id == foreign_run.flow_id)
            .where(MessageTable.session_id == "b-shared-session")
        )
    ).one()
    assert refreshed is not None
    assert refreshed.title == "B shared session"
    assert refreshed.metadata_json == {"source_flow_id": str(public_flow.id)}
    assert message.text == "Keep me"
    assert message.session_metadata == {"workspace_run_id": str(foreign_run.id), "user_id": str(foreign_user.id)}


@pytest.mark.asyncio
async def test_shared_source_flow_must_exist_and_be_public_without_leaking_private_owner(
    db: AsyncSession, user: User, foreign_flow: Flow
) -> None:
    for source_flow_id in (foreign_flow.id, uuid4()):
        with pytest.raises(HTTPException) as exc_info:
            await WorkspaceRunService.create_shared_run(
                db,
                user,
                source_flow_id,
                WorkspaceRunCreate(title="Rejected shared run"),
            )
        assert exc_info.value.status_code == 404
        assert exc_info.value.detail == "Run not found"


@pytest.mark.asyncio
async def test_owner_private_workspace_endpoints_still_accept_real_owned_flow_id(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    created = await WorkspaceRunService.create_run(
        db,
        user,
        flow.id,
        WorkspaceRunCreate(title="Owned private run", initial_message="Owned message"),
    )
    sessions = await WorkspaceRunService.list_sessions(db, user, flow.id)
    renamed = await WorkspaceRunService.rename_session(
        db, user, flow.id, created.session_id, WorkspaceSessionRenameRequest(title="Renamed private session")
    )
    detail = await WorkspaceRunService.get_run_detail(db, user, created.id)

    assert created.flow_id == flow.id
    assert created.created_by == user.id
    assert {item.id for item in sessions.items} == {"default-session", created.session_id}
    assert renamed.title == "Renamed private session"
    assert detail.id == created.id

    await WorkspaceRunService.delete_session(db, user, flow.id, created.session_id)
    after_delete = await WorkspaceRunService.list_sessions(db, user, flow.id)
    assert [item.id for item in after_delete.items] == ["default-session"]


@pytest.mark.asyncio
async def test_shared_rename_delete_scope_by_virtual_flow_id_and_current_user_metadata(
    db: AsyncSession, user: User, foreign_user: User, public_flow: Flow
) -> None:
    user_virtual_flow_id = compute_virtual_flow_id(user.id, public_flow.id)
    foreign_virtual_flow_id = compute_virtual_flow_id(foreign_user.id, public_flow.id)
    user_run = await _create_run(
        db,
        flow_id=user_virtual_flow_id,
        created_by=user.id,
        title="A run title",
        session_id="run-backed-shared-scope",
        metadata_json={"source_flow_id": str(public_flow.id)},
    )
    foreign_same_session_run = await _create_run(
        db,
        flow_id=foreign_virtual_flow_id,
        created_by=foreign_user.id,
        title="B run title",
        session_id="run-backed-shared-scope",
        metadata_json={"source_flow_id": str(public_flow.id)},
    )
    owned_message = await _create_message(
        db,
        flow_id=user_virtual_flow_id,
        session_id="message-only-shared-scope",
        text="A scoped message",
        session_metadata={"user_id": str(user.id)},
    )
    foreign_same_virtual_message = await _create_message(
        db,
        flow_id=user_virtual_flow_id,
        session_id="message-only-shared-scope",
        text="B forged same virtual flow message",
        session_metadata={"user_id": str(foreign_user.id)},
    )
    foreign_virtual_message = await _create_message(
        db,
        flow_id=foreign_virtual_flow_id,
        session_id="message-only-shared-scope",
        text="B virtual namespace message",
        session_metadata={"user_id": str(foreign_user.id)},
    )

    renamed_run = await WorkspaceRunService.rename_shared_session(
        db, user, public_flow.id, "run-backed-shared-scope", WorkspaceSessionRenameRequest(title="A renamed run")
    )
    renamed_message = await WorkspaceRunService.rename_shared_session(
        db, user, public_flow.id, "message-only-shared-scope", WorkspaceSessionRenameRequest(title="A renamed message")
    )
    await WorkspaceRunService.delete_shared_session(db, user, public_flow.id, "run-backed-shared-scope")
    await WorkspaceRunService.delete_shared_session(db, user, public_flow.id, "message-only-shared-scope")

    await db.refresh(user_run)
    await db.refresh(foreign_same_session_run)
    await db.refresh(foreign_same_virtual_message)
    await db.refresh(foreign_virtual_message)

    assert renamed_run.run_id == user_run.id
    assert renamed_message.id == "message-only-shared-scope"
    assert user_run.title == "A renamed run"
    assert user_run.metadata_json["archived"] is True
    assert foreign_same_session_run.title == "B run title"
    assert foreign_same_session_run.metadata_json == {"source_flow_id": str(public_flow.id)}
    assert await db.get(MessageTable, owned_message.id) is None
    assert foreign_same_virtual_message.text == "B forged same virtual flow message"
    assert foreign_same_virtual_message.session_metadata == {"user_id": str(foreign_user.id)}
    assert foreign_virtual_message.text == "B virtual namespace message"
    assert foreign_virtual_message.session_metadata == {"user_id": str(foreign_user.id)}


@pytest.mark.asyncio
async def test_tenant_and_scope_are_derived_from_current_user_not_client_payload(
    db: AsyncSession, user: User, public_flow: Flow, flow: Flow
) -> None:
    object.__setattr__(user, "tenant_id", "trusted-user-tenant")

    owned = await WorkspaceRunService.create_run(
        db,
        user,
        flow.id,
        WorkspaceRunCreate(
            title="Owned derived context",
            tenant_id="client-tenant",
            environment="client-env",
            scope="client-scope",
        ),
    )
    shared = await WorkspaceRunService.create_shared_run(
        db,
        user,
        public_flow.id,
        WorkspaceRunCreate(
            title="Shared derived context",
            tenant_id="client-tenant",
            environment="client-env",
            scope="client-scope",
        ),
    )
    user_scope = await WorkspaceRunService.create_run(
        db,
        user,
        flow.id,
        WorkspaceRunCreate(title="Explicit user scope", tenant_id="client-tenant", scope="user"),
    )

    assert owned.tenant_id == "trusted-user-tenant"
    assert owned.environment == "client-env"
    assert owned.scope == "user"
    assert shared.tenant_id == "trusted-user-tenant"
    assert shared.environment == "client-env"
    assert shared.scope == "user"
    assert user_scope.tenant_id == "trusted-user-tenant"
    assert user_scope.scope == "user"


@pytest.mark.asyncio
async def test_update_title_succeeds_for_owned_run(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Old title")

    response = await WorkspaceRunService.update_run(db, user, run.id, WorkspaceRunUpdate(title="New title"))

    assert response.id == run.id
    assert response.title == "New title"


@pytest.mark.asyncio
async def test_update_run_succeeds_for_current_user_shared_virtual_namespace(
    db: AsyncSession, user: User, public_flow: Flow
) -> None:
    virtual_flow_id = compute_virtual_flow_id(user.id, public_flow.id)
    run = await _create_run(
        db,
        flow_id=virtual_flow_id,
        created_by=user.id,
        title="Old shared title",
        metadata_json={"sourceFlowId": str(public_flow.id)},
    )

    response = await WorkspaceRunService.update_run(db, user, run.id, WorkspaceRunUpdate(title="New shared title"))

    await db.refresh(run)
    assert response.id == run.id
    assert response.title == "New shared title"
    assert run.flow_id == virtual_flow_id
    assert run.created_by == user.id
    assert run.metadata_json == {"sourceFlowId": str(public_flow.id)}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "metadata_json",
    [
        {},
        {"source_flow_id": "not-a-uuid"},
        {"source_flow_id": str(uuid4())},
        {"source_flow_id": str(uuid4()), "sourceFlowId": str(uuid4())},
    ],
)
async def test_update_run_rejects_malformed_shared_metadata_with_404(
    db: AsyncSession, user: User, public_flow: Flow, metadata_json: dict[str, str]
) -> None:
    run = await _create_run(
        db,
        flow_id=compute_virtual_flow_id(user.id, public_flow.id),
        created_by=user.id,
        title="Malformed shared run",
        metadata_json=metadata_json,
    )

    await _assert_not_found(WorkspaceRunService.update_run(db, user, run.id, WorkspaceRunUpdate(title="No leak")))


@pytest.mark.asyncio
async def test_update_run_rejects_shared_virtual_namespace_mismatch_with_404(
    db: AsyncSession, user: User, foreign_user: User, public_flow: Flow
) -> None:
    wrong_virtual_flow_id = compute_virtual_flow_id(foreign_user.id, public_flow.id)
    run = await _create_run(
        db,
        flow_id=wrong_virtual_flow_id,
        created_by=user.id,
        title="Wrong virtual namespace",
        metadata_json={"source_flow_id": str(public_flow.id)},
    )

    await _assert_not_found(WorkspaceRunService.update_run(db, user, run.id, WorkspaceRunUpdate(title="No leak")))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "initial_status", [WorkspaceRunStatus.PENDING, WorkspaceRunStatus.RUNNING, WorkspaceRunStatus.BLOCKED]
)
async def test_cancel_run_marks_active_run_failed_with_cancel_metadata_and_event(
    db: AsyncSession, user: User, flow: Flow, initial_status: WorkspaceRunStatus
) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title=f"{initial_status.value} run",
        status=initial_status,
        metadata_json={"safe": "kept"},
    )

    response = await WorkspaceRunService.cancel_run(
        db, user, run.id, WorkspaceRunCancelRequest(reason="User stopped it")
    )

    refreshed = await db.get(WorkspaceRun, run.id)
    event = (await db.exec(select(WorkspaceRunEvent).where(WorkspaceRunEvent.run_id == run.id))).one()
    assert refreshed is not None
    assert refreshed.status == WorkspaceRunStatus.FAILED
    assert refreshed.failed_at is not None
    assert refreshed.metadata_json is not None
    assert refreshed.metadata_json["safe"] == "kept"
    assert refreshed.metadata_json["cancelled"] is True
    assert refreshed.metadata_json["cancelled_at"]
    assert refreshed.metadata_json["cancel_reason"] == "User stopped it"
    assert refreshed.metadata_json["cancelled_by"] == str(user.id)
    assert response.cancelled is True
    assert response.status == WorkspaceRunStatus.FAILED
    assert response.event_id == event.id
    assert response.metadata_ == {
        "cancelled": True,
        "cancelled_at": refreshed.metadata_json["cancelled_at"],
        "cancel_reason": "User stopped it",
        "cancelled_by": str(user.id),
    }
    assert event.event_type == "run.failed"
    assert event.payload_json is not None
    assert event.payload_json["cancelled"] is True
    assert event.payload_json["run_id"] == str(run.id)
    assert event.payload_json["status"] == WorkspaceRunStatus.FAILED.value


@pytest.mark.asyncio
async def test_cancel_run_omits_blank_cancel_reason(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(
        db, flow_id=flow.id, created_by=user.id, title="Running run", status=WorkspaceRunStatus.RUNNING
    )

    response = await WorkspaceRunService.cancel_run(db, user, run.id, WorkspaceRunCancelRequest(reason="   "))

    refreshed = await db.get(WorkspaceRun, run.id)
    assert refreshed is not None
    assert refreshed.metadata_json is not None
    assert "cancel_reason" not in refreshed.metadata_json
    assert "cancel_reason" not in response.metadata_


@pytest.mark.asyncio
@pytest.mark.parametrize("terminal_status", [WorkspaceRunStatus.COMPLETED, WorkspaceRunStatus.FAILED])
async def test_cancel_run_rejects_terminal_runs_with_conflict(
    db: AsyncSession, user: User, flow: Flow, terminal_status: WorkspaceRunStatus
) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Terminal run", status=terminal_status)

    with pytest.raises(HTTPException) as exc_info:
        await WorkspaceRunService.cancel_run(db, user, run.id, WorkspaceRunCancelRequest(reason="too late"))

    assert exc_info.value.status_code == 409


@pytest.mark.asyncio
async def test_cancel_run_missing_run_raises_not_found(db: AsyncSession, user: User) -> None:
    with pytest.raises(HTTPException) as exc_info:
        await WorkspaceRunService.cancel_run(db, user, uuid4(), WorkspaceRunCancelRequest(reason="missing"))

    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_cancel_run_foreign_user_run_raises_not_found(
    db: AsyncSession, user: User, foreign_user: User, flow: Flow
) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=foreign_user.id,
        title="Foreign run",
        status=WorkspaceRunStatus.RUNNING,
    )

    with pytest.raises(HTTPException) as exc_info:
        await WorkspaceRunService.cancel_run(db, user, run.id, WorkspaceRunCancelRequest(reason="not mine"))

    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_branch_run_creates_child_without_mutating_source_and_does_not_copy_scopes_by_default(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    source = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Source",
        tenant_id="trusted-tenant",
        environment="prod",
        scope="team",
        metadata_json={"pinned": True, "rawToolPayload": {"token": "do-not-copy"}},
    )
    original_source = source.model_dump()
    db.add(WorkspaceEvidenceSource(run_id=source.id, name="Policy", source_type="document"))
    db.add(WorkspaceMemoryEntry(run_id=source.id, scope="team", key="region", value="west"))
    db.add(WorkspaceToolChoice(run_id=source.id, name="search", metadata_json={"raw": "do-not-copy"}))
    await db.commit()

    child = await WorkspaceRunService.branch_run(db, user, source.id, WorkspaceRunBranchCreate(title="Child"))
    refreshed_source = await db.get(WorkspaceRun, source.id)

    assert child.parent_run_id == source.id
    assert child.flow_id == source.flow_id
    assert child.tenant_id == "trusted-tenant"
    assert child.environment == "prod"
    assert child.scope == "team"
    assert child.created_by == user.id
    assert child.session_id == f"workspace-run-{child.id}"
    assert refreshed_source is not None
    assert refreshed_source.model_dump() == original_source
    assert (
        await db.exec(select(WorkspaceEvidenceSource).where(WorkspaceEvidenceSource.run_id == child.id))
    ).all() == []
    assert (await db.exec(select(WorkspaceMemoryEntry).where(WorkspaceMemoryEntry.run_id == child.id))).all() == []
    assert (await db.exec(select(WorkspaceToolChoice).where(WorkspaceToolChoice.run_id == child.id))).all() == []


@pytest.mark.asyncio
async def test_branch_run_copies_requested_scopes_with_sanitized_metadata_and_audit_events(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    source = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Source")
    boundary = await _create_message(db, flow_id=flow.id, session_id=source.session_id, text="Branch here")
    db.add(
        WorkspaceEvidenceSource(
            run_id=source.id,
            name="Policy",
            source_type="document",
            metadata_json={"documentId": "doc-1", "rawToolPayload": {"token": "secret"}},
        )
    )
    db.add(WorkspaceMemoryEntry(run_id=source.id, scope="team", key="region", value="west", reason="selected"))
    db.add(
        WorkspaceToolChoice(
            run_id=source.id,
            name="search",
            reason="useful",
            score=0.9,
            selected=True,
            metadata_json={"rawToolPayload": "secret"},
        )
    )
    await db.commit()

    child = await WorkspaceRunService.branch_run(
        db,
        user,
        source.id,
        WorkspaceRunBranchCreate(
            title="Child",
            from_message_id=boundary.id,
            copy_evidence_scope=True,
            copy_memory_scope=True,
            copy_tool_choices=True,
            initial_message="Continue from here",
        ),
    )

    evidence = (await db.exec(select(WorkspaceEvidenceSource).where(WorkspaceEvidenceSource.run_id == child.id))).one()
    memory = (await db.exec(select(WorkspaceMemoryEntry).where(WorkspaceMemoryEntry.run_id == child.id))).one()
    tool = (await db.exec(select(WorkspaceToolChoice).where(WorkspaceToolChoice.run_id == child.id))).one()
    initial_message = (
        await db.exec(
            select(MessageTable)
            .where(MessageTable.flow_id == child.flow_id)
            .where(MessageTable.session_id == child.session_id)
        )
    ).one()
    source_event = (await db.exec(select(WorkspaceRunEvent).where(WorkspaceRunEvent.run_id == source.id))).one()
    child_event = (await db.exec(select(WorkspaceRunEvent).where(WorkspaceRunEvent.run_id == child.id))).one()

    assert evidence.name == "Policy"
    assert evidence.metadata_json == {"documentId": "doc-1"}
    assert memory.value == "west"
    assert memory.reason == "selected"
    assert tool.name == "search"
    assert tool.selected is True
    assert tool.metadata_json is None
    assert initial_message.text == "Continue from here"
    assert source_event.event_type == "run.branched"
    assert source_event.summary == "Created child run from source run"
    assert child_event.event_type == "run.branch.created"
    assert child_event.summary == "Created as branch of source run"
    assert source_event.payload_json == child_event.payload_json
    assert source_event.payload_json["from_message_id"] == str(boundary.id)
    assert source_event.payload_json["copied"] == {"evidence_sources": 1, "memory_entries": 1, "tool_choices": 1}


@pytest.mark.asyncio
async def test_rollback_memory_entry_appends_rollback_record_without_mutating_source(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Run")
    trace_event_id = uuid4()
    source_entry = WorkspaceMemoryEntry(
        run_id=run.id,
        scope="team",
        key="region",
        value="west",
        operation="write",
        rollback_allowed=True,
        trace_event_id=trace_event_id,
        reason="selected",
        metadata_json={"source": "user"},
    )
    db.add(source_entry)
    await db.commit()
    await db.refresh(source_entry)

    response = await WorkspaceRunService.rollback_memory_entry(db, user, run.id, source_entry.id)

    entries = (
        await db.exec(
            select(WorkspaceMemoryEntry)
            .where(WorkspaceMemoryEntry.run_id == run.id)
            .order_by(WorkspaceMemoryEntry.created_at, WorkspaceMemoryEntry.id)
        )
    ).all()
    event = (await db.exec(select(WorkspaceRunEvent).where(WorkspaceRunEvent.run_id == run.id))).one()

    assert response.run_id == run.id
    assert response.memory_entry_id == source_entry.id
    assert response.rolled_back is True
    assert len(entries) == 2
    assert entries[0].id == source_entry.id
    assert entries[0].operation == "write"
    assert entries[0].rollback_allowed is True
    assert entries[0].metadata_json == {"source": "user"}
    rollback_entry = entries[1]
    assert rollback_entry.operation == "rollback"
    assert rollback_entry.rollback_allowed is False
    assert rollback_entry.trace_event_id == trace_event_id
    assert rollback_entry.rolled_back_entry_id == source_entry.id
    assert rollback_entry.scope == source_entry.scope
    assert rollback_entry.key == source_entry.key
    assert rollback_entry.value == source_entry.value
    assert rollback_entry.metadata_json == {"source_memory_entry_id": str(source_entry.id)}
    assert event.event_type == "memory.rollback.created"
    assert event.payload_json == {
        "memory_entry_id": str(source_entry.id),
        "rollback_entry_id": str(rollback_entry.id),
        "reason": f"Rollback of memory entry {source_entry.id}",
    }


@pytest.mark.asyncio
async def test_get_run_memory_returns_ordered_redacted_ledger_rows(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Run")
    older = datetime(2026, 1, 1, tzinfo=timezone.utc)
    newer = datetime(2026, 1, 2, tzinfo=timezone.utc)
    entries = [
        WorkspaceMemoryEntry(
            run_id=run.id,
            scope="user",
            key="preferred_currency",
            value="USD",
            operation="write",
            rollback_allowed=True,
            reason="user stated",
            created_at=newer,
        ),
        WorkspaceMemoryEntry(
            run_id=run.id,
            scope="user",
            key="api_key",
            value="secret-value",
            operation="write",
            rollback_allowed=False,
            metadata_json={"sensitive": True},
            created_at=older,
        ),
    ]
    db.add_all(entries)
    await db.commit()

    response = await WorkspaceRunService.get_run_memory(db, user, run.id)

    assert [item.key for item in response.items] == ["api_key", "preferred_currency"]
    assert response.items[0].value is None
    assert response.items[0].redacted_value == "[REDACTED]"
    assert response.items[1].value == "USD"
    assert response.items[1].redacted_value is None


@pytest.mark.asyncio
async def test_rollback_memory_entry_rejects_not_allowed_entry(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Run")
    source_entry = WorkspaceMemoryEntry(
        run_id=run.id,
        scope="user",
        key="region",
        value="west",
        operation="write",
        rollback_allowed=False,
    )
    db.add(source_entry)
    await db.commit()
    await db.refresh(source_entry)

    with pytest.raises(HTTPException) as exc_info:
        await WorkspaceRunService.rollback_memory_entry(db, user, run.id, source_entry.id)

    assert exc_info.value.status_code == 400
    rollback_count = len(
        (await db.exec(select(WorkspaceMemoryEntry).where(WorkspaceMemoryEntry.run_id == run.id))).all()
    )
    assert rollback_count == 1


@pytest.mark.asyncio
async def test_rollback_memory_entry_hides_entries_from_other_runs(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Run")
    other_run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Other run")
    other_entry = WorkspaceMemoryEntry(
        run_id=other_run.id,
        scope="user",
        key="region",
        value="west",
        operation="write",
        rollback_allowed=True,
    )
    db.add(other_entry)
    await db.commit()
    await db.refresh(other_entry)

    await _assert_not_found(WorkspaceRunService.rollback_memory_entry(db, user, run.id, other_entry.id))


@pytest.mark.asyncio
async def test_rollback_memory_entry_enforces_tenant_scope_permission(db: AsyncSession, user: User, flow: Flow) -> None:
    object.__setattr__(user, "tenant_id", "tenant-denied")
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Run",
        tenant_id="tenant-allowed",
    )
    entry = WorkspaceMemoryEntry(
        run_id=run.id,
        scope="tenant",
        key="shared_region",
        value="west",
        operation="write",
        rollback_allowed=True,
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)

    with pytest.raises(HTTPException) as exc_info:
        await WorkspaceRunService.rollback_memory_entry(db, user, run.id, entry.id)

    assert exc_info.value.status_code == 403


@pytest.mark.asyncio
async def test_get_run_memory_requires_elevated_permission_for_tenant_scope(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    object.__setattr__(user, "tenant_id", "tenant-a")
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Run", tenant_id="tenant-a")
    db.add(
        WorkspaceMemoryEntry(
            run_id=run.id,
            scope="tenant",
            key="shared_region",
            value="west",
            operation="write",
        )
    )
    await db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await WorkspaceRunService.get_run_memory(db, user, run.id)

    assert exc_info.value.status_code == 403


@pytest.mark.asyncio
async def test_get_run_memory_allows_tenant_scope_with_matching_tenant_and_permission(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    object.__setattr__(user, "tenant_id", "tenant-a")
    object.__setattr__(user, "permissions", ["workspace_memory.read_tenant"])
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Run", tenant_id="tenant-a")
    db.add(
        WorkspaceMemoryEntry(
            run_id=run.id,
            scope="tenant",
            key="shared_region",
            value="west",
            operation="write",
        )
    )
    await db.commit()

    response = await WorkspaceRunService.get_run_memory(db, user, run.id)

    assert response.items[0].key == "shared_region"
    assert response.items[0].value == "west"


@pytest.mark.asyncio
async def test_rollback_memory_entry_denies_tenant_scope_without_elevated_permission(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    object.__setattr__(user, "tenant_id", "tenant-a")
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Run", tenant_id="tenant-a")
    entry = WorkspaceMemoryEntry(
        run_id=run.id,
        scope="tenant",
        key="shared_region",
        value="west",
        operation="write",
        rollback_allowed=True,
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)

    with pytest.raises(HTTPException) as exc_info:
        await WorkspaceRunService.rollback_memory_entry(db, user, run.id, entry.id)

    assert exc_info.value.status_code == 403


@pytest.mark.asyncio
async def test_rollback_memory_entry_allows_tenant_scope_with_rollback_permission(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    object.__setattr__(user, "tenant_id", "tenant-a")
    object.__setattr__(user, "permissions", ["workspace_memory.rollback_tenant"])
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Run", tenant_id="tenant-a")
    entry = WorkspaceMemoryEntry(
        run_id=run.id,
        scope="tenant",
        key="shared_region",
        value="west",
        operation="write",
        rollback_allowed=True,
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)

    response = await WorkspaceRunService.rollback_memory_entry(db, user, run.id, entry.id)

    assert response.memory_entry_id == entry.id
    assert response.scope == "tenant"


async def _export_full_run_with_memory(db: AsyncSession, user: User, run_id: UUID) -> WorkspaceRunExport:
    response = await WorkspaceRunService.export_run(
        db,
        user,
        run_id,
        format="json",
        include_trace=False,
        include_evidence=False,
        include_memory=True,
        include_ops=False,
    )
    assert isinstance(response, WorkspaceRunExport)
    return response


@pytest.mark.asyncio
async def test_export_run_redacts_restricted_memory(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Run",
        metadata_json={"allow_memory_export": True},
    )
    db.add(
        WorkspaceMemoryEntry(
            run_id=run.id,
            scope="user",
            key="private_note",
            value="do not export",
            metadata_json={"restricted": True},
        )
    )
    await db.commit()

    response = await _export_full_run_with_memory(db, user, run.id)

    assert response.memory is not None
    assert response.memory[0].value is None
    assert response.memory[0].redacted_value == "[REDACTED]"


@pytest.mark.asyncio
@pytest.mark.parametrize("key", ["token", "raw_tool_payload"])
async def test_export_run_redacts_sensitive_memory_keys(db: AsyncSession, user: User, flow: Flow, key: str) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Run",
        metadata_json={"allow_memory_export": True},
    )
    db.add(WorkspaceMemoryEntry(run_id=run.id, scope="user", key=key, value="do not export"))
    await db.commit()

    response = await _export_full_run_with_memory(db, user, run.id)

    assert response.memory is not None
    assert response.memory[0].value is None
    assert response.memory[0].redacted_value == "[REDACTED]"


@pytest.mark.asyncio
async def test_export_run_keeps_unrestricted_memory_sanitized(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Run",
        metadata_json={"allow_memory_export": True},
    )
    db.add(
        WorkspaceMemoryEntry(
            run_id=run.id,
            scope="user",
            key="preferred_currency",
            value="USD",
            metadata_json={"raw_tool_payload": {"token": "do not export"}},
        )
    )
    await db.commit()

    response = await _export_full_run_with_memory(db, user, run.id)

    assert response.memory is not None
    assert response.memory[0].value == "USD"
    assert response.memory[0].redacted_value is None
    assert "metadataJson" not in response.memory[0].model_dump(by_alias=True)


@pytest.mark.asyncio
async def test_memory_export_and_run_export_use_consistent_shapes(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Run",
        metadata_json={"allow_memory_export": True},
    )
    db.add(
        WorkspaceMemoryEntry(
            run_id=run.id,
            scope="user",
            key="preferred_currency",
            value="USD",
            rollback_allowed=True,
        )
    )
    await db.commit()

    run_export = await _export_full_run_with_memory(db, user, run.id)
    memory_export = await WorkspaceRunService.export_run_memory(db, user, run.id)

    assert run_export.memory is not None
    assert run_export.memory[0].model_dump(by_alias=True) == memory_export.memory[0].model_dump(by_alias=True)


@pytest.mark.asyncio
async def test_export_run_memory_section_requires_tenant_entry_export_permission(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    object.__setattr__(user, "tenant_id", "tenant-a")
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Run",
        tenant_id="tenant-a",
        metadata_json={"allow_memory_export": True},
    )
    db.add(WorkspaceMemoryEntry(run_id=run.id, scope="tenant", key="shared_region", value="west"))
    await db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await _export_full_run_with_memory(db, user, run.id)

    assert exc_info.value.status_code == 403


@pytest.mark.asyncio
async def test_export_run_memory_requires_tenant_export_permission_for_tenant_scope(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    object.__setattr__(user, "tenant_id", "tenant-a")
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Run",
        tenant_id="tenant-a",
        scope="tenant",
        metadata_json={"allow_memory_export": True},
    )
    db.add(WorkspaceMemoryEntry(run_id=run.id, scope="tenant", key="shared_region", value="west"))
    await db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await WorkspaceRunService.export_run_memory(db, user, run.id)

    assert exc_info.value.status_code == 403


@pytest.mark.asyncio
async def test_export_run_memory_allows_tenant_scope_with_export_permission(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    object.__setattr__(user, "tenant_id", "tenant-a")
    object.__setattr__(user, "permissions", ["workspace_memory.export_tenant"])
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Run",
        tenant_id="tenant-a",
        scope="tenant",
        metadata_json={"allow_memory_export": True},
    )
    db.add(WorkspaceMemoryEntry(run_id=run.id, scope="tenant", key="shared_region", value="west"))
    await db.commit()

    response = await WorkspaceRunService.export_run_memory(db, user, run.id)

    assert response.memory[0].key == "shared_region"
    assert response.memory[0].value == "west"


@pytest.mark.asyncio
async def test_export_run_memory_sanitizes_and_audits(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Run",
        metadata_json={"allow_memory_export": True},
    )
    entry = WorkspaceMemoryEntry(
        run_id=run.id,
        scope="user",
        key="preferred_currency",
        value="USD",
        operation="write",
        rollback_allowed=True,
        metadata_json={"raw_tool_input": "secret"},
    )
    db.add(entry)
    await db.commit()

    response = await WorkspaceRunService.export_run_memory(db, user, run.id)
    event = (await db.exec(select(WorkspaceRunEvent).where(WorkspaceRunEvent.run_id == run.id))).one()

    assert response.run_id == run.id
    assert response.memory[0].value == "USD"
    assert event.event_type == "memory.exported"
    assert event.payload_json == {"format": "json", "entry_count": 1, "sanitized": True}


@pytest.mark.asyncio
async def test_export_run_memory_rejects_unsupported_format(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Run",
        metadata_json={"allow_memory_export": True},
    )

    with pytest.raises(HTTPException) as exc_info:
        await WorkspaceRunService.export_run_memory(db, user, run.id, "csv")

    assert exc_info.value.status_code == 422


@pytest.mark.asyncio
async def test_get_run_ops_maps_persisted_metrics_without_inferring_status(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Run")
    first = datetime(2026, 1, 1, 14, 22, 8, tzinfo=timezone.utc)
    second = datetime(2026, 1, 1, 14, 22, 9, tzinfo=timezone.utc)
    metrics = [
        WorkspaceOpsMetric(
            run_id=run.id,
            name="answer.faithfulness",
            value=0.94,
            status="frontend-custom-tone",
            recorded_at=first,
            metadata_json={"type": "eval", "threshold": 0.85},
        ),
        WorkspaceOpsMetric(
            run_id=run.id,
            name="loop_detector",
            value=0,
            status="ignored-for-tone",
            recorded_at=first,
            metadata_json={"type": "signal", "label": "Loop detector", "displayValue": "quiet", "tone": "success"},
        ),
        WorkspaceOpsMetric(run_id=run.id, name="latency_p50_ms", value=210, recorded_at=first),
        WorkspaceOpsMetric(run_id=run.id, name="latency_p95_ms", value=370, recorded_at=first),
        WorkspaceOpsMetric(
            run_id=run.id,
            name="regression_open_count",
            value=3,
            recorded_at=second,
            metadata_json={"trendPoints": [34, 21, 13]},
        ),
    ]
    db.add_all(metrics)
    await db.commit()

    response = await WorkspaceRunService.get_run_ops(db, user, run.id)

    assert len(response.items) == 5
    assert response.ops_eval_metrics[0].status == "frontend-custom-tone"
    assert response.ops_eval_metrics[0].score == 0.94
    assert response.ops_eval_metrics[0].threshold == 0.85
    assert response.ops_signals[0].label == "Loop detector"
    assert response.ops_signals[0].value == "quiet"
    assert response.ops_signals[0].tone == "success"
    assert response.latency_samples[0].p50_ms == 210
    assert response.latency_samples[0].p95_ms == 370
    assert response.regression_watch.open_count == 3
    assert response.regression_watch.trend_points == [34, 21, 13]
    assert response.computed_at == second


@pytest.mark.asyncio
async def test_get_run_ops_returns_empty_arrays_without_metrics(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Run")

    response = await WorkspaceRunService.get_run_ops(db, user, run.id)

    assert response.items == []
    assert response.ops_eval_metrics == []
    assert response.ops_signals == []
    assert response.latency_samples == []
    assert response.regression_watch.open_count == 0
    assert response.computed_at is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("flag", "helper_name"),
    [
        ("copy_evidence_scope", "_can_copy_evidence_scope"),
        ("copy_memory_scope", "_can_copy_memory_scope"),
        ("copy_tool_choices", "_can_copy_tool_choices"),
    ],
)
async def test_branch_run_rejects_restricted_copy_before_child_is_persisted(
    db: AsyncSession, user: User, flow: Flow, monkeypatch: pytest.MonkeyPatch, flag: str, helper_name: str
) -> None:
    source = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Source")
    monkeypatch.setattr(WorkspaceRunService, helper_name, lambda *_args: False)

    with pytest.raises(HTTPException) as exc_info:
        await WorkspaceRunService.branch_run(db, user, source.id, WorkspaceRunBranchCreate(**{flag: True}))

    assert exc_info.value.status_code == 403
    children = (await db.exec(select(WorkspaceRun).where(WorkspaceRun.parent_run_id == source.id))).all()
    assert children == []


@pytest.mark.asyncio
async def test_branch_run_rejects_invalid_or_foreign_boundary_messages(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    source = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Source")
    other_run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Other")
    foreign_message = await _create_message(db, flow_id=flow.id, session_id=other_run.session_id, text="Foreign")

    await _assert_not_found(
        WorkspaceRunService.branch_run(db, user, source.id, WorkspaceRunBranchCreate(from_message_id=uuid4()))
    )
    await _assert_not_found(
        WorkspaceRunService.branch_run(
            db, user, source.id, WorkspaceRunBranchCreate(from_message_id=foreign_message.id)
        )
    )


@pytest.mark.asyncio
async def test_branch_run_returns_404_for_foreign_source(
    db: AsyncSession, user: User, foreign_user: User, foreign_flow: Flow
) -> None:
    source = await _create_run(db, flow_id=foreign_flow.id, created_by=foreign_user.id, title="Foreign")

    await _assert_not_found(WorkspaceRunService.branch_run(db, user, source.id, WorkspaceRunBranchCreate()))


@pytest.mark.asyncio
async def test_update_forbidden_fields_are_rejected_by_write_schema() -> None:
    forbidden_fields = {
        "tenant_id": "tenant-1",
        "created_by": str(uuid4()),
        "flow_id": str(uuid4()),
        "session_id": "session-1",
        "trace_id": str(uuid4()),
    }

    for field_name, value in forbidden_fields.items():
        with pytest.raises(ValidationError) as exc_info:
            WorkspaceRunUpdate.model_validate({field_name: value})
        errors = exc_info.value.errors()
        assert errors[0]["type"] == "extra_forbidden"
        assert errors[0]["loc"] == (field_name,)


@pytest.mark.asyncio
async def test_update_foreign_run_returns_404(
    db: AsyncSession, user: User, foreign_user: User, foreign_flow: Flow
) -> None:
    foreign_run = await _create_run(db, flow_id=foreign_flow.id, created_by=foreign_user.id, title="Foreign run")

    await _assert_not_found(WorkspaceRunService.update_run(db, user, foreign_run.id, WorkspaceRunUpdate(title="Nope")))


@pytest.mark.asyncio
async def test_get_run_detail_serializes_frontend_response_shape(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Frontend contract run",
        status=WorkspaceRunStatus.RUNNING,
        tenant_id="tenant-1",
        environment="production",
        scope="finance",
        metadata_json={
            "agentName": "finance-agent",
            "agentPath": "finance-agent → chart-agent",
            "uncertainty": {"level": "low", "confidence": 0.98, "reasons": []},
            "evidence": {"warehouse": "analytics"},
            "traceEvents": [{"id": "trace-event-1", "message": "Started"}],
            "memoryLedger": [{"id": "memory-ledger-1", "key": "region", "value": "west"}],
            "opsEvalMetrics": [{"id": "eval-1", "name": "accuracy", "score": 0.99}],
            "latencySamples": [{"timestamp": "2026-01-01T00:00:00Z", "p95Ms": 120}],
        },
    )
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    db.add_all(
        [
            WorkspaceRunStage(
                run_id=run.id, label="Plan", status=WorkspaceStageStatus.DONE, position=1, completed_at=now
            ),
            WorkspaceApprovalRequest(
                run_id=run.id,
                title="Review query",
                description="Approve the generated query",
                status="PENDING",
                recommended_action="review",
                created_at=now,
            ),
            WorkspaceRunEvent(
                run_id=run.id,
                sequence=1,
                event_type="run.started",
                actor="assistant",
                summary="Started",
                created_at=now,
            ),
            WorkspaceEvidenceSource(
                run_id=run.id, name="Analytics warehouse", source_type="table", freshness="1h", confidence=0.99
            ),
            WorkspaceMemoryEntry(
                run_id=run.id, scope="user", key="region", value="west", reason="User preference", created_at=now
            ),
            WorkspaceOpsMetric(run_id=run.id, name="latency_p95_ms", value=120, unit="ms", recorded_at=now),
        ]
    )
    await db.commit()

    detail = await WorkspaceRunService.get_run_detail(db, user, run.id)
    payload = detail.model_dump(mode="json", by_alias=True)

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
    assert payload["stages"]
    assert payload["approvalRequests"]
    assert payload["events"]
    assert payload["evidenceSources"]
    assert payload["memoryEntries"]
    assert payload["metrics"]
    for key in ("toolChoices", "guardrailChecks", "guardrailEvents"):
        assert payload[key] == []


@pytest.mark.asyncio
async def test_get_run_detail_foreign_created_by_on_owned_flow_returns_404(
    db: AsyncSession, user: User, foreign_user: User, flow: Flow
) -> None:
    foreign_created_run = await _create_run(
        db, flow_id=flow.id, created_by=foreign_user.id, title="Foreign-created run"
    )

    await _assert_not_found(WorkspaceRunService.get_run_detail(db, user, foreign_created_run.id))


@pytest.mark.asyncio
async def test_empty_list_returns_exact_empty_payload(db: AsyncSession, user: User, flow: Flow) -> None:
    response = await WorkspaceRunService.list_runs(db, user, flow.id)

    assert response.model_dump(mode="json") == {"items": [], "next_cursor": None}


@pytest.mark.asyncio
async def test_list_run_events_filters_paginates_and_redacts_payloads(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Event run")
    base_time = datetime(2026, 1, 1, tzinfo=timezone.utc)
    first = WorkspaceRunEvent(
        run_id=run.id,
        sequence=1,
        event_type="trace.event.created",
        actor="assistant",
        summary="Warning trace",
        payload_json={"level": "warning", "safe": "ok", "token": "secret-token"},
        created_at=base_time,
    )
    second = WorkspaceRunEvent(
        run_id=run.id,
        sequence=2,
        event_type="message.created",
        actor="user",
        summary="Message",
        payload_json={"level": "info"},
        created_at=base_time + timedelta(seconds=1),
    )
    third = WorkspaceRunEvent(
        run_id=run.id,
        sequence=3,
        event_type="trace.event.created",
        actor="assistant",
        summary="Error trace",
        payload_json={"level": "error"},
        created_at=base_time + timedelta(seconds=2),
    )
    db.add(first)
    db.add(second)
    db.add(third)
    await db.commit()

    first_page = await WorkspaceRunService.list_run_events(
        db, user, run.id, level="warning,error", event_type="trace.event.created", limit=1
    )
    second_page = await WorkspaceRunService.list_run_events(
        db,
        user,
        run.id,
        level="warning,error",
        event_type="trace.event.created",
        limit=1,
        cursor=first_page.next_cursor,
    )

    assert [item.sequence for item in first_page.items] == [1]
    assert first_page.items[0].level == "warning"
    assert first_page.items[0].payload["token"] == "[REDACTED]"  # noqa: S105
    assert first_page.next_cursor is not None
    assert [item.sequence for item in second_page.items] == [3]
    assert second_page.next_cursor is None


@pytest.mark.asyncio
async def test_list_run_events_returns_404_for_foreign_run(
    db: AsyncSession, user: User, foreign_user: User, foreign_flow: Flow
) -> None:
    foreign_run = await _create_run(db, flow_id=foreign_flow.id, created_by=foreign_user.id, title="Foreign event run")
    db.add(
        WorkspaceRunEvent(
            run_id=foreign_run.id,
            sequence=1,
            event_type="trace.event.created",
            payload_json={"level": "error", "token": "foreign-secret"},
        )
    )
    await db.commit()

    await _assert_not_found(WorkspaceRunService.list_run_events(db, user, foreign_run.id))


@pytest.mark.asyncio
async def test_all_trace_read_methods_return_404_for_foreign_run(
    db: AsyncSession, user: User, foreign_user: User, foreign_flow: Flow
) -> None:
    foreign_run = await _create_run(db, flow_id=foreign_flow.id, created_by=foreign_user.id, title="Foreign trace run")
    foreign_run.trace_id = uuid4()
    db.add(foreign_run)
    await db.commit()

    await _assert_not_found(WorkspaceRunService.get_run_trace(db, user, foreign_run.id))
    await _assert_not_found(WorkspaceRunService.get_run_trace_summary(db, user, foreign_run.id))


@pytest.mark.asyncio
async def test_run_trace_returns_empty_arrays_when_trace_is_missing(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Missing trace")
    run.trace_id = uuid4()
    db.add(
        WorkspaceRunEvent(
            run_id=run.id,
            sequence=1,
            event_type="trace.event.created",
            actor="assistant",
            summary="Trace metadata only",
            payload_json={"level": "warning", "rawPrompt": "hidden"},
        )
    )
    db.add(run)
    await db.commit()

    trace = await WorkspaceRunService.get_run_trace(db, user, run.id)

    assert trace.trace_id == run.trace_id
    assert trace.lanes == []
    assert trace.segments == []
    assert trace.retry_groups == []
    assert trace.raw_events == []


@pytest.mark.asyncio
async def test_run_trace_returns_empty_arrays_when_run_has_no_trace_id(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="No trace")

    trace = await WorkspaceRunService.get_run_trace(db, user, run.id)

    assert trace.model_dump(mode="json") == {
        "trace_id": None,
        "lanes": [],
        "segments": [],
        "raw_events": [],
        "retry_groups": [],
    }


@pytest.mark.asyncio
async def test_run_trace_summary_returns_compact_timeline_without_raw_payload_fields(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Summary trace")
    trace_id = uuid4()
    run.trace_id = trace_id
    db.add(TraceTable(id=trace_id, name="Summary trace", flow_id=flow.id, session_id=run.session_id))
    db.add(
        WorkspaceRunEvent(
            run_id=run.id,
            sequence=1,
            event_type="message.created",
            actor="user",
            summary="User started run",
            payload_json={"level": "info", "rawToolPayload": "hidden"},
        )
    )
    db.add(
        WorkspaceRunEvent(
            run_id=run.id,
            sequence=2,
            event_type="trace.event.created",
            actor="assistant",
            summary="Assistant continued run",
            payload_json={"status": "ok", "token": "hidden"},
        )
    )
    db.add(run)
    await db.commit()

    summary = await WorkspaceRunService.get_run_trace_summary(db, user, run.id)

    assert summary.replay_available is True
    assert summary.handoff == {"from": "user", "to": "assistant"}
    assert summary.timeline == [
        {
            "sequence": 1,
            "event_type": "message.created",
            "actor": "user",
            "summary": "User started run",
            "created_at": summary.timeline[0]["created_at"],
            "level": "info",
            "status": None,
        },
        {
            "sequence": 2,
            "event_type": "trace.event.created",
            "actor": "assistant",
            "summary": "Assistant continued run",
            "created_at": summary.timeline[1]["created_at"],
            "level": None,
            "status": "ok",
        },
    ]
    assert all("payload" not in item and "metadata" not in item for item in summary.timeline)


@pytest.mark.asyncio
async def test_run_trace_guardrails_evidence_and_scope_read_methods(db: AsyncSession, user: User, flow: Flow) -> None:
    trace_id = uuid4()
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Derived data", tenant_id="tenant-1")
    run.trace_id = trace_id
    run.scope = "billing"
    run.metadata_json = {
        "evidence": {"status": "ready", "raw": "hidden"},
    }
    trace_row = TraceTable(id=trace_id, name="Workspace trace", flow_id=flow.id, session_id=run.session_id)
    span = SpanTable(
        trace_id=trace_id,
        name="Call safe tool",
        span_type=SpanType.TOOL,
        status=SpanStatus.OK,
        inputs={"prompt": "do not expose"},
        outputs={"toolPayload": "do not expose"},
        attributes={"retryGroupId": "group-1", "attempt": 1, "rawToolInput": "hidden"},
    )
    trace_event = WorkspaceRunEvent(
        run_id=run.id,
        sequence=1,
        event_type="trace.event.created",
        actor="assistant",
        summary="Safe trace event",
        payload_json={"level": "info", "retryGroupId": "group-1", "attempt": 1, "rawToolPayload": "hidden"},
    )
    guardrail_check = WorkspaceGuardrailCheck(run_id=run.id, name="PII", status="warning", detail="Review")
    guardrail_event = WorkspaceGuardrailEvent(
        run_id=run.id, check_id=guardrail_check.id, status="warning", message="PII"
    )
    evidence_source = WorkspaceEvidenceSource(
        run_id=run.id, name="Policy", source_type="document", freshness="fresh", confidence=0.9
    )
    db.add(run)
    db.add(trace_row)
    db.add(span)
    db.add(trace_event)
    db.add(guardrail_check)
    db.add(guardrail_event)
    db.add(evidence_source)
    await db.commit()

    trace = await WorkspaceRunService.get_run_trace(db, user, run.id)
    trace_summary = await WorkspaceRunService.get_run_trace_summary(db, user, run.id)
    guardrails = await WorkspaceRunService.get_run_guardrails(db, user, run.id)
    evidence = await WorkspaceRunService.get_run_evidence(db, user, run.id)
    scopes = await WorkspaceRunService.list_evidence_scopes(db, user, flow.id, tenant_id="tenant-1")

    assert trace.trace_id == trace_id
    assert trace.lanes == [{"id": "lane:tool", "label": "Tool", "span_type": "tool", "span_count": 1}]
    assert trace.segments[0]["name"] == "Call safe tool"
    assert "inputs" not in trace.segments[0]
    assert "outputs" not in trace.segments[0]
    assert "rawToolInput" not in trace.segments[0]["metadata"]
    assert trace.raw_events[0]["metadata"] == {"level": "info", "retryGroupId": "group-1", "attempt": 1}
    assert trace.retry_groups == [
        {
            "id": "group-1",
            "attempt_count": 1,
            "attempts": ["1"],
            "segment_ids": [str(span.id)],
            "event_ids": [str(trace_event.id)],
        }
    ]
    assert trace_summary.timeline == [
        {
            "sequence": 1,
            "event_type": "trace.event.created",
            "actor": "assistant",
            "summary": "Safe trace event",
            "created_at": trace_summary.timeline[0]["created_at"],
            "level": "info",
            "status": None,
        }
    ]
    assert trace_summary.replay_available is True
    assert guardrails.summary == {"passed": 0, "total": 1, "status": "warning"}
    assert [check.name for check in guardrails.checks] == ["PII"]
    assert [event.message for event in guardrails.events] == ["PII"]
    assert _recorded_evidence_metadata(evidence.summary) == {"status": "ready"}
    assert [source.name for source in evidence.sources] == ["Policy"]
    assert [(scope.scope, scope.tenant_id, scope.run_count) for scope in scopes.items] == [("billing", "tenant-1", 1)]


# The evidence response builder layers server-derived display fields on top of what a component
# actually recorded. Assertions about recorded content filter these out, so they stay strict about
# sanitization/redaction without pinning time-dependent derived values.
_DERIVED_EVIDENCE_METADATA_KEYS = {"freshnessScore", "freshnessStatus"}


def _recorded_evidence_metadata(metadata: dict) -> dict:
    return {key: value for key, value in metadata.items() if key not in _DERIVED_EVIDENCE_METADATA_KEYS}


@pytest.mark.asyncio
async def test_get_run_evidence_redacts_restricted_source_names(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Evidence redaction")
    public_source = WorkspaceEvidenceSource(
        run_id=run.id,
        name="Public policy",
        source_type="document",
        freshness="fresh",
        confidence=0.95,
        metadata_json={"documentId": "doc-1", "rawToolInput": "hidden"},
    )
    restricted_source = WorkspaceEvidenceSource(
        run_id=run.id,
        name="Restricted contract",
        source_type="document",
        freshness="stale",
        confidence=0.5,
        metadata_json={"restricted": True, "documentId": "doc-2", "token": "hidden"},
    )
    db.add(public_source)
    db.add(restricted_source)
    await db.commit()

    evidence = await WorkspaceRunService.get_run_evidence(db, user, run.id)

    assert [source.name for source in evidence.evidence_sources] == ["Public policy", "[REDACTED]"]
    assert [source.name_redacted for source in evidence.evidence_sources] == [False, True]
    assert _recorded_evidence_metadata(evidence.evidence_sources[0].metadata_) == {"documentId": "doc-1"}
    assert _recorded_evidence_metadata(evidence.evidence_sources[1].metadata_) == {"documentId": "doc-2"}
    assert evidence.confidence == 0.95
    assert [source.confidence for source in evidence.evidence_sources] == [0.95, 0.5]
    assert [source.freshness for source in evidence.evidence_sources] == ["fresh", "stale"]


@pytest.mark.asyncio
async def test_get_run_evidence_empty_state_returns_arrays_and_freshness(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Empty evidence")

    evidence = await WorkspaceRunService.get_run_evidence(db, user, run.id)

    assert evidence.summary == {}
    assert evidence.evidence_sources == []
    assert evidence.sources == []
    assert evidence.confidence is None
    assert evidence.freshness is None
    assert evidence.model_dump(mode="json", by_alias=True)["evidenceSources"] == []


@pytest.mark.asyncio
async def test_get_run_evidence_derives_freshness_when_component_supplies_none(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    """Freshness is derived server-side from when the source was recorded.

    The inspector panel is labelled "Server-provided freshness for each source", and its stale
    warning dot matches on `freshnessStatus`. No component passes freshness today, so a source
    recorded without one must still come back with a label, a 0-100 bar score, and a status --
    otherwise both the panel and the warning dot are permanently dead.
    """
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Derived freshness")
    db.add(
        WorkspaceEvidenceSource(
            run_id=run.id,
            name="analytics.vw_reorder_candidates",
            source_type="table",
            metadata_json={"queryHash": "abc123"},
        )
    )
    await db.commit()

    evidence = await WorkspaceRunService.get_run_evidence(db, user, run.id)

    source = evidence.evidence_sources[0]
    assert source.freshness == "now"
    assert source.metadata_["freshnessScore"] == 100.0
    assert source.metadata_["freshnessStatus"] == "fresh"
    # Recorded metadata survives alongside the derived fields.
    assert _recorded_evidence_metadata(source.metadata_) == {"queryHash": "abc123"}
    # Top level mirrors the per-source values so the summary cards populate.
    assert evidence.freshness == "now"
    assert evidence.summary["freshnessStatus"] == "fresh"
    # Confidence is deliberately left alone; it has no server-derivable meaning.
    assert evidence.confidence is None


@pytest.mark.asyncio
async def test_get_run_evidence_preserves_component_supplied_freshness(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    """A component-supplied freshness value wins over the derived one, metadata included."""
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Supplied freshness")
    db.add(
        WorkspaceEvidenceSource(
            run_id=run.id,
            name="Quarterly report",
            source_type="document",
            freshness="2026-01-01",
            metadata_json={"freshnessScore": 42.0, "freshnessStatus": "stale"},
        )
    )
    await db.commit()

    evidence = await WorkspaceRunService.get_run_evidence(db, user, run.id)

    source = evidence.evidence_sources[0]
    assert source.freshness == "2026-01-01"
    # Also covers the sanitizer allowlist: component-supplied freshness metadata must not be dropped.
    assert source.metadata_["freshnessScore"] == 42.0
    assert source.metadata_["freshnessStatus"] == "stale"
    assert evidence.freshness == "2026-01-01"


@pytest.mark.asyncio
async def test_list_evidence_scopes_filters_by_current_user_and_tenant_permission(
    db: AsyncSession, user: User, foreign_user: User, flow: Flow
) -> None:
    object.__setattr__(user, "tenant_id", "tenant-allowed")
    allowed_user_scope = WorkspaceEvidenceScope(
        flow_id=flow.id,
        user_id=user.id,
        tenant_id="tenant-allowed",
        scope="allowed-user-scope",
    )
    allowed_shared_scope = WorkspaceEvidenceScope(
        flow_id=flow.id,
        user_id=None,
        tenant_id="tenant-allowed",
        scope="allowed-shared-scope",
    )
    db.add(allowed_user_scope)
    db.add(allowed_shared_scope)
    db.add(
        WorkspaceEvidenceScope(
            flow_id=flow.id,
            user_id=foreign_user.id,
            tenant_id="tenant-allowed",
            scope="foreign-user-scope",
        )
    )
    db.add(
        WorkspaceEvidenceScope(
            flow_id=flow.id,
            user_id=user.id,
            tenant_id="tenant-denied",
            scope="denied-tenant-scope",
        )
    )
    await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Allowed run scope",
        tenant_id="tenant-allowed",
    )
    allowed_run = (await db.exec(select(WorkspaceRun).where(WorkspaceRun.title == "Allowed run scope"))).one()
    allowed_run.scope = "run-scope"
    await _create_run(
        db,
        flow_id=flow.id,
        created_by=foreign_user.id,
        title="Foreign run scope",
        tenant_id="tenant-allowed",
    )
    foreign_run = (await db.exec(select(WorkspaceRun).where(WorkspaceRun.title == "Foreign run scope"))).one()
    foreign_run.scope = "foreign-run-scope"
    db.add(allowed_run)
    db.add(foreign_run)
    await db.commit()

    scopes = await WorkspaceRunService.list_evidence_scopes(db, user, flow.id, tenant_id="tenant-allowed")
    denied_scopes = await WorkspaceRunService.list_evidence_scopes(db, user, flow.id, tenant_id="tenant-denied")

    assert [(item.scope, item.id, item.tenant_id, item.run_count, item.disabled) for item in scopes.items] == [
        ("allowed-shared-scope", allowed_shared_scope.id, "tenant-allowed", 0, False),
        ("allowed-user-scope", allowed_user_scope.id, "tenant-allowed", 0, False),
        ("run-scope", None, "tenant-allowed", 1, True),
    ]
    selectable_items = [item for item in scopes.items if not item.disabled]
    selectable_scope_ids = [item.id for item in selectable_items]
    assert selectable_scope_ids == [allowed_shared_scope.id, allowed_user_scope.id]
    assert all(isinstance(scope_id, UUID) for scope_id in selectable_scope_ids)
    assert all(item.scope for item in selectable_items)
    assert scopes.items[-1].disabled_reason == (
        "This evidence scope cannot be selected because it has no persisted UUID id."
    )
    assert denied_scopes.items == []


@pytest.mark.asyncio
async def test_list_evidence_scopes_can_list_owned_scopes_without_flow_filter(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    other_flow = await _create_flow(db, user, name="other-workspace-flow")

    first_run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="First scoped run",
        tenant_id="tenant-allowed",
    )
    first_run.scope = "first-scope"
    second_run = await _create_run(
        db,
        flow_id=other_flow.id,
        created_by=user.id,
        title="Second scoped run",
        tenant_id="tenant-allowed",
    )
    second_run.scope = "second-scope"
    db.add(first_run)
    db.add(second_run)
    await db.commit()

    scopes = await WorkspaceRunService.list_evidence_scopes(db, user, tenant_id="tenant-allowed")

    assert [(item.scope, item.id, item.tenant_id, item.run_count, item.disabled) for item in scopes.items] == [
        ("first-scope", None, "tenant-allowed", 1, True),
        ("second-scope", None, "tenant-allowed", 1, True),
    ]


@pytest.mark.asyncio
async def test_get_run_evidence_enforces_run_access(
    db: AsyncSession, user: User, foreign_user: User, foreign_flow: Flow
) -> None:
    foreign_run = await _create_run(
        db,
        flow_id=foreign_flow.id,
        created_by=foreign_user.id,
        title="Foreign evidence run",
    )
    db.add(WorkspaceEvidenceSource(run_id=foreign_run.id, name="Hidden", source_type="document"))
    await db.commit()

    await _assert_not_found(WorkspaceRunService.get_run_evidence(db, user, foreign_run.id))


@pytest.mark.asyncio
async def test_list_run_messages_returns_empty_for_run_without_session(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="No session", session_id="")

    response = await WorkspaceRunService.list_run_messages(db, user, run.id)

    assert response.model_dump(mode="json") == {"items": [], "next_cursor": None}


@pytest.mark.asyncio
async def test_list_run_messages_filters_by_run_flow_and_session_and_maps_actor(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Message run", session_id="run-session")
    now = datetime.now(timezone.utc)
    user_message = await _create_message(
        db, flow_id=flow.id, session_id="run-session", text="Start", timestamp=now, sender="User", sender_name="Ada"
    )
    assistant_message = await _create_message(
        db,
        flow_id=flow.id,
        session_id="run-session",
        text="Done",
        timestamp=now + timedelta(seconds=1),
        sender="Machine",
        sender_name="Workspace Agent",
    )
    tool_message = await _create_message(
        db,
        flow_id=flow.id,
        session_id="run-session",
        text="Tool output",
        timestamp=now + timedelta(seconds=2),
        sender="Tool",
        sender_name="Search",
    )
    await _create_message(db, flow_id=flow.id, session_id="other-session", text="Wrong session")
    await _create_message(db, flow_id=uuid4(), session_id="run-session", text="Wrong flow")

    response = await WorkspaceRunService.list_run_messages(db, user, run.id)

    assert [item.id for item in response.items] == [user_message.id, assistant_message.id, tool_message.id]
    assert [item.actor for item in response.items] == ["user", "assistant", "tool"]
    assert response.items[0].sender == "User"
    assert response.items[0].sender_name == "Ada"
    assert response.next_cursor is None


@pytest.mark.asyncio
async def test_list_run_messages_uses_causal_order_with_same_second_timestamp_precision(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Causal order", session_id="causal")
    base_time = datetime(2026, 6, 10, 20, 49, 46, tzinfo=timezone.utc)
    assistant_message = await _create_message(
        db,
        flow_id=flow.id,
        session_id="causal",
        text="Q3 revenue improved because renewals recovered.",
        timestamp=base_time,
        sender="assistant",
        sender_name="assistant",
    )
    user_message = await _create_message(
        db,
        flow_id=flow.id,
        session_id="causal",
        text="What changed in Q3 revenue?",
        timestamp=base_time + timedelta(microseconds=403297),
        sender="User",
        sender_name="User",
        session_metadata={"workspace_run_id": str(run.id), "user_id": str(user.id)},
    )
    next_user_message = await _create_message(
        db,
        flow_id=flow.id,
        session_id="causal",
        text="What about churn?",
        timestamp=base_time + timedelta(seconds=1),
        sender="User",
        sender_name="User",
        session_metadata={"workspace_run_id": str(run.id), "user_id": str(user.id)},
    )

    response = await WorkspaceRunService.list_run_messages(db, user, run.id)

    assert [item.id for item in response.items] == [user_message.id, assistant_message.id, next_user_message.id]


@pytest.mark.asyncio
async def test_list_run_messages_paginates_with_timestamp_cursor(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Paged messages", session_id="paged")
    now = datetime.now(timezone.utc)
    first = await _create_message(db, flow_id=flow.id, session_id="paged", text="First", timestamp=now)
    second = await _create_message(
        db, flow_id=flow.id, session_id="paged", text="Second", timestamp=now + timedelta(seconds=1)
    )
    third = await _create_message(
        db, flow_id=flow.id, session_id="paged", text="Third", timestamp=now + timedelta(seconds=2)
    )

    first_page = await WorkspaceRunService.list_run_messages(db, user, run.id, limit=2)
    second_page = await WorkspaceRunService.list_run_messages(db, user, run.id, limit=2, cursor=first_page.next_cursor)

    assert [item.id for item in first_page.items] == [first.id, second.id]
    assert first_page.next_cursor is not None
    assert [item.id for item in second_page.items] == [third.id]
    assert second_page.next_cursor is None


@pytest.mark.asyncio
async def test_list_run_messages_rejects_unknown_order_by(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Invalid order", session_id="ordered")

    with pytest.raises(HTTPException) as exc_info:
        await WorkspaceRunService.list_run_messages(db, user, run.id, order_by="sender")

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail == "Invalid order_by value. Allowed: timestamp"


@pytest.mark.asyncio
async def test_list_run_messages_rejects_malformed_cursor(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Bad cursor", session_id="cursor")

    with pytest.raises(HTTPException) as exc_info:
        await WorkspaceRunService.list_run_messages(db, user, run.id, cursor="not-a-cursor")

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "Invalid cursor"


@pytest.mark.asyncio
async def test_list_run_messages_caps_direct_service_limit(
    db: AsyncSession, user: User, flow: Flow, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Limit cap", session_id="cap")
    original_exec = db.exec
    captured_statements = []

    async def exec_spy(statement, *args, **kwargs):
        captured_statements.append(statement)
        return await original_exec(statement, *args, **kwargs)

    monkeypatch.setattr(db, "exec", exec_spy)

    await WorkspaceRunService.list_run_messages(db, user, run.id, limit=500)

    list_sql = str(captured_statements[-1].compile(compile_kwargs={"literal_binds": True}))
    assert "LIMIT 101" in list_sql


@pytest.mark.asyncio
async def test_stream_run_events_starts_with_run_created_and_normalizes_existing_events(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Streamed run",
        status=WorkspaceRunStatus.RUNNING,
    )
    session_event = WorkspaceRunEvent(
        run_id=run.id,
        sequence=1,
        event_type="session_promoted",
        actor="system",
        summary="Session promoted",
        payload_json={"session_id": run.session_id},
    )
    event = WorkspaceRunEvent(
        run_id=run.id,
        sequence=2,
        event_type="stage.updated",
        actor="assistant",
        summary="Planning started",
        payload_json={"stage": "plan"},
    )
    db.add(session_event)
    db.add(event)
    await db.commit()
    await db.refresh(event)

    generator = WorkspaceRunService.stream_run_events(session=db, run=run)
    run_created = await anext(generator)
    session_promoted = await anext(generator)
    stage_updated = await anext(generator)

    run_created_payload = json.loads(run_created["data"])
    session_promoted_payload = json.loads(session_promoted["data"])
    stage_updated_payload = json.loads(stage_updated["data"])

    assert run_created["event"] == "run.created"
    assert run_created_payload["event"] == "run.created"
    assert run_created_payload["run_id"] == str(run.id)
    assert run_created_payload["payload"]["title"] == "Streamed run"
    assert session_promoted["event"] == "session.promoted"
    assert session_promoted_payload["event"] == "session.promoted"
    assert session_promoted_payload["run_id"] == str(run.id)
    assert session_promoted_payload["payload"]["event_type"] == "session_promoted"
    assert "original_event" not in session_promoted_payload["payload"]
    assert stage_updated["event"] == "run.stage.updated"
    assert stage_updated_payload["event"] == "run.stage.updated"
    assert stage_updated_payload["run_id"] == str(run.id)
    assert stage_updated_payload["payload"]["payload"] == {"stage": "plan"}


@pytest.mark.asyncio
async def test_stream_run_events_replays_session_renamed_as_reducer_compatible_event(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Generated Session Title",
        status=WorkspaceRunStatus.RUNNING,
    )
    renamed_event = WorkspaceRunEvent(
        run_id=run.id,
        sequence=1,
        event_type="session.renamed",
        actor="assistant",
        summary="Session title generated",
        payload_json={
            "session": {
                "id": run.session_id,
                "title": "Generated Session Title",
                "runId": str(run.id),
            },
            "source": "ai",
            "model": {"provider": "openai", "name": "gpt-test"},
        },
    )
    db.add(renamed_event)
    await db.commit()

    generator = WorkspaceRunService.stream_run_events(session=db, run=run)
    await anext(generator)
    session_renamed = await anext(generator)
    payload = json.loads(session_renamed["data"])

    assert session_renamed["event"] == "session.renamed"
    assert payload["event"] == "session.renamed"
    assert payload["run_id"] == str(run.id)
    assert payload["payload"]["session"]["id"] == run.session_id
    assert payload["payload"]["session"]["title"] == "Generated Session Title"
    assert payload["payload"]["session"]["runId"] == str(run.id)
    assert payload["payload"]["session"]["status"] == WorkspaceRunStatus.RUNNING.value
    assert payload["payload"]["session"]["timeLabel"]
    assert payload["payload"]["source"] == "ai"
    assert payload["payload"]["model"] == {"provider": "openai", "name": "gpt-test"}
    assert "payload" not in payload["payload"].get("payload", {})


@pytest.mark.asyncio
async def test_stream_run_events_skips_stale_ai_session_renamed_after_manual_title(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Manual Session Title",
        status=WorkspaceRunStatus.RUNNING,
    )
    run.metadata_json = {
        "display_title": "Manual Session Title",
        "display_title_source": "manual",
    }
    stale_renamed_event = WorkspaceRunEvent(
        run_id=run.id,
        sequence=1,
        event_type="session.renamed",
        actor="assistant",
        summary="Session title generated",
        payload_json={
            "session": {
                "id": run.session_id,
                "title": "Generated Session Title",
                "runId": str(run.id),
            },
            "source": "ai",
        },
    )
    db.add(run)
    db.add(stale_renamed_event)
    await db.commit()
    await db.refresh(run)

    generator = WorkspaceRunService.stream_run_events(session=db, run=run)
    run_created = json.loads((await anext(generator))["data"])

    assert run_created["payload"]["title"] == "Manual Session Title"
    with pytest.raises(StopAsyncIteration):
        await anext(generator)


@pytest.mark.asyncio
async def test_stream_run_events_skips_ai_session_renamed_when_manual_source_is_current(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Same Visible Title",
        status=WorkspaceRunStatus.RUNNING,
    )
    run.metadata_json = {
        "display_title": "Same Visible Title",
        "display_title_source": "manual",
    }
    stale_ai_event = WorkspaceRunEvent(
        run_id=run.id,
        sequence=1,
        event_type="session.renamed",
        payload_json={
            "session": {
                "id": run.session_id,
                "title": "Same Visible Title",
                "runId": str(run.id),
            },
            "source": "ai",
        },
    )
    db.add(run)
    db.add(stale_ai_event)
    await db.commit()
    await db.refresh(run)

    generator = WorkspaceRunService.stream_run_events(session=db, run=run)
    await anext(generator)

    with pytest.raises(StopAsyncIteration):
        await anext(generator)


@pytest.mark.asyncio
async def test_stream_run_events_response_verifies_ownership_before_returning_response(
    db: AsyncSession, user: User, foreign_user: User, flow: Flow
) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=foreign_user.id, title="Foreign run")

    await _assert_not_found(WorkspaceRunService.stream_run_events_response(db, user, run.id))


@pytest.mark.asyncio
async def test_stream_run_events_redacts_sensitive_payloads(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Secret stream",
        status=WorkspaceRunStatus.RUNNING,
    )
    run.metadata_json = {
        "scope_locked": True,
        "scopeLocked": True,
        "pinned": True,
        "api_key": "sk-test",
        "credentials": {"username": "ada", "password": "pw-test"},
        "privatePrompt": "private instructions",
        "hiddenReasoning": "chain of thought",
        "rawToolPayload": {"query": "secret"},
        "prompt": "raw prompt metadata",
        "output": "raw output metadata",
        "rawPromptMetadata": {"messages": ["private prompt"]},
        "rawOutputMetadata": {"text": "private output"},
        "nested": {"safe": "value", "secret": "nested-secret"},
    }
    event = WorkspaceRunEvent(
        run_id=run.id,
        sequence=1,
        event_type="message.created",
        payload_json={
            "token": "tok-test",
            "nested": {"raw_tool_input": {"query": "secret"}, "safe": "value"},
            "items": [{"password": "pw-test"}],
        },
    )
    db.add(run)
    db.add(event)
    await db.commit()
    await db.refresh(run)

    generator = WorkspaceRunService.stream_run_events(session=db, run=run)
    run_created = json.loads((await anext(generator))["data"])
    message_created = json.loads((await anext(generator))["data"])

    assert run_created["payload"]["metadata"] == {
        "scope_locked": True,
        "scopeLocked": True,
        "pinned": True,
        "nested": {"safe": "value"},
    }
    event_payload = message_created["payload"]["payload"]
    assert event_payload["token"] == "[REDACTED]"  # noqa: S105
    assert event_payload["nested"]["raw_tool_input"] == "[REDACTED]"
    assert event_payload["nested"]["safe"] == "value"
    assert event_payload["items"][0]["password"] == "[REDACTED]"  # noqa: S105


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"delta": "hello"}, "hello"),
        ({"chunk": " world"}, " world"),
        ({"token": "!"}, "!"),
        ({"text": "answer"}, "answer"),
        ({"content": "renderable"}, "renderable"),
        ({"message": "assistant text"}, "assistant text"),
        ("bare string", None),
        ({"delta": {"text": "nested control text"}}, None),
        ({"content": [{"text": "tool payload text"}]}, None),
        ({"message": {"text": "agent step text"}}, None),
        ({"delta": ""}, None),
    ],
)
def test_extract_text_delta_only_accepts_direct_natural_language_fields(payload: object, expected: str | None) -> None:
    assert WorkspaceRunService._extract_text_delta(payload) == expected


@pytest.mark.asyncio
async def test_add_message_agent_steps_without_persisted_message_emits_trace_event_only(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Agent steps stream",
        status=WorkspaceRunStatus.RUNNING,
        session_id="agent-steps-session",
    )
    payload = {
        "id": str(uuid4()),
        "message": {"type": "agent_steps", "steps": [{"tool": "search", "status": "started"}]},
        "content": [{"type": "tool_call", "name": "search"}],
        "properties": {"source": "agent_steps"},
        "rawToolInput": {"api_key": "sk-test", "query": "private query"},
    }

    envelopes = [
        envelope async for envelope in WorkspaceRunService._build_message_envelopes_from_add_message(db, run, payload)
    ]
    persisted_events = (
        await db.exec(
            select(WorkspaceRunEvent).where(WorkspaceRunEvent.run_id == run.id).order_by(WorkspaceRunEvent.sequence)
        )
    ).all()
    persisted_messages = (
        await db.exec(
            select(MessageTable).where(MessageTable.flow_id == flow.id).where(MessageTable.session_id == run.session_id)
        )
    ).all()

    assert [envelope["event"] for envelope in envelopes] == ["trace.event.created"]
    assert persisted_messages == []
    assert [event.event_type for event in persisted_events] == ["trace.event.created"]
    raw_event = persisted_events[0].payload_json["raw_event"]
    assert raw_event["message"] == payload["message"]
    assert raw_event["rawToolInput"] == "[REDACTED]"


def test_redact_workspace_event_payload_masks_sensitive_keys_recursively() -> None:
    payload = {
        "safe": "value",
        "credentials": {"username": "ada", "password": "pw"},
        "privatePrompt": "hidden",
        "rawToolOutput": "raw",
        "children": [{"apiKey": "key", "note": "ok"}],
    }

    assert redact_workspace_event_payload(payload) == {
        "safe": "value",
        "credentials": "[REDACTED]",
        "privatePrompt": "[REDACTED]",
        "rawToolOutput": "[REDACTED]",
        "children": [{"apiKey": "[REDACTED]", "note": "ok"}],
    }


async def _create_approval(
    db: AsyncSession,
    *,
    run_id: UUID,
    title: str = "Approve external action",
    status: str = "PENDING",
) -> WorkspaceApprovalRequest:
    approval = WorkspaceApprovalRequest(run_id=run_id, title=title, status=status)
    db.add(approval)
    await db.commit()
    await db.refresh(approval)
    return approval


@pytest.mark.asyncio
async def test_list_run_approvals_returns_empty_list(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="No approvals")

    response = await WorkspaceRunService.list_run_approvals(db, user, run.id)

    assert response.items == []


@pytest.mark.asyncio
async def test_list_run_approvals_returns_current_users_approvals(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Visible approvals")
    approval = await _create_approval(db, run_id=run.id)

    response = await WorkspaceRunService.list_run_approvals(db, user, run.id)

    assert [item.id for item in response.items] == [approval.id]


@pytest.mark.asyncio
async def test_list_run_approvals_hides_foreign_run_approvals(
    db: AsyncSession, user: User, foreign_user: User, flow: Flow
) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=foreign_user.id, title="Foreign approvals")
    await _create_approval(db, run_id=run.id)

    await _assert_not_found(WorkspaceRunService.list_run_approvals(db, user, run.id))


@pytest.mark.parametrize(
    ("action", "expected_status"),
    [("approve", "APPROVED"), ("deny", "DENIED"), ("review", "REVIEWED")],
)
@pytest.mark.asyncio
async def test_resolve_approval_persists_resolution_and_audit_event(
    db: AsyncSession, user: User, flow: Flow, action: str, expected_status: str
) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title=f"{action} approval")
    approval = await _create_approval(db, run_id=run.id)

    response = await WorkspaceRunService.resolve_approval(
        db, user, approval.id, WorkspaceApprovalRequestResolve(action=action, comment="Reviewed by owner")
    )

    assert response.status == expected_status
    assert response.resolved_by == user.id
    assert response.resolved_at is not None
    assert response.resolution_comment == "Reviewed by owner"
    event = (await db.exec(select(WorkspaceRunEvent).where(WorkspaceRunEvent.run_id == run.id))).one()
    assert event.event_type == "approval.resolved"
    assert event.payload_json == {
        "approval_id": str(approval.id),
        "action": action,
        "status": expected_status,
        "resolved_by": str(user.id),
        "comment": "Reviewed by owner",
    }


@pytest.mark.asyncio
async def test_resolve_approval_allows_current_user_shared_run(db: AsyncSession, user: User, public_flow: Flow) -> None:
    shared_run = await WorkspaceRunService.create_shared_run(
        db,
        user,
        public_flow.id,
        WorkspaceRunCreate(title="Shared approval run", initial_message="Approve shared action"),
    )
    approval = await _create_approval(db, run_id=shared_run.id)

    response = await WorkspaceRunService.resolve_approval(
        db, user, approval.id, WorkspaceApprovalRequestResolve(action="approve", comment="Shared approved")
    )

    assert response.status == "APPROVED"
    assert response.resolved_by == user.id
    event = (
        await db.exec(
            select(WorkspaceRunEvent)
            .where(WorkspaceRunEvent.run_id == shared_run.id)
            .where(WorkspaceRunEvent.event_type == "approval.resolved")
        )
    ).one()
    assert event.payload_json == {
        "approval_id": str(approval.id),
        "action": "approve",
        "status": "APPROVED",
        "resolved_by": str(user.id),
        "comment": "Shared approved",
    }


@pytest.mark.asyncio
async def test_resolve_approval_hides_cross_user_shared_approval(
    db: AsyncSession, user: User, foreign_user: User, public_flow: Flow
) -> None:
    foreign_shared_run = await WorkspaceRunService.create_shared_run(
        db,
        foreign_user,
        public_flow.id,
        WorkspaceRunCreate(title="Foreign shared approval run", initial_message="Do not leak"),
    )
    approval = await _create_approval(db, run_id=foreign_shared_run.id)

    await _assert_not_found(
        WorkspaceRunService.resolve_approval(
            db, user, approval.id, WorkspaceApprovalRequestResolve(action="approve", comment="Should not work")
        )
    )
    await db.refresh(approval)
    assert approval.status == "PENDING"


@pytest.mark.asyncio
async def test_resolve_approval_unblocks_blocked_run_after_last_pending_approval(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    run = await _create_run(
        db, flow_id=flow.id, created_by=user.id, title="Blocked approval", status=WorkspaceRunStatus.BLOCKED
    )
    approval = await _create_approval(db, run_id=run.id)

    await WorkspaceRunService.resolve_approval(db, user, approval.id, WorkspaceApprovalRequestResolve(action="approve"))

    await db.refresh(run)
    assert run.status == WorkspaceRunStatus.RUNNING
    events = (
        await db.exec(
            select(WorkspaceRunEvent).where(WorkspaceRunEvent.run_id == run.id).order_by(WorkspaceRunEvent.sequence)
        )
    ).all()
    assert [(event.sequence, event.event_type) for event in events] == [
        (1, "approval.resolved"),
        (2, "run.status.updated"),
    ]
    assert events[1].payload_json == {"previous_status": "BLOCKED", "status": "RUNNING"}


@pytest.mark.asyncio
async def test_resolve_approval_hides_foreign_approval(
    db: AsyncSession, user: User, foreign_user: User, flow: Flow
) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=foreign_user.id, title="Foreign approval")
    approval = await _create_approval(db, run_id=run.id)

    await _assert_not_found(
        WorkspaceRunService.resolve_approval(db, user, approval.id, WorkspaceApprovalRequestResolve(action="approve"))
    )


def test_workspace_attachment_filename_sanitization_removes_path_segments() -> None:
    from langflow.services.workspace.attachments import sanitize_workspace_attachment_filename

    assert sanitize_workspace_attachment_filename("../evil.txt", b"payload") == "evil.txt"
    assert sanitize_workspace_attachment_filename(r"C:\\temp\\safe.txt", b"payload") == "safe.txt"


def test_workspace_attachment_filename_sanitization_uses_hash_fallback() -> None:
    from hashlib import sha256

    from langflow.services.workspace.attachments import sanitize_workspace_attachment_filename

    content = b"payload"
    assert sanitize_workspace_attachment_filename("..", content) == sha256(content).hexdigest()


async def test_session_title_generation_updates_first_user_message(
    db: AsyncSession, user: User, flow: Flow, monkeypatch
) -> None:
    from langflow.services.workspace.session_title_generation import WorkspaceSessionTitleGenerationService

    run = await _create_run(
        db, flow_id=flow.id, created_by=user.id, title="Default Session", session_id="title-session"
    )
    message = await _create_message(db, flow_id=flow.id, session_id=run.session_id, text="Help me plan a launch")

    monkeypatch.setattr(
        WorkspaceSessionTitleGenerationService, "_find_available_model", lambda **_: {"name": "test-model"}
    )

    async def _fake_invoke(_llm, _text, **_kwargs):
        return "Launch Plan"

    monkeypatch.setattr(WorkspaceSessionTitleGenerationService, "_invoke_llm", _fake_invoke)
    monkeypatch.setattr("langflow.services.workspace.session_title_generation.get_llm", lambda **_: object())

    result = await WorkspaceSessionTitleGenerationService.generate_for_first_user_message(
        session=db,
        current_user=user,
        run=run,
        first_user_message=message,
        request=WorkspaceSessionDisplayTitleGenerationRequest(enabled=True, provider="test", name="test-model"),
    )

    assert result.status == "updated"
    assert result.title == "Launch Plan"
    await db.refresh(run)
    assert run.session_id == "title-session"
    assert run.title == "Launch Plan"
    assert run.metadata_json["display_title_source"] == "ai"
    assert run.metadata_json["display_title_generation_message_id"] == str(message.id)


async def test_session_title_generation_skips_second_session_user_message_without_workspace_run_id(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    from langflow.services.workspace.session_title_generation import WorkspaceSessionTitleGenerationService

    run = await _create_run(
        db, flow_id=flow.id, created_by=user.id, title="Default Session", session_id="title-session"
    )
    await _create_message(
        db,
        flow_id=flow.id,
        session_id=run.session_id,
        text="Earlier prompt",
        timestamp=datetime.now(timezone.utc) - timedelta(minutes=1),
        session_metadata={"user_id": str(user.id)},
    )
    message = await _create_message(
        db,
        flow_id=flow.id,
        session_id=run.session_id,
        text="Later prompt",
        session_metadata={"workspace_run_id": str(run.id), "user_id": str(user.id)},
    )

    assert not await WorkspaceSessionTitleGenerationService._is_first_user_message(db, run, message, user)


@pytest.mark.parametrize(("sender", "sender_name"), [("user", "Someone"), ("Assistant", "Human")])
async def test_session_title_generation_counts_user_actor_aliases_as_prior_user_messages(
    db: AsyncSession, user: User, flow: Flow, sender: str, sender_name: str
) -> None:
    from langflow.services.workspace.session_title_generation import WorkspaceSessionTitleGenerationService

    run = await _create_run(
        db, flow_id=flow.id, created_by=user.id, title="Default Session", session_id="alias-session"
    )
    await _create_message(
        db,
        flow_id=flow.id,
        session_id=run.session_id,
        text="Earlier prompt",
        sender=sender,
        sender_name=sender_name,
        timestamp=datetime.now(timezone.utc) - timedelta(minutes=1),
    )
    message = await _create_message(db, flow_id=flow.id, session_id=run.session_id, text="Later prompt")

    assert not await WorkspaceSessionTitleGenerationService._is_first_user_message(db, run, message, user)


async def test_session_title_generation_ignores_prior_assistant_and_tool_messages(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    from langflow.services.workspace.session_title_generation import WorkspaceSessionTitleGenerationService

    run = await _create_run(
        db, flow_id=flow.id, created_by=user.id, title="Default Session", session_id="assistant-session"
    )
    earlier = datetime.now(timezone.utc) - timedelta(minutes=1)
    await _create_message(
        db,
        flow_id=flow.id,
        session_id=run.session_id,
        text="Assistant",
        sender="Machine",
        sender_name="Assistant",
        timestamp=earlier,
    )
    await _create_message(
        db,
        flow_id=flow.id,
        session_id=run.session_id,
        text="Tool",
        sender="Tool",
        sender_name="Tool",
        timestamp=earlier,
    )
    message = await _create_message(db, flow_id=flow.id, session_id=run.session_id, text="First user prompt")

    assert await WorkspaceSessionTitleGenerationService._is_first_user_message(db, run, message, user)


async def test_session_title_generation_ignores_prior_message_for_different_explicit_user(
    db: AsyncSession, user: User, foreign_user: User, flow: Flow
) -> None:
    from langflow.services.workspace.session_title_generation import WorkspaceSessionTitleGenerationService

    run = await _create_run(
        db, flow_id=flow.id, created_by=user.id, title="Default Session", session_id="shared-session"
    )
    await _create_message(
        db,
        flow_id=flow.id,
        session_id=run.session_id,
        text="Foreign user's prompt",
        timestamp=datetime.now(timezone.utc) - timedelta(minutes=1),
        session_metadata={"user_id": str(foreign_user.id)},
    )
    message = await _create_message(
        db,
        flow_id=flow.id,
        session_id=run.session_id,
        text="Current user's first prompt",
        session_metadata={"user_id": str(user.id)},
    )

    assert await WorkspaceSessionTitleGenerationService._is_first_user_message(db, run, message, user)


async def test_session_title_generation_workspace_run_id_mismatch_does_not_make_session_new(
    db: AsyncSession, user: User, flow: Flow
) -> None:
    from langflow.services.workspace.session_title_generation import WorkspaceSessionTitleGenerationService

    old_run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Old", session_id="continued-session")
    run = await _create_run(
        db, flow_id=flow.id, created_by=user.id, title="Default Session", session_id="continued-session"
    )
    await _create_message(
        db,
        flow_id=flow.id,
        session_id=run.session_id,
        text="Earlier prompt from old run",
        timestamp=datetime.now(timezone.utc) - timedelta(minutes=1),
        session_metadata={"workspace_run_id": str(old_run.id), "user_id": str(user.id)},
    )
    message = await _create_message(
        db,
        flow_id=flow.id,
        session_id=run.session_id,
        text="Later prompt in new run",
        session_metadata={"workspace_run_id": str(run.id), "user_id": str(user.id)},
    )

    assert not await WorkspaceSessionTitleGenerationService._is_first_user_message(db, run, message, user)


async def test_session_title_generation_ignores_later_user_messages(db: AsyncSession, user: User, flow: Flow) -> None:
    from langflow.services.workspace.session_title_generation import WorkspaceSessionTitleGenerationService

    run = await _create_run(
        db, flow_id=flow.id, created_by=user.id, title="Default Session", session_id="later-session"
    )
    message = await _create_message(
        db,
        flow_id=flow.id,
        session_id=run.session_id,
        text="Current prompt",
        timestamp=datetime.now(timezone.utc),
    )
    await _create_message(
        db,
        flow_id=flow.id,
        session_id=run.session_id,
        text="Future prompt",
        timestamp=datetime.now(timezone.utc) + timedelta(minutes=1),
    )

    assert await WorkspaceSessionTitleGenerationService._is_first_user_message(db, run, message, user)


def test_workspace_run_message_create_accepts_session_display_title_generation() -> None:
    payload = {
        "text": "hello",
        "sessionDisplayTitleGeneration": {"enabled": True, "provider": "OpenAI", "name": "gpt-4o-mini"},
    }

    message = WorkspaceRunMessageCreate.model_validate(payload)

    assert message.text == "hello"
    assert message.session_display_title_generation == WorkspaceSessionDisplayTitleGenerationRequest(
        enabled=True, provider="OpenAI", name="gpt-4o-mini"
    )


def test_workspace_run_message_create_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        WorkspaceRunMessageCreate.model_validate({"text": "hello", "displayName": "Wrong"})


def test_workspace_run_message_create_allows_missing_title_generation_provider_and_name() -> None:
    message = WorkspaceRunMessageCreate.model_validate(
        {"text": "hello", "sessionDisplayTitleGeneration": {"enabled": True}}
    )

    assert message.session_display_title_generation == WorkspaceSessionDisplayTitleGenerationRequest(enabled=True)


class _FakeTitleLLM:
    def __init__(self, title: str):
        self.title = title

    async def ainvoke(self, _messages: list[object]) -> str:
        return self.title


def _patch_title_generation_model(
    monkeypatch: pytest.MonkeyPatch, *, provider: str = "OpenAI", name: str = "gpt-4o-mini", title: str = "Launch Plan"
) -> None:
    monkeypatch.setattr(
        "langflow.services.workspace.session_title_generation.get_language_model_options",
        lambda **_: [{"provider": provider, "name": name}],
    )
    monkeypatch.setattr(
        "langflow.services.workspace.session_title_generation.get_llm",
        lambda **_: _FakeTitleLLM(title),
    )


async def _generate_title_for_message(
    db: AsyncSession,
    user: User,
    run: WorkspaceRun,
    message: MessageTable,
    request: WorkspaceSessionDisplayTitleGenerationRequest | None,
) -> Any:
    from langflow.services.workspace.session_title_generation import WorkspaceSessionTitleGenerationService

    return await WorkspaceSessionTitleGenerationService.generate_for_first_user_message(
        session=db,
        current_user=user,
        run=run,
        first_user_message=message,
        request=request,
    )


async def test_session_title_generation_success_updates_run_metadata_and_appends_rename_event(
    db: AsyncSession, user: User, flow: Flow, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_title_generation_model(monkeypatch, title='"**Launch Plan!**"')
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Default Session", session_id="ai-title")
    message = await _create_message(db, flow_id=flow.id, session_id=run.session_id, text="Help me plan a launch")

    result = await _generate_title_for_message(
        db,
        user,
        run,
        message,
        WorkspaceSessionDisplayTitleGenerationRequest(enabled=True, provider="OpenAI", name="gpt-4o-mini"),
    )

    assert result.status == "updated"
    assert result.title == "Launch Plan"
    await db.refresh(run)
    assert run.title == "Launch Plan"
    assert run.metadata_json["display_title"] == "Launch Plan"
    assert run.metadata_json["display_title_source"] == "ai"
    assert run.metadata_json["display_title_model"] == {"provider": "OpenAI", "name": "gpt-4o-mini"}
    assert run.metadata_json["display_title_generated_at"]
    assert run.metadata_json["display_title_generation_attempted_at"]
    assert run.metadata_json["display_title_generation_message_id"] == str(message.id)
    event = (await db.exec(select(WorkspaceRunEvent).where(WorkspaceRunEvent.run_id == run.id))).one()
    assert event.event_type == "session.renamed"
    assert event.payload_json["session"]["title"] == "Launch Plan"
    assert event.payload_json["source"] == "ai"
    assert event.payload_json["model"] == {"provider": "OpenAI", "name": "gpt-4o-mini"}


@pytest.mark.parametrize(
    ("request", "metadata_json", "expected_reason"),
    [
        (None, None, "disabled"),
        (
            WorkspaceSessionDisplayTitleGenerationRequest(enabled=False, provider="OpenAI", name="gpt-4o-mini"),
            None,
            "disabled",
        ),
        (WorkspaceSessionDisplayTitleGenerationRequest(enabled=True), None, "missing_model"),
        (
            WorkspaceSessionDisplayTitleGenerationRequest(enabled=True, provider="OpenAI", name="gpt-4o-mini"),
            {"display_title": "Custom", "display_title_source": "manual"},
            "manual_title_exists",
        ),
        (
            WorkspaceSessionDisplayTitleGenerationRequest(enabled=True, provider="OpenAI", name="gpt-4o-mini"),
            {"display_title_generation_attempted_at": "2026-01-01T00:00:00+00:00"},
            "already_attempted",
        ),
    ],
)
async def test_session_title_generation_skips_disabled_missing_manual_and_already_attempted(
    db: AsyncSession,
    user: User,
    flow: Flow,
    monkeypatch: pytest.MonkeyPatch,
    request: WorkspaceSessionDisplayTitleGenerationRequest | None,
    metadata_json: dict | None,
    expected_reason: str,
) -> None:
    _patch_title_generation_model(monkeypatch)
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Default Session",
        session_id=f"skip-{expected_reason}",
        metadata_json=metadata_json,
    )
    message = await _create_message(db, flow_id=flow.id, session_id=run.session_id, text="Hello")

    result = await _generate_title_for_message(db, user, run, message, request)

    assert result.status == "skipped"
    assert result.reason == expected_reason
    await db.refresh(run)
    assert run.title == "Default Session"


async def test_session_title_generation_skips_unavailable_model(
    db: AsyncSession, user: User, flow: Flow, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "langflow.services.workspace.session_title_generation.get_language_model_options", lambda **_: []
    )
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Default Session")
    message = await _create_message(db, flow_id=flow.id, session_id=run.session_id, text="Hello")

    result = await _generate_title_for_message(
        db,
        user,
        run,
        message,
        WorkspaceSessionDisplayTitleGenerationRequest(enabled=True, provider="OpenAI", name="gpt-4o-mini"),
    )

    assert result.status == "skipped"
    assert result.reason == "model_unavailable"


async def test_session_title_generation_skips_when_prior_user_message_exists(
    db: AsyncSession, user: User, flow: Flow, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_title_generation_model(monkeypatch)
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Default Session")
    await _create_message(
        db,
        flow_id=flow.id,
        session_id=run.session_id,
        text="First",
        timestamp=datetime.now(timezone.utc) - timedelta(minutes=1),
    )
    message = await _create_message(db, flow_id=flow.id, session_id=run.session_id, text="Second")

    result = await _generate_title_for_message(
        db,
        user,
        run,
        message,
        WorkspaceSessionDisplayTitleGenerationRequest(enabled=True, provider="OpenAI", name="gpt-4o-mini"),
    )

    assert result.status == "skipped"
    assert result.reason == "not_first_user_message"


@pytest.mark.parametrize(
    "unsafe_title",
    [
        "admin@example.com",
        "+1 (415) 555-1212",
        "sk-abcdefghijklmnopqrstuvwxyz",
        "token=abc123",
        "abc123def456ghi789jkl012mno345",
        "",
    ],
)
async def test_session_title_generation_rejects_unsafe_or_empty_output(
    db: AsyncSession, user: User, flow: Flow, monkeypatch: pytest.MonkeyPatch, unsafe_title: str
) -> None:
    _patch_title_generation_model(monkeypatch, title=unsafe_title)
    run = await _create_run(
        db, flow_id=flow.id, created_by=user.id, title="Default Session", session_id=f"unsafe-{uuid4()}"
    )
    message = await _create_message(db, flow_id=flow.id, session_id=run.session_id, text="Hello")

    result = await _generate_title_for_message(
        db,
        user,
        run,
        message,
        WorkspaceSessionDisplayTitleGenerationRequest(enabled=True, provider="OpenAI", name="gpt-4o-mini"),
    )

    assert result.status == "skipped"
    assert result.reason == "unsafe_output"
    await db.refresh(run)
    assert run.title == "Default Session"
    assert run.metadata_json["display_title_generation_message_id"] == str(message.id)


def test_session_title_generation_sanitizes_markdown_quotes_punctuation_and_length() -> None:
    from langflow.services.workspace.session_title_generation import WorkspaceSessionTitleGenerationService

    assert WorkspaceSessionTitleGenerationService.sanitize_title(' "**Launch Plan!!!**" ') == "Launch Plan"
    long_title = "This title is intentionally much longer than sixty characters so it should be trimmed safely"
    sanitized = WorkspaceSessionTitleGenerationService.sanitize_title(long_title)
    assert sanitized == long_title[:60].rstrip()
    assert len(sanitized) == 60


async def test_session_title_generation_manual_override_before_write_prevents_ai_overwrite(
    db: AsyncSession, user: User, flow: Flow, monkeypatch: pytest.MonkeyPatch
) -> None:
    from langflow.services.workspace.session_title_generation import WorkspaceSessionTitleGenerationService

    _patch_title_generation_model(monkeypatch, title="AI Title")
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Default Session", session_id="manual-race")
    message = await _create_message(db, flow_id=flow.id, session_id=run.session_id, text="Hello")
    original_get_run_for_update = WorkspaceSessionTitleGenerationService._get_run_for_update

    async def _manual_before_lock(session: AsyncSession, run_id: Any) -> WorkspaceRun:
        locked_run = await original_get_run_for_update(session, run_id)
        locked_run.title = "Manual Title"
        locked_run.metadata_json = {"display_title": "Manual Title", "display_title_source": "manual"}
        session.add(locked_run)
        await session.commit()
        return locked_run

    monkeypatch.setattr(WorkspaceSessionTitleGenerationService, "_get_run_for_update", _manual_before_lock)

    result = await _generate_title_for_message(
        db,
        user,
        run,
        message,
        WorkspaceSessionDisplayTitleGenerationRequest(enabled=True, provider="OpenAI", name="gpt-4o-mini"),
    )

    assert result.status == "skipped"
    assert result.reason == "manual_title_exists"
    await db.refresh(run)
    assert run.title == "Manual Title"
    assert run.metadata_json["display_title_source"] == "manual"


async def test_session_title_generation_default_session_event_payload_marks_default(
    db: AsyncSession, user: User, flow: Flow, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_title_generation_model(monkeypatch, title="Default Flow Chat")
    run = await _create_run(
        db,
        flow_id=flow.id,
        created_by=user.id,
        title="Default Session",
        session_id=str(flow.id),
        metadata_json={"source_flow_id": str(flow.id)},
    )
    message = await _create_message(db, flow_id=flow.id, session_id=run.session_id, text="Hello")

    result = await _generate_title_for_message(
        db,
        user,
        run,
        message,
        WorkspaceSessionDisplayTitleGenerationRequest(enabled=True, provider="OpenAI", name="gpt-4o-mini"),
    )

    assert result.status == "updated"
    assert result.event.payload_json["session"]["isDefault"] is True


class _CapturingTitleLLM:
    def __init__(self, title: str = "File Analysis") -> None:
        self.title = title
        self.messages: list[object] = []

    async def ainvoke(self, messages: list[object]) -> str:
        self.messages = messages
        return self.title


async def test_session_title_generation_prompt_includes_safe_attachment_basenames() -> None:
    from langflow.services.workspace.session_title_generation import WorkspaceSessionTitleGenerationService

    llm = _CapturingTitleLLM()

    title = await WorkspaceSessionTitleGenerationService._invoke_llm(
        llm,
        "帮我看看这个文件",
        files=[
            "/tmp/uploads/sales_q2.xlsx",
            {"filename": "customer_feedback.csv", "mime_type": "text/csv"},
        ],
    )

    assert title == "File Analysis"
    human_prompt = llm.messages[1].content
    assert "User message:" in human_prompt
    assert "Attachments (2):" in human_prompt
    assert "sales_q2.xlsx" in human_prompt
    assert "customer_feedback.csv (text/csv)" in human_prompt
    assert "/tmp/uploads" not in human_prompt


async def test_session_title_generation_prompt_sanitizes_path_like_attachment_names() -> None:
    from langflow.services.workspace.session_title_generation import WorkspaceSessionTitleGenerationService

    llm = _CapturingTitleLLM()

    await WorkspaceSessionTitleGenerationService._invoke_llm(
        llm,
        "帮我看看这个文件",
        files=["../secret/sales_q2.xlsx", r"C:\\Users\\me\\customer_feedback.csv"],
    )

    human_prompt = llm.messages[1].content
    assert "sales_q2.xlsx" in human_prompt
    assert "customer_feedback.csv" in human_prompt
    assert "../secret" not in human_prompt
    assert "C:\\Users" not in human_prompt


async def test_session_title_generation_prompt_does_not_include_file_content_or_storage_urls() -> None:
    from langflow.services.workspace.session_title_generation import WorkspaceSessionTitleGenerationService

    llm = _CapturingTitleLLM()

    await WorkspaceSessionTitleGenerationService._invoke_llm(
        llm,
        "summarize this",
        files=[
            "data:application/pdf;base64,TOP_SECRET_FILE_BODY",
            "https://storage.example/signed/report-raw.pdf?token=secret-token",
            {
                "filename": "/storage/private/report.pdf",
                "mimeType": "application/pdf",
                "content": "TOP SECRET FILE BODY",
                "url": "https://storage.example/signed?token=secret-token",
                "path": "/storage/private/report.pdf",
            },
        ],
    )

    human_prompt = llm.messages[1].content
    assert "report.pdf (application/pdf)" in human_prompt
    assert "report-raw.pdf" not in human_prompt
    assert "TOP SECRET FILE BODY" not in human_prompt
    assert "TOP_SECRET_FILE_BODY" not in human_prompt
    assert "data:application/pdf" not in human_prompt
    assert "secret-token" not in human_prompt
    assert "/storage/private" not in human_prompt
    assert "storage.example" not in human_prompt


async def test_session_title_generation_prompt_preserves_workspace_upload_original_basename() -> None:
    from langflow.services.workspace.session_title_generation import WorkspaceSessionTitleGenerationService

    llm = _CapturingTitleLLM()

    await WorkspaceSessionTitleGenerationService._invoke_llm(
        llm,
        "帮我看看这个文件",
        files=[
            "flow-id/workspace-run-123e4567-e89b-12d3-a456-426614174000-2026-06-20_12-30-45_report.pdf",
            "workspace-shared-upload-2026-06-20_12-30-45_sales_q2.xlsx",
        ],
    )

    human_prompt = llm.messages[1].content
    assert "report.pdf" in human_prompt
    assert "sales_q2.xlsx" in human_prompt
    assert "workspace-run-123e4567" not in human_prompt
    assert "workspace-shared-upload" not in human_prompt


async def test_session_title_generation_prompt_redacts_sensitive_attachment_metadata() -> None:
    from langflow.services.workspace.session_title_generation import WorkspaceSessionTitleGenerationService

    llm = _CapturingTitleLLM()

    await WorkspaceSessionTitleGenerationService._invoke_llm(
        llm,
        "summarize this",
        files=[
            "sk-abcdefghijklmnopqrstuvwxyz.csv",
            "customer-admin@example.com-feedback.txt",
            {
                "filename": "report.pdf",
                "mime_type": "application/pdf; token=super-secret-token",
            },
        ],
    )

    human_prompt = llm.messages[1].content
    assert "[REDACTED].csv" in human_prompt
    assert "[REDACTED]-feedback.txt" in human_prompt
    assert "application/pdf; [REDACTED]" in human_prompt
    assert "sk-abcdefghijklmnopqrstuvwxyz" not in human_prompt
    assert "admin@example.com" not in human_prompt
    assert "super-secret-token" not in human_prompt


async def test_session_title_generation_prompt_redacts_sensitive_metadata_split_by_final_dot() -> None:
    from langflow.services.workspace.session_title_generation import WorkspaceSessionTitleGenerationService

    llm = _CapturingTitleLLM()

    await WorkspaceSessionTitleGenerationService._invoke_llm(
        llm,
        "summarize this",
        files=[
            "customer-admin@example.com",
            "report.sk-abcdefghijklmnopqrstuvwxyz",
        ],
    )

    human_prompt = llm.messages[1].content
    assert "[REDACTED]" in human_prompt
    assert "customer-admin@example.com" not in human_prompt
    assert "admin@example.com" not in human_prompt
    assert "sk-abcdefghijklmnopqrstuvwxyz" not in human_prompt


async def test_session_title_generation_prompt_without_files_keeps_existing_user_text_behavior() -> None:
    from langflow.services.workspace.session_title_generation import WorkspaceSessionTitleGenerationService

    llm = _CapturingTitleLLM("Launch Plan")

    title = await WorkspaceSessionTitleGenerationService._invoke_llm(llm, "Help me plan a launch")

    assert title == "Launch Plan"
    assert llm.messages[1].content == "Help me plan a launch"

@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("statuses", "expected_status", "expected_passed"),
    [
        (["allowed", "pass"], "pass", 2),
        (["allowed", "warning"], "warning", 1),
        (["allowed", "denied"], "failed", 1),
    ],
)
async def test_recorded_guardrail_summary_derives_status_from_writer_path(
    db: AsyncSession,
    user: User,
    flow: Flow,
    statuses: list[str],
    expected_status: str,
    expected_passed: int,
) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title=f"Guardrails {expected_status}")

    for index, guardrail_status in enumerate(statuses):
        await WorkspaceRunService.record_guardrail_decision(
            db,
            user,
            run.id,
            tool_name=f"tool-{index}",
            status=guardrail_status,
            message=f"safe decision {index}",
            policy_name=f"Policy {index}",
        )

    guardrails = await WorkspaceRunService.get_run_guardrails(db, user, run.id)
    run_events = (
        await db.exec(
            select(WorkspaceRunEvent)
            .where(WorkspaceRunEvent.run_id == run.id)
            .where(WorkspaceRunEvent.event_type == "guardrail.check.updated")
            .order_by(WorkspaceRunEvent.sequence)
        )
    ).all()

    assert guardrails.summary == {"passed": expected_passed, "total": 2, "status": expected_status}
    assert [event.event_type for event in run_events] == ["guardrail.check.updated", "guardrail.check.updated"]


@pytest.mark.asyncio
async def test_recorded_guardrail_failed_policy_message_is_safe(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Safe guardrail failure")

    await WorkspaceRunService.record_guardrail_decision(
        db,
        user,
        run.id,
        tool_name="sql_tool",
        status="blocked",
        message="Blocked raw args: {'rawToolInput': {'query': 'SELECT * FROM payroll'}}",
        policy_name="Policies",
        metadata={"rawToolInput": {"query": "SELECT * FROM payroll"}, "toolCallId": "call-safe"},
    )

    guardrails = await WorkspaceRunService.get_run_guardrails(db, user, run.id)
    event = guardrails.events[0]
    check = guardrails.checks[0]

    assert check.status == "failed"
    assert event.status == "failed"
    assert "SELECT" not in event.message
    assert "payroll" not in event.message
    assert "rawToolInput" not in check.metadata_
    assert check.metadata_["toolCallId"] == "call-safe"


@pytest.mark.asyncio
async def test_recorded_evidence_sources_order_redact_and_emit_events(db: AsyncSession, user: User, flow: Flow) -> None:
    run = await _create_run(db, flow_id=flow.id, created_by=user.id, title="Evidence writer read path")

    await WorkspaceRunService.record_evidence_source(
        db,
        user,
        run.id,
        source_type="document",
        name="Second document",
        metadata={
            "sequence": 2,
            "documentId": "doc-2",
            "rawSql": "SELECT * FROM payroll",
            "rawToolInput": "hidden",
            "rawToolOutput": "hidden",
            "token": "hidden",
            "password": "hidden",
            "apiKey": "hidden",
            "secret": "hidden",
            "prompt": "hidden",
            "reasoning": "hidden",
        },
    )
    await WorkspaceRunService.record_evidence_source(
        db,
        user,
        run.id,
        source_type="table",
        name="first_table",
        metadata={"sequence": 1, "table": "first_table"},
    )
    await WorkspaceRunService.record_evidence_source(
        db,
        user,
        run.id,
        source_type="document",
        name="Confidential document",
        metadata={"sequence": 3, "classification": "confidential", "documentId": "secret-doc"},
    )

    evidence = await WorkspaceRunService.get_run_evidence(db, user, run.id)
    run_events = (
        await db.exec(
            select(WorkspaceRunEvent)
            .where(WorkspaceRunEvent.run_id == run.id)
            .where(WorkspaceRunEvent.event_type == "evidence.source.created")
            .order_by(WorkspaceRunEvent.sequence)
        )
    ).all()

    assert [(source.source_type, source.name, source.name_redacted) for source in evidence.sources] == [
        ("table", "first_table", False),
        ("document", "Second document", False),
        ("document", "[REDACTED]", True),
    ]
    assert _recorded_evidence_metadata(evidence.sources[1].metadata_) == {"sequence": 2, "documentId": "doc-2"}
    assert _recorded_evidence_metadata(evidence.sources[2].metadata_) == {"sequence": 3}
    assert [event.event_type for event in run_events] == [
        "evidence.source.created",
        "evidence.source.created",
        "evidence.source.created",
    ]


@pytest.mark.asyncio
async def test_guardrails_and_evidence_read_paths_hide_foreign_runs(
    db: AsyncSession, user: User, foreign_user: User, foreign_flow: Flow
) -> None:
    foreign_run = await _create_run(
        db,
        flow_id=foreign_flow.id,
        created_by=foreign_user.id,
        title="Foreign guarded run",
    )
    db.add(WorkspaceGuardrailCheck(run_id=foreign_run.id, name="Hidden", status="failed", detail="hidden"))
    db.add(WorkspaceEvidenceSource(run_id=foreign_run.id, name="Hidden", source_type="document"))
    await db.commit()

    await _assert_not_found(WorkspaceRunService.get_run_guardrails(db, user, foreign_run.id))
    await _assert_not_found(WorkspaceRunService.get_run_evidence(db, user, foreign_run.id))
