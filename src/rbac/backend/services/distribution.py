"""Workflow distribution service for RBAC V1."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from langflow.services.database.models.flow.model import AccessTypeEnum, Flow

from rbac.backend.constants import (
    DISTRIBUTION_MODE_COPY,
    DISTRIBUTION_STATUS_FAILED,
    DISTRIBUTION_STATUS_SKIPPED,
    DISTRIBUTION_STATUS_SUCCESS,
)
from rbac.backend.crud import distributions as distribution_crud
from rbac.backend.crud import workflow_assignments as assignment_crud
from rbac.backend.services.audit import (
    WORKFLOW_ASSIGNED_TO_GROUP,
    WORKFLOW_DISTRIBUTED,
    WORKFLOW_DISTRIBUTION_TARGET_CREATED,
    create_audit_log,
)
from rbac.backend.services.authorization import can_distribute_workflow
from rbac.backend.services.sanitizer import sanitize_for_distribution_copy

if TYPE_CHECKING:
    from uuid import UUID

    from sqlmodel.ext.asyncio.session import AsyncSession

    from rbac.backend.models import FlowDistribution, FlowDistributionTarget, WorkflowGroupAssignment


@dataclass(frozen=True)
class WorkflowDistributionResult:
    """Distribution batch with per-target results."""

    distribution: FlowDistribution
    targets: list[FlowDistributionTarget]
    assignment: WorkflowGroupAssignment | None = None


async def distribute_workflow(
    session: AsyncSession,
    actor_user: Any,
    *,
    group_id: UUID,
    flow_id: UUID,
    target_user_ids: list[UUID] | None = None,
    all_active_members: bool = False,
    mode: str = DISTRIBUTION_MODE_COPY,
    sanitize_secrets: bool = True,
    note: str | None = None,
    auto_assign_source_to_group: bool = False,
) -> WorkflowDistributionResult:
    """Copy a source workflow to active group-member recipients.

    OWNER/ADMIN members can distribute their own workflows in enabled groups,
    superusers can distribute any workflow, and USER members are denied by the
    authorization layer. The distributing user is excluded from targets by
    default, and each recipient failure is stored without aborting other targets.
    """
    if mode != DISTRIBUTION_MODE_COPY:
        msg = f"Unsupported distribution mode: {mode}"
        raise ValueError(msg)

    source_flow = await session.get(Flow, flow_id)
    if source_flow is None:
        msg = f"Workflow not found: {flow_id}"
        raise LookupError(msg)
    if source_flow.user_id is None:
        msg = f"Workflow owner not found for workflow: {flow_id}"
        raise LookupError(msg)

    if not await can_distribute_workflow(session, actor_user, group_id, flow_id):
        msg = "Actor is not allowed to distribute this workflow to the group."
        raise PermissionError(msg)

    requested_targets = await _resolve_target_user_ids(
        session,
        group_id=group_id,
        actor_user_id=actor_user.id,
        target_user_ids=target_user_ids,
        all_active_members=all_active_members,
    )

    assignment = await assignment_crud.get_active_assignment(session, group_id=group_id, flow_id=flow_id)
    assignment_audit_needed = False
    if assignment is None:
        if not auto_assign_source_to_group:
            msg = f"Active workflow assignment not found for group {group_id} and flow {flow_id}."
            raise LookupError(msg)
        assignment = await assignment_crud.get_assignment(session, group_id=group_id, flow_id=flow_id)
        if assignment is None:
            assignment = await assignment_crud.create_assignment(
                session,
                group_id=group_id,
                flow_id=flow_id,
                assigned_by=actor_user.id,
            )
        else:
            assignment = await assignment_crud.reactivate_assignment(session, assignment, assigned_by=actor_user.id)
        assignment_audit_needed = True

    if assignment_audit_needed:
        await create_audit_log(
            session,
            actor_user_id=actor_user.id,
            action=WORKFLOW_ASSIGNED_TO_GROUP,
            object_type="workflow_group_assignment",
            object_id=assignment.id,
            group_id=group_id,
            metadata={
                "flow_id": str(flow_id),
                "assignment_id": str(assignment.id),
                "source": "distribution_auto_assign",
            },
        )

    # Retain the metadata field for responses while preventing callers from disabling copy sanitization.
    sanitize_secrets = True
    distribution = await distribution_crud.create_distribution(
        session,
        source_flow_id=source_flow.id,
        source_owner_id=source_flow.user_id,
        group_id=group_id,
        distributed_by=actor_user.id,
        mode=mode,
        sanitize_secrets=sanitize_secrets,
        note=note,
    )
    await create_audit_log(
        session,
        actor_user_id=actor_user.id,
        action=WORKFLOW_DISTRIBUTED,
        object_type="flow_distribution",
        object_id=distribution.id,
        group_id=group_id,
        metadata={"flow_id": str(flow_id), "distribution_id": str(distribution.id)},
    )

    active_member_user_ids = await distribution_crud.get_active_group_member_user_ids(session, group_id=group_id)

    target_results: list[FlowDistributionTarget] = []
    for target_user_id in requested_targets:
        if target_user_id not in active_member_user_ids:
            target_results.append(
                await _record_target_result(
                    session,
                    actor_user_id=actor_user.id,
                    group_id=group_id,
                    distribution_id=distribution.id,
                    target_user_id=target_user_id,
                    status=DISTRIBUTION_STATUS_SKIPPED,
                    error="Target user is not an active group member.",
                )
            )
            continue

        try:
            async with session.begin_nested():
                target_flow = await _copy_flow_for_target(
                    session,
                    source_flow=source_flow,
                    target_user_id=target_user_id,
                )
        except Exception as exc:  # noqa: BLE001 - per-target failures must not abort the batch.
            target_results.append(
                await _record_target_result(
                    session,
                    actor_user_id=actor_user.id,
                    group_id=group_id,
                    distribution_id=distribution.id,
                    target_user_id=target_user_id,
                    status=DISTRIBUTION_STATUS_FAILED,
                    error=str(exc),
                )
            )
            continue

        target_results.append(
            await _record_target_result(
                session,
                actor_user_id=actor_user.id,
                group_id=group_id,
                distribution_id=distribution.id,
                target_user_id=target_user_id,
                status=DISTRIBUTION_STATUS_SUCCESS,
                target_flow_id=target_flow.id,
            )
        )

    return WorkflowDistributionResult(distribution=distribution, targets=target_results, assignment=assignment)


async def _resolve_target_user_ids(
    session: AsyncSession,
    *,
    group_id: UUID,
    actor_user_id: UUID,
    target_user_ids: list[UUID] | None,
    all_active_members: bool,
) -> list[UUID]:
    if all_active_members:
        if target_user_ids is not None:
            msg = "target_user_ids cannot be specified when all_active_members is true."
            raise ValueError(msg)
        target_user_ids = list(await distribution_crud.get_active_group_member_user_ids(session, group_id=group_id))
    elif not target_user_ids:
        msg = "target_user_ids must contain at least one user unless all_active_members is true."
        raise ValueError(msg)
    return _dedupe_target_user_ids(target_user_ids, excluded_user_id=actor_user_id)


def _dedupe_target_user_ids(target_user_ids: list[UUID], *, excluded_user_id: UUID) -> list[UUID]:
    seen: set[UUID] = set()
    deduped: list[UUID] = []
    for target_user_id in target_user_ids:
        if target_user_id == excluded_user_id or target_user_id in seen:
            continue
        seen.add(target_user_id)
        deduped.append(target_user_id)
    return deduped


async def _copy_flow_for_target(
    session: AsyncSession,
    *,
    source_flow: Flow,
    target_user_id: UUID,
) -> Flow:
    folder = await distribution_crud.get_or_create_received_workflows_folder(session, user_id=target_user_id)
    existing_names = await distribution_crud.list_user_flow_names(session, user_id=target_user_id)
    copied_flow = Flow(
        name=_dedupe_flow_name(source_flow.name, existing_names),
        description=source_flow.description,
        icon=source_flow.icon,
        icon_bg_color=source_flow.icon_bg_color,
        gradient=source_flow.gradient,
        data=sanitize_for_distribution_copy(source_flow.data),
        is_component=source_flow.is_component,
        webhook=source_flow.webhook,
        endpoint_name=None,
        tags=list(source_flow.tags or []),
        locked=False,
        mcp_enabled=False,
        action_name=source_flow.action_name,
        action_description=source_flow.action_description,
        access_type=AccessTypeEnum.PRIVATE,
        user_id=target_user_id,
        folder_id=folder.id,
    )
    return await distribution_crud.create_flow_copy(session, copied_flow)


def _dedupe_flow_name(source_name: str, existing_names: set[str]) -> str:
    if source_name not in existing_names:
        return source_name

    suffix = 1
    while True:
        candidate = f"{source_name} ({suffix})"
        if candidate not in existing_names:
            return candidate
        suffix += 1


async def _record_target_result(
    session: AsyncSession,
    *,
    actor_user_id: UUID,
    group_id: UUID,
    distribution_id: UUID,
    target_user_id: UUID,
    status: str,
    target_flow_id: UUID | None = None,
    error: str | None = None,
) -> FlowDistributionTarget:
    target = await distribution_crud.create_distribution_target(
        session,
        distribution_id=distribution_id,
        target_user_id=target_user_id,
        target_flow_id=target_flow_id,
        status=status,
        error=error,
    )
    await create_audit_log(
        session,
        actor_user_id=actor_user_id,
        action=WORKFLOW_DISTRIBUTION_TARGET_CREATED,
        object_type="flow_distribution_target",
        object_id=target.id,
        group_id=group_id,
        target_user_id=target_user_id,
        metadata={
            "distribution_id": str(distribution_id),
            "target_flow_id": str(target_flow_id) if target_flow_id is not None else None,
            "status": status,
        },
    )
    return target
