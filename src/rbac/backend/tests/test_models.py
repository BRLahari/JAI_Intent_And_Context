# ruff: noqa: S101
"""Database-level coverage for RBAC V1 SQLModel constraints."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from rbac.backend.constants import (
    DISTRIBUTION_MODE_COPY,
    DISTRIBUTION_STATUS_SUCCESS,
    ROLE_ADMIN,
    ROLE_OWNER,
    ROLE_USER,
)
from rbac.backend.models import (
    FlowDistribution,
    FlowDistributionTarget,
    RbacAuditLog,
    Role,
    UserGroupMembership,
    UserGroupPermission,
    WorkflowGroupAssignment,
)
from rbac.backend.services.audit import GROUP_CREATED, create_audit_log
from rbac.backend.services.groups import create_group as create_group_service
from rbac.backend.services.roles import ensure_system_roles
from rbac.backend.services.sanitizer import SENSITIVE_MASK
from rbac.backend.tests.fixtures import add_membership, assign_flow, create_flow, create_group, create_user, role

if TYPE_CHECKING:
    from sqlmodel.ext.asyncio.session import AsyncSession


_UNIQUE_CONSTRAINT_PATTERN = r"UNIQUE constraint failed|unique constraint"


@pytest.mark.asyncio
async def test_role_seed_is_idempotent(rbac_session: AsyncSession) -> None:
    await ensure_system_roles(rbac_session)
    await ensure_system_roles(rbac_session)
    await rbac_session.commit()

    role_names = (await rbac_session.exec(select(Role.name))).all()

    assert sorted(role_names) == [ROLE_ADMIN, ROLE_OWNER, ROLE_USER]
    assert role_names.count(ROLE_OWNER) == 1
    assert role_names.count(ROLE_ADMIN) == 1
    assert role_names.count(ROLE_USER) == 1


@pytest.mark.asyncio
async def test_user_group_name_is_unique_after_normalization(rbac_session: AsyncSession) -> None:
    superuser = await create_user(rbac_session, "group-admin", superuser=True)
    owner = await create_user(rbac_session, "group-owner")

    await create_group_service(
        rbac_session,
        superuser,
        name="  duplicate-group  ",
        owner_user_ids=[owner.id],
    )
    await rbac_session.commit()

    with pytest.raises(ValueError, match="Group name already exists: duplicate-group"):
        await create_group_service(
            rbac_session,
            superuser,
            name="duplicate-group",
            owner_user_ids=[owner.id],
        )


@pytest.mark.asyncio
async def test_user_group_membership_is_unique_per_group_and_user(rbac_session: AsyncSession) -> None:
    owner = await create_user(rbac_session, "membership-owner")
    member = await create_user(rbac_session, "membership-member")
    group = await create_group(rbac_session, owner)
    owner_role = await role(rbac_session, ROLE_OWNER)
    await add_membership(rbac_session, group, member, ROLE_OWNER)

    rbac_session.add(
        UserGroupMembership(group_id=group.id, user_id=member.id, role_id=owner_role.id, added_by=owner.id)
    )
    with pytest.raises(IntegrityError, match=_UNIQUE_CONSTRAINT_PATTERN):
        await rbac_session.commit()
    await rbac_session.rollback()


@pytest.mark.asyncio
async def test_user_group_permission_is_unique_per_group_object_and_action(rbac_session: AsyncSession) -> None:
    owner = await create_user(rbac_session, "permission-owner")
    group = await create_group(rbac_session, owner)

    rbac_session.add(
        UserGroupPermission(group_id=group.id, object_type="CustomObject", action="CustomAction", created_by=owner.id)
    )
    await rbac_session.commit()

    rbac_session.add(
        UserGroupPermission(group_id=group.id, object_type="CustomObject", action="CustomAction", created_by=owner.id)
    )
    with pytest.raises(IntegrityError, match=_UNIQUE_CONSTRAINT_PATTERN):
        await rbac_session.commit()
    await rbac_session.rollback()


@pytest.mark.asyncio
async def test_workflow_group_assignment_is_unique_per_flow_and_group(rbac_session: AsyncSession) -> None:
    owner = await create_user(rbac_session, "assignment-owner")
    group = await create_group(rbac_session, owner)
    flow = await create_flow(rbac_session, owner)
    await assign_flow(rbac_session, group, flow, owner)

    rbac_session.add(WorkflowGroupAssignment(flow_id=flow.id, group_id=group.id, assigned_by=owner.id))
    with pytest.raises(IntegrityError, match=_UNIQUE_CONSTRAINT_PATTERN):
        await rbac_session.commit()
    await rbac_session.rollback()


@pytest.mark.asyncio
async def test_flow_distribution_target_is_unique_per_distribution_and_target_user(
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "distribution-owner")
    recipient = await create_user(rbac_session, "distribution-recipient")
    group = await create_group(rbac_session, owner)
    flow = await create_flow(rbac_session, owner)
    distribution = FlowDistribution(
        source_flow_id=flow.id,
        source_owner_id=owner.id,
        group_id=group.id,
        distributed_by=owner.id,
        mode=DISTRIBUTION_MODE_COPY,
    )
    rbac_session.add(distribution)
    await rbac_session.commit()
    await rbac_session.refresh(distribution)

    rbac_session.add(
        FlowDistributionTarget(
            distribution_id=distribution.id,
            target_user_id=recipient.id,
            status=DISTRIBUTION_STATUS_SUCCESS,
        )
    )
    await rbac_session.commit()

    rbac_session.add(
        FlowDistributionTarget(
            distribution_id=distribution.id,
            target_user_id=recipient.id,
            status=DISTRIBUTION_STATUS_SUCCESS,
        )
    )
    with pytest.raises(IntegrityError, match=_UNIQUE_CONSTRAINT_PATTERN):
        await rbac_session.commit()
    await rbac_session.rollback()


@pytest.mark.asyncio
async def test_rbac_audit_log_can_be_written_and_read_back_with_sanitized_metadata(
    rbac_session: AsyncSession,
) -> None:
    actor = await create_user(rbac_session, "audit-actor")

    audit_log = await create_audit_log(
        rbac_session,
        actor_user_id=actor.id,
        action=GROUP_CREATED,
        object_type="group",
        metadata={"api_key": "secret", "nested": {"token": "also-secret"}, "safe": "visible"},
    )
    await rbac_session.commit()

    assert audit_log is not None
    persisted_log = (await rbac_session.exec(select(RbacAuditLog).where(RbacAuditLog.id == audit_log.id))).one()
    assert persisted_log.actor_user_id == actor.id
    assert persisted_log.action == GROUP_CREATED
    assert persisted_log.object_type == "group"
    assert persisted_log.metadata_ == {
        "api_key": SENSITIVE_MASK,
        "nested": {"token": SENSITIVE_MASK},
        "safe": "visible",
    }
