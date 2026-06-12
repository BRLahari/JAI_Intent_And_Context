"""CRUD helpers for RBAC workflow distributions."""

from __future__ import annotations

from typing import TYPE_CHECKING

from langflow.services.database.models.flow.model import Flow
from langflow.services.database.models.folder.model import Folder
from langflow.services.database.models.user.model import User
from sqlmodel import col, select

from rbac.backend.constants import RECEIVED_WORKFLOWS_FOLDER_NAME
from rbac.backend.models import FlowDistribution, FlowDistributionTarget, UserGroupMembership

if TYPE_CHECKING:
    from uuid import UUID

    from sqlmodel.ext.asyncio.session import AsyncSession


async def create_distribution(
    session: AsyncSession,
    *,
    source_flow_id: UUID | None,
    source_owner_id: UUID,
    group_id: UUID,
    distributed_by: UUID,
    mode: str,
    sanitize_secrets: bool = True,
    note: str | None = None,
) -> FlowDistribution:
    """Create and flush a workflow distribution batch row."""
    distribution = FlowDistribution(
        source_flow_id=source_flow_id,
        source_owner_id=source_owner_id,
        group_id=group_id,
        distributed_by=distributed_by,
        mode=mode,
        sanitize_secrets=sanitize_secrets,
        note=note,
    )
    session.add(distribution)
    await session.flush()
    return distribution


async def create_distribution_target(
    session: AsyncSession,
    *,
    distribution_id: UUID,
    target_user_id: UUID,
    status: str,
    target_flow_id: UUID | None = None,
    error: str | None = None,
) -> FlowDistributionTarget:
    """Create and flush a per-recipient distribution result row."""
    target = FlowDistributionTarget(
        distribution_id=distribution_id,
        target_user_id=target_user_id,
        target_flow_id=target_flow_id,
        status=status,
        error=error,
    )
    session.add(target)
    await session.flush()
    return target


async def get_active_group_member_user_ids(session: AsyncSession, *, group_id: UUID) -> set[UUID]:
    """Return active, enabled user IDs for the group."""
    statement = (
        select(User.id)
        .join(UserGroupMembership, UserGroupMembership.user_id == User.id)
        .where(
            UserGroupMembership.group_id == group_id,
            UserGroupMembership.is_active.is_(True),
            User.is_active.is_(True),
        )
    )
    return set((await session.exec(statement)).all())


async def get_or_create_received_workflows_folder(session: AsyncSession, *, user_id: UUID) -> Folder:
    """Find or create a recipient's dedicated received-workflows folder."""
    statement = select(Folder).where(Folder.user_id == user_id, Folder.name == RECEIVED_WORKFLOWS_FOLDER_NAME)
    folder = (await session.exec(statement)).first()
    if folder is not None:
        return folder

    folder = Folder(name=RECEIVED_WORKFLOWS_FOLDER_NAME, user_id=user_id)
    session.add(folder)
    await session.flush()
    return folder


async def list_user_flow_names(session: AsyncSession, *, user_id: UUID) -> set[str]:
    """Return all flow names already used by a user."""
    statement = select(Flow.name).where(Flow.user_id == user_id)
    return set((await session.exec(statement)).all())


async def create_flow_copy(session: AsyncSession, flow: Flow) -> Flow:
    """Create and flush a copied flow."""
    session.add(flow)
    await session.flush()
    return flow


async def list_group_distributions(session: AsyncSession, *, group_id: UUID) -> list[FlowDistribution]:
    """List distributions for a group, newest first."""
    statement = (
        select(FlowDistribution)
        .where(FlowDistribution.group_id == group_id)
        .order_by(col(FlowDistribution.created_at).desc())
    )
    return list((await session.exec(statement)).all())


async def list_distribution_targets(
    session: AsyncSession,
    *,
    distribution_id: UUID,
) -> list[FlowDistributionTarget]:
    """List target results for a distribution batch."""
    statement = select(FlowDistributionTarget).where(FlowDistributionTarget.distribution_id == distribution_id)
    return list((await session.exec(statement)).all())
