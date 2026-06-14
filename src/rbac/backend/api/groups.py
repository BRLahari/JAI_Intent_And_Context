"""FastAPI routes for RBAC group management."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated, Any
from uuid import UUID  # noqa: TC003

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from langflow.services.database.models.flow.model import Flow
from langflow.services.database.models.user.model import User
from lfx.services.deps import injectable_session_scope
from pydantic import ConfigDict, ValidationInfo, field_validator
from sqlmodel import SQLModel, col, func, select

from rbac.backend.api.deps import get_current_active_rbac_user
from rbac.backend.constants import ACTION_READ, OBJECT_GROUP, ROLE_ADMIN, ROLE_OWNER, ROLE_USER
from rbac.backend.crud import audit as audit_crud
from rbac.backend.crud import distributions as distribution_crud
from rbac.backend.crud import memberships as membership_crud
from rbac.backend.crud import permissions as permission_crud
from rbac.backend.models import (
    FlowDistribution,
    FlowDistributionTarget,
    Role,
    UserGroup,
    UserGroupMembership,
    UserGroupPermission,
    WorkflowGroupAssignment,
)
from rbac.backend.schemas.audit import AuditListResponse, AuditLogResponse
from rbac.backend.schemas.distribution import (
    DistributionCreateRequest,
    DistributionCreateResponse,
    DistributionDetailResponse,
    DistributionResponse,
    DistributionTargetResponse,
)
from rbac.backend.schemas.groups import (
    GroupCreateRequest,
    GroupCreateResponse,
    GroupDetailResponse,
    GroupListRequest,
    GroupPageCapabilityResponse,
    GroupPermissionResponse,
    GroupResponse,
    GroupUpdateRequest,
    GroupUpdateResponse,
    GroupUserSearchResponse,
)
from rbac.backend.schemas.memberships import (
    MembershipCreateRequest,
    MembershipCreateResponse,
    MembershipResponse,
    MembershipUpdateRequest,
    MembershipUpdateResponse,
)
from rbac.backend.schemas.workflow_assignments import (
    GroupWorkflowResponse,
    ReceivedWorkflowMarker,
    WorkflowAssignmentCreateResponse,
    WorkflowAssignmentMetadata,
    WorkflowBasicInfo,
    WorkflowOwnerMetadata,
)
from rbac.backend.services import groups as group_service
from rbac.backend.services import memberships as membership_service
from rbac.backend.services import workflow_assignments as assignment_service
from rbac.backend.services import workflow_reads as workflow_read_service
from rbac.backend.services.audit import (
    PERMISSION_GRANTED,
    PERMISSION_REVOKED,
    create_audit_log,
)
from rbac.backend.services.authorization import can_view_group_page, is_superuser
from rbac.backend.services.distribution import distribute_workflow
from rbac.backend.services.permissions import normalize_permission_action, normalize_permission_object_type
from rbac.backend.services.sanitizer import sanitize_for_cross_user_read

if TYPE_CHECKING:
    from langflow.services.database.models.user.model import UserRead
    from sqlmodel.ext.asyncio.session import AsyncSession

    from rbac.backend.models import RbacAuditLog

router = APIRouter(prefix="/groups", tags=["Groups"])

CurrentRbacUser = Annotated["User | UserRead", Depends(get_current_active_rbac_user)]
DbSession = Annotated["AsyncSession", Depends(injectable_session_scope)]


class PermissionUpdateItem(SQLModel):
    """Permission update item accepted by the group permission route."""

    model_config = ConfigDict(extra="forbid", from_attributes=True, populate_by_name=True)

    object_type: str
    action: str
    is_enabled: bool = True

    @field_validator("object_type", "action")
    @classmethod
    def normalize_non_empty(cls, value: str, info: ValidationInfo) -> str:
        normalized = value.strip()
        if not normalized:
            msg = "Permission object_type and action must not be empty."
            raise ValueError(msg)
        if info.field_name == "object_type":
            return normalize_permission_object_type(normalized)
        return normalize_permission_action(normalized)


@dataclass(slots=True)
class GroupCounts:
    """Aggregated RBAC counts for a group response."""

    owner_count: int = 0
    admin_count: int = 0
    member_count: int = 0
    workflow_count: int = 0


class PermissionUpdateRequest(SQLModel):
    """Request payload for replacing a group's permission template."""

    model_config = ConfigDict(extra="forbid", from_attributes=True, populate_by_name=True)

    permissions: list[PermissionUpdateItem]


@router.get("/received-workflows", response_model=list[ReceivedWorkflowMarker])
async def list_received_workflows(
    current_user: CurrentRbacUser,
    session: DbSession,
    flow_id: Annotated[UUID | None, Query()] = None,
    target_flow_id: Annotated[UUID | None, Query()] = None,
) -> list[ReceivedWorkflowMarker]:
    """List distribution markers for workflows received by the current user."""
    statement = (
        select(FlowDistribution, FlowDistributionTarget, Flow, UserGroup, User)
        .join(FlowDistributionTarget, FlowDistributionTarget.distribution_id == FlowDistribution.id)
        .outerjoin(Flow, Flow.id == FlowDistribution.source_flow_id)
        .outerjoin(UserGroup, UserGroup.id == FlowDistribution.group_id)
        .outerjoin(User, User.id == FlowDistribution.source_owner_id)
        .where(FlowDistributionTarget.target_user_id == current_user.id)
        .order_by(col(FlowDistributionTarget.created_at).desc())
    )
    if flow_id is not None:
        statement = statement.where(FlowDistribution.source_flow_id == flow_id)
    if target_flow_id is not None:
        statement = statement.where(FlowDistributionTarget.target_flow_id == target_flow_id)

    rows = (await session.exec(statement)).all()
    return [
        ReceivedWorkflowMarker(
            id=target.id,
            workflow_id=target.target_flow_id,
            flow_id=target.target_flow_id,
            source_flow_id=distribution.source_flow_id,
            source_flow_name=source_flow.name if source_flow is not None else None,
            source_owner_id=distribution.source_owner_id,
            source_owner_username=source_owner.username if source_owner is not None else None,
            group_id=distribution.group_id,
            group_name=group.name if group is not None else None,
            distribution_id=distribution.id,
            target_flow_id=target.target_flow_id,
            distributed_by=distribution.distributed_by,
            distributed_at=distribution.created_at,
            status=target.status,
            note=distribution.note,
        )
        for distribution, target, source_flow, group, source_owner in rows
    ]


@router.get("/audit", response_model=AuditListResponse)
async def list_rbac_audit(
    current_user: CurrentRbacUser,
    session: DbSession,
    actor_user_id: Annotated[UUID | None, Query()] = None,
    action: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditListResponse:
    """List RBAC audit events visible to the current RBAC session user."""
    return await _list_audit_logs(
        session,
        actor_user_id=actor_user_id,
        action=action,
        group_id=await _audit_scope_group_ids(session, current_user),
        limit=limit,
        offset=offset,
    )


@router.get("", response_model=list[GroupResponse])
async def list_groups(
    current_user: CurrentRbacUser,
    session: DbSession,
    include_disabled: Annotated[bool, Query()] = GroupListRequest.model_fields["include_disabled"].default,
) -> list[GroupResponse]:
    """List groups visible to the current RBAC session user."""
    try:
        groups = await group_service.list_groups(session, current_user, include_disabled=include_disabled)
    except PermissionError as exc:
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    return await _group_responses_for_actor(session, groups, current_user.id)


@router.post("", response_model=GroupCreateResponse, status_code=status.HTTP_201_CREATED)
async def create_group(
    payload: GroupCreateRequest,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> GroupCreateResponse:
    """Create a new RBAC group with initial owner memberships."""
    try:
        detail = await group_service.create_group(
            session,
            current_user,
            name=payload.name,
            description=payload.description,
            owner_user_ids=payload.owner_user_ids,
            permission_template=payload.permission_template,
        )
        await session.commit()
    except PermissionError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    except ValueError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_400_BAD_REQUEST, exc) from exc
    await session.refresh(detail.group)
    counts = await _group_counts_by_id(session, [detail.group.id])
    return GroupCreateResponse.model_validate(
        _group_response_payload(detail.group, counts.get(detail.group.id, GroupCounts()))
    )


@router.get("/users/search", response_model=list[GroupUserSearchResponse])
async def search_group_users(
    current_user: CurrentRbacUser,
    session: DbSession,
    username: Annotated[str, Query(min_length=1, max_length=255)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[GroupUserSearchResponse]:
    """Search users by username for authorized group managers."""
    await _require_group_user_search_access(session, current_user)

    search_term = username.strip()
    if not search_term:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Username search must not be empty.")

    username_filter = f"%{search_term}%"
    statement = (
        select(User)
        .where(User.username.ilike(username_filter))  # type: ignore[attr-defined]
        .order_by(col(User.username))
        .limit(limit)
    )
    users = (await session.exec(statement)).all()
    return [GroupUserSearchResponse.model_validate(user) for user in users]


@router.get("/capabilities", response_model=GroupPageCapabilityResponse)
async def get_group_page_capabilities(
    current_user: CurrentRbacUser,
    session: DbSession,
) -> GroupPageCapabilityResponse:
    """Return the current session user's RBAC group-page capabilities."""
    if is_superuser(current_user):
        managed_group_count = (await session.exec(select(func.count()).select_from(UserGroup))).one()
        return GroupPageCapabilityResponse(
            can_access_group_page=True,
            is_superuser=True,
            managed_group_count=managed_group_count,
            roles=["SUPERUSER"],
        )

    statement = (
        select(UserGroupMembership.group_id, Role.name)
        .join(UserGroup, UserGroupMembership.group_id == UserGroup.id)
        .join(Role, UserGroupMembership.role_id == Role.id)
        .join(UserGroupPermission, UserGroupPermission.group_id == UserGroup.id)
        .where(
            UserGroupMembership.user_id == current_user.id,
            UserGroupMembership.is_active.is_(True),
            col(Role.name).in_({ROLE_OWNER, ROLE_ADMIN}),
            Role.is_active.is_(True),
            UserGroup.is_enabled.is_(True),
            UserGroupPermission.object_type == OBJECT_GROUP,
            UserGroupPermission.action == ACTION_READ,
            UserGroupPermission.is_enabled.is_(True),
        )
    )
    rows = (await session.exec(statement)).all()
    managed_group_ids = {group_id for group_id, _role_name in rows}
    roles = sorted({role_name for _group_id, role_name in rows})
    return GroupPageCapabilityResponse(
        can_access_group_page=bool(managed_group_ids),
        is_superuser=False,
        managed_group_count=len(managed_group_ids),
        roles=roles,
    )


@router.get("/{group_id}", response_model=GroupDetailResponse)
async def get_group(
    group_id: UUID,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> GroupDetailResponse:
    """Return RBAC group details for an authorized session user."""
    try:
        detail = await group_service.get_group_detail(session, current_user, group_id)
    except PermissionError as exc:
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    counts = await _group_counts_by_id(session, [group_id])
    role_names_by_group_id = await _active_membership_role_names_for_user(session, current_user.id, [group_id])
    role_name = role_names_by_group_id.get(group_id)
    response = GroupDetailResponse.model_validate(
        _group_response_payload(detail.group, counts.get(group_id, GroupCounts()))
    )
    response.current_user_role = role_name
    response.membership_role = role_name
    response.memberships = [(await _membership_response(session, membership)) for membership in detail.memberships]
    response.permissions = [
        GroupPermissionResponse.model_validate(permission.model_dump()) for permission in detail.permissions
    ]
    return response


@router.patch("/{group_id}", response_model=GroupUpdateResponse)
async def update_group(
    group_id: UUID,
    payload: GroupUpdateRequest,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> GroupUpdateResponse:
    """Update mutable RBAC group metadata."""
    try:
        group = await group_service.update_group(
            session,
            current_user,
            group_id,
            name=payload.name,
            description=payload.description,
        )
        await session.commit()
    except PermissionError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    except ValueError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_400_BAD_REQUEST, exc) from exc
    await session.refresh(group)
    counts = await _group_counts_by_id(session, [group_id])
    return GroupUpdateResponse.model_validate(
        _group_response_payload(group, counts.get(group_id, GroupCounts()))
    )


@router.delete("/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_group(
    group_id: UUID,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> Response:
    """Disable an RBAC group."""
    try:
        await group_service.disable_group(session, current_user, group_id)
        await session.commit()
    except PermissionError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{group_id}/members", response_model=list[MembershipResponse])
async def list_group_members(
    group_id: UUID,
    current_user: CurrentRbacUser,
    session: DbSession,
    active_only: Annotated[bool, Query()] = True,  # noqa: FBT002
    role: Annotated[str | None, Query()] = None,
) -> list[MembershipResponse]:
    """List group members visible to group-page readers."""
    await _require_group_page_access(session, current_user, group_id)
    memberships = await membership_crud.list_memberships(session, group_id, active_only=active_only)
    if role is not None:
        normalized_role = role.strip().upper()
        memberships = [
            membership
            for membership in memberships
            if await _membership_role_name(session, membership) == normalized_role
        ]
    return [await _membership_response(session, membership) for membership in memberships]


@router.post("/{group_id}/members", response_model=MembershipCreateResponse, status_code=status.HTTP_201_CREATED)
async def add_group_member(
    group_id: UUID,
    payload: MembershipCreateRequest,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> MembershipCreateResponse:
    """Add or reactivate a group member."""
    try:
        membership = await membership_service.add_member(
            session,
            current_user,
            group_id,
            user_id=payload.user_id,
            role=payload.role,
        )
        await session.commit()
    except PermissionError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    except ValueError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_400_BAD_REQUEST, exc) from exc
    return MembershipCreateResponse.model_validate(await _membership_response(session, membership))


@router.patch("/{group_id}/members/{user_id}/role", response_model=MembershipUpdateResponse)
async def update_group_member_role(
    group_id: UUID,
    user_id: UUID,
    payload: MembershipUpdateRequest,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> MembershipUpdateResponse:
    """Change a group member role."""
    try:
        membership = await membership_service.change_member_role(
            session,
            current_user,
            group_id,
            user_id=user_id,
            role=payload.role,
        )
        await session.commit()
    except PermissionError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    except ValueError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_400_BAD_REQUEST, exc) from exc
    return MembershipUpdateResponse.model_validate(await _membership_response(session, membership))


@router.delete("/{group_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_group_member(
    group_id: UUID,
    user_id: UUID,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> Response:
    """Remove a member from a group."""
    try:
        await membership_service.remove_member(session, current_user, group_id, user_id=user_id)
        await session.commit()
    except PermissionError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    except ValueError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_400_BAD_REQUEST, exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{group_id}/permissions", response_model=list[GroupPermissionResponse])
async def list_group_permissions(
    group_id: UUID,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> list[GroupPermissionResponse]:
    """List group permissions using the group-page access rule."""
    await _require_group_page_access(session, current_user, group_id)
    permissions = await permission_crud.list_permissions(session, group_id)
    return [GroupPermissionResponse.model_validate(permission.model_dump()) for permission in permissions]


@router.put("/{group_id}/permissions", response_model=list[GroupPermissionResponse])
async def replace_group_permissions(
    group_id: UUID,
    payload: PermissionUpdateRequest,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> list[GroupPermissionResponse]:
    """Replace group permissions. This route is restricted to superusers."""
    try:
        _require_superuser(current_user, "Only superusers can update group permissions.")
        await _require_group(session, group_id)
        permissions = await _replace_permissions(session, current_user, group_id, payload.permissions)
        await session.commit()
        for permission in permissions:
            await session.refresh(permission)
    except PermissionError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    except ValueError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_400_BAD_REQUEST, exc) from exc
    return [GroupPermissionResponse.model_validate(permission.model_dump()) for permission in permissions]


@router.get("/{group_id}/workflows", response_model=list[GroupWorkflowResponse])
async def list_group_workflows(
    group_id: UUID,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> list[GroupWorkflowResponse]:
    """List workflows actively assigned to a group."""
    try:
        records = await assignment_service.list_group_workflows(session, current_user, group_id=group_id)
    except PermissionError as exc:
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    return [_workflow_record_response(record, current_user) for record in records]


@router.post(
    "/{group_id}/workflows/{flow_id}/assign",
    response_model=WorkflowAssignmentCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
async def assign_group_workflow(
    group_id: UUID,
    flow_id: UUID,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> WorkflowAssignmentCreateResponse:
    """Assign a workflow to a group."""
    try:
        assignment = await assignment_service.assign_workflow_to_group(
            session,
            current_user,
            group_id=group_id,
            flow_id=flow_id,
        )
        await session.commit()
    except PermissionError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    return WorkflowAssignmentCreateResponse.model_validate(assignment)


@router.delete("/{group_id}/workflows/{flow_id}/assign", status_code=status.HTTP_204_NO_CONTENT)
async def unassign_group_workflow(
    group_id: UUID,
    flow_id: UUID,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> Response:
    """Remove a workflow assignment from a group."""
    try:
        await assignment_service.remove_workflow_assignment(session, current_user, group_id=group_id, flow_id=flow_id)
        await session.commit()
    except PermissionError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{group_id}/workflows/{flow_id}", response_model=GroupWorkflowResponse)
async def get_group_workflow(
    group_id: UUID,
    flow_id: UUID,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> GroupWorkflowResponse:
    """Read a group workflow through the RBAC route boundary."""
    try:
        response = await workflow_read_service.get_group_workflow_detail(
            session,
            current_user,
            group_id=group_id,
            flow_id=flow_id,
        )
        await session.commit()
    except PermissionError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    return response


@router.get("/{group_id}/workflows/{flow_id}/messages", response_model=list[dict[str, Any]])
async def get_group_workflow_messages(
    group_id: UUID,
    flow_id: UUID,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> list[dict[str, Any]]:
    """Read workflow messages through the RBAC route boundary."""
    try:
        messages = await workflow_read_service.get_group_workflow_messages(
            session,
            current_user,
            group_id=group_id,
            flow_id=flow_id,
        )
        await session.commit()
    except PermissionError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    return messages


@router.get("/{group_id}/workflows/{flow_id}/logs", response_model=list[dict[str, Any]])
async def get_group_workflow_logs(
    group_id: UUID,
    flow_id: UUID,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> list[dict[str, Any]]:
    """Read workflow execution logs through the RBAC route boundary."""
    try:
        logs = await workflow_read_service.get_group_workflow_logs(
            session,
            current_user,
            group_id=group_id,
            flow_id=flow_id,
        )
        await session.commit()
    except PermissionError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    return logs


@router.get("/{group_id}/workflows/{flow_id}/history", response_model=list[dict[str, Any]])
async def get_group_workflow_history(
    group_id: UUID,
    flow_id: UUID,
    current_user: CurrentRbacUser,
    session: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict[str, Any]]:
    """Read workflow version history through the RBAC route boundary."""
    try:
        history = await workflow_read_service.get_group_workflow_history(
            session,
            current_user,
            group_id=group_id,
            flow_id=flow_id,
            limit=limit,
            offset=offset,
        )
        await session.commit()
    except PermissionError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    return history


@router.get("/{group_id}/workflows/{flow_id}/project", response_model=dict[str, Any])
async def get_group_workflow_project(
    group_id: UUID,
    flow_id: UUID,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> dict[str, Any]:
    """Read the project that contains a group workflow through the RBAC route boundary."""
    try:
        project = await workflow_read_service.get_group_workflow_project(
            session,
            current_user,
            group_id=group_id,
            flow_id=flow_id,
        )
        await session.commit()
    except PermissionError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    return project


@router.post("/{group_id}/workflows/{flow_id}/distribute", response_model=DistributionCreateResponse)
async def distribute_group_workflow(
    group_id: UUID,
    flow_id: UUID,
    payload: DistributionCreateRequest,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> DistributionCreateResponse:
    """Distribute a group workflow to active group members."""
    try:
        result = await distribute_workflow(
            session,
            current_user,
            group_id=group_id,
            flow_id=flow_id,
            target_user_ids=payload.target_user_ids,
            all_active_members=payload.all_active_members,
            mode=payload.mode,
            sanitize_secrets=payload.sanitize_secrets,
            note=payload.note,
            auto_assign_source_to_group=payload.auto_assign_source_to_group,
        )
        await session.commit()
    except PermissionError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    except ValueError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_400_BAD_REQUEST, exc) from exc
    return await _distribution_response(session, result.distribution, targets=result.targets)


@router.get("/{group_id}/distributions", response_model=list[DistributionResponse])
async def list_group_distributions(
    group_id: UUID,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> list[DistributionResponse]:
    """List distribution batches for a group."""
    await _require_group_page_access(session, current_user, group_id)
    distributions = await distribution_crud.list_group_distributions(session, group_id=group_id)
    return [await _distribution_response(session, distribution) for distribution in distributions]


@router.get("/{group_id}/distributions/{distribution_id}", response_model=DistributionDetailResponse)
async def get_group_distribution(
    group_id: UUID,
    distribution_id: UUID,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> DistributionDetailResponse:
    """Return a distribution batch with target results."""
    await _require_group_page_access(session, current_user, group_id)
    distribution = await session.get(FlowDistribution, distribution_id)
    if distribution is None or distribution.group_id != group_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Distribution not found.")
    targets = await distribution_crud.list_distribution_targets(session, distribution_id=distribution_id)
    response = await _distribution_response(session, distribution, targets=targets)
    return DistributionDetailResponse.model_validate(response)


@router.get("/{group_id}/audit", response_model=AuditListResponse)
async def list_group_audit(
    group_id: UUID,
    current_user: CurrentRbacUser,
    session: DbSession,
    actor_user_id: Annotated[UUID | None, Query()] = None,
    action: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditListResponse:
    """List paginated audit events for one group."""
    await _require_group_audit_access(session, current_user, group_id)
    return await _list_audit_logs(
        session,
        actor_user_id=actor_user_id,
        action=action,
        group_id=group_id,
        limit=limit,
        offset=offset,
    )


async def _require_group_user_search_access(session: AsyncSession, current_user: User | UserRead) -> None:
    """Require superuser or active OWNER/ADMIN membership in at least one enabled group."""
    if is_superuser(current_user):
        return

    statement = (
        select(UserGroupMembership.id)
        .join(UserGroup, UserGroupMembership.group_id == UserGroup.id)
        .join(Role, UserGroupMembership.role_id == Role.id)
        .where(
            UserGroupMembership.user_id == current_user.id,
            UserGroupMembership.is_active.is_(True),
            UserGroup.is_enabled.is_(True),
            Role.is_active.is_(True),
            col(Role.name).in_({ROLE_OWNER, ROLE_ADMIN}),
        )
    )
    if (await session.exec(statement)).first() is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only superusers or active group owners/admins can search users.",
        )


async def _require_group(session: AsyncSession, group_id: UUID) -> UserGroup:
    group = await session.get(UserGroup, group_id)
    if group is None:
        msg = f"Group not found: {group_id}"
        raise LookupError(msg)
    return group


async def _require_group_page_access(session: AsyncSession, current_user: User | UserRead, group_id: UUID) -> None:
    try:
        await _require_group(session, group_id)
    except LookupError as exc:
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    if not await can_view_group_page(session, current_user, group_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Actor is not allowed to view this group.")


async def _require_group_audit_access(session: AsyncSession, current_user: User | UserRead, group_id: UUID) -> None:
    try:
        await _require_group(session, group_id)
    except LookupError as exc:
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    if await can_view_group_page(session, current_user, group_id):
        return
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Actor is not allowed to view group audit logs.")


async def _audit_scope_group_ids(session: AsyncSession, current_user: User | UserRead) -> set[UUID] | None:
    if is_superuser(current_user):
        return None

    statement = (
        select(UserGroupMembership.group_id)
        .join(UserGroup, UserGroupMembership.group_id == UserGroup.id)
        .join(Role, UserGroupMembership.role_id == Role.id)
        .join(UserGroupPermission, UserGroupPermission.group_id == UserGroup.id)
        .where(
            UserGroupMembership.user_id == current_user.id,
            UserGroupMembership.is_active.is_(True),
            UserGroup.is_enabled.is_(True),
            Role.is_active.is_(True),
            col(Role.name).in_({ROLE_OWNER, ROLE_ADMIN}),
            UserGroupPermission.object_type == OBJECT_GROUP,
            UserGroupPermission.action == ACTION_READ,
            UserGroupPermission.is_enabled.is_(True),
        )
    )
    group_ids = set((await session.exec(statement)).all())
    if not group_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Actor is not allowed to view RBAC audit logs.",
        )
    return group_ids


def _require_superuser(current_user: User | UserRead, detail: str) -> None:
    if not is_superuser(current_user):
        raise PermissionError(detail)


async def _active_membership_role_names_for_user(
    session: AsyncSession, user_id: UUID, group_ids: list[UUID]
) -> dict[UUID, str]:
    if not group_ids:
        return {}

    statement = (
        select(UserGroupMembership.group_id, Role.name)
        .join(Role, UserGroupMembership.role_id == Role.id)
        .where(
            UserGroupMembership.user_id == user_id,
            UserGroupMembership.is_active.is_(True),
            Role.is_active.is_(True),
            col(UserGroupMembership.group_id).in_(group_ids),
        )
    )
    return dict((await session.exec(statement)).all())


async def _group_responses_for_actor(
    session: AsyncSession, groups: list[UserGroup], actor_user_id: UUID
) -> list[GroupResponse]:
    """Build group list responses with actor membership role metadata.

    Superuser visibility is broader than membership visibility, so role metadata
    must come only from an actual active membership row for the actor.
    """
    group_ids = [group.id for group in groups]
    role_names_by_group_id = await _active_membership_role_names_for_user(session, actor_user_id, group_ids)
    counts_by_group_id = await _group_counts_by_id(session, group_ids)
    return [
        _group_response_with_actor_role(
            group,
            role_names_by_group_id.get(group.id),
            counts_by_group_id.get(group.id, GroupCounts()),
        )
        for group in groups
    ]


async def _group_counts_by_id(session: AsyncSession, group_ids: list[UUID]) -> dict[UUID, GroupCounts]:
    """Return active role membership and workflow counts keyed by group id."""
    if not group_ids:
        return {}

    counts_by_group_id = {group_id: GroupCounts() for group_id in group_ids}
    membership_statement = (
        select(UserGroupMembership.group_id, Role.name, func.count(UserGroupMembership.id))
        .join(Role, UserGroupMembership.role_id == Role.id)
        .where(
            col(UserGroupMembership.group_id).in_(group_ids),
            UserGroupMembership.is_active.is_(True),
            Role.is_active.is_(True),
        )
        .group_by(UserGroupMembership.group_id, Role.name)
    )
    for group_id, role_name, count in (await session.exec(membership_statement)).all():
        group_counts = counts_by_group_id[group_id]
        count_value = int(count)
        if role_name == ROLE_OWNER:
            group_counts.owner_count = count_value
        elif role_name == ROLE_ADMIN:
            group_counts.admin_count = count_value
        elif role_name == ROLE_USER:
            group_counts.member_count = count_value

    workflow_statement = (
        select(WorkflowGroupAssignment.group_id, func.count(WorkflowGroupAssignment.id))
        .where(
            col(WorkflowGroupAssignment.group_id).in_(group_ids),
            WorkflowGroupAssignment.is_active.is_(True),
        )
        .group_by(WorkflowGroupAssignment.group_id)
    )
    for group_id, count in (await session.exec(workflow_statement)).all():
        counts_by_group_id[group_id].workflow_count = int(count)

    return counts_by_group_id


def _group_response_payload(group: UserGroup, counts: GroupCounts) -> dict[str, Any]:
    payload = group.model_dump()
    payload.update(
        {
            "owner_count": counts.owner_count,
            "admin_count": counts.admin_count,
            "member_count": counts.member_count,
            "workflow_count": counts.workflow_count,
        }
    )
    return payload


def _group_response_with_actor_role(group: UserGroup, role_name: str | None, counts: GroupCounts) -> GroupResponse:
    response = GroupResponse.model_validate(_group_response_payload(group, counts))
    response.current_user_role = role_name
    response.membership_role = role_name
    return response


async def _membership_role_name(session: AsyncSession, membership: Any) -> str | None:
    role = await session.get(membership_crud.Role, membership.role_id) if hasattr(membership_crud, "Role") else None
    if role is None:
        from rbac.backend.models import Role

        role = await session.get(Role, membership.role_id)
    return role.name if role is not None else None


async def _membership_response(session: AsyncSession, membership: Any) -> MembershipResponse:
    from rbac.backend.models import Role

    user = await session.get(User, membership.user_id)
    role = await session.get(Role, membership.role_id)
    data = membership.model_dump()
    data.update(
        {
            "username": user.username if user is not None else None,
            "email": getattr(user, "email", None) if user is not None else None,
            "profile_image": getattr(user, "profile_image", None) if user is not None else None,
            "role": role.model_dump() if role is not None else None,
        }
    )
    return MembershipResponse.model_validate(data)


async def _replace_permissions(
    session: AsyncSession,
    current_user: User | UserRead,
    group_id: UUID,
    permissions: list[PermissionUpdateItem],
) -> list[UserGroupPermission]:
    desired = {(permission.object_type, permission.action): permission for permission in permissions}
    existing = {
        (permission.object_type, permission.action): permission
        for permission in await permission_crud.list_permissions(session, group_id)
    }
    result: list[UserGroupPermission] = []

    for key, item in desired.items():
        permission = existing.get(key)
        previous_enabled = permission.is_enabled if permission is not None else False
        if permission is None:
            permission = UserGroupPermission(
                group_id=group_id,
                object_type=item.object_type,
                action=item.action,
                is_enabled=item.is_enabled,
                created_by=current_user.id,
                updated_by=current_user.id,
            )
        else:
            permission.is_enabled = item.is_enabled
            permission.updated_by = current_user.id
        session.add(permission)
        await session.flush()
        result.append(permission)
        if previous_enabled != item.is_enabled:
            await create_audit_log(
                session,
                actor_user_id=current_user.id,
                action=PERMISSION_GRANTED if item.is_enabled else PERMISSION_REVOKED,
                object_type="group_permission",
                object_id=permission.id,
                group_id=group_id,
                metadata={"object_type": item.object_type, "action": item.action},
            )

    for key, permission in existing.items():
        if key in desired:
            continue
        if permission.is_enabled:
            permission.is_enabled = False
            permission.updated_by = current_user.id
            session.add(permission)
            await session.flush()
            await create_audit_log(
                session,
                actor_user_id=current_user.id,
                action=PERMISSION_REVOKED,
                object_type="group_permission",
                object_id=permission.id,
                group_id=group_id,
                metadata={"object_type": permission.object_type, "action": permission.action},
            )
        result.append(permission)
    return result


def _workflow_record_response(record: Any, current_user: User | UserRead) -> GroupWorkflowResponse:
    workflow = record.workflow
    workflow_payload = workflow.model_dump() if hasattr(workflow, "model_dump") else workflow
    if getattr(workflow, "user_id", None) is not None and workflow.user_id != current_user.id:
        workflow_payload = sanitize_for_cross_user_read(workflow_payload)
    workflow_payload = {
        key: workflow_payload.get(key) for key in WorkflowBasicInfo.model_fields if key in workflow_payload
    }
    return GroupWorkflowResponse(
        workflow=WorkflowBasicInfo.model_validate(workflow_payload),
        owner=WorkflowOwnerMetadata(owner_id=record.owner_id, owner_username=record.owner_username),
        assignment=WorkflowAssignmentMetadata.model_validate(record.assignment),
        received=record.received,
        can_view=True,
    )


async def _distribution_response(
    session: AsyncSession,
    distribution: FlowDistribution,
    *,
    targets: list[FlowDistributionTarget] | None = None,
) -> DistributionResponse:
    source_flow = (
        await session.get(Flow, distribution.source_flow_id) if distribution.source_flow_id is not None else None
    )
    group = await session.get(UserGroup, distribution.group_id)
    source_owner = await session.get(User, distribution.source_owner_id)
    distributed_by = await session.get(User, distribution.distributed_by)
    target_rows = (
        targets
        if targets is not None
        else await distribution_crud.list_distribution_targets(
            session,
            distribution_id=distribution.id,
        )
    )
    target_responses = []
    for target in target_rows:
        target_user = await session.get(User, target.target_user_id)
        target_responses.append(
            DistributionTargetResponse(
                id=target.id,
                distribution_id=target.distribution_id,
                target_user_id=target.target_user_id,
                target_username=target_user.username if target_user is not None else None,
                target_email=getattr(target_user, "email", None) if target_user is not None else None,
                target_flow_id=target.target_flow_id,
                status=target.status,
                error=target.error,
                created_at=target.created_at,
            )
        )
    return DistributionResponse(
        id=distribution.id,
        source_flow_id=distribution.source_flow_id,
        source_flow_name=source_flow.name if source_flow is not None else None,
        source_owner_id=distribution.source_owner_id,
        source_owner_username=source_owner.username if source_owner is not None else None,
        group_id=distribution.group_id,
        group_name=group.name if group is not None else None,
        distributed_by=distribution.distributed_by,
        distributed_by_username=distributed_by.username if distributed_by is not None else None,
        mode=distribution.mode,
        sanitize_secrets=distribution.sanitize_secrets,
        note=distribution.note,
        created_at=distribution.created_at,
        targets=target_responses,
    )


async def _list_audit_logs(
    session: AsyncSession,
    *,
    group_id: audit_crud.GroupAuditFilter,
    actor_user_id: UUID | None,
    action: str | None,
    limit: int,
    offset: int,
) -> AuditListResponse:
    total = await audit_crud.count_audit_logs(
        session,
        group_id=group_id,
        actor_user_id=actor_user_id,
        action=action,
    )
    audit_logs = await audit_crud.list_audit_logs(
        session,
        group_id=group_id,
        actor_user_id=actor_user_id,
        action=action,
        limit=limit,
        offset=offset,
    )
    items = [await _audit_log_response(session, audit_log) for audit_log in audit_logs]
    return AuditListResponse(items=items, total=total, limit=limit, offset=offset)


async def _audit_log_response(session: AsyncSession, audit_log: RbacAuditLog) -> AuditLogResponse:
    actor = await session.get(User, audit_log.actor_user_id)
    target = await session.get(User, audit_log.target_user_id) if audit_log.target_user_id is not None else None
    group = await session.get(UserGroup, audit_log.group_id) if audit_log.group_id is not None else None
    data = audit_log.model_dump(by_alias=True)
    data["metadata"] = sanitize_for_cross_user_read(audit_log.metadata_) if audit_log.metadata_ is not None else None
    data.update(
        {
            "actor_username": actor.username if actor is not None else None,
            "target_username": target.username if target is not None else None,
            "group_name": group.name if group is not None else None,
        }
    )
    return AuditLogResponse.model_validate(data)


def _http_error(status_code: int, exc: Exception) -> HTTPException:
    return HTTPException(status_code=status_code, detail=str(exc))
