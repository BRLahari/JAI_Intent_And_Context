"""Workflow group assignment service for RBAC V1."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from langflow.services.database.models.flow.model import Flow

from rbac.backend.constants import ACTION_READ, OBJECT_WORKFLOW
from rbac.backend.crud import groups as group_crud
from rbac.backend.crud import workflow_assignments as assignment_crud
from rbac.backend.services.audit import WORKFLOW_ASSIGNED_TO_GROUP, WORKFLOW_REMOVED_FROM_GROUP, create_audit_log
from rbac.backend.services.authorization import can_assign_workflow, can_view_group_page, is_superuser
from rbac.backend.services.permissions import has_group_permission

if TYPE_CHECKING:
    from uuid import UUID

    from sqlmodel.ext.asyncio.session import AsyncSession

    from rbac.backend.models import WorkflowGroupAssignment


async def assign_workflow_to_group(
    session: AsyncSession,
    actor_user: Any,
    *,
    group_id: UUID,
    flow_id: UUID,
    audit_metadata: dict[str, Any] | None = None,
    audit_when_already_active: bool = True,
) -> WorkflowGroupAssignment:
    """Assign a workflow to a group through the workflow assignment boundary.

    USER members cannot assign workflows. OWNER/ADMIN members may only assign
    their own workflows to groups where they have an active membership and the
    group is enabled. Superusers may assign any existing workflow.
    """
    await _require_group_and_flow(session, group_id=group_id, flow_id=flow_id)
    if not await can_assign_workflow(session, actor_user, group_id, flow_id):
        msg = "Actor is not allowed to assign this workflow to the group."
        raise PermissionError(msg)

    assignment = await assignment_crud.get_assignment(session, group_id=group_id, flow_id=flow_id)
    should_audit = audit_when_already_active
    if assignment is None:
        assignment = await assignment_crud.create_assignment(
            session,
            group_id=group_id,
            flow_id=flow_id,
            assigned_by=actor_user.id,
        )
        should_audit = True
    elif not assignment.is_active:
        assignment = await assignment_crud.reactivate_assignment(session, assignment, assigned_by=actor_user.id)
        should_audit = True

    if should_audit:
        metadata = {"flow_id": str(flow_id), "assignment_id": str(assignment.id)}
        if audit_metadata:
            metadata.update(audit_metadata)
        await create_audit_log(
            session,
            actor_user_id=actor_user.id,
            action=WORKFLOW_ASSIGNED_TO_GROUP,
            object_type="workflow_group_assignment",
            object_id=assignment.id,
            group_id=group_id,
            metadata=metadata,
        )
    return assignment


async def remove_workflow_assignment(
    session: AsyncSession,
    actor_user: Any,
    *,
    group_id: UUID,
    flow_id: UUID,
) -> WorkflowGroupAssignment:
    """Soft-remove an active workflow group assignment."""
    await _require_group_and_flow(session, group_id=group_id, flow_id=flow_id)
    if not await can_assign_workflow(session, actor_user, group_id, flow_id):
        msg = "Actor is not allowed to remove this workflow assignment."
        raise PermissionError(msg)

    assignment = await get_active_assignment(session, group_id=group_id, flow_id=flow_id)
    if assignment is None:
        msg = f"Active workflow assignment not found for group {group_id} and flow {flow_id}."
        raise LookupError(msg)

    removed_assignment = await assignment_crud.deactivate_assignment(session, assignment, removed_by=actor_user.id)
    await create_audit_log(
        session,
        actor_user_id=actor_user.id,
        action=WORKFLOW_REMOVED_FROM_GROUP,
        object_type="workflow_group_assignment",
        object_id=removed_assignment.id,
        group_id=group_id,
        metadata={"flow_id": str(flow_id), "assignment_id": str(removed_assignment.id)},
    )
    return removed_assignment


async def list_group_workflows(
    session: AsyncSession,
    actor_user: Any,
    *,
    group_id: UUID,
) -> list[assignment_crud.GroupWorkflowRecord]:
    """Return active assignment workflows visible from the group page.

    Legacy workflows without an active ``workflow_group_assignment`` remain
    owner-only because this list is built exclusively from active assignment
    rows and never from group permissions alone.
    """
    await _require_group(session, group_id)
    if not await can_view_group_page(session, actor_user, group_id):
        msg = "Actor is not allowed to view this group's workflows."
        raise PermissionError(msg)
    if not is_superuser(actor_user) and not await has_group_permission(session, group_id, OBJECT_WORKFLOW, ACTION_READ):
        msg = "Actor is not allowed to view this group's workflows."
        raise PermissionError(msg)
    return await assignment_crud.list_group_workflows(session, group_id=group_id)


async def get_active_assignment(
    session: AsyncSession,
    *,
    group_id: UUID,
    flow_id: UUID,
) -> WorkflowGroupAssignment | None:
    """Return the active assignment boundary for a group workflow, if present."""
    return await assignment_crud.get_active_assignment(session, group_id=group_id, flow_id=flow_id)


async def _require_group_and_flow(session: AsyncSession, *, group_id: UUID, flow_id: UUID) -> tuple[object, Flow]:
    group = await _require_group(session, group_id)
    flow = await session.get(Flow, flow_id)
    if flow is None:
        msg = f"Workflow not found: {flow_id}"
        raise LookupError(msg)
    return group, flow


async def _require_group(session: AsyncSession, group_id: UUID):
    group = await group_crud.get_group(session, group_id)
    if group is None:
        msg = f"Group not found: {group_id}"
        raise LookupError(msg)
    return group
