"""Group and membership service tests for RBAC V1."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from langflow.services.database.models.user.model import User
from sqlalchemy import event
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

from rbac.backend.constants import DEFAULT_PERMISSION_TEMPLATE, ROLE_ADMIN, ROLE_OWNER, ROLE_USER
from rbac.backend.models import RbacAuditLog, Role, UserGroupMembership, UserGroupPermission
from rbac.backend.services.audit import GROUP_CREATED, GROUP_DISABLED, GROUP_UPDATED
from rbac.backend.services.groups import create_group, disable_group, update_group
from rbac.backend.services.memberships import add_member, change_member_role, remove_member

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

_TEST_PASSWORD = "hashed"  # noqa: S105


@pytest.fixture
def rbac_services_db_engine():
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
async def rbac_services_session(rbac_services_db_engine) -> AsyncGenerator[AsyncSession, None]:
    async with rbac_services_db_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    async with AsyncSession(rbac_services_db_engine, expire_on_commit=False) as session:
        await _seed_roles(session)
        yield session
    async with rbac_services_db_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
    await rbac_services_db_engine.dispose()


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


async def _role_name(session: AsyncSession, membership: UserGroupMembership) -> str:
    role = await session.get(Role, membership.role_id)
    assert role is not None
    return role.name


@pytest.mark.asyncio
async def test_group_create_update_disable_are_superuser_only(rbac_services_session: AsyncSession) -> None:
    superuser = await _create_user(rbac_services_session, "super", superuser=True)
    owner = await _create_user(rbac_services_session, "owner")
    regular = await _create_user(rbac_services_session, "regular")

    with pytest.raises(PermissionError):
        await create_group(rbac_services_session, regular, name="regular-group", owner_user_ids=[owner.id])

    detail = await create_group(rbac_services_session, superuser, name="super-group", owner_user_ids=[owner.id])

    with pytest.raises(PermissionError):
        await update_group(rbac_services_session, owner, detail.group.id, description="blocked")
    with pytest.raises(PermissionError):
        await disable_group(rbac_services_session, owner, detail.group.id)

    updated_group = await update_group(rbac_services_session, superuser, detail.group.id, description="updated")
    disabled_group = await disable_group(rbac_services_session, superuser, detail.group.id)
    await rbac_services_session.commit()

    assert updated_group.description == "updated"
    assert not disabled_group.is_enabled
    audit_actions = (await rbac_services_session.exec(select(RbacAuditLog.action))).all()
    assert set(audit_actions) == {GROUP_CREATED, GROUP_UPDATED, GROUP_DISABLED}


@pytest.mark.asyncio
async def test_create_group_requires_unique_name_existing_owner_and_writes_permission_template(
    rbac_services_session: AsyncSession,
) -> None:
    superuser = await _create_user(rbac_services_session, "super", superuser=True)
    owner = await _create_user(rbac_services_session, "owner")

    with pytest.raises(ValueError, match="At least one"):
        await create_group(rbac_services_session, superuser, name="empty-owner", owner_user_ids=[])
    with pytest.raises(LookupError, match="User not found"):
        await create_group(rbac_services_session, superuser, name="missing-owner", owner_user_ids=[uuid4()])

    default_detail = await create_group(
        rbac_services_session, superuser, name="default-template", owner_user_ids=[owner.id]
    )
    custom_detail = await create_group(
        rbac_services_session,
        superuser,
        name="custom-template",
        owner_user_ids=[owner.id],
        permission_template=["Workflow:Read", "Group:Read"],
    )
    with pytest.raises(ValueError, match="already exists"):
        await create_group(rbac_services_session, superuser, name="default-template", owner_user_ids=[owner.id])
    await rbac_services_session.commit()

    default_permissions = {
        f"{permission.object_type}:{permission.action}"
        for permission in (
            await rbac_services_session.exec(
                select(UserGroupPermission).where(UserGroupPermission.group_id == default_detail.group.id)
            )
        ).all()
    }
    custom_permissions = {
        f"{permission.object_type}:{permission.action}"
        for permission in (
            await rbac_services_session.exec(
                select(UserGroupPermission).where(UserGroupPermission.group_id == custom_detail.group.id)
            )
        ).all()
    }
    assert default_permissions == set(DEFAULT_PERMISSION_TEMPLATE)
    assert custom_permissions == {"Workflow:Read", "Group:Read"}
    assert await _role_name(rbac_services_session, default_detail.memberships[0]) == ROLE_OWNER


@pytest.mark.asyncio
async def test_owner_and_admin_member_management_rules(rbac_services_session: AsyncSession) -> None:
    superuser = await _create_user(rbac_services_session, "super", superuser=True)
    owner = await _create_user(rbac_services_session, "owner")
    admin = await _create_user(rbac_services_session, "admin")
    user = await _create_user(rbac_services_session, "user")
    resurrected = await _create_user(rbac_services_session, "resurrected")
    group = (await create_group(rbac_services_session, superuser, name="member-rules", owner_user_ids=[owner.id])).group

    admin_membership = await add_member(rbac_services_session, owner, group.id, user_id=admin.id, role=ROLE_USER)
    admin_membership = await change_member_role(
        rbac_services_session, owner, group.id, user_id=admin.id, role=ROLE_ADMIN
    )
    user_membership = await add_member(rbac_services_session, admin, group.id, user_id=user.id, role=ROLE_USER)
    removed_membership = await remove_member(rbac_services_session, admin, group.id, user_id=user.id)
    first_resurrected = await add_member(rbac_services_session, owner, group.id, user_id=resurrected.id, role=ROLE_USER)
    await remove_member(rbac_services_session, owner, group.id, user_id=resurrected.id)
    second_resurrected = await add_member(
        rbac_services_session, owner, group.id, user_id=resurrected.id, role=ROLE_USER
    )
    await rbac_services_session.commit()

    assert await _role_name(rbac_services_session, admin_membership) == ROLE_ADMIN
    assert not removed_membership.is_active
    assert second_resurrected.id == first_resurrected.id
    assert second_resurrected.is_active
    assert user_membership.id == removed_membership.id


@pytest.mark.asyncio
async def test_admin_cannot_manage_owner_or_admin(rbac_services_session: AsyncSession) -> None:
    superuser = await _create_user(rbac_services_session, "super", superuser=True)
    owner = await _create_user(rbac_services_session, "owner")
    admin = await _create_user(rbac_services_session, "admin")
    another_admin = await _create_user(rbac_services_session, "another-admin")
    group = (
        await create_group(rbac_services_session, superuser, name="admin-blocked", owner_user_ids=[owner.id])
    ).group
    await add_member(rbac_services_session, owner, group.id, user_id=admin.id, role=ROLE_USER)
    await change_member_role(rbac_services_session, owner, group.id, user_id=admin.id, role=ROLE_ADMIN)
    await add_member(rbac_services_session, owner, group.id, user_id=another_admin.id, role=ROLE_USER)
    await change_member_role(rbac_services_session, owner, group.id, user_id=another_admin.id, role=ROLE_ADMIN)

    with pytest.raises(PermissionError):
        await remove_member(rbac_services_session, admin, group.id, user_id=owner.id)
    with pytest.raises(PermissionError):
        await remove_member(rbac_services_session, admin, group.id, user_id=another_admin.id)
    with pytest.raises(PermissionError):
        await add_member(
            rbac_services_session,
            admin,
            group.id,
            user_id=await _new_user_id(rbac_services_session),
            role=ROLE_ADMIN,
        )


@pytest.mark.asyncio
async def test_owner_cannot_remove_or_downgrade_owner_and_last_owner_is_protected(
    rbac_services_session: AsyncSession,
) -> None:
    superuser = await _create_user(rbac_services_session, "super", superuser=True)
    owner = await _create_user(rbac_services_session, "owner")
    second_owner = await _create_user(rbac_services_session, "second-owner")
    group = (
        await create_group(rbac_services_session, superuser, name="owner-protection", owner_user_ids=[owner.id])
    ).group
    await add_member(rbac_services_session, superuser, group.id, user_id=second_owner.id, role=ROLE_OWNER)

    with pytest.raises(PermissionError):
        await remove_member(rbac_services_session, owner, group.id, user_id=second_owner.id)
    with pytest.raises(PermissionError):
        await change_member_role(rbac_services_session, owner, group.id, user_id=second_owner.id, role=ROLE_USER)

    await remove_member(rbac_services_session, superuser, group.id, user_id=second_owner.id)
    with pytest.raises(PermissionError):
        await remove_member(rbac_services_session, superuser, group.id, user_id=owner.id)
    with pytest.raises(PermissionError):
        await change_member_role(rbac_services_session, superuser, group.id, user_id=owner.id, role=ROLE_USER)


async def _new_user_id(session: AsyncSession):
    user = await _create_user(session, "new-user")
    return user.id
