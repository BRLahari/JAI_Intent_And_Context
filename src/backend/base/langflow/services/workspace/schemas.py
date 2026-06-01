"""Read schemas for the Agent Workspace backend surface."""

from __future__ import annotations

import datetime  # noqa: TC003
import uuid  # noqa: TC003
from enum import Enum
from typing import Any

from pydantic import ConfigDict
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


class WorkspaceRunDisplayInfo(WorkspaceReadSchema):
    environment_chip_text: str | None = None
    scope_chip_text: str | None = None
    scope_locked: bool | None = None
    tenant_chip_text: str | None = None
    top_bar_title: str | None = None
    status_text: WorkspaceRunStatus | None = None
    progress_letters: list[str] = Field(default_factory=list)
    metrics_text: dict[str, str] = Field(default_factory=dict)
    approvals_text: str | None = None
    unread_notifications_count: int | None = None
    run_header_chip_values: dict[str, str] = Field(default_factory=dict)


class WorkspaceRunStageRead(WorkspaceReadSchema):
    id: uuid.UUID
    run_id: uuid.UUID
    label: str
    status: WorkspaceStageStatus
    position: int
    started_at: datetime.datetime | None = None
    completed_at: datetime.datetime | None = None
    metadata_json: dict[str, Any] | None = None


class WorkspaceToolChoiceRead(WorkspaceReadSchema):
    id: uuid.UUID
    run_id: uuid.UUID
    name: str
    reason: str | None = None
    score: float | None = None
    selected: bool = False
    metadata_json: dict[str, Any] | None = None


class WorkspaceRunMetricRead(WorkspaceReadSchema):
    id: uuid.UUID
    run_id: uuid.UUID
    name: str
    value: float
    unit: str | None = None
    status: str | None = None
    recorded_at: datetime.datetime
    metadata_json: dict[str, Any] | None = None


class WorkspaceRunSummary(WorkspaceReadSchema):
    id: uuid.UUID
    flow_id: uuid.UUID
    session_id: str | None = None
    trace_id: uuid.UUID | None = None
    title: str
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


class WorkspaceRunDetail(WorkspaceRunSummary):
    metadata_json: dict[str, Any] | None = None
    stages: list[WorkspaceRunStageRead] = Field(default_factory=list)
    tool_choices: list[WorkspaceToolChoiceRead] = Field(default_factory=list)
    metrics: list[WorkspaceRunMetricRead] = Field(default_factory=list)


class WorkspaceErrorResponse(WorkspaceReadSchema):
    detail: str
    code: str | None = None
