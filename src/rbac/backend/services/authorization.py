"""Authorization rules for RBAC V1."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from langflow.services.database.models.flow.model import Flow
from sqlmodel import col, func, select

from rbac.backend.constants import ROLE_ADMIN, ROLE_OWNER, ROLE_USER
from rbac.backend.models import Role, UserGroup, UserGroupMembership, WorkflowGroupAssignment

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
_ALL_GROUP_ROLES = {ROLE_OWNER, ROLE_ADMIN, ROLE_USER}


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
    """Allow superusers or active members to view an RBAC group page."""
    if is_superuser(user):
        return True
    return await has_group_role(session, user.id, group_id, _ALL_GROUP_ROLES)


def can_create_group(user: Any) -> bool:
    """Allow active users to create groups; superusers are always allowed."""
    return is_superuser(user) or bool(getattr(user, "is_active", False))


async def can_update_group(session: AsyncSession, user: Any, group_id: UUID) -> bool:
    """Allow superusers and group owners to update group metadata."""
    if is_superuser(user):
        return True
    return await has_group_role(session, user.id, group_id, {ROLE_OWNER})


async def can_disable_group(session: AsyncSession, user: Any, group_id: UUID) -> bool:
    """Allow superusers and group owners to disable a group."""
    if is_superuser(user):
        return True
    return await has_group_role(session, user.id, group_id, {ROLE_OWNER})


async def can_update_permissions(session: AsyncSession, user: Any, group_id: UUID) -> bool:
    """Allow superusers and group owners to update group permissions."""
    if is_superuser(user):
        return True
    return await has_group_role(session, user.id, group_id, {ROLE_OWNER})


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

    actor_role = await _get_active_role_name(session, user.id, group_id)
    if actor_role == ROLE_OWNER:
        return _owner_can_manage_member(existing_role=existing_role, target_role=target_role, action=normalized_action)
    if actor_role == ROLE_ADMIN:
        return _admin_can_manage_member(
            existing_role=existing_role,
            target_role=target_role,
            action=normalized_action,
        )
    return False


async def can_assign_workflow(session: AsyncSession, user: Any, group_id: UUID, flow_id: UUID) -> bool:
    """Allow assignment when an OWNER/ADMIN assigns their own flow to their enabled group."""
    if is_superuser(user):
        return True
    return await _can_share_own_workflow_to_enabled_group(session, user.id, group_id, flow_id)


async def can_read_group_workflow(session: AsyncSession, user: Any, group_id: UUID, flow_id: UUID) -> bool:
    """Allow reads of active group workflow assignments according to RBAC V1."""
    if is_superuser(user):
        return True

    flow = await session.get(Flow, flow_id)
    if flow is None:
        return False

    if flow.user_id == user.id:
        return await _has_active_assignment(session, group_id, flow_id)

    if await has_group_role(session, user.id, group_id, _OWNER_ADMIN_ROLES):
        return await _has_active_assignment(session, group_id, flow_id)

    return False


async def can_distribute_workflow(session: AsyncSession, user: Any, group_id: UUID, flow_id: UUID) -> bool:
    """Allow distribution when an OWNER/ADMIN distributes their own flow to their enabled group."""
    if is_superuser(user):
        return True
    return await _can_share_own_workflow_to_enabled_group(session, user.id, group_id, flow_id)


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
    action: ManageMemberAction,
) -> bool:
    if action == _MANAGE_MEMBER_ADD:
        return target_role in {ROLE_ADMIN, ROLE_USER}
    return existing_role in {ROLE_ADMIN, ROLE_USER}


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
