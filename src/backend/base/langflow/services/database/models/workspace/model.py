"""Database table skeletons for Agent Workspace runs and related records."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, Index, Integer, String, UniqueConstraint
from sqlalchemy import Enum as SQLEnum
from sqlmodel import JSON, Column, Field, SQLModel, Text

from langflow.services.workspace.schemas import WorkspaceRunStatus, WorkspaceStageStatus


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _enum_values(enum_cls):
    return [member.value for member in enum_cls]


class WorkspaceRun(SQLModel, table=True):  # type: ignore[call-arg]
    """Top-level Agent Workspace run record."""

    __tablename__ = "workspace_run"
    __table_args__ = (
        Index("ix_workspace_run_flow_id_created_at", "flow_id", "created_at"),
        Index("ix_workspace_run_tenant_id_created_at", "tenant_id", "created_at"),
        Index("ix_workspace_run_parent_run_id_lookup", "parent_run_id"),
        Index("ix_workspace_run_status", "status"),
        Index("ix_workspace_run_created_by_created_at", "created_by", "created_at"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    flow_id: UUID = Field(index=True)
    session_id: str | None = Field(default=None, index=True, nullable=True)
    trace_id: UUID | None = Field(default=None, index=True, nullable=True)
    title: str = Field(nullable=False)
    status: WorkspaceRunStatus = Field(
        default=WorkspaceRunStatus.PENDING,
        sa_column=Column(
            SQLEnum(WorkspaceRunStatus, name="workspace_run_status", values_callable=_enum_values),
            nullable=False,
        ),
    )
    tenant_id: str | None = Field(default=None, index=True, nullable=True)
    environment: str | None = Field(default=None, nullable=True)
    scope: str | None = Field(default=None, nullable=True)
    created_by: UUID | None = Field(default=None, index=True, nullable=True)
    parent_run_id: UUID | None = Field(default=None, index=True, nullable=True)
    created_at: datetime = Field(default_factory=_utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))
    updated_at: datetime = Field(default_factory=_utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))
    started_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))
    completed_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))
    failed_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))
    metadata_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON, nullable=True))


class WorkspaceRunEvent(SQLModel, table=True):  # type: ignore[call-arg]
    """Append-only event emitted during an Agent Workspace run."""

    __tablename__ = "workspace_run_event"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    run_id: UUID = Field(index=True, nullable=False)
    sequence: int = Field(default=0, nullable=False)
    event_type: str = Field(nullable=False, index=True)
    actor: str | None = Field(default=None, nullable=True)
    summary: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    payload_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    created_at: datetime = Field(default_factory=_utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))


class WorkspaceRunStage(SQLModel, table=True):  # type: ignore[call-arg]
    """Stage-level state for a workspace run."""

    __tablename__ = "workspace_run_stage"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    run_id: UUID = Field(index=True, nullable=False)
    label: str = Field(nullable=False)
    status: WorkspaceStageStatus = Field(
        default=WorkspaceStageStatus.PENDING,
        sa_column=Column(
            SQLEnum(WorkspaceStageStatus, name="workspace_stage_status", values_callable=_enum_values),
            nullable=False,
        ),
    )
    position: int = Field(default=0, nullable=False)
    started_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))
    completed_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))
    metadata_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON, nullable=True))

    @property
    def task_label(self) -> str | None:
        return (self.metadata_json or {}).get("task_label")


class WorkspaceToolChoice(SQLModel, table=True):  # type: ignore[call-arg]
    """Tool candidate or selection captured for a run."""

    __tablename__ = "workspace_tool_choice"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    run_id: UUID = Field(index=True, nullable=False)
    name: str = Field(nullable=False)
    reason: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    score: float | None = Field(default=None, nullable=True)
    selected: bool = Field(default=False, nullable=False)
    metadata_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    created_at: datetime = Field(default_factory=_utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))


class WorkspaceRunAttachment(SQLModel, table=True):  # type: ignore[call-arg]
    __tablename__ = "workspace_run_attachment"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    run_id: UUID = Field(index=True, nullable=False)
    name: str = Field(nullable=False)
    content_type: str | None = Field(default=None, nullable=True)
    uri: str | None = Field(default=None, nullable=True)
    metadata_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    created_at: datetime = Field(default_factory=_utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))


class WorkspaceGuardrailCheck(SQLModel, table=True):  # type: ignore[call-arg]
    __tablename__ = "workspace_guardrail_check"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    run_id: UUID = Field(index=True, nullable=False)
    name: str = Field(nullable=False)
    status: str = Field(nullable=False, index=True)
    detail: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    metadata_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    created_at: datetime = Field(default_factory=_utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))


class WorkspaceGuardrailEvent(SQLModel, table=True):  # type: ignore[call-arg]
    __tablename__ = "workspace_guardrail_event"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    run_id: UUID = Field(index=True, nullable=False)
    check_id: UUID | None = Field(default=None, index=True, nullable=True)
    status: str = Field(nullable=False, index=True)
    message: str = Field(sa_column=Column(Text, nullable=False))
    metadata_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    created_at: datetime = Field(default_factory=_utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))


class WorkspaceEvidenceSource(SQLModel, table=True):  # type: ignore[call-arg]
    __tablename__ = "workspace_evidence_source"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    run_id: UUID = Field(index=True, nullable=False)
    name: str = Field(nullable=False)
    source_type: str = Field(nullable=False)
    freshness: str | None = Field(default=None, nullable=True)
    confidence: float | None = Field(default=None, nullable=True)
    metadata_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    created_at: datetime = Field(default_factory=_utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))


class WorkspaceEvidenceScope(SQLModel, table=True):  # type: ignore[call-arg]
    """Server-authorized evidence scope available to a workspace user."""

    __tablename__ = "workspace_evidence_scope"
    __table_args__ = (
        Index("ix_workspace_evidence_scope_flow_tenant_scope", "flow_id", "tenant_id", "scope"),
        Index("ix_workspace_evidence_scope_user_tenant", "user_id", "tenant_id"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    flow_id: UUID = Field(index=True, nullable=False)
    user_id: UUID | None = Field(default=None, index=True, nullable=True)
    tenant_id: str | None = Field(default=None, index=True, nullable=True)
    scope: str = Field(nullable=False, index=True)
    metadata_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    created_at: datetime = Field(default_factory=_utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))
    updated_at: datetime = Field(default_factory=_utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))


class WorkspaceApprovalRequest(SQLModel, table=True):  # type: ignore[call-arg]
    __tablename__ = "workspace_approval_request"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    run_id: UUID = Field(index=True, nullable=False)
    title: str = Field(nullable=False)
    description: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    status: str = Field(default="PENDING", nullable=False, index=True)
    recommended_action: str | None = Field(default=None, nullable=True)
    created_at: datetime = Field(default_factory=_utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))
    resolved_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))
    resolved_by: UUID | None = Field(default=None, nullable=True)
    resolution_comment: str | None = Field(default=None, sa_column=Column(Text, nullable=True))


class WorkspaceMemoryEntry(SQLModel, table=True):  # type: ignore[call-arg]
    __tablename__ = "workspace_memory_entry"
    __table_args__ = (
        Index("ix_workspace_memory_entry_run_operation_created_at", "run_id", "operation", "created_at"),
        Index("ix_workspace_memory_entry_rolled_back_entry_id", "rolled_back_entry_id"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    run_id: UUID = Field(index=True, nullable=False)
    scope: str = Field(nullable=False, index=True)
    key: str = Field(nullable=False)
    value: str = Field(sa_column=Column(Text, nullable=False))
    operation: str = Field(default="write", sa_column=Column(String, nullable=False, server_default="write"))
    rollback_allowed: bool = Field(
        default=False,
        sa_column=Column(Boolean, nullable=False, server_default="false"),
    )
    trace_event_id: UUID | None = Field(default=None, nullable=True)
    rolled_back_entry_id: UUID | None = Field(default=None, nullable=True)
    reason: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    expires_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))
    metadata_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    created_at: datetime = Field(default_factory=_utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))


class WorkspaceOpsMetric(SQLModel, table=True):  # type: ignore[call-arg]
    __tablename__ = "workspace_ops_metric"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    run_id: UUID = Field(index=True, nullable=False)
    name: str = Field(nullable=False)
    value: float = Field(nullable=False)
    unit: str | None = Field(default=None, nullable=True)
    status: str | None = Field(default=None, nullable=True, index=True)
    recorded_at: datetime = Field(default_factory=_utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))
    metadata_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON, nullable=True))


class WorkspaceAnswerCacheEntry(SQLModel, table=True):  # type: ignore[call-arg]
    """A prior answer that may be reusable for a semantically equivalent question.

    ``scope_key`` is the reuse isolation boundary and participates in the unique
    constraint, so an entry can only ever be matched within the scope that produced
    it. In v1 it is always ``user:{user_id}``, which makes a cross-user hit
    unrepresentable rather than merely unlikely; the column exists so group- or
    tenant-wide reuse can widen the boundary later without a schema change.

    ``source_manifest_json`` records what the originating run actually read, as
    ``[{"source_type": ..., "resource_id": ..., "version_token": ...}]``. Answer
    validity is re-derived by asking each source whether its version token still
    matches, which is what keeps this generic across SQL, SharePoint, knowledge
    bases and anything registered later.
    """

    __tablename__ = "workspace_answer_cache_entry"
    __table_args__ = (
        UniqueConstraint(
            "scope_key",
            "question_hash",
            name="uq_workspace_answer_cache_entry_scope_question",
        ),
        Index("ix_workspace_answer_cache_entry_scope_expires_at", "scope_key", "expires_at"),
        Index("ix_workspace_answer_cache_entry_flow_id_created_at", "flow_id", "created_at"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    scope_key: str = Field(nullable=False, index=True)
    question_hash: str = Field(nullable=False, index=True)
    question_text: str = Field(sa_column=Column(Text, nullable=False))
    normalized_question: str = Field(sa_column=Column(Text, nullable=False))
    user_id: UUID = Field(index=True, nullable=False)
    flow_id: UUID = Field(index=True, nullable=False)
    source_run_id: UUID = Field(index=True, nullable=False)
    source_message_id: UUID | None = Field(default=None, nullable=True)
    answer_preview: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    plan_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    source_manifest_json: list[dict[str, Any]] | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    question_class: str = Field(
        default="operational", sa_column=Column(String, nullable=False, server_default="operational")
    )
    # False when any recorded source has no registered freshness probe, so validity
    # cannot be proven. Such entries may still supply a plan but never an answer.
    answer_eligible: bool = Field(
        default=False,
        sa_column=Column(Boolean, nullable=False, server_default="false"),
    )
    embedding_model: str | None = Field(default=None, nullable=True)
    hit_count: int = Field(default=0, sa_column=Column(Integer, nullable=False, server_default="0"))
    expires_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))
    last_validated_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))
    created_at: datetime = Field(default_factory=_utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))
    updated_at: datetime = Field(default_factory=_utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))
    metadata_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON, nullable=True))


class WorkspaceAnswerCacheProbe(SQLModel, table=True):  # type: ignore[call-arg]
    """Shadow-mode decision log: what the cache would have done, without doing it.

    One row per lookup. ``verdict`` is one of ``hit_fresh``, ``hit_stale``,
    ``miss_no_candidate``, ``miss_below_threshold``, ``rejected_guard``,
    ``rejected_scope`` or ``ineligible``. ``served`` stays ``False`` for the whole
    of Phase 1 and is what proves shadow mode actually held once serving is enabled.
    """

    __tablename__ = "workspace_answer_cache_probe"
    __table_args__ = (
        Index("ix_workspace_answer_cache_probe_verdict_created_at", "verdict", "created_at"),
        Index("ix_workspace_answer_cache_probe_scope_key_created_at", "scope_key", "created_at"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    run_id: UUID = Field(index=True, nullable=False)
    scope_key: str = Field(nullable=False, index=True)
    question_hash: str = Field(nullable=False, index=True)
    verdict: str = Field(nullable=False)
    matched_entry_id: UUID | None = Field(default=None, index=True, nullable=True)
    similarity: float | None = Field(default=None, nullable=True)
    reject_reason: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    freshness_json: list[dict[str, Any]] | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    estimated_tokens_saved: int | None = Field(default=None, nullable=True)
    lookup_ms: float | None = Field(default=None, nullable=True)
    served: bool = Field(
        default=False,
        sa_column=Column(Boolean, nullable=False, server_default="false"),
    )
    created_at: datetime = Field(default_factory=_utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))
