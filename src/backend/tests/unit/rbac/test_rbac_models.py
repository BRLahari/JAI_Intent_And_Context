"""Database-level tests for RBAC V1 models and migration seed data."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from langflow.services.database.models.flow.model import Flow
from langflow.services.database.models.user.model import User
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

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
    UserGroup,
    UserGroupMembership,
    UserGroupPermission,
    WorkflowGroupAssignment,
)

if TYPE_CHECKING:
    from types import ModuleType

_MIGRATION_PATH = (
    Path(__file__).resolve().parents[3] / "base/langflow/alembic/versions/b8c7d6e5f4a3_add_rbac_v1_tables.py"
)
_EXPECTED_TABLES = {
    "role",
    "user_group",
    "user_group_membership",
    "user_group_permission",
    "workflow_group_assignment",
    "flow_distribution",
    "flow_distribution_target",
    "rbac_audit_log",
}
_TEST_PASSWORD = "hashed"  # noqa: S105


@pytest.fixture
def migration_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("rbac_v1_migration", _MIGRATION_PATH)
    if spec is None or spec.loader is None:
        pytest.fail(f"Could not load migration module from {_MIGRATION_PATH}")

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def rbac_db_engine():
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
async def rbac_session(rbac_db_engine):
    async with rbac_db_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    async with AsyncSession(rbac_db_engine, expire_on_commit=False) as session:
        yield session
    async with rbac_db_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
    await rbac_db_engine.dispose()


def _run_with_alembic_operations(connection: sa.Connection, migration_module: ModuleType, operation: str) -> None:
    operations = Operations(MigrationContext.configure(connection))
    migration_module.op = operations
    getattr(migration_module, operation)()


async def _create_user(session: AsyncSession, username: str) -> User:
    user = User(username=username, password=_TEST_PASSWORD, is_active=True)
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def _create_role(session: AsyncSession, name: str = ROLE_OWNER) -> Role:
    role = Role(name=f"{name}-{uuid4()}")
    session.add(role)
    await session.commit()
    await session.refresh(role)
    return role


async def _create_group(session: AsyncSession, user_id, name: str | None = None) -> UserGroup:
    group = UserGroup(name=name or f"group-{uuid4()}", created_by=user_id)
    session.add(group)
    await session.commit()
    await session.refresh(group)
    return group


async def _create_flow(session: AsyncSession, user_id) -> Flow:
    flow = Flow(name=f"flow-{uuid4()}", user_id=user_id, data={"nodes": [], "edges": []})
    session.add(flow)
    await session.commit()
    await session.refresh(flow)
    return flow


@pytest.mark.asyncio
async def test_rbac_models_are_registered_in_sqlmodel_metadata_and_create_all(rbac_session: AsyncSession) -> None:
    assert _EXPECTED_TABLES.issubset(SQLModel.metadata.tables)

    bind = await rbac_session.connection()
    table_names = await bind.run_sync(lambda sync_connection: set(sa.inspect(sync_connection).get_table_names()))
    assert _EXPECTED_TABLES.issubset(table_names)


@pytest.mark.asyncio
async def test_new_model_imports_do_not_break_existing_database_initialization(rbac_db_engine) -> None:
    async with rbac_db_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
        table_names = await conn.run_sync(lambda sync_connection: set(sa.inspect(sync_connection).get_table_names()))

    assert {"user", "flow", "folder"}.issubset(table_names)
    assert _EXPECTED_TABLES.issubset(table_names)
    await rbac_db_engine.dispose()


def test_rbac_migration_creates_tables_and_seeds_roles_idempotently(migration_module: ModuleType) -> None:
    engine = sa.create_engine("sqlite:///:memory:")

    with engine.begin() as connection:
        _run_with_alembic_operations(connection, migration_module, "upgrade")
        _run_with_alembic_operations(connection, migration_module, "upgrade")

        inspector = sa.inspect(connection)
        assert _EXPECTED_TABLES.issubset(set(inspector.get_table_names()))

        role_names = connection.execute(sa.text("SELECT name FROM role ORDER BY name")).scalars().all()
        assert role_names == [ROLE_ADMIN, ROLE_OWNER, ROLE_USER]


@pytest.mark.asyncio
async def test_group_name_is_unique(rbac_session: AsyncSession) -> None:
    user = await _create_user(rbac_session, "group-owner")
    rbac_session.add(UserGroup(name="unique-group", created_by=user.id))
    await rbac_session.commit()

    rbac_session.add(UserGroup(name="unique-group", created_by=user.id))
    with pytest.raises(IntegrityError, match=r"UNIQUE constraint failed|unique constraint"):
        await rbac_session.commit()


@pytest.mark.asyncio
async def test_membership_is_unique_per_group_and_user(rbac_session: AsyncSession) -> None:
    user = await _create_user(rbac_session, "member")
    role = await _create_role(rbac_session)
    group = await _create_group(rbac_session, user.id)

    rbac_session.add(UserGroupMembership(group_id=group.id, user_id=user.id, role_id=role.id, added_by=user.id))
    await rbac_session.commit()

    rbac_session.add(UserGroupMembership(group_id=group.id, user_id=user.id, role_id=role.id, added_by=user.id))
    with pytest.raises(IntegrityError, match=r"UNIQUE constraint failed|unique constraint"):
        await rbac_session.commit()


@pytest.mark.asyncio
async def test_permission_is_unique_per_group_object_and_action(rbac_session: AsyncSession) -> None:
    user = await _create_user(rbac_session, "permission-owner")
    group = await _create_group(rbac_session, user.id)

    rbac_session.add(UserGroupPermission(group_id=group.id, object_type="Workflow", action="Read", created_by=user.id))
    await rbac_session.commit()

    rbac_session.add(UserGroupPermission(group_id=group.id, object_type="Workflow", action="Read", created_by=user.id))
    with pytest.raises(IntegrityError, match=r"UNIQUE constraint failed|unique constraint"):
        await rbac_session.commit()


@pytest.mark.asyncio
async def test_workflow_assignment_is_unique_per_flow_and_group(rbac_session: AsyncSession) -> None:
    user = await _create_user(rbac_session, "workflow-owner")
    group = await _create_group(rbac_session, user.id)
    flow = await _create_flow(rbac_session, user.id)

    rbac_session.add(WorkflowGroupAssignment(flow_id=flow.id, group_id=group.id, assigned_by=user.id))
    await rbac_session.commit()

    rbac_session.add(WorkflowGroupAssignment(flow_id=flow.id, group_id=group.id, assigned_by=user.id))
    with pytest.raises(IntegrityError, match=r"UNIQUE constraint failed|unique constraint"):
        await rbac_session.commit()


@pytest.mark.asyncio
async def test_distribution_target_is_unique_per_distribution_and_target_user(rbac_session: AsyncSession) -> None:
    owner = await _create_user(rbac_session, "distribution-owner")
    recipient = await _create_user(rbac_session, "distribution-recipient")
    group = await _create_group(rbac_session, owner.id)
    flow = await _create_flow(rbac_session, owner.id)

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
            target_flow_id=None,
            status=DISTRIBUTION_STATUS_SUCCESS,
        )
    )
    await rbac_session.commit()

    rbac_session.add(
        FlowDistributionTarget(
            distribution_id=distribution.id,
            target_user_id=recipient.id,
            target_flow_id=None,
            status=DISTRIBUTION_STATUS_SUCCESS,
        )
    )
    with pytest.raises(IntegrityError, match=r"UNIQUE constraint failed|unique constraint"):
        await rbac_session.commit()


@pytest.mark.asyncio
async def test_audit_log_can_store_optional_metadata(rbac_session: AsyncSession) -> None:
    actor = await _create_user(rbac_session, "audit-actor")
    audit_log = RbacAuditLog(
        actor_user_id=actor.id,
        action="Group:Create",
        object_type="Group",
        object_id=None,
        metadata={"reason": "model test"},
    )
    rbac_session.add(audit_log)
    await rbac_session.commit()
    await rbac_session.refresh(audit_log)

    stored_log = (await rbac_session.exec(select(RbacAuditLog).where(RbacAuditLog.id == audit_log.id))).one()
    assert stored_log.metadata_ == {"reason": "model test"}
