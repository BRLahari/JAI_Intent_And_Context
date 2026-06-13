"""Permission lookup helpers for RBAC V1."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlmodel import select

from rbac.backend.constants import (
    ACTION_ASSIGN_TO_GROUP,
    ACTION_CREATE,
    ACTION_DELETE,
    ACTION_DISTRIBUTE,
    ACTION_EXECUTE,
    ACTION_MANAGE_MEMBERS,
    ACTION_READ,
    ACTION_READ_LINKED,
    ACTION_UPDATE,
    ACTION_VIEW_HISTORY,
    ACTION_VIEW_LOGS,
    ACTION_VIEW_MESSAGES,
    OBJECT_GROUP,
    OBJECT_PROJECT,
    OBJECT_WORKFLOW,
)
from rbac.backend.models import UserGroup, UserGroupPermission

if TYPE_CHECKING:
    from uuid import UUID

    from sqlmodel.ext.asyncio.session import AsyncSession

_CANONICAL_OBJECT_TYPES = {value.lower(): value for value in (OBJECT_WORKFLOW, OBJECT_PROJECT, OBJECT_GROUP)}
_CANONICAL_ACTIONS = {
    value.lower(): value
    for value in (
        ACTION_CREATE,
        ACTION_READ,
        ACTION_UPDATE,
        ACTION_DELETE,
        ACTION_EXECUTE,
        ACTION_ASSIGN_TO_GROUP,
        ACTION_DISTRIBUTE,
        ACTION_VIEW_HISTORY,
        ACTION_VIEW_MESSAGES,
        ACTION_VIEW_LOGS,
        ACTION_READ_LINKED,
        ACTION_MANAGE_MEMBERS,
    )
}


def _normalize_permission_value(value: str, canonical_values: dict[str, str]) -> str:
    normalized = value.strip()
    return canonical_values.get(normalized.lower(), normalized)


def normalize_permission_object_type(object_type: str) -> str:
    """Return the canonical RBAC permission object type when known."""
    return _normalize_permission_value(object_type, _CANONICAL_OBJECT_TYPES)


def normalize_permission_action(action: str) -> str:
    """Return the canonical RBAC permission action when known."""
    return _normalize_permission_value(action, _CANONICAL_ACTIONS)


async def has_group_permission(
    session: AsyncSession,
    group_id: UUID,
    object_type: str,
    action: str,
) -> bool:
    """Return whether an enabled group has an enabled object/action permission."""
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


async def require_group_permission(
    session: AsyncSession,
    group_id: UUID,
    object_type: str,
    action: str,
) -> None:
    """Require an enabled group permission or raise ``PermissionError``."""
    if await has_group_permission(session, group_id, object_type, action):
        return
    normalized_object_type = normalize_permission_object_type(object_type)
    normalized_action = normalize_permission_action(action)
    msg = f"Missing required group permission: {normalized_object_type}:{normalized_action}"
    raise PermissionError(msg)
