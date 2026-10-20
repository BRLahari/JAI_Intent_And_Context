from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from langflow.api.utils.flow_utils import compute_virtual_flow_id
from langflow.services.database.models.flow.model import AccessTypeEnum, Flow
from langflow.services.database.models.message.model import MessageTable
from langflow.services.database.models.traces.model import (
    SpanStatus,
    SpanTable,
    SpanType,
    TraceTable,
)
from langflow.services.database.models.user.model import User
from langflow.services.database.models.workspace import WorkspaceOpsMetric, WorkspaceRun
from langflow.services.workspace.schemas import WorkspaceRunStatus
from langflow.services.workspace.service import WorkspaceRunService
from sqlalchemy import event
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

NOW = datetime(2026, 1, 2, 12, 0, 0, tzinfo=timezone.utc)
HOUR_MS = 60 * 60 * 1000


@pytest.fixture(name="db")
async def db_fixture():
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

    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        yield session
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
    await engine.dispose()


async def _persist(db: AsyncSession, *records):
    for record in records:
        db.add(record)
    await db.commit()
    for record in records:
        await db.refresh(record)


async def _user(db: AsyncSession, username: str) -> User:
    user = User(username=username, password="hashed", is_active=True)
    await _persist(db, user)
    return user


async def _flow(db: AsyncSession, user: User, *, public: bool = False) -> Flow:
    flow = Flow(
        name=f"flow-{uuid4()}",
        user_id=user.id,
        data={"nodes": [], "edges": []},
        access_type=AccessTypeEnum.PUBLIC if public else AccessTypeEnum.PRIVATE,
    )
    await _persist(db, flow)
    return flow


def _run(
    flow: Flow,
    user: User,
    *,
    started: datetime,
    ended: datetime | None = None,
    status: WorkspaceRunStatus = WorkspaceRunStatus.COMPLETED,
    trace_id: UUID | None = None,
    session_id: str = "usage-session",
    metadata_json: dict[str, Any] | None = None,
) -> WorkspaceRun:
    return WorkspaceRun(
        flow_id=flow.id,
        created_by=user.id,
        title="usage run",
        status=status,
        session_id=session_id,
        trace_id=trace_id,
        created_at=started,
        updated_at=ended or started,
        started_at=started,
        completed_at=ended if status == WorkspaceRunStatus.COMPLETED else None,
        failed_at=ended if status == WorkspaceRunStatus.FAILED else None,
        metadata_json=metadata_json,
    )


async def _usage(db: AsyncSession, user: User, **kwargs):
    return await WorkspaceRunService.get_user_usage_window(db, user, now=NOW, **kwargs)


@pytest.mark.asyncio
async def test_returns_empty_summary_when_no_runs_exist(db: AsyncSession) -> None:
    user = await _user(db, "empty-user")

    usage = await _usage(db, user)

    assert usage.total_tokens == 0
    assert usage.agent_working_time_ms == 0
    assert usage.run_count == 0
    assert usage.active_run_count == 0
    assert usage.window_hours == 24


@pytest.mark.asyncio
async def test_counts_only_current_user_runs(db: AsyncSession) -> None:
    user = await _user(db, "current-user")
    other = await _user(db, "other-user")
    flow = await _flow(db, user)
    await _persist(
        db,
        _run(flow, user, started=NOW - timedelta(hours=2), ended=NOW - timedelta(hours=1)),
        _run(
            flow,
            other,
            started=NOW - timedelta(hours=3),
            ended=NOW - timedelta(hours=1),
        ),
    )

    usage = await _usage(db, user, flow_id=flow.id)

    assert usage.run_count == 1
    assert usage.agent_working_time_ms == HOUR_MS


@pytest.mark.asyncio
async def test_clamps_working_time_to_last_24_hours(db: AsyncSession) -> None:
    user = await _user(db, "clamp-user")
    flow = await _flow(db, user)
    await _persist(
        db,
        _run(
            flow,
            user,
            started=NOW - timedelta(hours=25),
            ended=NOW - timedelta(hours=23),
        ),
    )

    usage = await _usage(db, user, flow_id=flow.id)

    assert usage.agent_working_time_ms == HOUR_MS


@pytest.mark.asyncio
async def test_active_run_uses_now_as_end_time(db: AsyncSession) -> None:
    user = await _user(db, "active-user")
    flow = await _flow(db, user)
    await _persist(
        db,
        _run(
            flow,
            user,
            started=NOW - timedelta(minutes=90),
            status=WorkspaceRunStatus.RUNNING,
        ),
    )

    usage = await _usage(db, user, flow_id=flow.id)

    assert usage.agent_working_time_ms == 90 * 60 * 1000
    assert usage.active_run_count == 1


@pytest.mark.asyncio
async def test_sums_concurrent_runs_as_agent_capacity_time(db: AsyncSession) -> None:
    user = await _user(db, "capacity-user")
    flow = await _flow(db, user)
    await _persist(
        db,
        _run(flow, user, started=NOW - timedelta(hours=2), ended=NOW - timedelta(hours=1)),
        _run(flow, user, started=NOW - timedelta(hours=2), ended=NOW - timedelta(hours=1)),
    )

    usage = await _usage(db, user, flow_id=flow.id)

    assert usage.agent_working_time_ms == 2 * HOUR_MS


@pytest.mark.asyncio
async def test_archived_runs_do_not_contribute_to_usage_window(db: AsyncSession) -> None:
    user = await _user(db, "archived-user")
    flow = await _flow(db, user)
    normal_run = _run(
        flow,
        user,
        started=NOW - timedelta(hours=2),
        ended=NOW - timedelta(hours=1),
    )
    archived_run = _run(
        flow,
        user,
        started=NOW - timedelta(hours=2, minutes=30),
        ended=NOW - timedelta(minutes=30),
        metadata_json={"archived": True},
    )
    await _persist(
        db,
        normal_run,
        archived_run,
        WorkspaceOpsMetric(
            run_id=archived_run.id,
            name="tokens",
            value=1000,
            recorded_at=NOW - timedelta(hours=1),
        ),
        MessageTable(
            flow_id=flow.id,
            run_id=archived_run.id,
            session_id=archived_run.session_id,
            text="assistant",
            sender="AI",
            sender_name="Assistant",
            timestamp=NOW - timedelta(minutes=90),
            properties={"usage": {"total_tokens": 500}},
            files=[],
            content_blocks=[],
            category="message",
        ),
    )

    usage = await _usage(db, user, flow_id=flow.id)

    assert usage.run_count == 1
    assert usage.agent_working_time_ms == HOUR_MS
    assert usage.total_tokens == 0


@pytest.mark.asyncio
async def test_uses_trace_span_tokens_before_ops_and_message_fallback(
    db: AsyncSession,
) -> None:
    user = await _user(db, "trace-priority-user")
    flow = await _flow(db, user)
    trace_id = uuid4()
    run = _run(
        flow,
        user,
        started=NOW - timedelta(minutes=30),
        ended=NOW - timedelta(minutes=10),
        trace_id=trace_id,
    )
    await _persist(
        db,
        run,
        TraceTable(id=trace_id, name="trace", flow_id=flow.id, session_id=run.session_id),
        SpanTable(
            trace_id=trace_id,
            name="leaf",
            span_type=SpanType.LLM,
            status=SpanStatus.OK,
            start_time=NOW - timedelta(minutes=25),
            end_time=NOW - timedelta(minutes=20),
            attributes={"total_tokens": 100},
        ),
        WorkspaceOpsMetric(
            run_id=run.id,
            name="token_count",
            value=999,
            recorded_at=NOW - timedelta(minutes=15),
        ),
        MessageTable(
            flow_id=flow.id,
            run_id=run.id,
            session_id=run.session_id,
            text="assistant",
            sender="AI",
            sender_name="Assistant",
            timestamp=NOW - timedelta(minutes=15),
            properties={"usage": {"total_tokens": 555}},
            files=[],
            content_blocks=[],
            category="message",
        ),
    )

    usage = await _usage(db, user, flow_id=flow.id)

    assert usage.total_tokens == 100


@pytest.mark.asyncio
async def test_leaf_spans_avoid_nested_double_counting(db: AsyncSession) -> None:
    user = await _user(db, "leaf-user")
    flow = await _flow(db, user)
    trace_id = uuid4()
    parent_id = uuid4()
    run = _run(
        flow,
        user,
        started=NOW - timedelta(minutes=30),
        ended=NOW - timedelta(minutes=10),
        trace_id=trace_id,
    )
    await _persist(
        db,
        run,
        TraceTable(id=trace_id, name="trace", flow_id=flow.id, session_id=run.session_id),
        SpanTable(
            id=parent_id,
            trace_id=trace_id,
            name="parent",
            span_type=SpanType.CHAIN,
            status=SpanStatus.OK,
            start_time=NOW - timedelta(minutes=30),
            end_time=NOW - timedelta(minutes=10),
            attributes={"total_tokens": 1000},
        ),
        SpanTable(
            trace_id=trace_id,
            parent_span_id=parent_id,
            name="child",
            span_type=SpanType.LLM,
            status=SpanStatus.OK,
            start_time=NOW - timedelta(minutes=25),
            end_time=NOW - timedelta(minutes=20),
            attributes={
                "gen_ai.usage.input_tokens": 40,
                "gen_ai.usage.output_tokens": 60,
            },
        ),
    )

    usage = await _usage(db, user, flow_id=flow.id)

    assert usage.total_tokens == 100


@pytest.mark.asyncio
async def test_trace_leaf_detection_uses_all_trace_spans_not_only_window_overlaps(db: AsyncSession) -> None:
    user = await _user(db, "trace-boundary-user")
    flow = await _flow(db, user)
    trace_id = uuid4()
    parent_id = uuid4()
    run = _run(
        flow,
        user,
        started=NOW - timedelta(minutes=30),
        ended=NOW - timedelta(minutes=10),
        trace_id=trace_id,
    )
    await _persist(
        db,
        run,
        TraceTable(id=trace_id, name="trace", flow_id=flow.id, session_id=run.session_id),
        SpanTable(
            id=parent_id,
            trace_id=trace_id,
            name="parent",
            span_type=SpanType.CHAIN,
            status=SpanStatus.OK,
            start_time=NOW - timedelta(minutes=30),
            end_time=NOW - timedelta(minutes=10),
            attributes={"total_tokens": 1000},
        ),
        SpanTable(
            trace_id=trace_id,
            parent_span_id=parent_id,
            name="child",
            span_type=SpanType.LLM,
            status=SpanStatus.OK,
            start_time=NOW - timedelta(hours=25, minutes=5),
            end_time=NOW - timedelta(hours=25),
            attributes={"total_tokens": 100},
        ),
    )

    usage = await _usage(db, user, flow_id=flow.id)

    assert usage.total_tokens == 0


@pytest.mark.asyncio
async def test_span_working_time_merges_nested_overlapping_intervals_inside_one_run(
    db: AsyncSession,
) -> None:
    user = await _user(db, "span-time-user")
    flow = await _flow(db, user)
    trace_id = uuid4()
    run = _run(
        flow,
        user,
        started=NOW - timedelta(hours=3),
        ended=NOW - timedelta(minutes=30),
        trace_id=trace_id,
    )
    await _persist(
        db,
        run,
        TraceTable(id=trace_id, name="trace", flow_id=flow.id, session_id=run.session_id),
        SpanTable(
            trace_id=trace_id,
            name="a",
            span_type=SpanType.LLM,
            status=SpanStatus.OK,
            start_time=datetime(2026, 1, 2, 10, tzinfo=timezone.utc),
            end_time=datetime(2026, 1, 2, 11, tzinfo=timezone.utc),
        ),
        SpanTable(
            trace_id=trace_id,
            name="b",
            span_type=SpanType.LLM,
            status=SpanStatus.OK,
            start_time=datetime(2026, 1, 2, 10, 30, tzinfo=timezone.utc),
            end_time=datetime(2026, 1, 2, 11, 30, tzinfo=timezone.utc),
        ),
    )

    usage = await _usage(db, user, flow_id=flow.id)

    assert usage.agent_working_time_ms == 90 * 60 * 1000


@pytest.mark.asyncio
async def test_falls_back_to_latest_ops_token_metric_when_no_trace_tokens_exist(
    db: AsyncSession,
) -> None:
    user = await _user(db, "metric-user")
    flow = await _flow(db, user)
    run = _run(
        flow,
        user,
        started=NOW - timedelta(minutes=30),
        ended=NOW - timedelta(minutes=10),
    )
    await _persist(
        db,
        run,
        WorkspaceOpsMetric(
            run_id=run.id,
            name="tokens",
            value=100,
            recorded_at=NOW - timedelta(minutes=20),
        ),
        WorkspaceOpsMetric(
            run_id=run.id,
            name="tokens",
            value=300,
            recorded_at=NOW - timedelta(minutes=15),
        ),
    )

    usage = await _usage(db, user, flow_id=flow.id)

    assert usage.total_tokens == 300


@pytest.mark.asyncio
async def test_falls_back_to_assistant_message_usage_when_no_trace_or_ops_token_exists(
    db: AsyncSession,
) -> None:
    user = await _user(db, "message-user")
    flow = await _flow(db, user)
    run = _run(
        flow,
        user,
        started=NOW - timedelta(minutes=30),
        ended=NOW - timedelta(minutes=10),
    )
    await _persist(
        db,
        run,
        MessageTable(
            flow_id=flow.id,
            run_id=run.id,
            session_id=run.session_id,
            text="assistant",
            sender="AI",
            sender_name="Assistant",
            timestamp=NOW - timedelta(minutes=20),
            properties={"usage": {"total_tokens": 123}},
            files=[],
            content_blocks=[],
            category="message",
        ),
        MessageTable(
            flow_id=flow.id,
            run_id=run.id,
            session_id=run.session_id,
            text="user",
            sender="User",
            sender_name="User",
            timestamp=NOW - timedelta(minutes=21),
            properties={"usage": {"total_tokens": 999}},
            files=[],
            content_blocks=[],
            category="message",
        ),
    )

    usage = await _usage(db, user, flow_id=flow.id)

    assert usage.total_tokens == 123


@pytest.mark.asyncio
async def test_shared_flow_scope_uses_current_user_virtual_flow_namespace(
    db: AsyncSession,
) -> None:
    owner = await _user(db, "shared-owner")
    user = await _user(db, "shared-current")
    other = await _user(db, "shared-other")
    source_flow = await _flow(db, owner, public=True)
    current_virtual_flow = Flow(
        id=compute_virtual_flow_id(user.id, source_flow.id),
        name="current virtual",
        user_id=user.id,
        data={"nodes": [], "edges": []},
    )
    other_virtual_flow = Flow(
        id=compute_virtual_flow_id(other.id, source_flow.id),
        name="other virtual",
        user_id=other.id,
        data={"nodes": [], "edges": []},
    )
    await _persist(db, current_virtual_flow, other_virtual_flow)
    await _persist(
        db,
        _run(
            current_virtual_flow,
            user,
            started=NOW - timedelta(hours=2),
            ended=NOW - timedelta(hours=1),
        ),
        _run(
            other_virtual_flow,
            other,
            started=NOW - timedelta(hours=2),
            ended=NOW - timedelta(hours=1),
        ),
    )

    usage = await _usage(db, user, source_flow_id=source_flow.id)

    assert usage.scope == "shared_flow"
    assert usage.source_flow_id == source_flow.id
    assert usage.flow_id == current_virtual_flow.id
    assert usage.run_count == 1


@pytest.mark.asyncio
async def test_flow_scope_verifies_access(db: AsyncSession) -> None:
    user = await _user(db, "access-user")
    other = await _user(db, "access-other")
    owned_flow = await _flow(db, user)
    foreign_flow = await _flow(db, other)

    usage = await _usage(db, user, flow_id=owned_flow.id)
    assert usage.scope == "flow"

    with pytest.raises(HTTPException) as exc_info:
        await _usage(db, user, flow_id=foreign_flow.id)
    assert exc_info.value.status_code in {403, 404}


@pytest.mark.asyncio
async def test_ten_minute_window_counts_only_recent_tokens(db: AsyncSession) -> None:
    user = await _user(db, "ten-minute-user")
    flow = await _flow(db, user)
    run = _run(flow, user, started=NOW - timedelta(minutes=30), ended=NOW)
    await _persist(db, run)
    for minutes, tokens in [(15, 500), (5, 120)]:
        await _persist(
            db,
            MessageTable(
                flow_id=flow.id,
                run_id=run.id,
                session_id=run.session_id,
                text="assistant",
                sender="AI",
                sender_name="Assistant",
                timestamp=NOW - timedelta(minutes=minutes),
                properties={"usage": {"total_tokens": tokens}},
                files=[],
                content_blocks=[],
                category="message",
            ),
        )
    usage = await _usage(db, user, window_minutes=10)
    assert usage.total_tokens == 120
    assert usage.window_start == NOW - timedelta(minutes=10)
    assert usage.window_minutes == 10
    assert (await _usage(db, user)).total_tokens == 620
