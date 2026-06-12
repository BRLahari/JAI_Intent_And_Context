"""Audit log service tests for RBAC V1."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from langflow.services.database.models.user.model import User
from sqlalchemy import event
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

from rbac.backend.models import RbacAuditLog, UserGroup
from rbac.backend.services.audit import ADMIN_VIEWED_WORKFLOW, GROUP_CREATED, PERMISSION_GRANTED, create_audit_log
from rbac.backend.services.sanitizer import SENSITIVE_MASK

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

_TEST_PASSWORD = "hashed"  # noqa: S105


@pytest.fixture
def rbac_audit_db_engine():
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
async def rbac_audit_session(rbac_audit_db_engine) -> AsyncGenerator[AsyncSession, None]:
    async with rbac_audit_db_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    async with AsyncSession(rbac_audit_db_engine, expire_on_commit=False) as session:
        yield session
    async with rbac_audit_db_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
    await rbac_audit_db_engine.dispose()


async def _create_user(session: AsyncSession, username: str) -> User:
    user = User(username=f"{username}-{uuid4()}", password=_TEST_PASSWORD, is_active=True)
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def _create_group(session: AsyncSession, creator: User) -> UserGroup:
    group = UserGroup(name=f"group-{uuid4()}", created_by=creator.id)
    session.add(group)
    await session.commit()
    await session.refresh(group)
    return group


@pytest.mark.asyncio
async def test_create_audit_log_writes_supported_event(rbac_audit_session: AsyncSession) -> None:
    actor = await _create_user(rbac_audit_session, "actor")
    group = await _create_group(rbac_audit_session, actor)

    audit_log = await create_audit_log(
        rbac_audit_session,
        actor_user_id=actor.id,
        action=GROUP_CREATED,
        object_type="group",
        object_id=group.id,
        group_id=group.id,
        metadata={"name": group.name},
    )
    await rbac_audit_session.commit()

    persisted = (await rbac_audit_session.exec(select(RbacAuditLog))).one()
    assert audit_log is not None
    assert persisted.id == audit_log.id
    assert persisted.actor_user_id == actor.id
    assert persisted.action == GROUP_CREATED
    assert persisted.object_type == "group"
    assert persisted.object_id == group.id
    assert persisted.group_id == group.id
    assert persisted.metadata_ == {"name": group.name}


@pytest.mark.asyncio
async def test_create_audit_log_sanitizes_metadata_before_write(rbac_audit_session: AsyncSession) -> None:
    actor = await _create_user(rbac_audit_session, "actor")
    target = await _create_user(rbac_audit_session, "target")
    group = await _create_group(rbac_audit_session, actor)

    await create_audit_log(
        rbac_audit_session,
        actor_user_id=actor.id,
        action=PERMISSION_GRANTED,
        object_type="permission",
        object_id=uuid4(),
        group_id=group.id,
        target_user_id=target.id,
        metadata={
            "permission": "workflow:read",
            "api_key": "sk-secret",
            "nested": {"token": "secret-token", "safe": "kept"},
            "items": [{"password": "p@ssw0rd", "label": "visible"}],
        },
    )
    await rbac_audit_session.commit()

    persisted = (await rbac_audit_session.exec(select(RbacAuditLog))).one()
    assert persisted.metadata_ == {
        "permission": "workflow:read",
        "api_key": SENSITIVE_MASK,
        "nested": {"token": SENSITIVE_MASK, "safe": "kept"},
        "items": [{"password": SENSITIVE_MASK, "label": "visible"}],
    }


@pytest.mark.asyncio
async def test_permission_change_audit_failure_fails_closed(rbac_audit_session: AsyncSession, monkeypatch) -> None:
    actor = await _create_user(rbac_audit_session, "actor")
    group = await _create_group(rbac_audit_session, actor)

    async def fail_flush() -> None:
        msg = "audit database unavailable"
        raise SQLAlchemyError(msg)

    monkeypatch.setattr(rbac_audit_session, "flush", fail_flush)

    with pytest.raises(SQLAlchemyError, match="audit database unavailable"):
        await create_audit_log(
            rbac_audit_session,
            actor_user_id=actor.id,
            action=PERMISSION_GRANTED,
            object_type="permission",
            object_id=uuid4(),
            group_id=group.id,
            metadata={"permission": "workflow:write"},
        )


@pytest.mark.asyncio
async def test_read_only_audit_failure_logs_sanitized_warning(
    rbac_audit_session: AsyncSession, monkeypatch, caplog
) -> None:
    actor = await _create_user(rbac_audit_session, "actor")

    async def fail_flush() -> None:
        msg = "contains-secret-token"
        raise SQLAlchemyError(msg)

    monkeypatch.setattr(rbac_audit_session, "flush", fail_flush)

    with caplog.at_level("WARNING", logger="rbac.backend.services.audit"):
        audit_log = await create_audit_log(
            rbac_audit_session,
            actor_user_id=actor.id,
            action=ADMIN_VIEWED_WORKFLOW,
            object_type="workflow",
            object_id=uuid4(),
            metadata={"token": "sensitive-token"},
        )

    assert audit_log is None
    assert "Failed to write non-critical RBAC read audit log" in caplog.text
    assert "sensitive-token" not in caplog.text
    assert "contains-secret-token" not in caplog.text
