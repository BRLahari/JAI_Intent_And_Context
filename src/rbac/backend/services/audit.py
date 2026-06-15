"""Audit log writing helpers for RBAC V1."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Literal

from sqlalchemy.exc import SQLAlchemyError

from rbac.backend.models import RbacAuditLog
from rbac.backend.services.sanitizer import sanitize_for_cross_user_read

if TYPE_CHECKING:
    from uuid import UUID

    from sqlmodel.ext.asyncio.session import AsyncSession

logger = logging.getLogger(__name__)

AuditAction = Literal[
    "GroupCreated",
    "GroupUpdated",
    "GroupDisabled",
    "MemberAdded",
    "MemberRemoved",
    "MemberRoleChanged",
    "PermissionGranted",
    "PermissionRevoked",
    "WorkflowAssignedToGroup",
    "WorkflowRemovedFromGroup",
    "WorkflowDistributed",
    "WorkflowDistributionTargetCreated",
    "AdminViewedWorkflow",
    "AdminViewedWorkflowMessages",
    "AdminViewedWorkflowLogs",
    "AdminViewedWorkflowHistory",
]

GROUP_CREATED: AuditAction = "GroupCreated"
GROUP_UPDATED: AuditAction = "GroupUpdated"
GROUP_DISABLED: AuditAction = "GroupDisabled"
MEMBER_ADDED: AuditAction = "MemberAdded"
MEMBER_REMOVED: AuditAction = "MemberRemoved"
MEMBER_ROLE_CHANGED: AuditAction = "MemberRoleChanged"
PERMISSION_GRANTED: AuditAction = "PermissionGranted"
PERMISSION_REVOKED: AuditAction = "PermissionRevoked"
WORKFLOW_ASSIGNED_TO_GROUP: AuditAction = "WorkflowAssignedToGroup"
WORKFLOW_REMOVED_FROM_GROUP: AuditAction = "WorkflowRemovedFromGroup"
WORKFLOW_DISTRIBUTED: AuditAction = "WorkflowDistributed"
WORKFLOW_DISTRIBUTION_TARGET_CREATED: AuditAction = "WorkflowDistributionTargetCreated"
ADMIN_VIEWED_WORKFLOW: AuditAction = "AdminViewedWorkflow"
ADMIN_VIEWED_WORKFLOW_MESSAGES: AuditAction = "AdminViewedWorkflowMessages"
ADMIN_VIEWED_WORKFLOW_LOGS: AuditAction = "AdminViewedWorkflowLogs"
ADMIN_VIEWED_WORKFLOW_HISTORY: AuditAction = "AdminViewedWorkflowHistory"

READ_ONLY_AUDIT_ACTIONS: frozenset[AuditAction] = frozenset(
    {
        ADMIN_VIEWED_WORKFLOW,
        ADMIN_VIEWED_WORKFLOW_MESSAGES,
        ADMIN_VIEWED_WORKFLOW_LOGS,
        ADMIN_VIEWED_WORKFLOW_HISTORY,
    }
)

SUPPORTED_AUDIT_ACTIONS: frozenset[AuditAction] = frozenset(
    {
        GROUP_CREATED,
        GROUP_UPDATED,
        GROUP_DISABLED,
        MEMBER_ADDED,
        MEMBER_REMOVED,
        MEMBER_ROLE_CHANGED,
        PERMISSION_GRANTED,
        PERMISSION_REVOKED,
        WORKFLOW_ASSIGNED_TO_GROUP,
        WORKFLOW_REMOVED_FROM_GROUP,
        WORKFLOW_DISTRIBUTED,
        WORKFLOW_DISTRIBUTION_TARGET_CREATED,
        ADMIN_VIEWED_WORKFLOW,
        ADMIN_VIEWED_WORKFLOW_MESSAGES,
        ADMIN_VIEWED_WORKFLOW_LOGS,
        ADMIN_VIEWED_WORKFLOW_HISTORY,
    }
)


def is_read_only_audit_action(action: str) -> bool:
    """Return whether audit failure may be non-blocking for ``action``."""
    return action in READ_ONLY_AUDIT_ACTIONS


def is_fail_closed_audit_action(action: str) -> bool:
    """Return whether audit failure must abort the protected operation."""
    return action in SUPPORTED_AUDIT_ACTIONS and not is_read_only_audit_action(action)


async def create_audit_log(
    session: AsyncSession,
    *,
    actor_user_id: UUID,
    action: AuditAction,
    object_type: str,
    object_id: UUID | None = None,
    group_id: UUID | None = None,
    target_user_id: UUID | None = None,
    metadata: dict[str, Any] | None = None,
) -> RbacAuditLog | None:
    """Persist a sanitized RBAC audit event.

    Mutating RBAC events fail closed: audit write failures are propagated so the
    caller can abort the protected operation. Read-only admin-view events are
    best-effort and return ``None`` on write failure after logging a sanitized
    warning.
    """
    if action not in SUPPORTED_AUDIT_ACTIONS:
        msg = f"Unsupported RBAC audit action: {action}"
        raise ValueError(msg)

    audit_log = RbacAuditLog(
        actor_user_id=actor_user_id,
        action=action,
        object_type=object_type,
        object_id=object_id,
        group_id=group_id,
        target_user_id=target_user_id,
        metadata=sanitize_for_cross_user_read(metadata) if metadata is not None else None,
    )

    try:
        session.add(audit_log)
        await session.flush()
    except SQLAlchemyError:
        if is_fail_closed_audit_action(action):
            raise
        await _rollback_read_only_audit(session)
        logger.warning("Failed to write non-critical RBAC read audit log for action %s", action)
        return None

    return audit_log


async def _rollback_read_only_audit(session: AsyncSession) -> None:
    try:
        await session.rollback()
    except SQLAlchemyError:
        logger.warning("Failed to roll back RBAC read audit transaction")
