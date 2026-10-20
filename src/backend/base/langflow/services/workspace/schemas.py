"""Read schemas for the Agent Workspace backend surface."""

from __future__ import annotations

import datetime
import re
import uuid
from enum import Enum
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    field_validator,
    model_validator,
)
from pydantic import (
    Field as PydanticField,
)
from pydantic.alias_generators import to_camel
from sqlmodel import Field, SQLModel


class WorkspaceRunStatus(str, Enum):
    """Frontend-compatible lifecycle values for an Agent Workspace run."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    BLOCKED = "BLOCKED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class WorkspaceStageStatus(str, Enum):
    """Frontend-compatible lifecycle values for a workspace stage."""

    DONE = "DONE"
    ACTIVE = "ACTIVE"
    PENDING = "PENDING"
    BLOCKED = "BLOCKED"


class WorkspaceReadSchema(SQLModel):
    """Base read schema that serializes snake_case fields as frontend camelCase."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


def _default_run_metrics_text() -> dict[str, str]:
    return {
        "step": "—",
        "elapsed": "—",
        "events": "—",
        "p95": "—",
        "tokens": "—",
        "cost": "—",
    }


def _default_run_header_chip_values() -> dict[str, str]:
    return {"runId": "—", "path": "—"}


class WorkspaceUserUsageWindowResponse(WorkspaceReadSchema):
    window_start: datetime.datetime
    window_end: datetime.datetime
    window_hours: float = 24
    window_minutes: int = 1440
    total_tokens: int = 0
    agent_working_time_ms: int = 0
    run_count: int = 0
    active_run_count: int = 0
    scope: Literal["global", "flow", "shared_flow"] = "shared_flow"
    source_flow_id: uuid.UUID | None = None
    flow_id: uuid.UUID | None = None
    computed_at: datetime.datetime


class WorkspaceRunTopBarMetricsText(WorkspaceReadSchema):
    step: str = "—"
    elapsed: str = "—"
    events: str = "—"
    p95: str = "—"
    tokens: str = "—"
    cost: str = "—"


class WorkspaceRunTopBarApprovalSummary(WorkspaceReadSchema):
    pending_count: int = 0


class WorkspaceRunTopBarNotificationSummary(WorkspaceReadSchema):
    warning_count: int = 0
    error_count: int = 0
    attention_count: int = 0


class WorkspaceRunDisplayInfo(WorkspaceReadSchema):
    environment_chip_text: str = "—"
    scope_chip_text: str = "—"
    scope_locked: bool = False
    tenant_chip_text: str = "—"
    top_bar_title: str = "Untitled run"
    status_text: WorkspaceRunStatus = WorkspaceRunStatus.PENDING
    progress_letters: list[str] = Field(default_factory=list)
    metrics_text: dict[str, str] = Field(default_factory=_default_run_metrics_text)
    approvals_text: str = "—"
    notification_attention_count: int = 0
    # Backward-compatible alias for older frontend payload consumers. This is an attention count,
    # not an unread/read-state count; remove only after all clients consume notificationAttentionCount.
    unread_notifications_count: int = 0
    run_header_chip_values: dict[str, str] = Field(default_factory=_default_run_header_chip_values)

    @model_validator(mode="before")
    @classmethod
    def sync_notification_attention_aliases(cls, values: Any) -> Any:
        """Keep the legacy unread field aligned with attention-count semantics."""
        if isinstance(values, dict):
            next_values = dict(values)
            attention_keys = ("notification_attention_count", "notificationAttentionCount")
            unread_keys = ("unread_notifications_count", "unreadNotificationsCount")
            attention_value = next((next_values[key] for key in attention_keys if key in next_values), None)
            unread_value = next((next_values[key] for key in unread_keys if key in next_values), None)
            if attention_value is None and unread_value is not None:
                next_values["notification_attention_count"] = unread_value
            if unread_value is None and attention_value is not None:
                next_values["unread_notifications_count"] = attention_value
            return next_values
        return values


class WorkspaceRunTopBarStage(WorkspaceReadSchema):
    id: uuid.UUID
    label: str
    status: WorkspaceStageStatus
    position: int


class WorkspaceRunStageRead(WorkspaceReadSchema):
    id: uuid.UUID
    run_id: uuid.UUID
    label: str
    status: WorkspaceStageStatus
    position: int
    started_at: datetime.datetime | None = None
    completed_at: datetime.datetime | None = None
    task_label: str | None = None


class WorkspaceToolChoiceRead(WorkspaceReadSchema):
    id: uuid.UUID
    run_id: uuid.UUID
    name: str
    reason: str | None = None
    score: float | None = None
    selected: bool = False


class WorkspaceRunMetricRead(WorkspaceReadSchema):
    id: uuid.UUID
    run_id: uuid.UUID
    name: str
    value: float
    unit: str | None = None
    status: str | None = None
    recorded_at: datetime.datetime


class WorkspaceRunEventRead(WorkspaceReadSchema):
    id: uuid.UUID
    run_id: uuid.UUID
    sequence: int
    event_type: str
    actor: str | None = None
    summary: str | None = None
    created_at: datetime.datetime


class WorkspaceGuardrailCheckRead(WorkspaceReadSchema):
    id: uuid.UUID
    run_id: uuid.UUID
    name: str
    status: str
    detail: str | None = None
    metadata_: dict[str, Any] = Field(default_factory=dict, alias="metadata")
    created_at: datetime.datetime


class WorkspaceGuardrailEventRead(WorkspaceReadSchema):
    id: uuid.UUID
    run_id: uuid.UUID
    check_id: uuid.UUID | None = None
    status: str
    message: str
    metadata_: dict[str, Any] = Field(default_factory=dict, alias="metadata")
    created_at: datetime.datetime


class WorkspaceEvidenceSourceRead(WorkspaceReadSchema):
    id: uuid.UUID
    run_id: uuid.UUID
    name: str
    source_type: str
    freshness: str | None = None
    confidence: float | None = None
    created_at: datetime.datetime


class WorkspaceApprovalRequestRead(WorkspaceReadSchema):
    id: uuid.UUID
    run_id: uuid.UUID
    title: str
    description: str | None = None
    status: str
    recommended_action: str | None = None
    created_at: datetime.datetime
    resolved_at: datetime.datetime | None = None
    resolved_by: uuid.UUID | None = None
    resolution_comment: str | None = None


class WorkspaceApprovalRequestListResponse(WorkspaceReadSchema):
    items: list[WorkspaceApprovalRequestRead] = Field(default_factory=list)


class WorkspaceMemoryEntryRead(WorkspaceReadSchema):
    id: uuid.UUID
    run_id: uuid.UUID
    scope: str
    key: str
    operation: str = "write"
    rollback_allowed: bool = False
    trace_event_id: uuid.UUID | None = None
    rolled_back_entry_id: uuid.UUID | None = None
    reason: str | None = None
    expires_at: datetime.datetime | None = None
    created_at: datetime.datetime


class WorkspaceMemoryLedgerEntryRead(WorkspaceReadSchema):
    """Frontend Phase 6 memory-ledger row with camelCase and legacy expiry aliases."""

    id: uuid.UUID
    scope: str
    operation: str
    key: str
    value: str | None = None
    redacted_value: str | None = None
    reason: str | None = None
    expires_at: datetime.datetime | None = Field(default=None, alias="expiry")
    rollback_allowed: bool = False
    created_at: datetime.datetime
    trace_event_id: uuid.UUID | None = None
    source: str | None = PydanticField(default=None, exclude_if=lambda value: value is None)
    tokens_saved: int | None = PydanticField(default=None, exclude_if=lambda value: value is None)
    """Tokens this row avoided or, on a write, cost to produce. Counts only, never content."""


class WorkspaceMemoryLedgerResponse(WorkspaceReadSchema):
    items: list[WorkspaceMemoryLedgerEntryRead] = Field(default_factory=list)


class WorkspaceMemoryRollbackResponse(WorkspaceMemoryLedgerEntryRead):
    """Ledger row created by a Phase 6 memory rollback operation."""

    run_id: uuid.UUID | None = None
    memory_entry_id: uuid.UUID | None = None
    rolled_back: bool = True


class WorkspaceMemoryExportMetadata(WorkspaceReadSchema):
    generated_at: datetime.datetime
    format: Literal["json"] = "json"
    entry_count: int = 0
    sanitized: bool = True
    included_fields: list[str] = Field(default_factory=list)


class WorkspaceMemoryExportResponse(WorkspaceReadSchema):
    metadata_: WorkspaceMemoryExportMetadata = Field(alias="metadata")
    items: list[WorkspaceMemoryLedgerEntryRead] = Field(default_factory=list)


class WorkspaceRunMemoryResponse(WorkspaceReadSchema):
    items: list[WorkspaceMemoryLedgerEntryRead] = Field(default_factory=list)


class WorkspaceOpsMetricRead(WorkspaceReadSchema):
    id: uuid.UUID
    run_id: uuid.UUID
    name: str
    value: float
    unit: str | None = None
    status: str | None = None
    recorded_at: datetime.datetime


class WorkspaceOpsEvalMetric(WorkspaceReadSchema):
    id: uuid.UUID | str
    name: str
    score: float
    threshold: float
    status: str


class WorkspaceOpsSignal(WorkspaceReadSchema):
    id: uuid.UUID | str
    label: str
    value: str
    tone: Literal["default", "success", "warning"] | None = None


class WorkspaceLatencySample(WorkspaceReadSchema):
    timestamp: datetime.datetime | str
    p50_ms: float
    p95_ms: float


class WorkspaceRegressionWatch(WorkspaceReadSchema):
    open_count: int = 0
    label: str = "open vs last release"
    trend_points: list[float] = Field(default_factory=list)


class WorkspaceRunOpsResponse(WorkspaceReadSchema):
    items: list[WorkspaceOpsMetricRead] = Field(default_factory=list)
    ops_eval_metrics: list[WorkspaceOpsEvalMetric] = Field(default_factory=list)
    ops_signals: list[WorkspaceOpsSignal] = Field(default_factory=list)
    latency_samples: list[WorkspaceLatencySample] = Field(default_factory=list)
    regression_watch: WorkspaceRegressionWatch = Field(default_factory=WorkspaceRegressionWatch)
    computed_at: datetime.datetime | None = None


class WorkspaceOpsResponse(WorkspaceReadSchema):
    eval_metrics: list[WorkspaceOpsEvalMetric] = Field(default_factory=list)
    signals: list[WorkspaceOpsSignal] = Field(default_factory=list)
    latency_samples: list[WorkspaceLatencySample] = Field(default_factory=list)
    regression_watch: WorkspaceRegressionWatch = Field(default_factory=WorkspaceRegressionWatch)


class WorkspaceMessageSummary(WorkspaceReadSchema):
    flow_id: uuid.UUID
    session_id: str
    message_count: int
    first_message_at: datetime.datetime | None = None
    last_message_at: datetime.datetime | None = None


class WorkspaceTraceSummary(WorkspaceReadSchema):
    trace_id: uuid.UUID
    has_trace: bool = True


class WorkspaceRunSummary(WorkspaceReadSchema):
    id: uuid.UUID
    flow_id: uuid.UUID
    session_id: str | None = None
    trace_id: uuid.UUID | None = None
    title: str = "Untitled run"
    status: WorkspaceRunStatus
    tenant_id: str | None = None
    environment: str | None = None
    scope: str | None = None
    created_by: uuid.UUID | None = None
    parent_run_id: uuid.UUID | None = None
    created_at: datetime.datetime
    updated_at: datetime.datetime
    started_at: datetime.datetime | None = None
    completed_at: datetime.datetime | None = None
    failed_at: datetime.datetime | None = None
    display: WorkspaceRunDisplayInfo | None = None


_WORKSPACE_RUN_CANCEL_METADATA_KEYS = ("cancelled", "cancelled_at", "cancel_reason", "cancelled_by")


class WorkspaceRunTopBarResponse(WorkspaceReadSchema):
    id: uuid.UUID
    title: str = "Untitled run"
    status: WorkspaceRunStatus
    environment: str = "—"
    scope: str = "—"
    tenant: str = "—"
    display: WorkspaceRunDisplayInfo
    stages: list[WorkspaceRunTopBarStage] = Field(default_factory=list)
    metrics_text: WorkspaceRunTopBarMetricsText = Field(default_factory=WorkspaceRunTopBarMetricsText)
    approval_summary: WorkspaceRunTopBarApprovalSummary = Field(default_factory=WorkspaceRunTopBarApprovalSummary)
    notification_summary: WorkspaceRunTopBarNotificationSummary = Field(
        default_factory=WorkspaceRunTopBarNotificationSummary
    )


class WorkspaceRunCancelResponse(WorkspaceReadSchema):
    cancelled: bool = True
    event_id: uuid.UUID
    status: WorkspaceRunStatus
    metadata_: dict[str, Any] = Field(default_factory=dict, alias="metadata")
    run: WorkspaceRunSummary | None = None

    @field_validator("metadata_")
    @classmethod
    def filter_public_metadata(cls, value: dict[str, Any]) -> dict[str, Any]:
        return {key: value[key] for key in _WORKSPACE_RUN_CANCEL_METADATA_KEYS if key in value}


class WorkspaceRunListItem(WorkspaceReadSchema):
    id: uuid.UUID
    title: str
    agent_name: str = "—"
    status: WorkspaceRunStatus
    time_label: str


class WorkspaceRunListResponse(WorkspaceReadSchema):
    items: list[WorkspaceRunListItem] = Field(default_factory=list)
    next_cursor: str | None = None


class WorkspaceSessionListItem(WorkspaceReadSchema):
    """Frontend list row for an Agent Workspace conversation session."""

    id: str
    title: str = "Default Session"
    has_messages: bool = False
    run_id: uuid.UUID | None = None
    status: WorkspaceRunStatus | None = None
    agent_name: str = "—"
    updated_at: datetime.datetime | None = None
    time_label: str = "—"
    is_default: bool = False


class WorkspaceSessionListResponse(WorkspaceReadSchema):
    """Paginated response for Agent Workspace conversation sessions."""

    items: list[WorkspaceSessionListItem] = Field(default_factory=list)
    next_cursor: str | None = None


class WorkspaceRunEventItem(WorkspaceRunEventRead):
    level: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


WorkspaceRunEventListItem = WorkspaceRunEventItem


class WorkspaceRunEventListResponse(WorkspaceReadSchema):
    items: list[WorkspaceRunEventItem] = Field(default_factory=list)
    next_cursor: str | None = None


class WorkspaceTraceResponse(WorkspaceReadSchema):
    trace_id: uuid.UUID | None = None
    lanes: list[dict[str, Any]] = Field(default_factory=list)
    segments: list[dict[str, Any]] = Field(default_factory=list)
    raw_events: list[dict[str, Any]] = Field(default_factory=list)
    retry_groups: list[dict[str, Any]] = Field(default_factory=list)


class WorkspaceTraceSummaryResponse(WorkspaceReadSchema):
    timeline: list[dict[str, Any]] = Field(default_factory=list)
    handoff: dict[str, Any] = Field(default_factory=dict)
    replay_available: bool = False


class WorkspaceRunTraceResponse(WorkspaceTraceResponse):
    run_id: uuid.UUID | None = None
    trace: dict[str, Any] = Field(default_factory=dict)
    trace_events: list[dict[str, Any]] = Field(default_factory=list)
    events: list[WorkspaceRunEventItem] = Field(default_factory=list)
    summary: WorkspaceTraceSummary | None = None


class WorkspaceRunGuardrailsResponse(WorkspaceReadSchema):
    summary: dict[str, Any] = Field(default_factory=dict)
    checks: list[WorkspaceGuardrailCheckRead] = Field(default_factory=list)
    events: list[WorkspaceGuardrailEventRead] = Field(default_factory=list)


class WorkspaceEvidenceSourceItem(WorkspaceReadSchema):
    id: uuid.UUID
    run_id: uuid.UUID
    name: str | None = None
    name_redacted: bool = False
    source_type: str
    confidence: float | None = None
    freshness: str | None = None
    metadata_: dict[str, Any] = Field(default_factory=dict, alias="metadata")
    created_at: datetime.datetime


class WorkspaceEvidenceResponse(WorkspaceReadSchema):
    summary: dict[str, Any] = Field(default_factory=dict)
    evidence_sources: list[WorkspaceEvidenceSourceItem] = Field(default_factory=list)
    confidence: float | None = None
    freshness: str | None = None


class WorkspaceRunEvidenceResponse(WorkspaceEvidenceResponse):
    sources: list[WorkspaceEvidenceSourceItem] = Field(default_factory=list)


class WorkspaceEvidenceScopeRead(WorkspaceReadSchema):
    scope: str
    id: uuid.UUID | None = None
    tenant_id: str | None = None
    run_count: int = 0
    disabled: bool = False
    disabled_reason: str | None = None


class WorkspaceEvidenceScopeListResponse(WorkspaceReadSchema):
    items: list[WorkspaceEvidenceScopeRead] = Field(default_factory=list)


class WorkspaceRunMessageRead(WorkspaceReadSchema):
    id: uuid.UUID
    flow_id: uuid.UUID | None = None
    session_id: str
    timestamp: datetime.datetime
    actor: str | None = None
    sender: str
    sender_name: str
    text: str
    files: list[str] = Field(default_factory=list)
    error: bool = False
    edit: bool = False
    category: str = "message"
    content_blocks: list[dict[str, Any]] = Field(default_factory=list)
    properties: dict[str, Any] = Field(default_factory=dict)
    session_metadata: dict[str, Any] | None = None

    @model_validator(mode="after")
    def default_actor_from_sender(self):
        """Populate the frontend actor field from legacy MessageTable sender values when omitted."""
        if self.actor:
            return self
        sender = self.sender.strip().lower()
        if sender in {"user", "human"}:
            self.actor = "user"
        elif sender in {"ai", "assistant", "bot", "machine"}:
            self.actor = "assistant"
        elif sender == "tool":
            self.actor = "tool"
        else:
            self.actor = sender or None
        return self


class WorkspaceRunMessageListResponse(WorkspaceReadSchema):
    items: list[WorkspaceRunMessageRead] = Field(default_factory=list)
    next_cursor: str | None = None


class WorkspaceRunMessageCreateResponse(WorkspaceRunMessageRead):
    """Response payload returned after a workspace run message is created."""

    execution_metadata: dict[str, Any] = Field(default_factory=dict)


class WorkspaceRunAttachmentRead(WorkspaceReadSchema):
    id: uuid.UUID
    filename: str
    mime_type: str | None = None
    size_bytes: int
    created_at: datetime.datetime
    uri: str
    file_path: str


class WorkspaceRunStreamEvent(WorkspaceReadSchema):
    event: str
    run_id: uuid.UUID | None = None
    timestamp: datetime.datetime = Field(default_factory=lambda: datetime.datetime.now(datetime.UTC))
    payload: dict[str, Any] = Field(default_factory=dict)
    data: dict[str, Any] = Field(default_factory=dict)


class WorkspaceWriteSchema(BaseModel):
    """Base write schema that accepts frontend camelCase fields and rejects unknown input."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
        str_strip_whitespace=True,
    )


class WorkspaceSessionRenameRequest(WorkspaceWriteSchema):
    """Payload for renaming a mutable Agent Workspace session display title."""

    title: str = Field(min_length=1, max_length=255)


MAX_SESSION_ID_LENGTH = 255
SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9_.:-]+$")


class WorkspaceRunCreate(WorkspaceWriteSchema):
    title: str = Field(default="Untitled run", min_length=1, max_length=255)
    initial_message: str | None = Field(default=None, max_length=10_000)
    session_id: str | None = Field(default=None, max_length=MAX_SESSION_ID_LENGTH)
    tenant_id: str | None = Field(default=None, max_length=255)
    environment: str | None = Field(default=None, max_length=255)
    scope: str | None = Field(default=None, max_length=255)
    files: list[str] = Field(default_factory=list, max_length=20)
    evidence_scope_id: uuid.UUID | None = None
    agent_name: str | None = Field(default=None, max_length=255)

    @field_validator("session_id", mode="before")
    @classmethod
    def validate_session_id(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, str):
            return value
        stripped = value.strip()
        if not stripped:
            msg = "session_id cannot be empty"
            raise ValueError(msg)
        if len(stripped) > MAX_SESSION_ID_LENGTH:
            msg = "session_id must be at most 255 characters"
            raise ValueError(msg)
        if not SESSION_ID_PATTERN.fullmatch(stripped):
            msg = "session_id may only contain letters, numbers, underscores, hyphens, periods, and colons"
            raise ValueError(msg)
        return stripped


class WorkspaceRunBranchCreate(WorkspaceWriteSchema):
    """Request payload for creating a child run from an existing workspace run."""

    title: str = Field(default="Untitled run", min_length=1, max_length=255)
    from_message_id: uuid.UUID | None = None
    copy_evidence_scope: bool = False
    copy_memory_scope: bool = False
    copy_tool_choices: bool = False
    initial_message: str | None = Field(default=None, max_length=10_000)


class WorkspaceRunSafeMetadata(WorkspaceWriteSchema):
    """Safe display metadata clients may update on a workspace run."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="ignore",
        str_strip_whitespace=True,
    )

    scope_locked: bool | None = None
    pinned: bool | None = None


class WorkspaceRunUpdate(WorkspaceWriteSchema):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    scope_locked: bool | None = None
    pinned: bool | None = None
    metadata: WorkspaceRunSafeMetadata | None = None


class WorkspaceRunCancelRequest(WorkspaceWriteSchema):
    reason: str | None = Field(default=None, max_length=10_000)

    @field_validator("reason", mode="before")
    @classmethod
    def strip_blank_reason(cls, value: Any) -> Any:
        if value is None or not isinstance(value, str):
            return value
        stripped = value.strip()
        return stripped or None


class WorkspaceApprovalRequestResolve(WorkspaceWriteSchema):
    action: Literal["approve", "deny", "review"]
    comment: str | None = Field(default=None, max_length=10_000)


class WorkspaceMemoryRollbackRequest(WorkspaceWriteSchema):
    reason: str = Field(min_length=1, max_length=10_000)


class WorkspaceSessionDisplayTitleGenerationRequest(WorkspaceWriteSchema):
    """Optional AI session-title generation settings for a workspace message send."""

    enabled: bool = False
    provider: str | None = Field(default=None, max_length=255)
    name: str | None = Field(default=None, max_length=255)


class WorkspaceRunMessageCreate(WorkspaceWriteSchema):
    text: str = Field(min_length=1, max_length=10_000)
    files: list[str] = Field(default_factory=list, max_length=20)
    evidence_scope_id: uuid.UUID | None = None
    agent_name: str | None = Field(default=None, max_length=255)
    session_display_title_generation: WorkspaceSessionDisplayTitleGenerationRequest | None = None


class WorkspaceRunPlanStep(WorkspaceReadSchema):
    id: uuid.UUID
    index: int
    label: str
    status: WorkspaceStageStatus


class WorkspaceRunDetail(WorkspaceRunSummary):
    run_display_id: str = "—"
    agent_name: str = "—"
    agent_path: str = "—"
    tenant: str = "—"
    initiated_by: str = "—"
    current_step: int = 0
    total_steps: int = 0
    plan: list[WorkspaceRunPlanStep] = Field(default_factory=list)
    approval: dict[str, Any] = Field(default_factory=dict)
    uncertainty: dict[str, Any] = Field(default_factory=dict)
    evidence: dict[str, Any] = Field(default_factory=dict)
    guardrails: dict[str, Any] = Field(default_factory=dict)
    trace: dict[str, Any] = Field(default_factory=dict)
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    stages: list[WorkspaceRunStageRead] = Field(default_factory=list)
    tool_choices: list[WorkspaceToolChoiceRead] = Field(default_factory=list)
    metrics: list[WorkspaceRunMetricRead] = Field(default_factory=list)
    events: list[WorkspaceRunEventRead] = Field(default_factory=list)
    guardrail_checks: list[WorkspaceGuardrailCheckRead] = Field(default_factory=list)
    guardrail_events: list[WorkspaceGuardrailEventRead] = Field(default_factory=list)
    evidence_sources: list[WorkspaceEvidenceSourceRead] = Field(default_factory=list)
    approval_requests: list[WorkspaceApprovalRequestRead] = Field(default_factory=list)
    memory_entries: list[WorkspaceMemoryEntryRead] = Field(default_factory=list)
    trace_events: list[dict[str, Any]] = Field(default_factory=list)
    memory_ledger: list[dict[str, Any]] = Field(default_factory=list)
    ops_eval_metrics: list[dict[str, Any]] = Field(default_factory=list)
    latency_samples: list[dict[str, Any]] = Field(default_factory=list)
    stage_summary: dict[str, int] = Field(default_factory=dict)
    message_summary: WorkspaceMessageSummary | None = None
    trace_summary: WorkspaceTraceSummary | None = None


class WorkspaceRunExportMessage(WorkspaceReadSchema):
    id: uuid.UUID
    timestamp: datetime.datetime
    actor: str | None = None
    text: str
    error: bool = False
    category: str = "message"
    content_blocks: list[dict[str, Any]] = Field(default_factory=list)


class WorkspaceRunExportTrace(WorkspaceReadSchema):
    summary: WorkspaceTraceSummaryResponse = Field(default_factory=WorkspaceTraceSummaryResponse)
    trace_id: uuid.UUID | None = None
    lanes: list[dict[str, Any]] = Field(default_factory=list)
    segments: list[dict[str, Any]] = Field(default_factory=list)
    events: list[dict[str, Any]] = Field(default_factory=list)
    retry_groups: list[dict[str, Any]] = Field(default_factory=list)


class WorkspaceRunExportEvidence(WorkspaceReadSchema):
    summary: dict[str, Any] = Field(default_factory=dict)
    sources: list[WorkspaceEvidenceSourceItem] = Field(default_factory=list)
    confidence: float | None = None
    freshness: str | None = None


class WorkspaceRunExportMemoryEntry(WorkspaceMemoryLedgerEntryRead):
    """Safe memory-ledger row included in a full workspace run export."""


class WorkspaceRunExportOpsMetric(WorkspaceReadSchema):
    id: uuid.UUID
    name: str
    value: float
    unit: str | None = None
    status: str | None = None
    recorded_at: datetime.datetime


class WorkspaceRunExportAuditMetadata(WorkspaceReadSchema):
    event_type: str = "run.exported"
    generated_at: datetime.datetime
    format: Literal["json", "markdown"]
    included_sections: list[str] = Field(default_factory=list)


class WorkspaceRunExport(WorkspaceReadSchema):
    run: WorkspaceRunSummary
    messages: list[WorkspaceRunExportMessage] = Field(default_factory=list)
    audit: WorkspaceRunExportAuditMetadata
    trace: WorkspaceRunExportTrace | None = None
    evidence: WorkspaceRunExportEvidence | None = None
    memory: list[WorkspaceRunExportMemoryEntry] | None = None
    ops_metrics: list[WorkspaceRunExportOpsMetric] | None = None


class WorkspaceRunMemoryExportResponse(WorkspaceReadSchema):
    run_id: uuid.UUID
    format: Literal["json"] = "json"
    memory: list[WorkspaceMemoryLedgerEntryRead] = Field(default_factory=list)


class WorkspaceErrorResponse(WorkspaceReadSchema):
    detail: str
    code: str | None = None
