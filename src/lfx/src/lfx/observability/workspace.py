"""Lightweight workspace observation bridge for runtime components.

This module intentionally has no dependency on the Langflow backend package. It
uses context-local state so runtime code can emit workspace observations only
when a backend execution path explicitly installs a context and recorder.
"""

from __future__ import annotations

import logging
import math
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, Protocol

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator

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


_context_var: ContextVar[WorkspaceObservationContext | None] = ContextVar(
    "workspace_observation_context",
    default=None,
)
_recorder_var: ContextVar[WorkspaceObservationRecorder | None] = ContextVar(
    "workspace_observation_recorder",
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
    """Install a recorder for the current async context."""
    token = _recorder_var.set(recorder)
    try:
        yield recorder
    finally:
        _recorder_var.reset(token)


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


_BLOCKED_METADATA_KEYS = {
    "api_key",
    "apikey",
    "authorization",
    "body",
    "chain_of_thought",
    "content",
    "credential",
    "credentials",
    "document",
    "headers",
    "input",
    "output",
    "password",
    "payload",
    "prompt",
    "raw",
    "raw_sql",
    "response",
    "secret",
    "sql",
    "text",
    "token",
}


def _sanitize_evidence_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
    """Keep only small scalar evidence identifiers and drop raw runtime payloads."""
    if not metadata:
        return {}

    safe: dict[str, Any] = {}
    for key, value in metadata.items():
        if not isinstance(key, str):
            continue
        normalized_key = key.lower().replace("-", "_")
        if normalized_key in _BLOCKED_METADATA_KEYS or normalized_key.startswith("raw_"):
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

    observation = (
        source_type
        if isinstance(source_type, EvidenceSourceObservation)
        else EvidenceSourceObservation(
            source_type=source_type,
            name=name,
            confidence=confidence,
            freshness=freshness,
            metadata=_sanitize_evidence_metadata(metadata),
        )
    )

    if isinstance(source_type, EvidenceSourceObservation):
        observation = EvidenceSourceObservation(
            source_type=source_type.source_type,
            name=source_type.name,
            confidence=source_type.confidence,
            freshness=source_type.freshness,
            metadata=_sanitize_evidence_metadata(source_type.metadata),
        )

    try:
        await recorder.record_evidence_source(context, observation)
    except Exception:
        logger.exception("Failed to record workspace evidence source observation")
