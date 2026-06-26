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

    scope: str = "run"
    key: str = "memory"
    value: str | None = None
    operation: Literal["write", "store", "update", "delete", "rollback"] = "write"
    reason: str | None = None
    expires_at: str | datetime | None = None
    rollback_allowed: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)
    source: str | None = None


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


_MEMORY_KEY_MAX_LENGTH = 120
_MEMORY_VALUE_MAX_LENGTH = 2000
_MEMORY_REASON_MAX_LENGTH = 500
_MEMORY_SOURCE_MAX_LENGTH = 120
_MEMORY_METADATA_VALUE_MAX_LENGTH = 512


def _truncate_string(value: str | None, max_length: int) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        return None
    return stripped[:max_length]


def _truncate_datetime_string(value: str | datetime | None, max_length: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        value = value.isoformat()
    return _truncate_string(value, max_length)


def _normalize_memory_metadata_key(key: str) -> str:
    return "".join(character for character in key.lower() if character.isalnum())


_BLOCKED_MEMORY_METADATA_KEY_TOKENS = (
    "apikey",
    "authorization",
    "credential",
    "password",
    "prompt",
    "raw",
    "secret",
    "sql",
    "token",
    "chainofthought",
    "toolinput",
    "tooloutput",
    "payload",
    "response",
    "text",
)


def _is_blocked_memory_metadata_key(key: str) -> bool:
    normalized_key = _normalize_memory_metadata_key(key)
    return any(token in normalized_key for token in _BLOCKED_MEMORY_METADATA_KEY_TOKENS)


def _sanitize_memory_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
    """Keep only small scalar metadata and drop raw/sensitive runtime payloads."""
    if not metadata:
        return {}

    safe: dict[str, Any] = {}
    for key, value in metadata.items():
        if not isinstance(key, str) or _is_blocked_memory_metadata_key(key):
            continue
        if isinstance(value, str):
            trimmed = value.strip()
            if trimmed:
                safe[key] = trimmed[:_MEMORY_METADATA_VALUE_MAX_LENGTH]
        elif isinstance(value, bool | int):
            safe[key] = value
        elif isinstance(value, float):
            if math.isfinite(value):
                safe[key] = value
    return safe


def _build_memory_entry_observation(
    observation: MemoryEntryObservation | str,
    value: str | None = None,
    scope: str = "run",
    operation: Literal["write", "store", "update", "delete", "rollback"] = "write",
    source: str | None = None,
    reason: str | None = None,
    rollback_allowed: bool = False,  # noqa: FBT001,FBT002
    expires_at: str | datetime | None = None,
    metadata: dict[str, Any] | None = None,
) -> MemoryEntryObservation:
    if isinstance(observation, MemoryEntryObservation):
        return MemoryEntryObservation(
            key=_truncate_string(observation.key, _MEMORY_KEY_MAX_LENGTH) or "memory",
            value=_truncate_string(observation.value, _MEMORY_VALUE_MAX_LENGTH),
            scope=_truncate_string(observation.scope, _MEMORY_SOURCE_MAX_LENGTH) or "run",
            operation=observation.operation,
            source=_truncate_string(observation.source, _MEMORY_SOURCE_MAX_LENGTH),
            reason=_truncate_string(observation.reason, _MEMORY_REASON_MAX_LENGTH),
            rollback_allowed=observation.rollback_allowed,
            expires_at=_truncate_datetime_string(observation.expires_at, _MEMORY_SOURCE_MAX_LENGTH),
            metadata=_sanitize_memory_metadata(observation.metadata),
        )
    return MemoryEntryObservation(
        key=_truncate_string(observation, _MEMORY_KEY_MAX_LENGTH) or "memory",
        value=_truncate_string(value, _MEMORY_VALUE_MAX_LENGTH),
        scope=_truncate_string(scope, _MEMORY_SOURCE_MAX_LENGTH) or "run",
        operation=operation,
        source=_truncate_string(source, _MEMORY_SOURCE_MAX_LENGTH),
        reason=_truncate_string(reason, _MEMORY_REASON_MAX_LENGTH),
        rollback_allowed=rollback_allowed,
        expires_at=_truncate_datetime_string(expires_at, _MEMORY_SOURCE_MAX_LENGTH),
        metadata=_sanitize_memory_metadata(metadata),
    )


async def _record_memory_entry_observation(
    context: WorkspaceObservationContext,
    recorder: WorkspaceObservationRecorder,
    observation: MemoryEntryObservation,
) -> None:
    try:
        await recorder.record_memory_entry(context, observation)
    except Exception:
        logger.exception("Failed to record workspace memory entry observation")


async def emit_memory_entry(
    observation: MemoryEntryObservation | str,
    value: str | None = None,
    scope: str = "run",
    operation: Literal["write", "store", "update", "delete", "rollback"] = "write",
    source: str | None = None,
    reason: str | None = None,
    rollback_allowed: bool = False,  # noqa: FBT001,FBT002
    expires_at: str | datetime | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Emit a sanitized memory observation when workspace observation is active."""
    context = _context_var.get()
    recorder = _recorder_var.get()
    if context is None or recorder is None:
        return

    memory_observation = _build_memory_entry_observation(
        observation,
        value=value,
        scope=scope,
        operation=operation,
        source=source,
        reason=reason,
        rollback_allowed=rollback_allowed,
        expires_at=expires_at,
        metadata=metadata,
    )
    await _record_memory_entry_observation(context, recorder, memory_observation)


def emit_memory_entry_nowait(
    observation: MemoryEntryObservation | str,
    value: str | None = None,
    scope: str = "run",
    operation: Literal["write", "store", "update", "delete", "rollback"] = "write",
    source: str | None = None,
    reason: str | None = None,
    rollback_allowed: bool = False,  # noqa: FBT001,FBT002
    expires_at: str | datetime | None = None,
    metadata: dict[str, Any] | None = None,
) -> bool:
    """Schedule memory-entry recording from sync code, including worker threads."""
    context = _context_var.get()
    recorder = _recorder_var.get()
    loop = _recorder_loop_var.get()
    if context is None or recorder is None or loop is None or loop.is_closed():
        return False

    memory_observation = _build_memory_entry_observation(
        observation,
        value=value,
        scope=scope,
        operation=operation,
        source=source,
        reason=reason,
        rollback_allowed=rollback_allowed,
        expires_at=expires_at,
        metadata=metadata,
    )
    asyncio.run_coroutine_threadsafe(_record_memory_entry_observation(context, recorder, memory_observation), loop)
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
    coroutine = _record_evidence_source_observation(context, recorder, observation)
    try:
        running_loop = asyncio.get_running_loop()
    except RuntimeError:
        running_loop = None

    if running_loop is loop:
        loop.create_task(coroutine)
        return True

    future = asyncio.run_coroutine_threadsafe(coroutine, loop)
    try:
        future.result(timeout=0.25)
    except TimeoutError:
        logger.debug("Workspace evidence source observation still pending after synchronous wait")
    except Exception:
        logger.exception("Failed to record workspace evidence source observation")
    return True
