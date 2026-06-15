"""Read helpers for RBAC group workflow resources."""

from __future__ import annotations

import ast
import json
from typing import TYPE_CHECKING, Any

from langflow.services.database.models.flow.model import Flow
from langflow.services.database.models.flow_version.model import FlowVersion, FlowVersionReadWithData
from langflow.services.database.models.folder.model import Folder
from langflow.services.database.models.message.model import MessageTable
from langflow.services.database.models.transactions.model import TransactionTable
from langflow.services.database.models.user.model import User
from sqlmodel import col, select

from rbac.backend.constants import (
    ACTION_READ_LINKED,
    ACTION_VIEW_HISTORY,
    ACTION_VIEW_LOGS,
    ACTION_VIEW_MESSAGES,
    OBJECT_PROJECT,
    OBJECT_WORKFLOW,
)
from rbac.backend.crud import groups as group_crud
from rbac.backend.schemas.workflow_assignments import (
    GroupWorkflowResponse,
    WorkflowAssignmentMetadata,
    WorkflowBasicInfo,
    WorkflowOwnerMetadata,
)
from rbac.backend.services.audit import (
    ADMIN_VIEWED_WORKFLOW,
    ADMIN_VIEWED_WORKFLOW_HISTORY,
    ADMIN_VIEWED_WORKFLOW_LOGS,
    ADMIN_VIEWED_WORKFLOW_MESSAGES,
    create_audit_log,
)
from rbac.backend.services.authorization import (
    can_read_group_workflow,
    can_view_group_page,
    has_enabled_group_permission,
    is_superuser,
)
from rbac.backend.services.sanitizer import sanitize_for_cross_user_read
from rbac.backend.services.workflow_assignments import get_active_assignment

if TYPE_CHECKING:
    from uuid import UUID

    from langflow.services.database.models.user.model import UserRead
    from sqlmodel.ext.asyncio.session import AsyncSession

    from rbac.backend.models import WorkflowGroupAssignment
    from rbac.backend.services.audit import AuditAction


async def get_group_workflow_detail(
    session: AsyncSession,
    actor_user: User | UserRead,
    *,
    group_id: UUID,
    flow_id: UUID,
) -> GroupWorkflowResponse:
    """Return a group-assigned workflow detail response for an authorized actor."""
    flow, assignment = await _require_group_workflow_read(session, actor_user, group_id=group_id, flow_id=flow_id)
    await _audit_cross_user_read(
        session, actor_user, group_id, flow, ADMIN_VIEWED_WORKFLOW, metadata={"resource": "workflow"}
    )
    return await _workflow_response(session, actor_user, flow, assignment=assignment, include_data=True)


async def get_group_workflow_messages(
    session: AsyncSession,
    actor_user: User | UserRead,
    *,
    group_id: UUID,
    flow_id: UUID,
) -> list[dict[str, Any]]:
    """Return messages for a group-assigned workflow visible to an authorized actor."""
    flow, _assignment = await _require_group_workflow_read(
        session,
        actor_user,
        group_id=group_id,
        flow_id=flow_id,
        required_permission=(OBJECT_WORKFLOW, ACTION_VIEW_MESSAGES),
    )
    statement = select(MessageTable).where(MessageTable.flow_id == flow_id).order_by(col(MessageTable.timestamp).asc())
    messages = (await session.exec(statement)).all()
    await _audit_cross_user_read(session, actor_user, group_id, flow, ADMIN_VIEWED_WORKFLOW_MESSAGES)
    return [
        _sanitize_if_cross_user(
            message.model_dump(),
            actor_user=actor_user,
            flow=flow,
        )
        for message in messages
    ]


async def get_group_workflow_logs(
    session: AsyncSession,
    actor_user: User | UserRead,
    *,
    group_id: UUID,
    flow_id: UUID,
) -> list[dict[str, Any]]:
    """Return execution logs for a group-assigned workflow visible to an authorized actor."""
    flow, _assignment = await _require_group_workflow_read(
        session,
        actor_user,
        group_id=group_id,
        flow_id=flow_id,
        required_permission=(OBJECT_WORKFLOW, ACTION_VIEW_LOGS),
    )
    statement = (
        select(TransactionTable)
        .where(TransactionTable.flow_id == flow_id)
        .order_by(col(TransactionTable.timestamp).desc())
    )
    transactions = (await session.exec(statement)).all()
    await _audit_cross_user_read(session, actor_user, group_id, flow, ADMIN_VIEWED_WORKFLOW_LOGS)
    return [
        _sanitize_if_cross_user(
            {
                **transaction.model_dump(),
                "inputs": _deserialize_json_string(transaction.inputs),
                "outputs": _deserialize_json_string(transaction.outputs),
            },
            actor_user=actor_user,
            flow=flow,
        )
        for transaction in transactions
    ]


async def get_group_workflow_history(
    session: AsyncSession,
    actor_user: User | UserRead,
    *,
    group_id: UUID,
    flow_id: UUID,
    limit: int = 50,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Return version history for a group-assigned workflow visible to an authorized actor."""
    flow, _assignment = await _require_group_workflow_read(
        session,
        actor_user,
        group_id=group_id,
        flow_id=flow_id,
        required_permission=(OBJECT_WORKFLOW, ACTION_VIEW_HISTORY),
    )
    statement = (
        select(FlowVersion)
        .where(FlowVersion.flow_id == flow_id)
        .order_by(col(FlowVersion.version_number).desc())
        .offset(offset)
        .limit(limit)
    )
    versions = (await session.exec(statement)).all()
    await _audit_cross_user_read(session, actor_user, group_id, flow, ADMIN_VIEWED_WORKFLOW_HISTORY)
    return [
        _sanitize_if_cross_user(
            FlowVersionReadWithData.model_validate(version, from_attributes=True).model_dump(),
            actor_user=actor_user,
            flow=flow,
        )
        for version in versions
    ]


async def get_group_workflow_project(
    session: AsyncSession,
    actor_user: User | UserRead,
    *,
    group_id: UUID,
    flow_id: UUID,
) -> dict[str, Any]:
    """Return only the folder/project associated with a group-assigned workflow."""
    flow, _assignment = await _require_group_workflow_read(
        session,
        actor_user,
        group_id=group_id,
        flow_id=flow_id,
        required_permission=(OBJECT_PROJECT, ACTION_READ_LINKED),
    )
    if flow.folder_id is None:
        project: dict[str, Any] = {}
    else:
        folder = await session.get(Folder, flow.folder_id)
        project = folder.model_dump() if folder is not None else {}
    await _audit_cross_user_read(
        session,
        actor_user,
        group_id,
        flow,
        ADMIN_VIEWED_WORKFLOW,
        metadata={"resource": "project", "project_id": str(flow.folder_id) if flow.folder_id else None},
    )
    return _sanitize_if_cross_user(project, actor_user=actor_user, flow=flow)


async def _require_group_workflow_read(
    session: AsyncSession,
    actor_user: User | UserRead,
    *,
    group_id: UUID,
    flow_id: UUID,
    required_permission: tuple[str, str] | None = None,
) -> tuple[Flow, WorkflowGroupAssignment]:
    """Require assignment, generic workflow read, and optional subresource permission."""
    group = await group_crud.get_group(session, group_id)
    if group is None:
        msg = f"Group not found: {group_id}"
        raise LookupError(msg)
    if not group.is_enabled:
        msg = "Disabled groups cannot be used to read workflows."
        raise PermissionError(msg)
    if not await can_view_group_page(session, actor_user, group_id):
        msg = "Actor is not allowed to view this group."
        raise PermissionError(msg)

    assignment = await get_active_assignment(session, group_id=group_id, flow_id=flow_id)
    if assignment is None:
        msg = f"Active workflow assignment not found for group {group_id} and flow {flow_id}."
        raise LookupError(msg)

    flow = await session.get(Flow, flow_id)
    if flow is None:
        msg = f"Workflow not found: {flow_id}"
        raise LookupError(msg)

    if not await can_read_group_workflow(session, actor_user, group_id, flow_id):
        msg = "Actor is not allowed to read this workflow."
        raise PermissionError(msg)

    if required_permission is not None and not is_superuser(actor_user):
        object_type, action = required_permission
        if not await has_enabled_group_permission(session, group_id, object_type, action):
            msg = f"Missing required group permission: {object_type}:{action}"
            raise PermissionError(msg)
    # RBAC V1 superusers bypass enabled group permission rows above, but they
    # still must pass enabled-group and active-assignment boundaries.

    return flow, assignment


async def _workflow_response(
    session: AsyncSession,
    actor_user: User | UserRead,
    flow: Flow,
    *,
    assignment: WorkflowGroupAssignment,
    include_data: bool,
) -> GroupWorkflowResponse:
    owner = await session.get(User, flow.user_id) if flow.user_id is not None else None
    workflow_data = flow.model_dump()
    if not include_data:
        workflow_data.pop("data", None)
    workflow_data = _sanitize_if_cross_user(workflow_data, actor_user=actor_user, flow=flow)
    workflow_data = {key: workflow_data.get(key) for key in WorkflowBasicInfo.model_fields if key in workflow_data}
    return GroupWorkflowResponse(
        workflow=WorkflowBasicInfo.model_validate(workflow_data),
        owner=WorkflowOwnerMetadata(
            owner_id=flow.user_id,
            owner_username=owner.username if owner is not None else None,
            owner_email=getattr(owner, "email", None) if owner is not None else None,
            owner_profile_image=getattr(owner, "profile_image", None) if owner is not None else None,
        ),
        assignment=WorkflowAssignmentMetadata.model_validate(assignment),
        can_view=True,
    )


async def _audit_cross_user_read(
    session: AsyncSession,
    actor_user: User | UserRead,
    group_id: UUID,
    flow: Flow,
    action: AuditAction,
    *,
    metadata: dict[str, Any] | None = None,
) -> None:
    if not _is_cross_user(actor_user, flow):
        return

    await create_audit_log(
        session,
        actor_user_id=actor_user.id,
        action=action,
        object_type="workflow",
        object_id=flow.id,
        group_id=group_id,
        target_user_id=flow.user_id,
        metadata={"flow_id": str(flow.id), **(metadata or {})},
    )


def _sanitize_if_cross_user(value: Any, *, actor_user: User | UserRead, flow: Flow) -> Any:
    if _is_cross_user(actor_user, flow):
        return sanitize_for_cross_user_read(value)
    return value


def _deserialize_json_string(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _deserialize_json_string(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_deserialize_json_string(item) for item in value]
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        try:
            return _deserialize_json_string(ast.literal_eval(value))
        except (SyntaxError, ValueError):
            return value


def _is_cross_user(actor_user: User | UserRead, flow: Flow) -> bool:
    return flow.user_id is not None and flow.user_id != actor_user.id
