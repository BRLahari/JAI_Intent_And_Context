"""Authorization rule tests for RBAC V1."""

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
from rbac.backend.models import Role, UserGroup, UserGroupMembership, WorkflowGroupAssignment
from rbac.backend.services.authorization import (
    can_assign_workflow,
    can_create_group,
    can_disable_group,
    can_distribute_workflow,
    can_manage_member,
    can_read_group_workflow,
    can_update_group,
    can_update_permissions,
    can_view_group_page,
    get_active_membership,
    has_group_role,
    is_superuser,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

_TEST_PASSWORD = "hashed"  # noqa: S105


@pytest.fixture
def rbac_authz_db_engine():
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
async def rbac_authz_session(rbac_authz_db_engine) -> AsyncGenerator[AsyncSession, None]:
    async with rbac_authz_db_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    async with AsyncSession(rbac_authz_db_engine, expire_on_commit=False) as session:
        await _seed_roles(session)
        yield session
    async with rbac_authz_db_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
    await rbac_authz_db_engine.dispose()


async def _seed_roles(session: AsyncSession) -> None:
    for role_name in (ROLE_OWNER, ROLE_ADMIN, ROLE_USER):
        session.add(Role(name=role_name))
    await session.commit()


async def _role(session: AsyncSession, role_name: str) -> Role:
    return (await session.exec(select(Role).where(Role.name == role_name))).one()


async def _create_user(session: AsyncSession, username: str, *, superuser: bool = False) -> User:
    user = User(username=f"{username}-{uuid4()}", password=_TEST_PASSWORD, is_active=True, is_superuser=superuser)
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def _create_group(session: AsyncSession, creator: User, *, enabled: bool = True) -> UserGroup:
    group = UserGroup(name=f"group-{uuid4()}", created_by=creator.id, is_enabled=enabled)
    session.add(group)
    await session.commit()
    await session.refresh(group)
    await set_permission_template(
        session,
        group_id=group.id,
        template=DEFAULT_PERMISSION_TEMPLATE,
        actor_user_id=creator.id,
    )
    await session.commit()
    await session.refresh(group)
    return group


async def _create_flow(session: AsyncSession, owner: User) -> Flow:
    flow = Flow(name=f"flow-{uuid4()}", user_id=owner.id, data={"nodes": [], "edges": []})
    session.add(flow)
    await session.commit()
    await session.refresh(flow)
    return flow


async def _add_membership(
    session: AsyncSession,
    group: UserGroup,
    user: User,
    role_name: str,
    *,
    active: bool = True,
) -> UserGroupMembership:
    role = await _role(session, role_name)
    membership = UserGroupMembership(
        group_id=group.id,
        user_id=user.id,
        role_id=role.id,
        added_by=group.created_by,
        is_active=active,
    )
    session.add(membership)
    await session.commit()
    await session.refresh(membership)
    return membership


@pytest.mark.asyncio
async def test_superuser_detection_and_group_creation(rbac_authz_session: AsyncSession) -> None:
    regular_user = await _create_user(rbac_authz_session, "regular")
    superuser = await _create_user(rbac_authz_session, "super", superuser=True)
    inactive_user = User(username="inactive", password=_TEST_PASSWORD, is_active=False)

    assert not is_superuser(regular_user)
    assert is_superuser(superuser)
    assert not can_create_group(regular_user)
    assert can_create_group(superuser)
    assert not can_create_group(inactive_user)


@pytest.mark.asyncio
async def test_active_membership_and_role_lookup_require_active_membership_and_role(
    rbac_authz_session: AsyncSession,
) -> None:
    owner = await _create_user(rbac_authz_session, "owner")
    inactive_member = await _create_user(rbac_authz_session, "inactive-member")
    group = await _create_group(rbac_authz_session, owner)

    owner_membership = await _add_membership(rbac_authz_session, group, owner, ROLE_OWNER)
    await _add_membership(rbac_authz_session, group, inactive_member, ROLE_USER, active=False)

    assert await get_active_membership(rbac_authz_session, owner.id, group.id) == owner_membership
    assert await has_group_role(rbac_authz_session, owner.id, group.id, {ROLE_OWNER})
    assert not await get_active_membership(rbac_authz_session, inactive_member.id, group.id)
    assert not await has_group_role(rbac_authz_session, inactive_member.id, group.id, {ROLE_USER})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("role_name", "can_update", "can_disable", "can_permissions", "can_view"),
    [
        (ROLE_OWNER, False, False, True, True),
        (ROLE_ADMIN, False, False, False, True),
        (ROLE_USER, False, False, False, True),
    ],
)
async def test_group_page_and_group_management_role_matrix(
    rbac_authz_session: AsyncSession,
    role_name: str,
    can_update,
    can_disable,
    can_permissions,
    can_view,
) -> None:
    creator = await _create_user(rbac_authz_session, "creator")
    actor = await _create_user(rbac_authz_session, f"actor-{role_name}")
    group = await _create_group(rbac_authz_session, creator)
    await _add_membership(rbac_authz_session, group, actor, role_name)

    assert await can_view_group_page(rbac_authz_session, actor, group.id) is can_view
    assert await can_update_group(rbac_authz_session, actor, group.id) is can_update
    assert await can_disable_group(rbac_authz_session, actor, group.id) is can_disable
    assert await can_update_permissions(rbac_authz_session, actor, group.id) is can_permissions


@pytest.mark.asyncio
async def test_superuser_can_manage_group_objects_without_membership(rbac_authz_session: AsyncSession) -> None:
    creator = await _create_user(rbac_authz_session, "creator")
    superuser = await _create_user(rbac_authz_session, "super", superuser=True)
    group = await _create_group(rbac_authz_session, creator)

    assert await can_view_group_page(rbac_authz_session, superuser, group.id)
    assert await can_update_group(rbac_authz_session, superuser, group.id)
    assert await can_disable_group(rbac_authz_session, superuser, group.id)
    assert await can_update_permissions(rbac_authz_session, superuser, group.id)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("actor_role", "action", "existing_role", "target_role", "new_role", "expected"),
    [
        (ROLE_OWNER, "add", None, ROLE_USER, None, True),
        (ROLE_OWNER, "add", None, ROLE_ADMIN, None, False),
        (ROLE_OWNER, "add", None, ROLE_OWNER, None, False),
        (ROLE_OWNER, "remove", ROLE_USER, None, None, True),
        (ROLE_OWNER, "remove", ROLE_ADMIN, None, None, True),
        (ROLE_OWNER, "remove", ROLE_OWNER, None, None, False),
        (ROLE_OWNER, "update", ROLE_ADMIN, None, ROLE_USER, True),
        (ROLE_OWNER, "update", ROLE_USER, None, ROLE_ADMIN, True),
        (ROLE_OWNER, "update", ROLE_OWNER, None, ROLE_ADMIN, False),
        (ROLE_ADMIN, "add", None, ROLE_USER, None, True),
        (ROLE_ADMIN, "add", None, ROLE_ADMIN, None, False),
        (ROLE_ADMIN, "remove", ROLE_USER, None, None, True),
        (ROLE_ADMIN, "remove", ROLE_ADMIN, None, None, False),
        (ROLE_ADMIN, "remove", ROLE_OWNER, None, None, False),
        (ROLE_ADMIN, "update", ROLE_USER, None, ROLE_ADMIN, False),
        (ROLE_ADMIN, "update", ROLE_USER, None, ROLE_USER, False),
        (ROLE_USER, "add", None, ROLE_USER, None, False),
        (ROLE_USER, "remove", ROLE_USER, None, None, False),
    ],
)
async def test_member_management_role_matrix(
    rbac_authz_session: AsyncSession,
    actor_role: str,
    action: str,
    existing_role: str | None,
    target_role: str | None,
    new_role: str | None,
    expected,
) -> None:
    creator = await _create_user(rbac_authz_session, "creator")
    actor = await _create_user(rbac_authz_session, f"actor-{actor_role}")
    group = await _create_group(rbac_authz_session, creator)
    await _add_membership(rbac_authz_session, group, actor, actor_role)

    target_user_id = None
    if existing_role is not None:
        target = await _create_user(rbac_authz_session, f"target-{existing_role}")
        target_user_id = target.id
        await _add_membership(rbac_authz_session, group, target, existing_role)

    assert (
        await can_manage_member(
            rbac_authz_session,
            actor,
            group.id,
            target_user_id=target_user_id,
            target_role=target_role,
            new_role=new_role,
            action=action,
        )
        is expected
    )


@pytest.mark.asyncio
async def test_last_active_owner_cannot_be_removed_or_downgraded_even_by_superuser(
    rbac_authz_session: AsyncSession,
) -> None:
    owner = await _create_user(rbac_authz_session, "owner")
    superuser = await _create_user(rbac_authz_session, "super", superuser=True)
    group = await _create_group(rbac_authz_session, owner)
    await _add_membership(rbac_authz_session, group, owner, ROLE_OWNER)

    assert not await can_manage_member(
        rbac_authz_session,
        superuser,
        group.id,
        target_user_id=owner.id,
        action="remove",
    )
    assert not await can_manage_member(
        rbac_authz_session,
        superuser,
        group.id,
        target_user_id=owner.id,
        new_role=ROLE_ADMIN,
        action="update",
    )

    second_owner = await _create_user(rbac_authz_session, "second-owner")
    await _add_membership(rbac_authz_session, group, second_owner, ROLE_OWNER)

    assert await can_manage_member(
        rbac_authz_session,
        superuser,
        group.id,
        target_user_id=owner.id,
        action="remove",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("role_name", "owns_flow", "group_enabled", "can_share"),
    [
        (ROLE_OWNER, True, True, True),
        (ROLE_ADMIN, True, True, True),
        (ROLE_USER, True, True, False),
        (ROLE_OWNER, False, True, False),
        (ROLE_ADMIN, True, False, False),
    ],
)
async def test_assign_and_distribute_require_owner_or_admin_own_flow_and_enabled_group(
    rbac_authz_session: AsyncSession,
    role_name: str,
    owns_flow,
    group_enabled,
    can_share,
) -> None:
    creator = await _create_user(rbac_authz_session, "creator")
    actor = await _create_user(rbac_authz_session, f"actor-{role_name}")
    other_owner = await _create_user(rbac_authz_session, "other-owner")
    group = await _create_group(rbac_authz_session, creator, enabled=group_enabled)
    await _add_membership(rbac_authz_session, group, actor, role_name)
    flow = await _create_flow(rbac_authz_session, actor if owns_flow else other_owner)

    assert await can_assign_workflow(rbac_authz_session, actor, group.id, flow.id) is can_share
    assert await can_distribute_workflow(rbac_authz_session, actor, group.id, flow.id) is can_share


@pytest.mark.asyncio
async def test_superuser_can_assign_and_distribute_without_membership_or_ownership(
    rbac_authz_session: AsyncSession,
) -> None:
    creator = await _create_user(rbac_authz_session, "creator")
    flow_owner = await _create_user(rbac_authz_session, "flow-owner")
    superuser = await _create_user(rbac_authz_session, "super", superuser=True)
    group = await _create_group(rbac_authz_session, creator, enabled=False)
    flow = await _create_flow(rbac_authz_session, flow_owner)

    assert await can_assign_workflow(rbac_authz_session, superuser, group.id, flow.id)
    assert await can_distribute_workflow(rbac_authz_session, superuser, group.id, flow.id)


@pytest.mark.asyncio
async def test_group_workflow_read_rules_prevent_user_cross_user_reads(rbac_authz_session: AsyncSession) -> None:
    creator = await _create_user(rbac_authz_session, "creator")
    owner = await _create_user(rbac_authz_session, "owner")
    admin = await _create_user(rbac_authz_session, "admin")
    user = await _create_user(rbac_authz_session, "user")
    group = await _create_group(rbac_authz_session, creator)
    await _add_membership(rbac_authz_session, group, owner, ROLE_OWNER)
    await _add_membership(rbac_authz_session, group, admin, ROLE_ADMIN)
    await _add_membership(rbac_authz_session, group, user, ROLE_USER)
    owner_flow = await _create_flow(rbac_authz_session, owner)
    user_flow = await _create_flow(rbac_authz_session, user)
    rbac_authz_session.add(WorkflowGroupAssignment(flow_id=owner_flow.id, group_id=group.id, assigned_by=owner.id))
    rbac_authz_session.add(WorkflowGroupAssignment(flow_id=user_flow.id, group_id=group.id, assigned_by=user.id))
    await rbac_authz_session.commit()

    assert await can_read_group_workflow(rbac_authz_session, owner, group.id, owner_flow.id)
    assert await can_read_group_workflow(rbac_authz_session, admin, group.id, owner_flow.id)
    assert await can_read_group_workflow(rbac_authz_session, user, group.id, user_flow.id)
    assert not await can_read_group_workflow(rbac_authz_session, user, group.id, owner_flow.id)
