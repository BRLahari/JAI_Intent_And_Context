"""Membership management service for RBAC V1."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from langflow.services.database.models.user.model import User

from rbac.backend.constants import ROLE_OWNER
from rbac.backend.crud import groups as group_crud
from rbac.backend.crud import memberships as membership_crud
from rbac.backend.services.audit import MEMBER_ADDED, MEMBER_REMOVED, MEMBER_ROLE_CHANGED, create_audit_log
from rbac.backend.services.authorization import can_manage_member

if TYPE_CHECKING:
    from uuid import UUID

    from sqlmodel.ext.asyncio.session import AsyncSession

    from rbac.backend.models import UserGroupMembership


async def add_member(
    session: AsyncSession,
    actor_user: Any,
    group_id: UUID,
    *,
    user_id: UUID,
    role: str,
) -> UserGroupMembership:
    """Add a user to a group, reactivating an inactive membership when present."""
    await _require_group(session, group_id)
    await _require_user(session, user_id)
    role_row = await _require_role(session, role)
    if not await can_manage_member(
        session, actor_user, group_id, target_user_id=user_id, target_role=role, action="add"
    ):
        msg = "Actor is not allowed to add this member with the requested role."
        raise PermissionError(msg)

    existing_membership = await membership_crud.get_membership(session, group_id, user_id)
    if existing_membership is not None and existing_membership.is_active:
        msg = "User already has an active membership in this group."
        raise ValueError(msg)

    if existing_membership is None:
        membership = await membership_crud.create_membership(
            session,
            group_id=group_id,
            user_id=user_id,
            role_id=role_row.id,
            added_by=actor_user.id,
        )
    else:
        membership = await membership_crud.reactivate_membership(
            session,
            existing_membership,
            role_id=role_row.id,
            added_by=actor_user.id,
        )

    await create_audit_log(
        session,
        actor_user_id=actor_user.id,
        action=MEMBER_ADDED,
        object_type="membership",
        object_id=membership.id,
        group_id=group_id,
        target_user_id=user_id,
        metadata={"role": role},
    )
    return membership


async def change_member_role(
    session: AsyncSession,
    actor_user: Any,
    group_id: UUID,
    *,
    user_id: UUID,
    role: str,
) -> UserGroupMembership:
    """Change an active member's role according to RBAC management rules."""
    await _require_group(session, group_id)
    role_row = await _require_role(session, role)
    membership = await _require_active_membership(session, group_id, user_id)
    if not await can_manage_member(
        session, actor_user, group_id, target_user_id=user_id, new_role=role, action="update"
    ):
        msg = "Actor is not allowed to change this member role."
        raise PermissionError(msg)

    updated_membership = await membership_crud.update_membership_role(
        session,
        membership,
        role_id=role_row.id,
        updated_by=actor_user.id,
    )
    await create_audit_log(
        session,
        actor_user_id=actor_user.id,
        action=MEMBER_ROLE_CHANGED,
        object_type="membership",
        object_id=membership.id,
        group_id=group_id,
        target_user_id=user_id,
        metadata={"role": role},
    )
    return updated_membership


async def remove_member(
    session: AsyncSession,
    actor_user: Any,
    group_id: UUID,
    *,
    user_id: UUID,
) -> UserGroupMembership:
    """Remove an active member according to RBAC management rules."""
    await _require_group(session, group_id)
    membership = await _require_active_membership(session, group_id, user_id)
    if not await can_manage_member(session, actor_user, group_id, target_user_id=user_id, action="remove"):
        msg = "Actor is not allowed to remove this member."
        raise PermissionError(msg)

    removed_membership = await membership_crud.deactivate_membership(session, membership, removed_by=actor_user.id)
    await create_audit_log(
        session,
        actor_user_id=actor_user.id,
        action=MEMBER_REMOVED,
        object_type="membership",
        object_id=membership.id,
        group_id=group_id,
        target_user_id=user_id,
        metadata={},
    )
    return removed_membership


async def _require_group(session: AsyncSession, group_id: UUID):
    group = await group_crud.get_group(session, group_id)
    if group is None:
        msg = f"Group not found: {group_id}"
        raise LookupError(msg)
    if not group.is_enabled:
        msg = f"Group is disabled: {group_id}"
        raise ValueError(msg)
    return group


async def _require_user(session: AsyncSession, user_id: UUID) -> User:
    user = await session.get(User, user_id)
    if user is None:
        msg = f"User not found: {user_id}"
        raise LookupError(msg)
    return user


async def _require_role(session: AsyncSession, role_name: str):
    role = await membership_crud.get_role_by_name(session, role_name)
    if role is None:
        msg = f"Role not found: {role_name}"
        raise LookupError(msg)
    if role.name == ROLE_OWNER:
        # Non-superuser handling is rejected by can_manage_member; this branch documents that
        # OWNER is intentionally a supported service input for superuser workflows.
        return role
    return role


async def _require_active_membership(session: AsyncSession, group_id: UUID, user_id: UUID) -> UserGroupMembership:
    membership = await membership_crud.get_membership(session, group_id, user_id)
    if membership is None or not membership.is_active:
        msg = "Active membership not found."
        raise LookupError(msg)
    return membership
