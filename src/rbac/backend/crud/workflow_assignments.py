"""CRUD helpers for RBAC workflow group assignments."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from langflow.services.database.models.flow.model import Flow
from langflow.services.database.models.user.model import User
from sqlmodel import col, select

from rbac.backend.models import WorkflowGroupAssignment

if TYPE_CHECKING:
    from uuid import UUID

    from sqlmodel.ext.asyncio.session import AsyncSession


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class GroupWorkflowRecord:
    """Active group workflow assignment with workflow owner metadata."""

    assignment: WorkflowGroupAssignment
    workflow: Flow
    owner_id: UUID | None
    owner_username: str | None
    received: bool = False


async def get_assignment(
    session: AsyncSession,
    *,
    group_id: UUID,
    flow_id: UUID,
) -> WorkflowGroupAssignment | None:
    """Return an assignment row, including inactive historical rows."""
    statement = select(WorkflowGroupAssignment).where(
        WorkflowGroupAssignment.group_id == group_id,
        WorkflowGroupAssignment.flow_id == flow_id,
    )
    return (await session.exec(statement)).first()


async def get_active_assignment(
    session: AsyncSession,
    *,
    group_id: UUID,
    flow_id: UUID,
) -> WorkflowGroupAssignment | None:
    """Return the active assignment boundary for a group workflow, if present."""
    statement = select(WorkflowGroupAssignment).where(
        WorkflowGroupAssignment.group_id == group_id,
        WorkflowGroupAssignment.flow_id == flow_id,
        WorkflowGroupAssignment.is_active.is_(True),
    )
    return (await session.exec(statement)).first()


async def create_assignment(
    session: AsyncSession,
    *,
    group_id: UUID,
    flow_id: UUID,
    assigned_by: UUID,
) -> WorkflowGroupAssignment:
    """Create and flush a workflow group assignment row."""
    assignment = WorkflowGroupAssignment(group_id=group_id, flow_id=flow_id, assigned_by=assigned_by)
    session.add(assignment)
    await session.flush()
    return assignment


async def reactivate_assignment(
    session: AsyncSession,
    assignment: WorkflowGroupAssignment,
    *,
    assigned_by: UUID,
) -> WorkflowGroupAssignment:
    """Reactivate a previously inactive workflow assignment without duplicating it."""
    assignment.is_active = True
    assignment.assigned_by = assigned_by
    assignment.assigned_at = utc_now()
    assignment.removed_by = None
    assignment.removed_at = None
    session.add(assignment)
    await session.flush()
    return assignment


async def deactivate_assignment(
    session: AsyncSession,
    assignment: WorkflowGroupAssignment,
    *,
    removed_by: UUID,
) -> WorkflowGroupAssignment:
    """Soft-remove an active workflow assignment and flush."""
    assignment.is_active = False
    assignment.removed_by = removed_by
    assignment.removed_at = utc_now()
    session.add(assignment)
    await session.flush()
    return assignment


async def list_group_workflows(session: AsyncSession, *, group_id: UUID) -> list[GroupWorkflowRecord]:
    """List workflows with active assignments for a group, including owner metadata.

    Workflows without an active ``workflow_group_assignment`` are intentionally
    excluded so legacy owner-only workflows do not inherit group permissions.
    """
    statement = (
        select(WorkflowGroupAssignment, Flow, User)
        .join(Flow, WorkflowGroupAssignment.flow_id == Flow.id)
        .outerjoin(User, Flow.user_id == User.id)
        .where(
            WorkflowGroupAssignment.group_id == group_id,
            WorkflowGroupAssignment.is_active.is_(True),
        )
        .order_by(col(WorkflowGroupAssignment.assigned_at).desc())
    )
    rows = (await session.exec(statement)).all()
    return [
        GroupWorkflowRecord(
            assignment=assignment,
            workflow=workflow,
            owner_id=workflow.user_id,
            owner_username=owner.username if owner is not None else None,
            received=False,
        )
        for assignment, workflow, owner in rows
    ]
