"""Pydantic/SQLModel schemas for RBAC workflow group assignments."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import Any
from uuid import UUID  # noqa: TC003

from pydantic import ConfigDict
from sqlmodel import Field, SQLModel


class _RbacSchema(SQLModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True, populate_by_name=True)


class WorkflowAssignmentCreateRequest(_RbacSchema):
    """Request payload for assigning a workflow to a group."""

    group_id: UUID
    flow_id: UUID


class WorkflowAssignmentUpdateRequest(_RbacSchema):
    """Request payload for toggling an assignment lifecycle."""

    is_active: bool


class WorkflowAssignmentListRequest(_RbacSchema):
    """Query-style filters for group workflow assignments."""

    group_id: UUID
    active_only: bool = True
    owner_user_id: UUID | None = None
    received_only: bool = False
    limit: int | None = Field(default=None, ge=1, le=500)
    offset: int = Field(default=0, ge=0)


class WorkflowAssignmentDetailRequest(_RbacSchema):
    """Request object for retrieving one workflow assignment."""

    group_id: UUID
    flow_id: UUID
    include_received_marker: bool = True


class WorkflowAssignmentResponse(_RbacSchema):
    """Assignment boundary metadata."""

    id: UUID
    flow_id: UUID
    group_id: UUID
    assigned_by: UUID
    assigned_at: datetime
    is_active: bool
    removed_by: UUID | None = None
    removed_at: datetime | None = None


class WorkflowBasicInfo(_RbacSchema):
    """Basic workflow fields shown in group workflow responses."""

    id: UUID
    name: str
    description: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    icon: str | None = None
    icon_bg_color: str | None = None
    gradient: str | None = None
    endpoint_name: str | None = None
    is_component: bool | None = None
    folder_id: UUID | None = None
    project_id: UUID | None = None
    data: dict[str, Any] | None = None


class WorkflowOwnerMetadata(_RbacSchema):
    """Owner metadata for a workflow assigned to a group."""

    owner_id: UUID | None = None
    owner_username: str | None = None
    owner_email: str | None = None
    owner_profile_image: str | None = None


class WorkflowAssignmentMetadata(_RbacSchema):
    """Assignment metadata for a group workflow response."""

    id: UUID
    assigned_by: UUID
    assigned_at: datetime
    is_active: bool
    removed_by: UUID | None = None
    removed_at: datetime | None = None


class ReceivedWorkflowMarker(_RbacSchema):
    """Reserved marker for workflows received through copy distribution."""

    id: UUID | None = None
    workflow_id: UUID | None = None
    flow_id: UUID | None = None
    source_flow_id: UUID | None = None
    source_flow_name: str | None = None
    source_owner_id: UUID | None = None
    source_owner_username: str | None = None
    group_id: UUID | None = None
    group_name: str | None = None
    distribution_id: UUID | None = None
    target_flow_id: UUID | None = None
    distributed_by: UUID | None = None
    distributed_at: datetime | None = None
    status: str | None = None
    note: str | None = None


class GroupWorkflowResponse(_RbacSchema):
    """Group workflow response with workflow, owner, assignment, and received-marker fields."""

    workflow: WorkflowBasicInfo
    owner: WorkflowOwnerMetadata
    assignment: WorkflowAssignmentMetadata
    received_marker: ReceivedWorkflowMarker | None = None
    received: bool = False
    can_view: bool | None = None
    can_edit: bool | None = None
    can_run: bool | None = None
    can_distribute: bool | None = None


class WorkflowAssignmentCreateResponse(WorkflowAssignmentResponse):
    """Response returned after assigning a workflow."""


class WorkflowAssignmentUpdateResponse(WorkflowAssignmentResponse):
    """Response returned after changing assignment lifecycle state."""


class WorkflowAssignmentListResponse(_RbacSchema):
    """Response envelope for group workflow list results."""

    items: list[GroupWorkflowResponse]
    total: int | None = Field(default=None, ge=0)
    limit: int | None = Field(default=None, ge=1)
    offset: int = Field(default=0, ge=0)


class WorkflowAssignmentDetailResponse(GroupWorkflowResponse):
    """Detailed group workflow response."""
