"""Lightweight workspace observation bridge for runtime components.

This module intentionally has no dependency on the Langflow backend package. It
uses context-local state so runtime code can emit workspace observations only
when a backend execution path explicitly installs a context and recorder.
"""

from __future__ import annotations

import logging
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


async def emit_evidence_source(observation: EvidenceSourceObservation) -> None:
    """Emit an evidence-source reference when both context and recorder are active."""
    context = _context_var.get()
    recorder = _recorder_var.get()
    if context is None or recorder is None:
        return

    try:
        await recorder.record_evidence_source(context, observation)
    except Exception:
        logger.exception("Failed to record workspace evidence source observation")
