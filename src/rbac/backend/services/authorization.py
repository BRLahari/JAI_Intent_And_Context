"""Authorization rules for RBAC V1."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from langflow.services.database.models.flow.model import Flow
from sqlmodel import col, func, select

from rbac.backend.constants import (
    ACTION_ASSIGN_TO_GROUP,
    ACTION_DISTRIBUTE,
    ACTION_MANAGE_MEMBERS,
    ACTION_READ,
    OBJECT_GROUP,
    OBJECT_WORKFLOW,
    ROLE_ADMIN,
    ROLE_OWNER,
    ROLE_USER,
)
from rbac.backend.models import Role, UserGroup, UserGroupMembership, UserGroupPermission, WorkflowGroupAssignment
from rbac.backend.services.permissions import normalize_permission_action, normalize_permission_object_type

if TYPE_CHECKING:
    from collections.abc import Iterable
    from uuid import UUID

    from sqlmodel.ext.asyncio.session import AsyncSession

GroupRole = str
ManageMemberAction = str

_MANAGE_MEMBER_ADD: ManageMemberAction = "add"
_MANAGE_MEMBER_REMOVE: ManageMemberAction = "remove"
_MANAGE_MEMBER_UPDATE: ManageMemberAction = "update"
_OWNER_ADMIN_ROLES = {ROLE_OWNER, ROLE_ADMIN}


def is_superuser(user: Any) -> bool:
    """Return whether ``user`` has global RBAC management privileges."""
    return bool(getattr(user, "is_superuser", False))


async def get_active_membership(
    session: AsyncSession,
    user_id: UUID,
    group_id: UUID,
) -> UserGroupMembership | None:
    """Return the user's active group membership, if its role is active."""
    statement = (
        select(UserGroupMembership)
        .join(Role, UserGroupMembership.role_id == Role.id)
        .where(
            UserGroupMembership.user_id == user_id,
            UserGroupMembership.group_id == group_id,
            UserGroupMembership.is_active.is_(True),
            Role.is_active.is_(True),
        )
    )
    return (await session.exec(statement)).first()


async def has_enabled_group_permission(
    session: AsyncSession,
    group_id: UUID,
    object_type: str,
    action: str,
) -> bool:
    """Return whether an enabled group has an enabled object/action permission row.

    RBAC V1 performs two independent checks: role capability/membership first,
    then group Object:Action permission rows. Superusers are treated as global
    administrators in the caller-level authorization checks. Callers that
    intentionally allow superusers to bypass group permission rows must do so
    before calling this helper so row-gated
    behavior stays explicit at each decision point.
    """
    group = await session.get(UserGroup, group_id)
    if group is None or not group.is_enabled:
        return False

    statement = select(UserGroupPermission.id).where(
        UserGroupPermission.group_id == group_id,
        UserGroupPermission.object_type == normalize_permission_object_type(object_type),
        UserGroupPermission.action == normalize_permission_action(action),
        UserGroupPermission.is_enabled.is_(True),
    )
    return (await session.exec(statement)).first() is not None


async def has_group_role(
    session: AsyncSession,
    user_id: UUID,
    group_id: UUID,
    roles: Iterable[GroupRole],
) -> bool:
    """Return whether the user has one of ``roles`` in an active group membership."""
    role_names = set(roles)
    if not role_names:
        return False

    statement = (
        select(UserGroupMembership.id)
        .join(Role, UserGroupMembership.role_id == Role.id)
        .where(
            UserGroupMembership.user_id == user_id,
            UserGroupMembership.group_id == group_id,
            UserGroupMembership.is_active.is_(True),
            Role.is_active.is_(True),
            col(Role.name).in_(role_names),
        )
    )
    return (await session.exec(statement)).first() is not None


async def can_view_group_page(session: AsyncSession, user: Any, group_id: UUID) -> bool:
    """Allow superusers or active OWNER/ADMIN members to view an enabled RBAC group page."""
    if is_superuser(user):
        return True

    group = await session.get(UserGroup, group_id)
    if group is None or not group.is_enabled:
        return False

    return await has_group_role(session, user.id, group_id, _OWNER_ADMIN_ROLES) and await has_enabled_group_permission(
        session, group_id, OBJECT_GROUP, ACTION_READ
    )


def can_create_group(user: Any) -> bool:
    """Allow only superusers to create groups."""
    return is_superuser(user)


async def can_update_group(_session: AsyncSession, user: Any, _group_id: UUID) -> bool:
    """Allow only superusers to update group metadata."""
    return is_superuser(user)


async def can_disable_group(_session: AsyncSession, user: Any, _group_id: UUID) -> bool:
    """Allow only superusers to disable a group."""
    return is_superuser(user)


async def can_update_permissions(_session: AsyncSession, user: Any, _group_id: UUID) -> bool:
    """Allow superusers only to update group permissions."""
    return is_superuser(user)


async def can_manage_member(
    session: AsyncSession,
    user: Any,
    group_id: UUID,
    *,
    target_user_id: UUID | None = None,
    target_role: GroupRole | None = None,
    new_role: GroupRole | None = None,
    action: ManageMemberAction = _MANAGE_MEMBER_UPDATE,
) -> bool:
    """Return whether ``user`` may add, remove, or update a member in ``group_id``.

    OWNER members may manage USER/ADMIN members but may not remove or downgrade
    another OWNER. ADMIN members may only add or remove USER members.
    The last active OWNER in a group is protected from removal or downgrade for
    every actor, including superusers.
    """
    normalized_action = action.lower()
    if normalized_action not in {_MANAGE_MEMBER_ADD, _MANAGE_MEMBER_REMOVE, _MANAGE_MEMBER_UPDATE}:
        return False

    existing_role = await _get_active_role_name(session, target_user_id, group_id) if target_user_id else None
    if await _would_remove_or_downgrade_last_owner(
        session,
        group_id,
        existing_role=existing_role,
        new_role=new_role,
        action=normalized_action,
    ):
        return False

    if is_superuser(user):
        return True

    if not await has_enabled_group_permission(session, group_id, OBJECT_GROUP, ACTION_MANAGE_MEMBERS):
        return False

    actor_role = await _get_active_role_name(session, user.id, group_id)
    if actor_role == ROLE_OWNER:
        return _owner_can_manage_member(
            existing_role=existing_role,
            target_role=target_role,
            new_role=new_role,
            action=normalized_action,
        )
    if actor_role == ROLE_ADMIN:
        return _admin_can_manage_member(
            existing_role=existing_role,
            target_role=target_role,
            action=normalized_action,
        )
    return False


async def can_assign_workflow(session: AsyncSession, user: Any, group_id: UUID, flow_id: UUID) -> bool:
    """Allow assignment when the actor can share and Workflow:AssignToGroup is enabled."""
    if is_superuser(user):
        return True

    can_share_workflow = await _can_share_own_workflow_to_enabled_group(session, user.id, group_id, flow_id)
    has_assign_permission = await has_enabled_group_permission(
        session, group_id, OBJECT_WORKFLOW, ACTION_ASSIGN_TO_GROUP
    )
    return can_share_workflow and has_assign_permission


async def can_read_group_workflow(session: AsyncSession, user: Any, group_id: UUID, flow_id: UUID) -> bool:
    """Allow reads only through active assignments for superusers or group OWNER/ADMIN members."""
    if not await _has_active_assignment(session, group_id, flow_id):
        return False
    if is_superuser(user):
        return True

    group = await session.get(UserGroup, group_id)
    if group is None or not group.is_enabled:
        return False

    return await has_group_role(session, user.id, group_id, _OWNER_ADMIN_ROLES) and await has_enabled_group_permission(
        session, group_id, OBJECT_WORKFLOW, ACTION_READ
    )


async def can_distribute_workflow(session: AsyncSession, user: Any, group_id: UUID, flow_id: UUID) -> bool:
    """Allow distribution when the actor can share and Workflow:Distribute is enabled."""
    if is_superuser(user):
        return True

    can_share_workflow = await _can_share_own_workflow_to_enabled_group(session, user.id, group_id, flow_id)
    has_distribute_permission = await has_enabled_group_permission(
        session, group_id, OBJECT_WORKFLOW, ACTION_DISTRIBUTE
    )
    return can_share_workflow and has_distribute_permission


async def _get_active_role_name(session: AsyncSession, user_id: UUID | None, group_id: UUID) -> GroupRole | None:
    if user_id is None:
        return None

    statement = (
        select(Role.name)
        .join(UserGroupMembership, UserGroupMembership.role_id == Role.id)
        .where(
            UserGroupMembership.user_id == user_id,
            UserGroupMembership.group_id == group_id,
            UserGroupMembership.is_active.is_(True),
            Role.is_active.is_(True),
        )
    )
    return (await session.exec(statement)).first()


async def _active_owner_count(session: AsyncSession, group_id: UUID) -> int:
    statement = (
        select(func.count(UserGroupMembership.id))
        .join(Role, UserGroupMembership.role_id == Role.id)
        .where(
            UserGroupMembership.group_id == group_id,
            UserGroupMembership.is_active.is_(True),
            Role.is_active.is_(True),
            Role.name == ROLE_OWNER,
        )
    )
    return int((await session.exec(statement)).one())


async def _would_remove_or_downgrade_last_owner(
    session: AsyncSession,
    group_id: UUID,
    *,
    existing_role: GroupRole | None,
    new_role: GroupRole | None,
    action: ManageMemberAction,
) -> bool:
    if existing_role != ROLE_OWNER:
        return False
    removes_owner = action == _MANAGE_MEMBER_REMOVE or (action == _MANAGE_MEMBER_UPDATE and new_role != ROLE_OWNER)
    if not removes_owner:
        return False
    return await _active_owner_count(session, group_id) <= 1


def _owner_can_manage_member(
    *,
    existing_role: GroupRole | None,
    target_role: GroupRole | None,
    new_role: GroupRole | None,
    action: ManageMemberAction,
) -> bool:
    manageable_roles = {ROLE_ADMIN, ROLE_USER}
    if action == _MANAGE_MEMBER_ADD:
        return target_role in manageable_roles
    if action == _MANAGE_MEMBER_REMOVE:
        return existing_role in manageable_roles
    return existing_role in manageable_roles and new_role in manageable_roles


def _admin_can_manage_member(
    *,
    existing_role: GroupRole | None,
    target_role: GroupRole | None,
    action: ManageMemberAction,
) -> bool:
    if action == _MANAGE_MEMBER_ADD:
        return target_role == ROLE_USER
    if action == _MANAGE_MEMBER_REMOVE:
        return existing_role == ROLE_USER
    return False


async def _can_share_own_workflow_to_enabled_group(
    session: AsyncSession,
    user_id: UUID,
    group_id: UUID,
    flow_id: UUID,
) -> bool:
    if not await has_group_role(session, user_id, group_id, _OWNER_ADMIN_ROLES):
        return False

    group = await session.get(UserGroup, group_id)
    if group is None or not group.is_enabled:
        return False

    flow = await session.get(Flow, flow_id)
    return flow is not None and flow.user_id == user_id


async def _has_active_assignment(session: AsyncSession, group_id: UUID, flow_id: UUID) -> bool:
    statement = select(WorkflowGroupAssignment.id).where(
        WorkflowGroupAssignment.group_id == group_id,
        WorkflowGroupAssignment.flow_id == flow_id,
        WorkflowGroupAssignment.is_active.is_(True),
    )
    return (await session.exec(statement)).first() is not None
