from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path
from typing import TYPE_CHECKING

from lfx.observability.workspace import (
    EvidenceSourceObservation,
    GuardrailDecisionObservation,
    MemoryEntryObservation,
    WorkspaceObservationContext,
    emit_evidence_source,
    emit_evidence_source_nowait,
    emit_guardrail_decision,
    emit_memory_entry,
    emit_memory_entry_nowait,
    get_workspace_observation_context,
    set_workspace_observation_recorder,
    workspace_observation_context,
)

if TYPE_CHECKING:
    import pytest


class FakeRecorder:
    def __init__(self) -> None:
        self.guardrails: list[tuple[WorkspaceObservationContext, GuardrailDecisionObservation]] = []
        self.evidence: list[tuple[WorkspaceObservationContext, EvidenceSourceObservation]] = []
        self.memory: list[tuple[WorkspaceObservationContext, MemoryEntryObservation]] = []

    async def record_guardrail_decision(
        self,
        context: WorkspaceObservationContext,
        observation: GuardrailDecisionObservation,
    ) -> None:
        self.guardrails.append((context, observation))

    async def record_evidence_source(
        self,
        context: WorkspaceObservationContext,
        observation: EvidenceSourceObservation,
    ) -> None:
        self.evidence.append((context, observation))

    async def record_memory_entry(
        self,
        context: WorkspaceObservationContext,
        observation: MemoryEntryObservation,
    ) -> None:
        self.memory.append((context, observation))


class FailingRecorder:
    async def record_guardrail_decision(
        self,
        _context: WorkspaceObservationContext,
        _observation: GuardrailDecisionObservation,
    ) -> None:
        msg = "guardrail recorder failed"
        raise RuntimeError(msg)

    async def record_evidence_source(
        self,
        _context: WorkspaceObservationContext,
        _observation: EvidenceSourceObservation,
    ) -> None:
        msg = "evidence recorder failed"
        raise RuntimeError(msg)

    async def record_memory_entry(
        self,
        _context: WorkspaceObservationContext,
        _observation: MemoryEntryObservation,
    ) -> None:
        msg = "memory recorder failed"
        raise RuntimeError(msg)


def test_emit_without_context_is_noop() -> None:
    async def run() -> None:
        recorder = FakeRecorder()

        async with set_workspace_observation_recorder(recorder):
            await emit_guardrail_decision(
                GuardrailDecisionObservation(tool_name="search", status="pass", message="Allowed")
            )
            await emit_evidence_source(EvidenceSourceObservation(source_type="company_data", name="Handbook"))
            await emit_memory_entry(MemoryEntryObservation(scope="run", key="preference", value="dark"))

        assert recorder.guardrails == []
        assert recorder.evidence == []
        assert recorder.memory == []

    asyncio.run(run())


def test_emit_without_recorder_is_noop() -> None:
    async def run() -> None:
        with workspace_observation_context(run_id="run-1") as context:
            assert get_workspace_observation_context() == context
            await emit_guardrail_decision(
                GuardrailDecisionObservation(tool_name="search", status="warning", message="Review suggested")
            )
            await emit_evidence_source(EvidenceSourceObservation(source_type="company_data", name="Handbook"))
            await emit_memory_entry(MemoryEntryObservation(scope="run", key="preference", value="dark"))

        assert get_workspace_observation_context() is None

    asyncio.run(run())


def test_emit_with_context_and_recorder_records_exactly_one_event() -> None:
    async def run() -> None:
        recorder = FakeRecorder()

        with workspace_observation_context(run_id="run-1", session_id="session-1") as context:
            async with set_workspace_observation_recorder(recorder):
                guardrail = GuardrailDecisionObservation(
                    tool_name="calculator",
                    status="failed",
                    message="Blocked",
                    policy_name="No math",
                    metadata={"sequence": 1},
                )
                evidence = EvidenceSourceObservation(
                    source_type="company_data",
                    name="Benefits FAQ",
                    confidence=0.9,
                    freshness="2026-06-01",
                    metadata={"document_id": "doc-1"},
                )

                await emit_guardrail_decision(guardrail)
                await emit_evidence_source(evidence)
                memory = MemoryEntryObservation(scope="run", key="customer", value="acme", metadata={"sequence": 1})
                await emit_memory_entry(memory)

        assert recorder.guardrails == [(context, guardrail)]
        assert recorder.evidence == [(context, evidence)]
        assert recorder.memory == [(context, memory)]

    asyncio.run(run())


def test_recorder_exception_is_swallowed_and_logged(caplog: pytest.LogCaptureFixture) -> None:
    async def run() -> None:
        caplog.set_level(logging.ERROR, logger="lfx.observability.workspace")

        with workspace_observation_context(run_id="run-1"):
            async with set_workspace_observation_recorder(FailingRecorder()):
                await emit_guardrail_decision(
                    GuardrailDecisionObservation(tool_name="search", status="pass", message="Allowed")
                )
                await emit_evidence_source(EvidenceSourceObservation(source_type="company_data", name="Handbook"))
                await emit_memory_entry(MemoryEntryObservation(scope="run", key="preference", value="dark"))

        assert "Failed to record workspace guardrail decision observation" in caplog.text
        assert "Failed to record workspace evidence source observation" in caplog.text
        assert "Failed to record workspace memory entry observation" in caplog.text

    asyncio.run(run())


def test_emit_evidence_source_helper_sanitizes_raw_payload_fields() -> None:
    async def run() -> None:
        recorder = FakeRecorder()

        with workspace_observation_context(run_id="run-1") as context:
            async with set_workspace_observation_recorder(recorder):
                await emit_evidence_source(
                    source_type="document",
                    name="Policy",
                    confidence=0.8,
                    metadata={
                        "documentId": "doc-1",
                        "raw_sql": "select * from secrets",
                        "text": "raw document text",
                        "token": "secret-token",
                        "accessToken": "compound-secret-token",
                        "rawToolOutput": "raw tool payload",
                        "promptText": "prompt payload",
                        "score": 0.8,
                    },
                )

        assert len(recorder.evidence) == 1
        assert recorder.evidence[0][0] == context
        observation = recorder.evidence[0][1]
        assert observation.source_type == "document"
        assert observation.metadata == {"documentId": "doc-1", "score": 0.8}

    asyncio.run(run())


def test_emit_evidence_source_nowait_records_from_worker_thread() -> None:
    async def run() -> None:
        recorder = FakeRecorder()

        with workspace_observation_context(run_id="run-1") as context:
            async with set_workspace_observation_recorder(recorder):
                scheduled = await asyncio.to_thread(
                    emit_evidence_source_nowait,
                    source_type="table",
                    name="orders",
                    metadata={"queryHash": "abc123", "rawToolOutput": "secret payload"},
                )
                await asyncio.sleep(0.01)

        assert scheduled is True
        assert len(recorder.evidence) == 1
        assert recorder.evidence[0][0] == context
        observation = recorder.evidence[0][1]
        assert observation.source_type == "table"
        assert observation.metadata == {"queryHash": "abc123"}

    asyncio.run(run())


def test_emit_evidence_source_nowait_does_not_block_recorder_loop() -> None:
    async def run() -> None:
        recorder = FakeRecorder()

        with workspace_observation_context(run_id="run-loop"):
            async with set_workspace_observation_recorder(recorder):
                scheduled = emit_evidence_source_nowait(
                    source_type="table",
                    name="orders",
                    metadata={"queryHash": "loop123"},
                )
                assert scheduled is True
                assert recorder.evidence == []
                await asyncio.sleep(0)

        assert len(recorder.evidence) == 1
        observation = recorder.evidence[0][1]
        assert observation.source_type == "table"
        assert observation.metadata == {"queryHash": "loop123"}

    asyncio.run(run())


def test_emit_memory_entry_nowait_records_from_worker_thread() -> None:
    async def run() -> None:
        recorder = FakeRecorder()

        with workspace_observation_context(run_id="run-1") as context:
            async with set_workspace_observation_recorder(recorder):
                observation = MemoryEntryObservation(scope="run", key="customer", value="acme")
                scheduled = await asyncio.to_thread(emit_memory_entry_nowait, observation)
                await asyncio.sleep(0.01)

        assert scheduled is True
        assert recorder.memory == [(context, observation)]

    asyncio.run(run())


def test_emit_memory_entry_helper_sanitizes_metadata_and_truncates_values() -> None:
    async def run() -> None:
        recorder = FakeRecorder()

        with workspace_observation_context(run_id="run-1") as context:
            async with set_workspace_observation_recorder(recorder):
                await emit_memory_entry(
                    "k" * 200,
                    value="v" * 2500,
                    source="s" * 200,
                    reason="r" * 600,
                    metadata={
                        "memoryId": "mem-1",
                        "raw_payload": "raw",
                        "toolInput": "secret input",
                        "toolOutput": "secret output",
                        "apiKey": "secret",
                        "responseText": "raw response",
                        "count": 3,
                        "score": 0.5,
                        "nested": {"not": "allowed"},
                    },
                )

        assert len(recorder.memory) == 1
        assert recorder.memory[0][0] == context
        observation = recorder.memory[0][1]
        assert observation.key == "k" * 120
        assert observation.value == "v" * 2000
        assert observation.source == "s" * 120
        assert observation.reason == "r" * 500
        assert observation.metadata == {"memoryId": "mem-1", "count": 3, "score": 0.5}

    asyncio.run(run())


def test_emit_memory_entry_nowait_records_positional_key_from_sync_component_call() -> None:
    async def run() -> None:
        recorder = FakeRecorder()

        with workspace_observation_context(run_id="run-1") as context:
            async with set_workspace_observation_recorder(recorder):
                emitted = emit_memory_entry_nowait(
                    "memory_smoke_code",
                    value="ORCHID-731",
                    scope="run",
                    operation="store",
                    source="workspace_memory_probe",
                    metadata={"component": "WorkspaceMemoryProbe"},
                )
                await asyncio.sleep(0.01)

        assert emitted is True
        assert len(recorder.memory) == 1
        recorded_context, observation = recorder.memory[0]
        assert recorded_context == context
        assert observation.key == "memory_smoke_code"
        assert observation.value == "ORCHID-731"
        assert observation.scope == "run"
        assert observation.operation == "store"
        assert observation.source == "workspace_memory_probe"
        assert observation.metadata == {"component": "WorkspaceMemoryProbe"}

    asyncio.run(run())


def test_emit_memory_entry_nowait_examples_do_not_use_key_keyword() -> None:
    repo_root = Path(__file__).resolve().parents[5]
    searched_paths = [repo_root / "docs", repo_root / "src"]
    keyword_call_pattern = re.compile(r"emit_memory_entry_nowait\s*\([^)]*\bkey\s*=", re.DOTALL)

    ignored_dirs = {".git", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".venv", "node_modules", "site-packages"}

    offenders = []
    for base_path in searched_paths:
        for path in base_path.rglob("*"):
            if ignored_dirs.intersection(path.parts):
                continue
            if not path.is_file() or path.suffix not in {".md", ".py"}:
                continue
            text = path.read_text(encoding="utf-8")
            if keyword_call_pattern.search(text):
                offenders.append(path.relative_to(repo_root).as_posix())

    assert offenders == []


def test_emit_memory_entry_nowait_returns_false_without_active_recorder() -> None:
    assert emit_memory_entry_nowait("preference", value="dark") is False

    async def run() -> None:
        with workspace_observation_context(run_id="run-1"):
            assert emit_memory_entry_nowait("preference", value="dark") is False

        async with set_workspace_observation_recorder(FakeRecorder()):
            assert emit_memory_entry_nowait("preference", value="dark") is False

    asyncio.run(run())


def test_memory_entry_observation_preserves_legacy_positional_order() -> None:
    observation = MemoryEntryObservation("run", "customer", "acme")

    assert observation.scope == "run"
    assert observation.key == "customer"
    assert observation.value == "acme"
    assert observation.operation == "write"
    assert observation.rollback_allowed is False


def test_emit_memory_entry_accepts_observation_keyword_and_datetime_expiration() -> None:
    from datetime import datetime, timezone

    async def run() -> None:
        recorder = FakeRecorder()
        expires_at = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)

        with workspace_observation_context(run_id="run-1"):
            async with set_workspace_observation_recorder(recorder):
                await emit_memory_entry(
                    observation=MemoryEntryObservation(
                        "run",
                        "customer",
                        "acme",
                        expires_at=expires_at,
                    )
                )

        assert len(recorder.memory) == 1
        observation = recorder.memory[0][1]
        assert observation.expires_at == expires_at.isoformat()
        assert observation.operation == "write"
        assert observation.rollback_allowed is False

    asyncio.run(run())


def test_emit_memory_entry_nowait_accepts_observation_keyword() -> None:
    async def run() -> None:
        recorder = FakeRecorder()
        observation = MemoryEntryObservation("run", "customer", "acme")

        with workspace_observation_context(run_id="run-1"):
            async with set_workspace_observation_recorder(recorder):
                scheduled = emit_memory_entry_nowait(observation=observation)
                await asyncio.sleep(0.01)

        assert scheduled is True
        assert len(recorder.memory) == 1
        assert recorder.memory[0][1] == observation

    asyncio.run(run())
