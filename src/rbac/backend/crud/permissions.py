"""CRUD helpers for RBAC group permissions."""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

from sqlmodel import select

from rbac.backend.models import UserGroupPermission
from rbac.backend.services.permissions import normalize_permission_action, normalize_permission_object_type

if TYPE_CHECKING:
    from collections.abc import Sequence
    from uuid import UUID

    from sqlmodel.ext.asyncio.session import AsyncSession


class PermissionSpec(NamedTuple):
    """Normalized group permission tuple."""

    object_type: str
    action: str


def parse_permission_template(template: Sequence[str | PermissionSpec | tuple[str, str]]) -> list[PermissionSpec]:
    """Normalize a permission template into object/action pairs."""
    permissions: list[PermissionSpec] = []
    for item in template:
        if isinstance(item, PermissionSpec):
            permissions.append(
                PermissionSpec(
                    object_type=normalize_permission_object_type(item.object_type),
                    action=normalize_permission_action(item.action),
                )
            )
            continue
        if isinstance(item, str):
            object_type, separator, action = item.partition(":")
            if not separator or not object_type or not action:
                msg = f"Invalid permission template entry: {item}"
                raise ValueError(msg)
            permissions.append(
                PermissionSpec(
                    object_type=normalize_permission_object_type(object_type),
                    action=normalize_permission_action(action),
                )
            )
            continue
        object_type, action = item
        permissions.append(
            PermissionSpec(
                object_type=normalize_permission_object_type(object_type),
                action=normalize_permission_action(action),
            )
        )
    return permissions


async def list_permissions(session: AsyncSession, group_id: UUID) -> list[UserGroupPermission]:
    """List permissions for a group."""
    statement = select(UserGroupPermission).where(UserGroupPermission.group_id == group_id)
    return list((await session.exec(statement)).all())


async def set_permission_template(
    session: AsyncSession,
    *,
    group_id: UUID,
    template: Sequence[str | PermissionSpec | tuple[str, str]],
    actor_user_id: UUID,
) -> list[UserGroupPermission]:
    """Create or enable permissions from a template for a group."""
    permissions: list[UserGroupPermission] = []
    for spec in parse_permission_template(template):
        statement = select(UserGroupPermission).where(
            UserGroupPermission.group_id == group_id,
            UserGroupPermission.object_type == spec.object_type,
            UserGroupPermission.action == spec.action,
        )
        permission = (await session.exec(statement)).first()
        if permission is None:
            permission = UserGroupPermission(
                group_id=group_id,
                object_type=spec.object_type,
                action=spec.action,
                created_by=actor_user_id,
            )
        else:
            permission.is_enabled = True
            permission.updated_by = actor_user_id
        session.add(permission)
        permissions.append(permission)
    await session.flush()
    return permissions
