# ruff: noqa: S101
"""Step 2 audit write tests."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from fastapi import HTTPException, status
from sqlmodel import select

from rbac.backend.api.groups import list_group_audit, list_rbac_audit
from rbac.backend.constants import ROLE_ADMIN, ROLE_OWNER, ROLE_USER
from rbac.backend.crud.audit import count_audit_logs, list_audit_logs
from rbac.backend.models import RbacAuditLog
from rbac.backend.services.audit import GROUP_CREATED, create_audit_log
from rbac.backend.services.sanitizer import SENSITIVE_MASK
from rbac.backend.tests.fixtures import add_membership, create_user
from rbac.backend.tests.fixtures import create_group as create_group_fixture

DEFAULT_AUDIT_LIMIT = 50
SUPERUSER_AUDIT_TOTAL = 2

if TYPE_CHECKING:
    from uuid import UUID

    from sqlmodel.ext.asyncio.session import AsyncSession


@pytest.mark.asyncio
async def test_audit_log_write_persists_sanitized_metadata(rbac_session: AsyncSession) -> None:
    actor = await create_user(rbac_session, "actor")

    audit_log = await create_audit_log(
        rbac_session,
        actor_user_id=actor.id,
        action=GROUP_CREATED,
        object_type="group",
        metadata={"api_key": "secret", "safe": "visible"},
    )
    await rbac_session.commit()

    assert audit_log is not None
    assert audit_log.id is not None
    assert audit_log.actor_user_id == actor.id
    assert audit_log.action == GROUP_CREATED
    assert audit_log.metadata_ == {"api_key": SENSITIVE_MASK, "safe": "visible"}


async def _insert_audit_log(
    session: AsyncSession,
    *,
    actor_user_id: UUID,
    group_id: UUID | None,
    action: str = GROUP_CREATED,
    metadata: dict[str, Any] | None = None,
) -> RbacAuditLog:
    audit_log = RbacAuditLog(
        actor_user_id=actor_user_id,
        action=action,
        object_type="group",
        group_id=group_id,
        metadata_=metadata,
    )
    session.add(audit_log)
    await session.commit()
    await session.refresh(audit_log)
    return audit_log


@pytest.mark.asyncio
async def test_audit_crud_lists_and_counts_filtered_logs(rbac_session: AsyncSession) -> None:
    actor = await create_user(rbac_session, "actor")
    other_actor = await create_user(rbac_session, "other-actor")
    first_group = await create_group_fixture(rbac_session, actor)
    second_group = await create_group_fixture(rbac_session, actor)
    first_log = await _insert_audit_log(rbac_session, actor_user_id=actor.id, group_id=first_group.id)
    await _insert_audit_log(
        rbac_session,
        actor_user_id=other_actor.id,
        group_id=second_group.id,
        action="GroupUpdated",
    )

    results = await list_audit_logs(rbac_session, group_id=first_group.id, actor_user_id=actor.id, limit=50, offset=0)
    total = await count_audit_logs(rbac_session, group_id=first_group.id, actor_user_id=actor.id)

    assert [audit_log.id for audit_log in results] == [first_log.id]
    assert total == 1


@pytest.mark.asyncio
async def test_global_audit_superuser_reads_all_logs(rbac_session: AsyncSession) -> None:
    superuser = await create_user(rbac_session, "super", superuser=True)
    actor = await create_user(rbac_session, "actor")
    first_group = await create_group_fixture(rbac_session, actor)
    second_group = await create_group_fixture(rbac_session, actor)
    first_log = await _insert_audit_log(rbac_session, actor_user_id=actor.id, group_id=first_group.id)
    second_log = await _insert_audit_log(rbac_session, actor_user_id=actor.id, group_id=second_group.id)

    response = await list_rbac_audit(superuser, rbac_session)

    assert {item.id for item in response.items} == {first_log.id, second_log.id}
    assert response.total == SUPERUSER_AUDIT_TOTAL
    assert response.limit == DEFAULT_AUDIT_LIMIT
    assert response.offset == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("role_name", [ROLE_OWNER, ROLE_ADMIN])
async def test_group_audit_allows_owner_or_admin_and_sanitizes_metadata(
    rbac_session: AsyncSession,
    role_name: str,
) -> None:
    creator = await create_user(rbac_session, "creator")
    actor = await create_user(rbac_session, f"actor-{role_name}")
    group = await create_group_fixture(rbac_session, creator)
    await add_membership(rbac_session, group, actor, role_name)
    audit_log = await _insert_audit_log(
        rbac_session,
        actor_user_id=creator.id,
        group_id=group.id,
        metadata={"api_key": "secret", "safe": "visible"},
    )

    response = await list_group_audit(group.id, actor, rbac_session)

    assert [item.id for item in response.items] == [audit_log.id]
    assert response.items[0].metadata_ == {"api_key": SENSITIVE_MASK, "safe": "visible"}


@pytest.mark.asyncio
async def test_global_audit_owner_reads_only_managed_group_logs(rbac_session: AsyncSession) -> None:
    creator = await create_user(rbac_session, "creator")
    owner = await create_user(rbac_session, "owner")
    owned_group = await create_group_fixture(rbac_session, creator)
    other_group = await create_group_fixture(rbac_session, creator)
    await add_membership(rbac_session, owned_group, owner, ROLE_OWNER)
    owned_log = await _insert_audit_log(rbac_session, actor_user_id=creator.id, group_id=owned_group.id)
    await _insert_audit_log(rbac_session, actor_user_id=creator.id, group_id=other_group.id)

    response = await list_rbac_audit(owner, rbac_session)

    assert [item.id for item in response.items] == [owned_log.id]
    assert response.total == 1


@pytest.mark.asyncio
async def test_audit_rejects_user_role(rbac_session: AsyncSession) -> None:
    creator = await create_user(rbac_session, "creator")
    user = await create_user(rbac_session, "user")
    group = await create_group_fixture(rbac_session, creator)
    await add_membership(rbac_session, group, user, ROLE_USER)
    await _insert_audit_log(rbac_session, actor_user_id=creator.id, group_id=group.id)

    with pytest.raises(HTTPException) as group_exc:
        await list_group_audit(group.id, user, rbac_session)
    with pytest.raises(HTTPException) as global_exc:
        await list_rbac_audit(user, rbac_session)

    assert group_exc.value.status_code == status.HTTP_403_FORBIDDEN
    assert global_exc.value.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.asyncio
async def test_audit_rejects_owner_for_unmanaged_group(rbac_session: AsyncSession) -> None:
    creator = await create_user(rbac_session, "creator")
    owner = await create_user(rbac_session, "owner")
    managed_group = await create_group_fixture(rbac_session, creator)
    unmanaged_group = await create_group_fixture(rbac_session, creator)
    await add_membership(rbac_session, managed_group, owner, ROLE_OWNER)
    await _insert_audit_log(rbac_session, actor_user_id=creator.id, group_id=unmanaged_group.id)

    with pytest.raises(HTTPException) as exc_info:
        await list_group_audit(unmanaged_group.id, owner, rbac_session)

    assert exc_info.value.status_code == status.HTTP_403_FORBIDDEN
    audit_count = (await rbac_session.exec(select(RbacAuditLog))).all()
    assert len(audit_count) == 1
