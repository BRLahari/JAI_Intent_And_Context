import asyncio
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langflow.services.database.models.flow.model import Flow
from langflow.services.database.models.message.model import MessageTable
from langflow.services.database.models.user.model import User
from langflow.services.database.models.workspace import WorkspaceRun, WorkspaceRunEvent
from langflow.services.workspace.schemas import (
    WorkspaceRunMessageCreate,
    WorkspaceRunStatus,
    WorkspaceSessionDisplayTitleGenerationRequest,
)
from langflow.services.workspace.service import WorkspaceRunService
from langflow.services.workspace.session_title_generation import WorkspaceSessionTitleGenerationService
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession


@pytest.fixture
def current_user() -> User:
    return User(id=uuid4(), username="title-user", password="not-used", is_active=True)  # noqa: S106


async def _persist(session: AsyncSession, *records):
    for record in records:
        session.add(record)
    await session.commit()
    for record in records:
        await session.refresh(record)


def _flow(user: User, flow_id) -> Flow:
    return Flow(id=flow_id, name="workspace-title-flow", data={"nodes": [], "edges": []}, user_id=user.id)


def _run(user: User) -> WorkspaceRun:
    return WorkspaceRun(
        id=uuid4(),
        flow_id=uuid4(),
        session_id="session-1",
        title="Default Session",
        status=WorkspaceRunStatus.PENDING,
        created_by=user.id,
        metadata_json={},
    )


def _message(run: WorkspaceRun, *, text: str = "Plan a launch campaign", timestamp=None) -> MessageTable:
    return MessageTable(
        flow_id=run.flow_id,
        run_id=run.id,
        session_id=run.session_id or "session-1",
        sender="User",
        sender_name="User",
        text=text,
        files=[],
        timestamp=timestamp or datetime.now(timezone.utc),
    )


class FakeLLM:
    def __init__(self, output: str):
        self.output = output
        self.calls = 0

    async def ainvoke(self, _messages):
        self.calls += 1
        return SimpleNamespace(content=self.output)


def _request() -> WorkspaceSessionDisplayTitleGenerationRequest:
    return WorkspaceSessionDisplayTitleGenerationRequest(enabled=True, provider="OpenAI", name="gpt-test")


def _patch_model(monkeypatch: pytest.MonkeyPatch, output: str = "Launch Campaign") -> FakeLLM:
    fake_llm = FakeLLM(output)
    monkeypatch.setattr(
        "langflow.services.workspace.session_title_generation.get_language_model_options",
        lambda **_kwargs: [{"provider": "OpenAI", "name": "gpt-test", "metadata": {}}],
    )
    monkeypatch.setattr(
        "langflow.services.workspace.session_title_generation.get_llm",
        lambda **_kwargs: fake_llm,
    )
    return fake_llm


async def test_valid_model_first_user_message_updates_run_title_and_metadata(
    async_session: AsyncSession, current_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_llm = _patch_model(monkeypatch, '"**Launch Campaign!**"')
    run = _run(current_user)
    message = _message(run)
    await _persist(async_session, current_user, run, message)

    result = await WorkspaceSessionTitleGenerationService.generate_for_first_user_message(
        session=async_session, current_user=current_user, run=run, first_user_message=message, request=_request()
    )

    assert result.status == "updated"
    assert result.title == "Launch Campaign"
    assert fake_llm.calls == 1
    await async_session.refresh(run)
    assert run.title == "Launch Campaign"
    assert run.metadata_json["display_title"] == "Launch Campaign"
    assert run.metadata_json["display_title_source"] == "ai"
    assert run.metadata_json["display_title_model"] == {"provider": "OpenAI", "name": "gpt-test"}
    assert run.metadata_json["display_title_generation_message_id"] == str(message.id)
    assert run.metadata_json["display_title_generated_at"]
    event = (await async_session.exec(select(WorkspaceRunEvent).where(WorkspaceRunEvent.run_id == run.id))).one()
    assert event.event_type == "session.renamed"
    assert event.payload_json["title"] == "Launch Campaign"


async def test_api_workspace_message_without_run_id_generates_title(
    async_session: AsyncSession, current_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_model(monkeypatch, "Metadata Linked Prompt")
    run = _run(current_user)
    message = WorkspaceRunService._build_workspace_message(
        current_user=current_user,
        run=run,
        text="Plan a launch campaign",
    )
    await _persist(async_session, current_user, run, message)

    assert message.run_id is None
    assert message.session_metadata["workspace_run_id"] == str(run.id)

    result = await WorkspaceSessionTitleGenerationService.generate_for_first_user_message(
        session=async_session, current_user=current_user, run=run, first_user_message=message, request=_request()
    )

    assert result.status == "updated"
    await async_session.refresh(run)
    assert run.title == "Metadata Linked Prompt"


async def test_generated_title_event_uses_prompt_agent_name_from_message_metadata(
    async_session: AsyncSession, current_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_model(monkeypatch, "Launch Campaign")
    run = _run(current_user)
    message = _message(run)
    message.session_metadata = {"workspace_run_id": str(run.id), "agent_name": "Prompt Agent"}
    await _persist(async_session, current_user, run, message)

    result = await WorkspaceSessionTitleGenerationService.generate_for_first_user_message(
        session=async_session, current_user=current_user, run=run, first_user_message=message, request=_request()
    )

    assert result.status == "updated"
    assert result.event is not None
    assert result.event.payload_json["session"]["agentName"] == "Prompt Agent"


async def test_not_first_user_message_skips(
    async_session: AsyncSession, current_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_llm = _patch_model(monkeypatch)
    run = _run(current_user)
    first = _message(run, timestamp=datetime.now(timezone.utc) - timedelta(minutes=1))
    second = _message(run)
    await _persist(async_session, current_user, run, first, second)

    result = await WorkspaceSessionTitleGenerationService.generate_for_first_user_message(
        session=async_session, current_user=current_user, run=run, first_user_message=second, request=_request()
    )

    assert result.status == "skipped"
    assert result.reason == "not_first_user_message"
    assert fake_llm.calls == 0


async def test_manual_title_source_skips(
    async_session: AsyncSession, current_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_llm = _patch_model(monkeypatch)
    run = _run(current_user)
    run.metadata_json = {"display_title_source": "manual", "display_title": "My Title"}
    message = _message(run)
    await _persist(async_session, current_user, run, message)

    result = await WorkspaceSessionTitleGenerationService.generate_for_first_user_message(
        session=async_session, current_user=current_user, run=run, first_user_message=message, request=_request()
    )

    assert result.status == "skipped"
    assert result.reason == "manual_title_exists"
    assert fake_llm.calls == 0


async def test_manual_title_from_locked_recheck_skips_after_model_call(
    async_session: AsyncSession, current_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_llm = _patch_model(monkeypatch, "AI Replacement")
    run = _run(current_user)
    message = _message(run)
    await _persist(async_session, current_user, run, message)

    async def fake_get_run_for_update(_cls, _session, _run_id):
        run.title = "Manual During Generation"
        run.metadata_json = {"display_title": "Manual During Generation", "display_title_source": "manual"}
        return run

    monkeypatch.setattr(
        WorkspaceSessionTitleGenerationService, "_get_run_for_update", classmethod(fake_get_run_for_update)
    )

    result = await WorkspaceSessionTitleGenerationService.generate_for_first_user_message(
        session=async_session, current_user=current_user, run=run, first_user_message=message, request=_request()
    )

    assert fake_llm.calls == 1
    assert result.status == "skipped"
    assert result.reason == "manual_title_exists"
    assert run.title == "Manual During Generation"
    assert run.metadata_json["display_title_source"] == "manual"


async def test_unavailable_model_skips_without_raising(
    async_session: AsyncSession, current_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "langflow.services.workspace.session_title_generation.get_language_model_options", lambda **_kwargs: []
    )
    run = _run(current_user)
    message = _message(run)
    await _persist(async_session, current_user, run, message)

    result = await WorkspaceSessionTitleGenerationService.generate_for_first_user_message(
        session=async_session, current_user=current_user, run=run, first_user_message=message, request=_request()
    )

    assert result.status == "skipped"
    assert result.reason == "model_unavailable"
    await async_session.refresh(run)
    assert run.title == "Default Session"


@pytest.mark.parametrize("output", ["", "Default Session", "user@example.com", "sk-1234567890abcdef"])
async def test_unsafe_or_empty_model_output_skips(
    async_session: AsyncSession, current_user: User, monkeypatch: pytest.MonkeyPatch, output: str
) -> None:
    _patch_model(monkeypatch, output)
    run = _run(current_user)
    message = _message(run)
    await _persist(async_session, current_user, run, message)

    result = await WorkspaceSessionTitleGenerationService.generate_for_first_user_message(
        session=async_session, current_user=current_user, run=run, first_user_message=message, request=_request()
    )

    assert result.status == "skipped"
    assert result.reason == "unsafe_output"


async def test_idempotency_does_not_generate_twice(
    async_session: AsyncSession, current_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_llm = _patch_model(monkeypatch)
    run = _run(current_user)
    message = _message(run)
    await _persist(async_session, current_user, run, message)

    first_result = await WorkspaceSessionTitleGenerationService.generate_for_first_user_message(
        session=async_session, current_user=current_user, run=run, first_user_message=message, request=_request()
    )
    second_result = await WorkspaceSessionTitleGenerationService.generate_for_first_user_message(
        session=async_session, current_user=current_user, run=run, first_user_message=message, request=_request()
    )

    assert first_result.status == "updated"
    assert second_result.status == "skipped"
    assert second_result.reason == "already_attempted"
    assert fake_llm.calls == 1


async def test_provider_id_matches_display_name_model_options(
    async_session: AsyncSession, current_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_model(monkeypatch, "Provider ID Title")
    run = _run(current_user)
    message = _message(run)
    await _persist(async_session, current_user, run, message)

    request = WorkspaceSessionDisplayTitleGenerationRequest(enabled=True, provider="openai", name="gpt-test")
    result = await WorkspaceSessionTitleGenerationService.generate_for_first_user_message(
        session=async_session, current_user=current_user, run=run, first_user_message=message, request=request
    )

    assert result.status == "updated"
    assert result.title == "Provider ID Title"


async def test_existing_display_title_without_source_is_treated_as_manual(
    async_session: AsyncSession, current_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_llm = _patch_model(monkeypatch, "AI Replacement")
    run = _run(current_user)
    run.title = "Manual Title"
    run.metadata_json = {"display_title": "Manual Title"}
    message = _message(run)
    await _persist(async_session, current_user, run, message)

    result = await WorkspaceSessionTitleGenerationService.generate_for_first_user_message(
        session=async_session, current_user=current_user, run=run, first_user_message=message, request=_request()
    )

    assert result.status == "skipped"
    assert result.reason == "manual_title_exists"
    assert fake_llm.calls == 0
    await async_session.refresh(run)
    assert run.title == "Manual Title"
    assert run.metadata_json == {"display_title": "Manual Title"}


async def test_send_run_message_schedules_session_title_generation_payload(
    async_session: AsyncSession, current_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _run(current_user)
    flow = _flow(current_user, run.flow_id)
    await _persist(async_session, current_user, flow, run)
    scheduled: dict[str, object] = {}

    def fake_schedule(**kwargs):
        scheduled.update(kwargs)

    monkeypatch.setattr(WorkspaceRunService, "_schedule_session_title_generation", staticmethod(fake_schedule))

    payload = WorkspaceRunMessageCreate(text="Plan a launch", session_display_title_generation=_request())
    response = await WorkspaceRunService.send_run_message(async_session, current_user, run.id, payload)

    assert response.text == "Plan a launch"
    assert scheduled["current_user"] == current_user
    assert scheduled["run_id"] == run.id
    assert scheduled["message_id"] == response.id
    assert scheduled["request"] == payload.session_display_title_generation


async def test_stream_run_message_attempts_session_title_generation_payload(
    async_session: AsyncSession, current_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _run(current_user)
    flow = _flow(current_user, run.flow_id)
    await _persist(async_session, current_user, flow, run)
    attempted: dict[str, object] = {}

    def fake_start(**kwargs):
        attempted.update(kwargs)

    monkeypatch.setattr(WorkspaceRunService, "_start_session_title_generation_event_task", staticmethod(fake_start))

    payload = WorkspaceRunMessageCreate(text="Plan a launch", session_display_title_generation=_request())
    stream = WorkspaceRunService.stream_run_message(
        session=async_session, current_user=current_user, run=run, payload=payload
    )
    first_envelope = await anext(stream)
    await stream.aclose()

    assert first_envelope["event"] == "run.status.updated"
    assert attempted["current_user"] == current_user
    assert attempted["run_id"] == run.id
    assert attempted["request"] == payload.session_display_title_generation


async def test_stream_title_generation_event_payload_is_frontend_parseable(
    async_session: AsyncSession, current_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _run(current_user)
    flow = _flow(current_user, run.flow_id)
    await _persist(async_session, current_user, flow, run)
    title_event = WorkspaceRunEvent(
        run_id=run.id,
        sequence=3,
        event_type="session.renamed",
        actor="system",
        summary="Workspace session title generated",
        payload_json={
            "session": {
                "id": run.session_id,
                "title": "Launch Campaign",
                "agentName": "Revenue agent",
                "timeLabel": "—",
                "runId": str(run.id),
            },
            "source": "ai",
            "model": {"provider": "OpenAI", "name": "gpt-test"},
        },
    )
    completed_title_task: asyncio.Future[WorkspaceRunEvent | None] = asyncio.Future()
    completed_title_task.set_result(title_event)

    monkeypatch.setattr(
        WorkspaceRunService,
        "_start_session_title_generation_event_task",
        staticmethod(lambda **_kwargs: completed_title_task),
    )

    payload = WorkspaceRunMessageCreate(text="Plan a launch", session_display_title_generation=_request())
    stream = WorkspaceRunService.stream_run_message(
        session=async_session, current_user=current_user, run=run, payload=payload
    )
    assert (await anext(stream))["event"] == "run.status.updated"
    assert (await anext(stream))["event"] == "message.created"
    rename_envelope = await anext(stream)
    await stream.aclose()

    assert rename_envelope["event"] == "session.renamed"
    data = json.loads(rename_envelope["data"])
    payload_json = data["payload"]
    assert payload_json["source"] == "ai"
    assert payload_json["model"] == {"provider": "OpenAI", "name": "gpt-test"}
    assert payload_json["session"]["id"] == run.session_id
    assert payload_json["session"]["title"] == "Launch Campaign"
    assert payload_json["session"]["agentName"] == "Revenue agent"
    assert payload_json["session"]["status"] == WorkspaceRunStatus.RUNNING.value
    assert payload_json["session"]["timeLabel"] == "now"


async def test_bounded_title_generation_wait_emits_slow_completion(current_user: User) -> None:
    run = _run(current_user)
    title_event = WorkspaceRunEvent(
        run_id=run.id,
        sequence=3,
        event_type="session.renamed",
        actor="system",
        summary="Workspace session title generated",
        payload_json={"session": {"id": run.session_id, "title": "Launch Campaign"}},
    )
    title_future: asyncio.Future[WorkspaceRunEvent | None] = asyncio.Future()

    async def complete_title() -> None:
        await asyncio.sleep(0)
        title_future.set_result(title_event)

    complete_task = asyncio.create_task(complete_title())

    result = await WorkspaceRunService._await_session_title_generation_event(title_future, timeout_seconds=0.1)

    assert result == title_event
    await complete_task


async def test_bounded_title_generation_wait_leaves_slow_task_running() -> None:
    title_future: asyncio.Future[WorkspaceRunEvent | None] = asyncio.Future()

    result = await WorkspaceRunService._await_session_title_generation_event(title_future, timeout_seconds=0.001)

    assert result is None
    assert not title_future.cancelled()


def test_generated_title_is_sanitized() -> None:
    assert WorkspaceSessionTitleGenerationService.sanitize_title('  "## Hello\nWorld!!!"  ') == "Hello World"
    assert WorkspaceSessionTitleGenerationService.sanitize_title("Long title " * 8) == ("Long title " * 8)[:60].rstrip()
