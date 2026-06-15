"""Group management service for RBAC V1."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from langflow.services.database.models.user.model import User
from sqlmodel import col, select

from rbac.backend.constants import (
    ACTION_READ,
    DEFAULT_PERMISSION_TEMPLATE,
    OBJECT_GROUP,
    ROLE_ADMIN,
    ROLE_OWNER,
    ROLE_USER,
)
from rbac.backend.crud import groups as group_crud
from rbac.backend.crud import memberships as membership_crud
from rbac.backend.crud import permissions as permission_crud
from rbac.backend.models import Role, UserGroup, UserGroupMembership, UserGroupPermission
from rbac.backend.services.audit import GROUP_CREATED, GROUP_DISABLED, GROUP_UPDATED, create_audit_log
from rbac.backend.services.authorization import can_view_group_page, is_superuser

if TYPE_CHECKING:
    from collections.abc import Sequence
    from uuid import UUID

    from sqlmodel.ext.asyncio.session import AsyncSession


@dataclass(frozen=True)
class GroupDetail:
    """Aggregated group detail used by API handlers and tests."""

    group: UserGroup
    memberships: list[UserGroupMembership]
    permissions: list[UserGroupPermission]


async def create_group(
    session: AsyncSession,
    actor_user: Any,
    *,
    name: str,
    owner_user_ids: Sequence[UUID],
    description: str | None = None,
    permission_template: Sequence[str | permission_crud.PermissionSpec | tuple[str, str]] | None = None,
) -> GroupDetail:
    """Create a group with OWNER memberships, permissions, and audit.

    Group creation is superuser-only. Names are globally unique. At least one
    owner must be supplied and every owner user id must exist.
    """
    _require_superuser(actor_user)
    normalized_name = _normalize_name(name)
    owners = _deduplicate_ids(owner_user_ids)
    if not owners:
        msg = "At least one owner_user_id is required."
        raise ValueError(msg)
    if await group_crud.get_group_by_name(session, normalized_name) is not None:
        msg = f"Group name already exists: {normalized_name}"
        raise ValueError(msg)
    await _require_users_exist(session, owners)

    group = await group_crud.create_group(
        session,
        name=normalized_name,
        description=description,
        created_by=actor_user.id,
    )
    owner_role = await _require_role(session, ROLE_OWNER)
    memberships = [
        await membership_crud.create_membership(
            session,
            group_id=group.id,
            user_id=owner_id,
            role_id=owner_role.id,
            added_by=actor_user.id,
        )
        for owner_id in owners
    ]
    permissions = await permission_crud.set_permission_template(
        session,
        group_id=group.id,
        template=DEFAULT_PERMISSION_TEMPLATE if permission_template is None else permission_template,
        actor_user_id=actor_user.id,
    )
    await create_audit_log(
        session,
        actor_user_id=actor_user.id,
        action=GROUP_CREATED,
        object_type="group",
        object_id=group.id,
        group_id=group.id,
        metadata={"name": group.name, "owner_user_ids": [str(owner_id) for owner_id in owners]},
    )
    return GroupDetail(group=group, memberships=memberships, permissions=permissions)


async def update_group(
    session: AsyncSession,
    actor_user: Any,
    group_id: UUID,
    *,
    name: str | None = None,
    description: str | None = None,
) -> UserGroup:
    """Update group metadata. Only superusers may update groups."""
    _require_superuser(actor_user)
    group = await _require_group(session, group_id)
    normalized_name = _normalize_name(name) if name is not None else None
    if normalized_name is not None and normalized_name != group.name:
        existing_group = await group_crud.get_group_by_name(session, normalized_name)
        if existing_group is not None and existing_group.id != group.id:
            msg = f"Group name already exists: {normalized_name}"
            raise ValueError(msg)
    updated_group = await group_crud.update_group(
        session,
        group,
        updated_by=actor_user.id,
        name=normalized_name,
        description=description,
    )
    await create_audit_log(
        session,
        actor_user_id=actor_user.id,
        action=GROUP_UPDATED,
        object_type="group",
        object_id=group.id,
        group_id=group.id,
        metadata={"name": updated_group.name},
    )
    return updated_group


async def disable_group(session: AsyncSession, actor_user: Any, group_id: UUID) -> UserGroup:
    """Disable a group. Only superusers may disable groups."""
    _require_superuser(actor_user)
    group = await _require_group(session, group_id)
    disabled_group = await group_crud.disable_group(session, group, disabled_by=actor_user.id)
    await create_audit_log(
        session,
        actor_user_id=actor_user.id,
        action=GROUP_DISABLED,
        object_type="group",
        object_id=group.id,
        group_id=group.id,
        metadata={"name": disabled_group.name},
    )
    return disabled_group


async def list_groups(session: AsyncSession, actor_user: Any, *, include_disabled: bool = False) -> list[UserGroup]:
    """List groups visible to an actor."""
    if is_superuser(actor_user):
        return await group_crud.list_groups(session, include_disabled=include_disabled)
    if include_disabled:
        msg = "Only superusers can include disabled groups."
        raise PermissionError(msg)

    managed_group_statement = (
        select(UserGroup)
        .join(UserGroupMembership, UserGroupMembership.group_id == UserGroup.id)
        .join(Role, UserGroupMembership.role_id == Role.id)
        .join(UserGroupPermission, UserGroupPermission.group_id == UserGroup.id)
        .where(
            UserGroupMembership.user_id == actor_user.id,
            UserGroupMembership.is_active.is_(True),
            UserGroup.is_enabled.is_(True),
            Role.is_active.is_(True),
            col(Role.name).in_({ROLE_OWNER, ROLE_ADMIN}),
            UserGroupPermission.object_type == OBJECT_GROUP,
            UserGroupPermission.action == ACTION_READ,
            UserGroupPermission.is_enabled.is_(True),
        )
        .order_by(col(UserGroup.created_at).desc())
    )
    managed_groups = list((await session.exec(managed_group_statement)).all())
    if managed_groups:
        return managed_groups

    active_role_statement = (
        select(Role.name)
        .join(UserGroupMembership, UserGroupMembership.role_id == Role.id)
        .join(UserGroup, UserGroupMembership.group_id == UserGroup.id)
        .where(
            UserGroupMembership.user_id == actor_user.id,
            UserGroupMembership.is_active.is_(True),
            UserGroup.is_enabled.is_(True),
            Role.is_active.is_(True),
        )
    )
    active_role_names = set((await session.exec(active_role_statement)).all())
    if active_role_names and active_role_names <= {ROLE_USER}:
        msg = "ROLE_USER memberships do not grant group page access."
        raise PermissionError(msg)
    return []


async def get_group_detail(session: AsyncSession, actor_user: Any, group_id: UUID) -> GroupDetail:
    """Return group details for actors allowed by the group-page read policy."""
    group = await _require_group(session, group_id)
    if not await can_view_group_page(session, actor_user, group_id):
        msg = "Actor is not allowed to view this group."
        raise PermissionError(msg)
    memberships = await membership_crud.list_memberships(session, group_id, active_only=True)
    permissions = await permission_crud.list_permissions(session, group_id)
    return GroupDetail(group=group, memberships=memberships, permissions=permissions)


def _require_superuser(actor_user: Any) -> None:
    if not is_superuser(actor_user):
        msg = "Only superusers can manage group metadata."
        raise PermissionError(msg)


def _normalize_name(name: str) -> str:
    normalized_name = name.strip()
    if not normalized_name:
        msg = "Group name is required."
        raise ValueError(msg)
    return normalized_name


def _deduplicate_ids(user_ids: Sequence[UUID]) -> list[UUID]:
    return list(dict.fromkeys(user_ids))


async def _require_group(session: AsyncSession, group_id: UUID) -> UserGroup:
    group = await group_crud.get_group(session, group_id)
    if group is None:
        msg = f"Group not found: {group_id}"
        raise LookupError(msg)
    return group


async def _require_users_exist(session: AsyncSession, user_ids: Sequence[UUID]) -> None:
    statement = select(User.id).where(col(User.id).in_(user_ids))
    found_ids = set((await session.exec(statement)).all())
    missing_ids = set(user_ids) - found_ids
    if missing_ids:
        missing = ", ".join(sorted(str(user_id) for user_id in missing_ids))
        msg = f"User not found: {missing}"
        raise LookupError(msg)


async def _require_role(session: AsyncSession, role_name: str):
    role = await membership_crud.get_role_by_name(session, role_name)
    if role is None:
        msg = f"Role not found: {role_name}"
        raise LookupError(msg)
    return role
