"""Workflow distribution service tests for RBAC V1."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from langflow.services.database.models.flow.model import AccessTypeEnum, Flow
from langflow.services.database.models.folder.model import Folder
from langflow.services.database.models.user.model import User
from sqlalchemy import event
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

from rbac.backend.constants import (
    DEFAULT_PERMISSION_TEMPLATE,
    DISTRIBUTION_STATUS_FAILED,
    DISTRIBUTION_STATUS_SKIPPED,
    DISTRIBUTION_STATUS_SUCCESS,
    RECEIVED_WORKFLOWS_FOLDER_NAME,
    ROLE_ADMIN,
    ROLE_OWNER,
    ROLE_USER,
)
from rbac.backend.crud.permissions import set_permission_template
from rbac.backend.models import (
    FlowDistributionTarget,
    RbacAuditLog,
    Role,
    UserGroup,
    UserGroupMembership,
    WorkflowGroupAssignment,
)
from rbac.backend.services.audit import (
    WORKFLOW_ASSIGNED_TO_GROUP,
    WORKFLOW_DISTRIBUTED,
    WORKFLOW_DISTRIBUTION_TARGET_CREATED,
)
from rbac.backend.services.distribution import distribute_workflow

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

_TEST_PASSWORD = "hashed"  # noqa: S105


@pytest.fixture
def rbac_distribution_db_engine():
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
async def rbac_distribution_session(rbac_distribution_db_engine) -> AsyncGenerator[AsyncSession, None]:
    async with rbac_distribution_db_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    async with AsyncSession(rbac_distribution_db_engine, expire_on_commit=False) as session:
        await _seed_roles(session)
        yield session
    async with rbac_distribution_db_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
    await rbac_distribution_db_engine.dispose()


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


async def _create_group(session: AsyncSession, owner: User) -> UserGroup:
    group = UserGroup(name=f"group-{uuid4()}", created_by=owner.id)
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
    session: AsyncSession,
    group: UserGroup,
    user: User,
    role_name: str,
) -> UserGroupMembership:
    role = (await session.exec(select(Role).where(Role.name == role_name))).one()
    membership = UserGroupMembership(group_id=group.id, user_id=user.id, role_id=role.id, added_by=group.created_by)
    session.add(membership)
    await session.commit()
    await session.refresh(membership)
    return membership


async def _create_flow(session: AsyncSession, owner: User, *, name: str = "Shared Flow") -> Flow:
    flow = Flow(
        name=name,
        user_id=owner.id,
        data={"nodes": [{"data": {"api_key": "secret"}}], "edges": []},
        endpoint_name=f"endpoint-{uuid4()}",
        access_type=AccessTypeEnum.PUBLIC,
    )
    session.add(flow)
    await session.commit()
    await session.refresh(flow)
    return flow


async def _assign_flow(session: AsyncSession, group: UserGroup, flow: Flow, actor: User) -> WorkflowGroupAssignment:
    assignment = WorkflowGroupAssignment(flow_id=flow.id, group_id=group.id, assigned_by=actor.id)
    session.add(assignment)
    await session.commit()
    await session.refresh(assignment)
    return assignment


@pytest.mark.asyncio
async def test_user_role_cannot_distribute_own_workflow(
    rbac_distribution_session: AsyncSession,
) -> None:
    owner = await _create_user(rbac_distribution_session, "owner")
    user = await _create_user(rbac_distribution_session, "user")
    recipient = await _create_user(rbac_distribution_session, "recipient")
    group = await _create_group(rbac_distribution_session, owner)
    await _create_membership(rbac_distribution_session, group, user, ROLE_USER)
    await _create_membership(rbac_distribution_session, group, recipient, ROLE_USER)
    source_flow = await _create_flow(rbac_distribution_session, user)
    await _assign_flow(rbac_distribution_session, group, source_flow, owner)

    with pytest.raises(PermissionError, match="not allowed to distribute"):
        await distribute_workflow(
            rbac_distribution_session,
            user,
            group_id=group.id,
            flow_id=source_flow.id,
            target_user_ids=[recipient.id],
        )


@pytest.mark.asyncio
async def test_distribute_workflow_skips_targets_that_are_not_active_group_members(
    rbac_distribution_session: AsyncSession,
) -> None:
    owner = await _create_user(rbac_distribution_session, "owner")
    recipient = await _create_user(rbac_distribution_session, "recipient")
    group = await _create_group(rbac_distribution_session, owner)
    source_flow = await _create_flow(rbac_distribution_session, owner)
    await _assign_flow(rbac_distribution_session, group, source_flow, owner)

    result = await distribute_workflow(
        rbac_distribution_session,
        owner,
        group_id=group.id,
        flow_id=source_flow.id,
        target_user_ids=[recipient.id],
    )
    await rbac_distribution_session.commit()

    assert result.targets[0].target_user_id == recipient.id
    assert result.targets[0].status == DISTRIBUTION_STATUS_SKIPPED
    assert result.targets[0].target_flow_id is None
    assert result.targets[0].error == "Target user is not an active group member."
    copied_flows = (await rbac_distribution_session.exec(select(Flow).where(Flow.user_id == recipient.id))).all()
    assert copied_flows == []


@pytest.mark.asyncio
async def test_distribute_workflow_excludes_self_and_copies_to_target_user(
    rbac_distribution_session: AsyncSession,
) -> None:
    owner = await _create_user(rbac_distribution_session, "owner")
    recipient = await _create_user(rbac_distribution_session, "recipient")
    group = await _create_group(rbac_distribution_session, owner)
    await _create_membership(rbac_distribution_session, group, recipient, ROLE_USER)
    source_flow = await _create_flow(rbac_distribution_session, owner)
    await _assign_flow(rbac_distribution_session, group, source_flow, owner)

    result = await distribute_workflow(
        rbac_distribution_session,
        owner,
        group_id=group.id,
        flow_id=source_flow.id,
        target_user_ids=[owner.id, recipient.id],
    )
    await rbac_distribution_session.commit()

    assert [target.target_user_id for target in result.targets] == [recipient.id]
    assert result.targets[0].status == DISTRIBUTION_STATUS_SUCCESS
    copied_flow = await rbac_distribution_session.get(Flow, result.targets[0].target_flow_id)
    assert copied_flow is not None
    assert copied_flow.user_id == recipient.id
    assert copied_flow.name == source_flow.name
    assert copied_flow.data == {"nodes": [{"data": {"api_key": None}}], "edges": []}


@pytest.mark.asyncio
async def test_distribute_workflow_creates_received_folder_and_private_copy_with_cleared_endpoint(
    rbac_distribution_session: AsyncSession,
) -> None:
    owner = await _create_user(rbac_distribution_session, "owner")
    recipient = await _create_user(rbac_distribution_session, "recipient")
    group = await _create_group(rbac_distribution_session, owner)
    await _create_membership(rbac_distribution_session, group, recipient, ROLE_USER)
    source_flow = await _create_flow(rbac_distribution_session, owner)
    await _assign_flow(rbac_distribution_session, group, source_flow, owner)

    result = await distribute_workflow(
        rbac_distribution_session,
        owner,
        group_id=group.id,
        flow_id=source_flow.id,
        target_user_ids=[recipient.id],
    )
    await rbac_distribution_session.commit()

    folder = (
        await rbac_distribution_session.exec(
            select(Folder).where(Folder.user_id == recipient.id, Folder.name == RECEIVED_WORKFLOWS_FOLDER_NAME)
        )
    ).one()
    copied_flow = await rbac_distribution_session.get(Flow, result.targets[0].target_flow_id)
    assert copied_flow is not None
    assert copied_flow.folder_id == folder.id
    assert copied_flow.endpoint_name is None
    assert copied_flow.access_type == AccessTypeEnum.PRIVATE


@pytest.mark.asyncio
async def test_distribute_workflow_creates_received_marker_and_audit_logs(
    rbac_distribution_session: AsyncSession,
) -> None:
    owner = await _create_user(rbac_distribution_session, "owner")
    recipient = await _create_user(rbac_distribution_session, "recipient")
    group = await _create_group(rbac_distribution_session, owner)
    await _create_membership(rbac_distribution_session, group, recipient, ROLE_USER)
    source_flow = await _create_flow(rbac_distribution_session, owner)
    await _assign_flow(rbac_distribution_session, group, source_flow, owner)

    result = await distribute_workflow(
        rbac_distribution_session,
        owner,
        group_id=group.id,
        flow_id=source_flow.id,
        target_user_ids=[recipient.id],
    )
    await rbac_distribution_session.commit()

    marker = (await rbac_distribution_session.exec(select(FlowDistributionTarget))).one()
    assert marker.distribution_id == result.distribution.id
    assert marker.target_user_id == recipient.id
    assert marker.target_flow_id == result.targets[0].target_flow_id
    assert marker.status == DISTRIBUTION_STATUS_SUCCESS
    audit_actions = (await rbac_distribution_session.exec(select(RbacAuditLog.action))).all()
    assert audit_actions == [WORKFLOW_DISTRIBUTED, WORKFLOW_DISTRIBUTION_TARGET_CREATED]


@pytest.mark.asyncio
async def test_auto_assign_source_audits_created_assignment_only_when_created(
    rbac_distribution_session: AsyncSession,
) -> None:
    owner = await _create_user(rbac_distribution_session, "auto-created-owner")
    recipient = await _create_user(rbac_distribution_session, "auto-created-recipient")
    group = await _create_group(rbac_distribution_session, owner)
    await _create_membership(rbac_distribution_session, group, recipient, ROLE_USER)
    source_flow = await _create_flow(rbac_distribution_session, owner)

    result = await distribute_workflow(
        rbac_distribution_session,
        owner,
        group_id=group.id,
        flow_id=source_flow.id,
        target_user_ids=[recipient.id],
        auto_assign_source_to_group=True,
    )
    await rbac_distribution_session.commit()

    assert result.assignment is not None
    audit_log = (
        await rbac_distribution_session.exec(
            select(RbacAuditLog).where(
                RbacAuditLog.action == WORKFLOW_ASSIGNED_TO_GROUP,
                RbacAuditLog.object_id == result.assignment.id,
            )
        )
    ).one()
    assert audit_log.object_type == "workflow_group_assignment"
    assert audit_log.group_id == group.id
    assert audit_log.metadata_ == {
        "flow_id": str(source_flow.id),
        "assignment_id": str(result.assignment.id),
        "source": "distribution_auto_assign",
    }


@pytest.mark.asyncio
async def test_auto_assign_source_audits_reactivated_assignment_only_when_reactivated(
    rbac_distribution_session: AsyncSession,
) -> None:
    owner = await _create_user(rbac_distribution_session, "auto-reactivated-owner")
    recipient = await _create_user(rbac_distribution_session, "auto-reactivated-recipient")
    group = await _create_group(rbac_distribution_session, owner)
    await _create_membership(rbac_distribution_session, group, recipient, ROLE_USER)
    source_flow = await _create_flow(rbac_distribution_session, owner)
    assignment = await _assign_flow(rbac_distribution_session, group, source_flow, owner)
    assignment.is_active = False
    rbac_distribution_session.add(assignment)
    await rbac_distribution_session.commit()

    result = await distribute_workflow(
        rbac_distribution_session,
        owner,
        group_id=group.id,
        flow_id=source_flow.id,
        target_user_ids=[recipient.id],
        auto_assign_source_to_group=True,
    )
    await rbac_distribution_session.commit()

    assert result.assignment is not None
    assert result.assignment.id == assignment.id
    audit_log = (
        await rbac_distribution_session.exec(
            select(RbacAuditLog).where(
                RbacAuditLog.action == WORKFLOW_ASSIGNED_TO_GROUP,
                RbacAuditLog.object_id == assignment.id,
            )
        )
    ).one()
    assert audit_log.metadata_["source"] == "distribution_auto_assign"


@pytest.mark.asyncio
async def test_auto_assign_source_does_not_duplicate_assignment_audit_for_existing_active_assignment(
    rbac_distribution_session: AsyncSession,
) -> None:
    owner = await _create_user(rbac_distribution_session, "auto-existing-owner")
    recipient = await _create_user(rbac_distribution_session, "auto-existing-recipient")
    group = await _create_group(rbac_distribution_session, owner)
    await _create_membership(rbac_distribution_session, group, recipient, ROLE_USER)
    source_flow = await _create_flow(rbac_distribution_session, owner)
    assignment = await _assign_flow(rbac_distribution_session, group, source_flow, owner)

    result = await distribute_workflow(
        rbac_distribution_session,
        owner,
        group_id=group.id,
        flow_id=source_flow.id,
        target_user_ids=[recipient.id],
        auto_assign_source_to_group=True,
    )
    await rbac_distribution_session.commit()

    assert result.assignment == assignment
    audit_logs = (
        await rbac_distribution_session.exec(
            select(RbacAuditLog).where(
                RbacAuditLog.action == WORKFLOW_ASSIGNED_TO_GROUP,
                RbacAuditLog.object_id == assignment.id,
            )
        )
    ).all()
    assert audit_logs == []


@pytest.mark.asyncio
async def test_distribute_workflow_records_partial_failure_status(
    rbac_distribution_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await _create_user(rbac_distribution_session, "owner")
    first_recipient = await _create_user(rbac_distribution_session, "first-recipient")
    failing_recipient = await _create_user(rbac_distribution_session, "failing-recipient")
    group = await _create_group(rbac_distribution_session, owner)
    await _create_membership(rbac_distribution_session, group, first_recipient, ROLE_USER)
    await _create_membership(rbac_distribution_session, group, failing_recipient, ROLE_USER)
    source_flow = await _create_flow(rbac_distribution_session, owner)
    await _assign_flow(rbac_distribution_session, group, source_flow, owner)

    import rbac.backend.services.distribution as distribution_service

    original_copy = distribution_service._copy_flow_for_target

    async def copy_or_fail(*args, **kwargs):
        if kwargs["target_user_id"] == failing_recipient.id:
            msg = "copy failed"
            raise RuntimeError(msg)
        return await original_copy(*args, **kwargs)

    monkeypatch.setattr(distribution_service, "_copy_flow_for_target", copy_or_fail)

    result = await distribute_workflow(
        rbac_distribution_session,
        owner,
        group_id=group.id,
        flow_id=source_flow.id,
        target_user_ids=[first_recipient.id, failing_recipient.id],
    )
    await rbac_distribution_session.commit()

    statuses = {target.target_user_id: target.status for target in result.targets}
    assert statuses == {
        first_recipient.id: DISTRIBUTION_STATUS_SUCCESS,
        failing_recipient.id: DISTRIBUTION_STATUS_FAILED,
    }
    failed_target = next(target for target in result.targets if target.target_user_id == failing_recipient.id)
    assert failed_target.target_flow_id is None
    assert failed_target.error == "copy failed"
    successful_copy = await rbac_distribution_session.get(
        Flow,
        next(target.target_flow_id for target in result.targets if target.target_user_id == first_recipient.id),
    )
    assert successful_copy is not None
    assert successful_copy.user_id == first_recipient.id
