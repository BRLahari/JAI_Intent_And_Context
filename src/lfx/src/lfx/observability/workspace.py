"""Lightweight workspace observation bridge for runtime components.

This module intentionally has no dependency on the Langflow backend package. It
uses context-local state so runtime code can emit workspace observations only
when a backend execution path explicitly installs a context and recorder.
"""

from __future__ import annotations

import asyncio
import logging
import math
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, Protocol

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator
    from datetime import datetime

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class WorkspaceObservationContext:
    """Identifiers describing the active Agent Workspace execution context."""

    run_id: str | None = None
    session_id: str | None = None
    message_id: str | None = None
    source_flow_id: str | None = None
    user_id: str | None = None


@dataclass(frozen=True, slots=True)
class GuardrailDecisionObservation:
    """Sanitized guardrail decision emitted by runtime policy/tool wrappers."""

    tool_name: str
    status: Literal["pass", "warning", "failed"]
    message: str
    policy_name: str | None = None
    policy_id: str | None = None
    component_name: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class EvidenceSourceObservation:
    """Sanitized evidence-source reference emitted by runtime data tools."""

    source_type: str
    name: str | None = None
    confidence: float | None = None
    freshness: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class MemoryEntryObservation:
    """Sanitized runtime memory entry emitted by memory tools/components."""

    scope: str
    key: str
    value: str
    operation: str = "write"
    reason: str | None = None
    expires_at: datetime | None = None
    rollback_allowed: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


class WorkspaceObservationRecorder(Protocol):
    """Backend-provided sink for workspace observations."""

    async def record_guardrail_decision(
        self,
        context: WorkspaceObservationContext,
        observation: GuardrailDecisionObservation,
    ) -> None: ...

    async def record_evidence_source(
        self,
        context: WorkspaceObservationContext,
        observation: EvidenceSourceObservation,
    ) -> None: ...

    async def record_memory_entry(
        self,
        context: WorkspaceObservationContext,
        observation: MemoryEntryObservation,
    ) -> None: ...


_context_var: ContextVar[WorkspaceObservationContext | None] = ContextVar(
    "workspace_observation_context",
    default=None,
)
_recorder_var: ContextVar[WorkspaceObservationRecorder | None] = ContextVar(
    "workspace_observation_recorder",
    default=None,
)
_recorder_loop_var: ContextVar[asyncio.AbstractEventLoop | None] = ContextVar(
    "workspace_observation_recorder_loop",
    default=None,
)


@contextmanager
def workspace_observation_context(
    *,
    run_id: str | None = None,
    session_id: str | None = None,
    message_id: str | None = None,
    source_flow_id: str | None = None,
    user_id: str | None = None,
) -> Iterator[WorkspaceObservationContext]:
    """Install workspace observation identifiers for the current context."""
    context = WorkspaceObservationContext(
        run_id=run_id,
        session_id=session_id,
        message_id=message_id,
        source_flow_id=source_flow_id,
        user_id=user_id,
    )
    token = _context_var.set(context)
    try:
        yield context
    finally:
        _context_var.reset(token)


@asynccontextmanager
async def set_workspace_observation_recorder(
    recorder: WorkspaceObservationRecorder | None,
) -> AsyncIterator[WorkspaceObservationRecorder | None]:
    """Install a recorder and its event loop for the current async context."""
    token = _recorder_var.set(recorder)
    loop_token = _recorder_loop_var.set(asyncio.get_running_loop() if recorder is not None else None)
    try:
        yield recorder
    finally:
        _recorder_var.reset(token)
        _recorder_loop_var.reset(loop_token)


def get_workspace_observation_context() -> WorkspaceObservationContext | None:
    """Return the active workspace observation context, if any."""
    return _context_var.get()


async def emit_guardrail_decision(observation: GuardrailDecisionObservation) -> None:
    """Emit a guardrail decision when both context and recorder are active."""
    context = _context_var.get()
    recorder = _recorder_var.get()
    if context is None or recorder is None:
        return

    try:
        await recorder.record_guardrail_decision(context, observation)
    except Exception:
        logger.exception("Failed to record workspace guardrail decision observation")


async def emit_memory_entry(observation: MemoryEntryObservation) -> None:
    """Emit a sanitized memory entry when both context and recorder are active."""
    context = _context_var.get()
    recorder = _recorder_var.get()
    if context is None or recorder is None:
        return

    try:
        await recorder.record_memory_entry(context, observation)
    except Exception:
        logger.exception("Failed to record workspace memory entry observation")


def emit_memory_entry_nowait(observation: MemoryEntryObservation) -> bool:
    """Schedule memory-entry recording from sync code, including worker threads."""
    context = _context_var.get()
    recorder = _recorder_var.get()
    loop = _recorder_loop_var.get()
    if context is None or recorder is None or loop is None or loop.is_closed():
        return False

    async def record() -> None:
        try:
            await recorder.record_memory_entry(context, observation)
        except Exception:
            logger.exception("Failed to record workspace memory entry observation")

    asyncio.run_coroutine_threadsafe(record(), loop)
    return True


_BLOCKED_METADATA_KEY_TOKENS = (
    "apikey",
    "authorization",
    "chainofthought",
    "credential",
    "header",
    "input",
    "output",
    "password",
    "payload",
    "prompt",
    "raw",
    "response",
    "secret",
    "sql",
    "text",
    "token",
)


def _normalize_evidence_metadata_key(key: str) -> str:
    return "".join(character for character in key.lower() if character.isalnum())


def _is_blocked_evidence_metadata_key(key: str) -> bool:
    normalized_key = _normalize_evidence_metadata_key(key)
    return any(token in normalized_key for token in _BLOCKED_METADATA_KEY_TOKENS)


def _sanitize_evidence_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
    """Keep only small scalar evidence identifiers and drop raw runtime payloads."""
    if not metadata:
        return {}

    safe: dict[str, Any] = {}
    for key, value in metadata.items():
        if not isinstance(key, str):
            continue
        if _is_blocked_evidence_metadata_key(key):
            continue
        if isinstance(value, str):
            trimmed = value.strip()
            if trimmed:
                safe[key] = trimmed[:512]
        elif isinstance(value, bool | int):
            safe[key] = value
        elif isinstance(value, float):
            if math.isfinite(value):
                safe[key] = value
        elif value is None:
            continue
    return safe


def _build_evidence_source_observation(
    source_type: EvidenceSourceObservation | str,
    name: str | None = None,
    confidence: float | None = None,
    freshness: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> EvidenceSourceObservation:
    if isinstance(source_type, EvidenceSourceObservation):
        return EvidenceSourceObservation(
            source_type=source_type.source_type,
            name=source_type.name,
            confidence=source_type.confidence,
            freshness=source_type.freshness,
            metadata=_sanitize_evidence_metadata(source_type.metadata),
        )
    return EvidenceSourceObservation(
        source_type=source_type,
        name=name,
        confidence=confidence,
        freshness=freshness,
        metadata=_sanitize_evidence_metadata(metadata),
    )


async def _record_evidence_source_observation(
    context: WorkspaceObservationContext,
    recorder: WorkspaceObservationRecorder,
    observation: EvidenceSourceObservation,
) -> None:
    try:
        await recorder.record_evidence_source(context, observation)
    except Exception:
        logger.exception("Failed to record workspace evidence source observation")


async def emit_evidence_source(
    source_type: EvidenceSourceObservation | str,
    name: str | None = None,
    confidence: float | None = None,
    freshness: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Emit a sanitized evidence-source reference when workspace observation is active.

    Runtime components should use this helper for company-data references only.
    It is a no-op unless a backend workspace context and recorder are installed,
    and it drops metadata keys that commonly contain raw documents, SQL, prompts,
    secrets, credentials, tokens, or tool payloads.
    """
    context = _context_var.get()
    recorder = _recorder_var.get()
    if context is None or recorder is None:
        return

    observation = _build_evidence_source_observation(
        source_type,
        name=name,
        confidence=confidence,
        freshness=freshness,
        metadata=metadata,
    )
    await _record_evidence_source_observation(context, recorder, observation)


def emit_evidence_source_nowait(
    source_type: EvidenceSourceObservation | str,
    name: str | None = None,
    confidence: float | None = None,
    freshness: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> bool:
    """Schedule evidence-source recording from sync code, including worker threads.

    Returns ``True`` when recording was scheduled and ``False`` when workspace
    observation is inactive. Exceptions raised by recorders are swallowed and
    logged by the scheduled coroutine, matching :func:`emit_evidence_source`.
    """
    context = _context_var.get()
    recorder = _recorder_var.get()
    loop = _recorder_loop_var.get()
    if context is None or recorder is None or loop is None or loop.is_closed():
        return False

    observation = _build_evidence_source_observation(
        source_type,
        name=name,
        confidence=confidence,
        freshness=freshness,
        metadata=metadata,
    )
    asyncio.run_coroutine_threadsafe(_record_evidence_source_observation(context, recorder, observation), loop)
    return True
