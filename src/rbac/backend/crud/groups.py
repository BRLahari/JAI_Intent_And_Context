"""CRUD helpers for RBAC user groups."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlmodel import col, select

from rbac.backend.models import UserGroup

if TYPE_CHECKING:
    from uuid import UUID

    from sqlmodel.ext.asyncio.session import AsyncSession


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


async def get_group(session: AsyncSession, group_id: UUID) -> UserGroup | None:
    """Return a group by id."""
    return await session.get(UserGroup, group_id)


async def get_group_by_name(session: AsyncSession, name: str) -> UserGroup | None:
    """Return a group by its globally unique name."""
    statement = select(UserGroup).where(UserGroup.name == name)
    return (await session.exec(statement)).first()


async def create_group(
    session: AsyncSession,
    *,
    name: str,
    created_by: UUID,
    description: str | None = None,
) -> UserGroup:
    """Create and flush a group row."""
    group = UserGroup(name=name, description=description, created_by=created_by)
    session.add(group)
    await session.flush()
    return group


async def update_group(
    session: AsyncSession,
    group: UserGroup,
    *,
    updated_by: UUID,
    name: str | None = None,
    description: str | None = None,
) -> UserGroup:
    """Update mutable group metadata and flush."""
    if name is not None:
        group.name = name
    if description is not None:
        group.description = description
    group.updated_by = updated_by
    group.updated_at = utc_now()
    session.add(group)
    await session.flush()
    return group


async def disable_group(session: AsyncSession, group: UserGroup, *, disabled_by: UUID) -> UserGroup:
    """Mark a group disabled and flush."""
    group.is_enabled = False
    group.disabled_by = disabled_by
    group.disabled_at = utc_now()
    group.updated_by = disabled_by
    group.updated_at = group.disabled_at
    session.add(group)
    await session.flush()
    return group


async def list_groups(session: AsyncSession, *, include_disabled: bool = False) -> list[UserGroup]:
    """List groups, optionally including disabled groups."""
    statement = select(UserGroup).order_by(col(UserGroup.created_at).desc())
    if not include_disabled:
        statement = statement.where(UserGroup.is_enabled.is_(True))
    return list((await session.exec(statement)).all())
