"""CRUD helpers for RBAC audit logs."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import false
from sqlmodel import col, func, select

from rbac.backend.models import RbacAuditLog

if TYPE_CHECKING:
    from sqlmodel.ext.asyncio.session import AsyncSession


GroupAuditFilter = UUID | Iterable[UUID] | None


def _apply_audit_filters(
    statement: Any,
    *,
    group_id: GroupAuditFilter = None,
    actor_user_id: UUID | None = None,
    action: str | None = None,
) -> Any:
    if group_id is not None:
        if isinstance(group_id, UUID):
            statement = statement.where(RbacAuditLog.group_id == group_id)
        else:
            group_ids = set(group_id)
            if not group_ids:
                return statement.where(false())
            statement = statement.where(col(RbacAuditLog.group_id).in_(group_ids))
    if actor_user_id is not None:
        statement = statement.where(RbacAuditLog.actor_user_id == actor_user_id)
    if action is not None:
        statement = statement.where(RbacAuditLog.action == action)
    return statement


async def list_audit_logs(
    session: AsyncSession,
    group_id: GroupAuditFilter = None,
    limit: int = 50,
    offset: int = 0,
    actor_user_id: UUID | None = None,
    action: str | None = None,
) -> list[RbacAuditLog]:
    """List RBAC audit log rows, newest first."""
    statement = select(RbacAuditLog).order_by(col(RbacAuditLog.created_at).desc()).offset(offset).limit(limit)
    statement = _apply_audit_filters(
        statement,
        group_id=group_id,
        actor_user_id=actor_user_id,
        action=action,
    )
    return list((await session.exec(statement)).all())


async def count_audit_logs(
    session: AsyncSession,
    group_id: GroupAuditFilter = None,
    limit: int = 50,  # noqa: ARG001 - mirrored with list_audit_logs for endpoint parameter forwarding
    offset: int = 0,  # noqa: ARG001 - mirrored with list_audit_logs for endpoint parameter forwarding
    actor_user_id: UUID | None = None,
    action: str | None = None,
) -> int:
    """Count RBAC audit log rows matching the list filters."""
    statement = select(func.count(RbacAuditLog.id))
    statement = _apply_audit_filters(
        statement,
        group_id=group_id,
        actor_user_id=actor_user_id,
        action=action,
    )
    return int((await session.exec(statement)).one())
