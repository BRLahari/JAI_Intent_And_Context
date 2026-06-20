from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langflow.services.database.models.message.model import MessageTable
from langflow.services.database.models.user.model import User
from langflow.services.database.models.workspace import WorkspaceRun, WorkspaceRunEvent
from langflow.services.workspace.schemas import WorkspaceRunStatus, WorkspaceSessionDisplayTitleGenerationRequest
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


def test_generated_title_is_sanitized() -> None:
    assert WorkspaceSessionTitleGenerationService.sanitize_title('  "## Hello\nWorld!!!"  ') == "Hello World"
    assert WorkspaceSessionTitleGenerationService.sanitize_title("Long title " * 8) == ("Long title " * 8)[:60].rstrip()
