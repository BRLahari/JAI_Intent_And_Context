"""Shared test helpers for RBAC Step 2 unit coverage."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from langflow.services.database.models.flow.model import Flow
from langflow.services.database.models.folder.model import Folder  # noqa: F401 - ensure table metadata is registered
from langflow.services.database.models.user.model import User
from sqlalchemy import event
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

from rbac.backend.constants import DEFAULT_PERMISSION_TEMPLATE
from rbac.backend.crud.permissions import set_permission_template
from rbac.backend.models import Role, UserGroup, UserGroupMembership, WorkflowGroupAssignment
from rbac.backend.services.roles import ensure_system_roles

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

TEST_PASSWORD = "hashed"  # noqa: S105


@pytest.fixture
async def rbac_session() -> AsyncGenerator[AsyncSession, None]:
    """Create an isolated async SQLModel session with Langflow/RBAC tables."""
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

    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        await seed_roles(session)
        yield session
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
    await engine.dispose()


async def seed_roles(session: AsyncSession) -> None:
    await ensure_system_roles(session)
    await session.commit()


async def role(session: AsyncSession, role_name: str) -> Role:
    return (await session.exec(select(Role).where(Role.name == role_name))).one()


async def create_user(session: AsyncSession, username: str, *, superuser: bool = False, active: bool = True) -> User:
    user = User(
        username=f"{username}-{uuid4()}",
        password=TEST_PASSWORD,
        is_active=active,
        is_superuser=superuser,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def create_group(
    session: AsyncSession, creator: User, *, enabled: bool = True, name: str | None = None
) -> UserGroup:
    group = UserGroup(name=name or f"group-{uuid4()}", created_by=creator.id, is_enabled=enabled)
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


async def add_membership(
    session: AsyncSession,
    group: UserGroup,
    user: User,
    role_name: str,
    *,
    active: bool = True,
) -> UserGroupMembership:
    role_row = await role(session, role_name)
    membership = UserGroupMembership(
        group_id=group.id,
        user_id=user.id,
        role_id=role_row.id,
        added_by=group.created_by,
        is_active=active,
    )
    session.add(membership)
    await session.commit()
    await session.refresh(membership)
    return membership


async def create_flow(
    session: AsyncSession,
    owner: User,
    *,
    name: str | None = None,
    data: dict | None = None,
) -> Flow:
    flow = Flow(name=name or f"flow-{uuid4()}", user_id=owner.id, data=data or {"nodes": [], "edges": []})
    session.add(flow)
    await session.commit()
    await session.refresh(flow)
    return flow


async def assign_flow(session: AsyncSession, group: UserGroup, flow: Flow, actor: User) -> WorkflowGroupAssignment:
    assignment = WorkflowGroupAssignment(group_id=group.id, flow_id=flow.id, assigned_by=actor.id)
    session.add(assignment)
    await session.commit()
    await session.refresh(assignment)
    return assignment
