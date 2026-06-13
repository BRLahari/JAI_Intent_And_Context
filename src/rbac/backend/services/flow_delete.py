"""RBAC cleanup helpers for flow deletion."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import delete, update

from rbac.backend.models import FlowDistribution, FlowDistributionTarget, WorkflowGroupAssignment

if TYPE_CHECKING:
    from uuid import UUID

    from sqlmodel.ext.asyncio.session import AsyncSession


async def detach_rbac_flow_references_before_delete(session: AsyncSession, flow_id: UUID) -> None:
    """Detach RBAC flow references that would otherwise block Flow deletion."""
    await session.exec(
        update(FlowDistribution).where(FlowDistribution.source_flow_id == flow_id).values(source_flow_id=None)
    )
    await session.exec(
        update(FlowDistributionTarget)
        .where(FlowDistributionTarget.target_flow_id == flow_id)
        .values(target_flow_id=None)
    )
    await session.exec(delete(WorkflowGroupAssignment).where(WorkflowGroupAssignment.flow_id == flow_id))
