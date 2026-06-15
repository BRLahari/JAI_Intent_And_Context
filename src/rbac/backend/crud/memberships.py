"""CRUD helpers for RBAC group memberships."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlmodel import func, select

from rbac.backend.models import Role, UserGroupMembership

if TYPE_CHECKING:
    from uuid import UUID

    from sqlmodel.ext.asyncio.session import AsyncSession


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


async def get_role_by_name(session: AsyncSession, role_name: str) -> Role | None:
    """Return an active role by name."""
    statement = select(Role).where(Role.name == role_name, Role.is_active.is_(True))
    return (await session.exec(statement)).first()


async def get_membership(session: AsyncSession, group_id: UUID, user_id: UUID) -> UserGroupMembership | None:
    """Return the membership row, including inactive historical rows."""
    statement = select(UserGroupMembership).where(
        UserGroupMembership.group_id == group_id,
        UserGroupMembership.user_id == user_id,
    )
    return (await session.exec(statement)).first()


async def list_memberships(
    session: AsyncSession, group_id: UUID, *, active_only: bool = True
) -> list[UserGroupMembership]:
    """List memberships for a group."""
    statement = select(UserGroupMembership).where(UserGroupMembership.group_id == group_id)
    if active_only:
        statement = statement.where(UserGroupMembership.is_active.is_(True))
    return list((await session.exec(statement)).all())


async def create_membership(
    session: AsyncSession,
    *,
    group_id: UUID,
    user_id: UUID,
    role_id: UUID,
    added_by: UUID,
) -> UserGroupMembership:
    """Create and flush a membership row."""
    membership = UserGroupMembership(group_id=group_id, user_id=user_id, role_id=role_id, added_by=added_by)
    session.add(membership)
    await session.flush()
    return membership


async def reactivate_membership(
    session: AsyncSession,
    membership: UserGroupMembership,
    *,
    role_id: UUID,
    added_by: UUID,
) -> UserGroupMembership:
    """Reactivate a previously inactive membership without creating a duplicate row."""
    now = utc_now()
    membership.role_id = role_id
    membership.is_active = True
    membership.added_by = added_by
    membership.added_at = now
    membership.removed_by = None
    membership.removed_at = None
    membership.updated_by = added_by
    membership.updated_at = now
    session.add(membership)
    await session.flush()
    return membership


async def update_membership_role(
    session: AsyncSession,
    membership: UserGroupMembership,
    *,
    role_id: UUID,
    updated_by: UUID,
) -> UserGroupMembership:
    """Change a membership role and flush."""
    membership.role_id = role_id
    membership.updated_by = updated_by
    membership.updated_at = utc_now()
    session.add(membership)
    await session.flush()
    return membership


async def deactivate_membership(
    session: AsyncSession,
    membership: UserGroupMembership,
    *,
    removed_by: UUID,
) -> UserGroupMembership:
    """Mark a membership inactive and flush."""
    now = utc_now()
    membership.is_active = False
    membership.removed_by = removed_by
    membership.removed_at = now
    membership.updated_by = removed_by
    membership.updated_at = now
    session.add(membership)
    await session.flush()
    return membership


async def active_owner_count(session: AsyncSession, group_id: UUID) -> int:
    """Return active OWNER count for a group."""
    statement = (
        select(func.count(UserGroupMembership.id))
        .join(Role, UserGroupMembership.role_id == Role.id)
        .where(
            UserGroupMembership.group_id == group_id,
            UserGroupMembership.is_active.is_(True),
            Role.is_active.is_(True),
            Role.name == "OWNER",
        )
    )
    return int((await session.exec(statement)).one())
