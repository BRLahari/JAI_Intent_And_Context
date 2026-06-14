"""Helpers for deleting users that have RBAC history."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from fastapi import HTTPException
from sqlalchemy import exists, func
from sqlmodel import select

from rbac.backend.constants import ROLE_OWNER
from rbac.backend.models import (
    FlowDistribution,
    FlowDistributionTarget,
    RbacAuditLog,
    Role,
    UserGroup,
    UserGroupMembership,
    UserGroupPermission,
    WorkflowGroupAssignment,
)

if TYPE_CHECKING:
    from uuid import UUID

    from langflow.services.database.models.user.model import User
    from sqlalchemy.ext.asyncio import AsyncSession

_LAST_OWNER_DETAIL = (
    "Cannot delete user because they are the last OWNER of enabled group(s). "
    "Transfer ownership or disable the group first."
)


async def _has_reference(session: AsyncSession, statement) -> bool:
    return bool(await session.scalar(statement))


async def has_rbac_user_references(session: AsyncSession, user_id: UUID) -> bool:
    """Return whether any RBAC table references the user."""
    reference_checks = [
        select(exists().where(UserGroup.created_by == user_id)),
        select(exists().where(UserGroup.updated_by == user_id)),
        select(exists().where(UserGroup.disabled_by == user_id)),
        select(exists().where(UserGroupMembership.user_id == user_id)),
        select(exists().where(UserGroupMembership.added_by == user_id)),
        select(exists().where(UserGroupMembership.removed_by == user_id)),
        select(exists().where(UserGroupMembership.updated_by == user_id)),
        select(exists().where(UserGroupPermission.created_by == user_id)),
        select(exists().where(UserGroupPermission.updated_by == user_id)),
        select(exists().where(WorkflowGroupAssignment.assigned_by == user_id)),
        select(exists().where(WorkflowGroupAssignment.removed_by == user_id)),
        select(exists().where(FlowDistribution.source_owner_id == user_id)),
        select(exists().where(FlowDistribution.distributed_by == user_id)),
        select(exists().where(FlowDistributionTarget.target_user_id == user_id)),
        select(exists().where(RbacAuditLog.actor_user_id == user_id)),
        select(exists().where(RbacAuditLog.target_user_id == user_id)),
    ]
    for statement in reference_checks:
        if await _has_reference(session, statement):
            return True
    return False


async def enabled_groups_where_user_is_last_owner(session: AsyncSession, user_id: UUID) -> list[UserGroup]:
    """Return enabled groups where the user is the only active OWNER."""
    owner_role_id = select(Role.id).where(Role.name == ROLE_OWNER).scalar_subquery()
    active_owner_counts = (
        select(
            UserGroupMembership.group_id,
            func.count(UserGroupMembership.id).label("owner_count"),
        )
        .where(
            UserGroupMembership.is_active.is_(True),
            UserGroupMembership.role_id == owner_role_id,
        )
        .group_by(UserGroupMembership.group_id)
        .subquery()
    )
    statement = (
        select(UserGroup)
        .join(UserGroupMembership, UserGroupMembership.group_id == UserGroup.id)
        .join(active_owner_counts, active_owner_counts.c.group_id == UserGroup.id)
        .where(
            UserGroup.is_enabled.is_(True),
            UserGroupMembership.user_id == user_id,
            UserGroupMembership.is_active.is_(True),
            UserGroupMembership.role_id == owner_role_id,
            active_owner_counts.c.owner_count == 1,
        )
    )
    return list((await session.exec(statement)).all())


async def deactivate_user_for_rbac_delete(
    session: AsyncSession,
    *,
    target_user: User,
    actor_user: User,
) -> bool:
    """Deactivate a user instead of deleting when RBAC history references them."""
    if not await has_rbac_user_references(session, target_user.id):
        return False

    if await enabled_groups_where_user_is_last_owner(session, target_user.id):
        raise HTTPException(status_code=409, detail=_LAST_OWNER_DETAIL)

    now = datetime.now(timezone.utc)
    target_user.is_active = False
    session.add(target_user)

    memberships = (
        await session.exec(
            select(UserGroupMembership).where(
                UserGroupMembership.user_id == target_user.id,
                UserGroupMembership.is_active.is_(True),
            )
        )
    ).all()
    for membership in memberships:
        membership.is_active = False
        membership.removed_by = actor_user.id
        membership.removed_at = now
        membership.updated_by = actor_user.id
        membership.updated_at = now
        session.add(membership)

    return True
