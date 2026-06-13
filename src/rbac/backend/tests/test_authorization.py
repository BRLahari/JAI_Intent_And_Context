# ruff: noqa: S101, FBT001
"""Step 2 authorization role-matrix tests."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from sqlmodel.ext.asyncio.session import AsyncSession

from rbac.backend.constants import ROLE_ADMIN, ROLE_OWNER, ROLE_USER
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
)
from rbac.backend.tests.fixtures import add_membership, assign_flow, create_flow, create_group, create_user


@pytest.mark.asyncio
@pytest.mark.parametrize(
    (
        "role_name",
        "can_view",
        "can_permissions",
        "can_manage_user",
        "can_manage_admin",
        "can_manage_owner",
        "can_share_own_workflow",
        "can_read_others_workflow",
    ),
    [
        (ROLE_OWNER, True, True, True, True, False, True, True),
        (ROLE_ADMIN, True, False, True, False, False, True, True),
        (ROLE_USER, False, False, False, False, False, False, False),
    ],
)
async def test_authorization_service_role_matrix(
    rbac_session: AsyncSession,
    role_name: str,
    can_view: bool,
    can_permissions: bool,
    can_manage_user: bool,
    can_manage_admin: bool,
    can_manage_owner: bool,
    can_share_own_workflow: bool,
    can_read_others_workflow: bool,
) -> None:
    creator = await create_user(rbac_session, "creator")
    actor = await create_user(rbac_session, f"actor-{role_name}")
    target_owner = await create_user(rbac_session, "target-owner")
    target_admin = await create_user(rbac_session, "target-admin")
    target_user = await create_user(rbac_session, "target-user")
    group = await create_group(rbac_session, creator)
    await add_membership(rbac_session, group, creator, ROLE_OWNER)
    await add_membership(rbac_session, group, actor, role_name)
    await add_membership(rbac_session, group, target_owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target_admin, ROLE_ADMIN)
    await add_membership(rbac_session, group, target_user, ROLE_USER)
    actor_flow = await create_flow(rbac_session, actor)
    owner_flow = await create_flow(rbac_session, creator)
    await assign_flow(rbac_session, group, actor_flow, actor)
    await assign_flow(rbac_session, group, owner_flow, creator)

    assert await can_view_group_page(rbac_session, actor, group.id) is can_view
    assert await can_update_permissions(rbac_session, actor, group.id) is can_permissions
    assert (
        await can_manage_member(rbac_session, actor, group.id, target_user_id=target_user.id, action="remove")
        is can_manage_user
    )
    assert (
        await can_manage_member(rbac_session, actor, group.id, target_user_id=target_admin.id, action="remove")
        is can_manage_admin
    )
    assert (
        await can_manage_member(rbac_session, actor, group.id, target_user_id=target_owner.id, action="remove")
        is can_manage_owner
    )
    assert await can_assign_workflow(rbac_session, actor, group.id, actor_flow.id) is can_share_own_workflow
    assert await can_distribute_workflow(rbac_session, actor, group.id, actor_flow.id) is can_share_own_workflow
    assert await can_read_group_workflow(rbac_session, actor, group.id, owner_flow.id) is can_read_others_workflow


@pytest.mark.asyncio
async def test_superuser_authorization_matrix_allows_global_management(rbac_session: AsyncSession) -> None:
    creator = await create_user(rbac_session, "creator")
    superuser = await create_user(rbac_session, "super", superuser=True)
    group = await create_group(rbac_session, creator)
    flow = await create_flow(rbac_session, creator)

    assert can_create_group(superuser)
    assert await can_update_group(rbac_session, superuser, group.id)
    assert await can_disable_group(rbac_session, superuser, group.id)
    assert await can_update_permissions(rbac_session, superuser, group.id)
    assert await can_manage_member(rbac_session, superuser, group.id, target_role=ROLE_USER, action="add")
    assert await can_assign_workflow(rbac_session, superuser, group.id, flow.id)
    assert await can_distribute_workflow(rbac_session, superuser, group.id, flow.id)
    assert not await can_read_group_workflow(rbac_session, superuser, group.id, flow.id)
    await assign_flow(rbac_session, group, flow, superuser)
    assert await can_read_group_workflow(rbac_session, superuser, group.id, flow.id)


@pytest.mark.asyncio
async def test_can_view_group_page_rejects_disabled_group_for_non_superusers(rbac_session: AsyncSession) -> None:
    owner = await create_user(rbac_session, "disabled-owner")
    admin = await create_user(rbac_session, "disabled-admin")
    superuser = await create_user(rbac_session, "disabled-super", superuser=True)
    group = await create_group(rbac_session, owner, enabled=False, name="disabled-view-group")
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, admin, ROLE_ADMIN)

    assert await can_view_group_page(rbac_session, owner, group.id) is False
    assert await can_view_group_page(rbac_session, admin, group.id) is False
    assert await can_view_group_page(rbac_session, superuser, group.id) is True


@pytest.mark.asyncio
async def test_owner_member_management_allows_admin_user_boundaries(rbac_session: AsyncSession) -> None:
    creator = await create_user(rbac_session, "owner-boundary-creator")
    owner = await create_user(rbac_session, "owner-boundary-owner")
    target_owner = await create_user(rbac_session, "owner-boundary-target-owner")
    target_admin = await create_user(rbac_session, "owner-boundary-target-admin")
    target_user = await create_user(rbac_session, "owner-boundary-target-user")
    group = await create_group(rbac_session, creator, name="owner-member-boundaries")
    await add_membership(rbac_session, group, creator, ROLE_OWNER)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target_owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target_admin, ROLE_ADMIN)
    await add_membership(rbac_session, group, target_user, ROLE_USER)

    assert await can_manage_member(rbac_session, owner, group.id, target_role=ROLE_ADMIN, action="add") is True
    assert await can_manage_member(rbac_session, owner, group.id, target_role=ROLE_USER, action="add") is True
    assert await can_manage_member(rbac_session, owner, group.id, target_role=ROLE_OWNER, action="add") is False
    assert (
        await can_manage_member(
            rbac_session,
            owner,
            group.id,
            target_user_id=target_user.id,
            new_role=ROLE_ADMIN,
            action="update",
        )
        is True
    )
    assert (
        await can_manage_member(
            rbac_session,
            owner,
            group.id,
            target_user_id=target_admin.id,
            new_role=ROLE_USER,
            action="update",
        )
        is True
    )
    assert (
        await can_manage_member(
            rbac_session,
            owner,
            group.id,
            target_user_id=target_user.id,
            new_role=ROLE_OWNER,
            action="update",
        )
        is False
    )
    assert (
        await can_manage_member(
            rbac_session,
            owner,
            group.id,
            target_user_id=target_owner.id,
            new_role=ROLE_USER,
            action="update",
        )
        is False
    )
    assert (
        await can_manage_member(rbac_session, owner, group.id, target_user_id=target_owner.id, action="remove") is False
    )


@pytest.mark.asyncio
async def test_admin_member_management_stays_limited_to_users(rbac_session: AsyncSession) -> None:
    creator = await create_user(rbac_session, "admin-boundary-creator")
    admin = await create_user(rbac_session, "admin-boundary-admin")
    target_owner = await create_user(rbac_session, "admin-boundary-target-owner")
    target_admin = await create_user(rbac_session, "admin-boundary-target-admin")
    target_user = await create_user(rbac_session, "admin-boundary-target-user")
    group = await create_group(rbac_session, creator, name="admin-member-boundaries")
    await add_membership(rbac_session, group, creator, ROLE_OWNER)
    await add_membership(rbac_session, group, admin, ROLE_ADMIN)
    await add_membership(rbac_session, group, target_owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target_admin, ROLE_ADMIN)
    await add_membership(rbac_session, group, target_user, ROLE_USER)

    assert await can_manage_member(rbac_session, admin, group.id, target_role=ROLE_USER, action="add") is True
    assert await can_manage_member(rbac_session, admin, group.id, target_role=ROLE_ADMIN, action="add") is False
    assert await can_manage_member(rbac_session, admin, group.id, target_role=ROLE_OWNER, action="add") is False
    assert (
        await can_manage_member(rbac_session, admin, group.id, target_user_id=target_user.id, action="remove") is True
    )
    assert (
        await can_manage_member(rbac_session, admin, group.id, target_user_id=target_admin.id, action="remove") is False
    )
    assert (
        await can_manage_member(rbac_session, admin, group.id, target_user_id=target_owner.id, action="remove") is False
    )
    assert (
        await can_manage_member(
            rbac_session,
            admin,
            group.id,
            target_user_id=target_user.id,
            new_role=ROLE_ADMIN,
            action="update",
        )
        is False
    )
