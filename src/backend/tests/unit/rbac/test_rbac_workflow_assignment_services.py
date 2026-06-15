"""Workflow group assignment service tests for RBAC V1."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from langflow.services.database.models.flow.model import Flow
from langflow.services.database.models.user.model import User
from sqlalchemy import event
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

from rbac.backend.constants import DEFAULT_PERMISSION_TEMPLATE, ROLE_ADMIN, ROLE_OWNER, ROLE_USER
from rbac.backend.crud.permissions import set_permission_template
from rbac.backend.models import RbacAuditLog, Role, UserGroup, UserGroupMembership, WorkflowGroupAssignment
from rbac.backend.services.audit import WORKFLOW_ASSIGNED_TO_GROUP, WORKFLOW_REMOVED_FROM_GROUP
from rbac.backend.services.authorization import can_read_group_workflow
from rbac.backend.services.workflow_assignments import (
    assign_workflow_to_group,
    get_active_assignment,
    list_group_workflows,
    remove_workflow_assignment,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

_TEST_PASSWORD = "hashed"  # noqa: S105


@pytest.fixture
def rbac_workflow_assignments_db_engine():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine.sync_engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):  # noqa: ARG001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


@pytest.fixture
async def rbac_workflow_assignments_session(
    rbac_workflow_assignments_db_engine,
) -> AsyncGenerator[AsyncSession, None]:
    async with rbac_workflow_assignments_db_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    async with AsyncSession(rbac_workflow_assignments_db_engine, expire_on_commit=False) as session:
        await _seed_roles(session)
        yield session
    async with rbac_workflow_assignments_db_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
    await rbac_workflow_assignments_db_engine.dispose()


async def _seed_roles(session: AsyncSession) -> None:
    for role_name in (ROLE_OWNER, ROLE_ADMIN, ROLE_USER):
        session.add(Role(name=role_name))
    await session.commit()


async def _create_user(session: AsyncSession, username: str, *, superuser: bool = False) -> User:
    user = User(username=f"{username}-{uuid4()}", password=_TEST_PASSWORD, is_active=True, is_superuser=superuser)
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def _create_group(session: AsyncSession, owner: User, *, enabled: bool = True) -> UserGroup:
    group = UserGroup(name=f"group-{uuid4()}", created_by=owner.id, is_enabled=enabled)
    session.add(group)
    await session.commit()
    await session.refresh(group)
    await set_permission_template(
        session,
        group_id=group.id,
        template=DEFAULT_PERMISSION_TEMPLATE,
        actor_user_id=owner.id,
    )
    await session.commit()
    await session.refresh(group)
    await _create_membership(session, group, owner, ROLE_OWNER)
    return group


async def _create_membership(
    session: AsyncSession, group: UserGroup, user: User, role_name: str
) -> UserGroupMembership:
    role = (await session.exec(select(Role).where(Role.name == role_name))).one()
    membership = UserGroupMembership(group_id=group.id, user_id=user.id, role_id=role.id, added_by=group.created_by)
    session.add(membership)
    await session.commit()
    await session.refresh(membership)
    return membership


async def _create_flow(session: AsyncSession, owner: User, *, name: str | None = None) -> Flow:
    flow = Flow(name=name or f"flow-{uuid4()}", user_id=owner.id, data={"nodes": [], "edges": []})
    session.add(flow)
    await session.commit()
    await session.refresh(flow)
    return flow


@pytest.mark.asyncio
async def test_owner_can_assign_own_workflow_and_list_includes_owner_metadata(
    rbac_workflow_assignments_session: AsyncSession,
) -> None:
    owner = await _create_user(rbac_workflow_assignments_session, "owner")
    group = await _create_group(rbac_workflow_assignments_session, owner)
    flow = await _create_flow(rbac_workflow_assignments_session, owner, name="Assigned Flow")

    assignment = await assign_workflow_to_group(
        rbac_workflow_assignments_session,
        owner,
        group_id=group.id,
        flow_id=flow.id,
    )
    workflows = await list_group_workflows(rbac_workflow_assignments_session, owner, group_id=group.id)
    await rbac_workflow_assignments_session.commit()

    assert assignment.is_active
    assert len(workflows) == 1
    assert workflows[0].assignment.id == assignment.id
    assert workflows[0].workflow.name == "Assigned Flow"
    assert workflows[0].owner_id == owner.id
    assert workflows[0].owner_username == owner.username
    assert workflows[0].received is False
    audit_actions = (await rbac_workflow_assignments_session.exec(select(RbacAuditLog.action))).all()
    assert audit_actions == [WORKFLOW_ASSIGNED_TO_GROUP]


@pytest.mark.asyncio
async def test_user_cannot_assign_and_owner_admin_must_assign_their_own_workflows_to_enabled_group(
    rbac_workflow_assignments_session: AsyncSession,
) -> None:
    owner = await _create_user(rbac_workflow_assignments_session, "owner")
    admin = await _create_user(rbac_workflow_assignments_session, "admin")
    user = await _create_user(rbac_workflow_assignments_session, "user")
    other_owner = await _create_user(rbac_workflow_assignments_session, "other-owner")
    group = await _create_group(rbac_workflow_assignments_session, owner)
    await _create_membership(rbac_workflow_assignments_session, group, admin, ROLE_ADMIN)
    await _create_membership(rbac_workflow_assignments_session, group, user, ROLE_USER)
    owner_flow = await _create_flow(rbac_workflow_assignments_session, owner)
    admin_flow = await _create_flow(rbac_workflow_assignments_session, admin)
    other_flow = await _create_flow(rbac_workflow_assignments_session, other_owner)
    disabled_group = await _create_group(rbac_workflow_assignments_session, owner, enabled=False)

    with pytest.raises(PermissionError):
        await assign_workflow_to_group(
            rbac_workflow_assignments_session,
            user,
            group_id=group.id,
            flow_id=owner_flow.id,
        )
    with pytest.raises(PermissionError):
        await assign_workflow_to_group(
            rbac_workflow_assignments_session,
            owner,
            group_id=group.id,
            flow_id=other_flow.id,
        )
    with pytest.raises(PermissionError):
        await assign_workflow_to_group(
            rbac_workflow_assignments_session,
            owner,
            group_id=disabled_group.id,
            flow_id=owner_flow.id,
        )

    admin_assignment = await assign_workflow_to_group(
        rbac_workflow_assignments_session,
        admin,
        group_id=group.id,
        flow_id=admin_flow.id,
    )

    assert admin_assignment.is_active
    assert admin_assignment.assigned_by == admin.id


@pytest.mark.asyncio
async def test_superuser_can_assign_any_existing_workflow_without_group_membership(
    rbac_workflow_assignments_session: AsyncSession,
) -> None:
    superuser = await _create_user(rbac_workflow_assignments_session, "super", superuser=True)
    owner = await _create_user(rbac_workflow_assignments_session, "owner")
    group = await _create_group(rbac_workflow_assignments_session, owner)
    flow = await _create_flow(rbac_workflow_assignments_session, owner)

    assignment = await assign_workflow_to_group(
        rbac_workflow_assignments_session,
        superuser,
        group_id=group.id,
        flow_id=flow.id,
    )

    assert assignment.is_active
    assert assignment.assigned_by == superuser.id


@pytest.mark.asyncio
async def test_remove_soft_deletes_assignment_and_reassign_reactivates_existing_row(
    rbac_workflow_assignments_session: AsyncSession,
) -> None:
    owner = await _create_user(rbac_workflow_assignments_session, "owner")
    group = await _create_group(rbac_workflow_assignments_session, owner)
    flow = await _create_flow(rbac_workflow_assignments_session, owner)

    assignment = await assign_workflow_to_group(
        rbac_workflow_assignments_session,
        owner,
        group_id=group.id,
        flow_id=flow.id,
    )
    removed_assignment = await remove_workflow_assignment(
        rbac_workflow_assignments_session,
        owner,
        group_id=group.id,
        flow_id=flow.id,
    )
    removed_assignment_id = removed_assignment.id
    removed_by = removed_assignment.removed_by
    removed_at = removed_assignment.removed_at
    is_active_after_soft_remove = removed_assignment.is_active
    active_after_remove = await get_active_assignment(
        rbac_workflow_assignments_session,
        group_id=group.id,
        flow_id=flow.id,
    )
    reactivated_assignment = await assign_workflow_to_group(
        rbac_workflow_assignments_session,
        owner,
        group_id=group.id,
        flow_id=flow.id,
    )
    await rbac_workflow_assignments_session.commit()

    assert removed_assignment_id == assignment.id
    assert not is_active_after_soft_remove
    assert removed_by == owner.id
    assert removed_at is not None
    assert active_after_remove is None
    assert reactivated_assignment.id == assignment.id
    assert reactivated_assignment.is_active
    assert reactivated_assignment.removed_by is None
    assert reactivated_assignment.removed_at is None
    stored_assignments = (await rbac_workflow_assignments_session.exec(select(WorkflowGroupAssignment))).all()
    assert len(stored_assignments) == 1
    audit_actions = (await rbac_workflow_assignments_session.exec(select(RbacAuditLog.action))).all()
    assert audit_actions.count(WORKFLOW_ASSIGNED_TO_GROUP) == 2
    assert audit_actions.count(WORKFLOW_REMOVED_FROM_GROUP) == 1


@pytest.mark.asyncio
async def test_legacy_workflow_without_active_assignment_stays_outside_group_workflow_boundary(
    rbac_workflow_assignments_session: AsyncSession,
) -> None:
    owner = await _create_user(rbac_workflow_assignments_session, "owner")
    admin = await _create_user(rbac_workflow_assignments_session, "admin")
    group = await _create_group(rbac_workflow_assignments_session, owner)
    await _create_membership(rbac_workflow_assignments_session, group, admin, ROLE_ADMIN)
    legacy_flow = await _create_flow(rbac_workflow_assignments_session, owner)

    active_assignment = await get_active_assignment(
        rbac_workflow_assignments_session,
        group_id=group.id,
        flow_id=legacy_flow.id,
    )
    workflows = await list_group_workflows(rbac_workflow_assignments_session, admin, group_id=group.id)
    admin_can_read_legacy_flow_as_group_workflow = await can_read_group_workflow(
        rbac_workflow_assignments_session,
        admin,
        group.id,
        legacy_flow.id,
    )

    assert active_assignment is None
    assert workflows == []
    assert admin_can_read_legacy_flow_as_group_workflow is False
