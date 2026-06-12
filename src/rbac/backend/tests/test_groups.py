# ruff: noqa: S101, FBT001
"""Step 2 group service tests."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from fastapi import HTTPException, status

if TYPE_CHECKING:
    from sqlmodel.ext.asyncio.session import AsyncSession

from rbac.backend.api.groups import search_group_users
from rbac.backend.constants import ROLE_ADMIN, ROLE_OWNER, ROLE_USER
from rbac.backend.schemas.groups import GroupUserSearchResponse
from rbac.backend.services.groups import create_group, disable_group, update_group
from rbac.backend.tests.fixtures import add_membership, create_user, role
from rbac.backend.tests.fixtures import create_group as create_group_fixture


@pytest.mark.asyncio
async def test_group_create_update_disable_are_superuser_only_and_create_permission_template(
    rbac_session: AsyncSession,
) -> None:
    regular = await create_user(rbac_session, "regular")
    superuser = await create_user(rbac_session, "super", superuser=True)
    owner = await create_user(rbac_session, "owner")

    with pytest.raises(PermissionError):
        await create_group(rbac_session, regular, name=" Team ", owner_user_ids=[owner.id])

    detail = await create_group(
        rbac_session,
        superuser,
        name=" Team ",
        owner_user_ids=[owner.id],
        permission_template=["Workflow:Read", ("Workflow", "Distribute")],
    )
    await rbac_session.commit()

    assert detail.group.name == "Team"
    assert [membership.user_id for membership in detail.memberships] == [owner.id]
    expected_permission_count = 2
    assert len(detail.permissions) == expected_permission_count
    assert {(permission.object_type, permission.action) for permission in detail.permissions} == {
        ("Workflow", "Read"),
        ("Workflow", "Distribute"),
    }
    owner_role = await role(rbac_session, ROLE_OWNER)
    assert detail.memberships[0].role_id == owner_role.id

    with pytest.raises(PermissionError):
        await update_group(rbac_session, regular, detail.group.id, name="Denied")
    with pytest.raises(PermissionError):
        await disable_group(rbac_session, regular, detail.group.id)

    updated_group = await update_group(rbac_session, superuser, detail.group.id, name="Updated", description="new")
    disabled_group = await disable_group(rbac_session, superuser, detail.group.id)

    assert updated_group.name == "Updated"
    assert disabled_group.is_enabled is False


@pytest.mark.asyncio
async def test_group_user_search_superuser_returns_minimal_username_matches(rbac_session: AsyncSession) -> None:
    superuser = await create_user(rbac_session, "super", superuser=True)
    matching_active = await create_user(rbac_session, "target-active")
    matching_inactive = await create_user(rbac_session, "target-inactive", active=False)
    await create_user(rbac_session, "other")

    results = await search_group_users(superuser, rbac_session, username="target", limit=10)

    assert [result.id for result in results] == [matching_active.id, matching_inactive.id]
    assert all(set(result.model_dump()) == {"id", "username", "is_active"} for result in results)


def test_group_user_search_response_forbids_sensitive_fields() -> None:
    assert set(GroupUserSearchResponse.model_fields) == {"id", "username", "is_active"}


@pytest.mark.asyncio
@pytest.mark.parametrize("role_name", [ROLE_OWNER, ROLE_ADMIN])
async def test_group_user_search_allows_active_owner_or_admin_in_enabled_group(
    rbac_session: AsyncSession, role_name: str
) -> None:
    creator = await create_user(rbac_session, "creator")
    actor = await create_user(rbac_session, f"actor-{role_name}")
    group = await create_group_fixture(rbac_session, creator, enabled=True)
    await add_membership(rbac_session, group, actor, role_name, active=True)
    match = await create_user(rbac_session, "searchable")

    results = await search_group_users(actor, rbac_session, username="search", limit=10)

    assert [result.id for result in results] == [match.id]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("role_name", "group_enabled", "membership_active"),
    [
        (ROLE_USER, True, True),
        (ROLE_OWNER, False, True),
        (ROLE_ADMIN, True, False),
    ],
)
async def test_group_user_search_denies_non_manager_or_disabled_membership(
    rbac_session: AsyncSession, role_name: str, group_enabled: bool, membership_active: bool
) -> None:
    creator = await create_user(rbac_session, "creator")
    actor = await create_user(rbac_session, f"actor-{role_name}")
    group = await create_group_fixture(rbac_session, creator, enabled=group_enabled)
    await add_membership(rbac_session, group, actor, role_name, active=membership_active)

    with pytest.raises(HTTPException) as exc_info:
        await search_group_users(actor, rbac_session, username="actor", limit=10)

    assert exc_info.value.status_code == status.HTTP_403_FORBIDDEN
