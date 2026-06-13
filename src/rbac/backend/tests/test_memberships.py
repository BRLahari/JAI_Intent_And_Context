# ruff: noqa: S101
"""Step 2 membership management tests."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from sqlmodel.ext.asyncio.session import AsyncSession

from rbac.backend.constants import ROLE_ADMIN, ROLE_OWNER, ROLE_USER
from rbac.backend.services.memberships import add_member, change_member_role, remove_member
from rbac.backend.tests.fixtures import add_membership, create_group, create_user, role


@pytest.mark.asyncio
async def test_owner_and_admin_member_management_boundaries(rbac_session: AsyncSession) -> None:
    creator = await create_user(rbac_session, "creator")
    owner = await create_user(rbac_session, "owner")
    admin = await create_user(rbac_session, "admin")
    user = await create_user(rbac_session, "user")
    new_user = await create_user(rbac_session, "new-user")
    new_admin_target = await create_user(rbac_session, "new-admin-target")
    group = await create_group(rbac_session, creator)
    await add_membership(rbac_session, group, creator, ROLE_OWNER)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, admin, ROLE_ADMIN)
    await add_membership(rbac_session, group, user, ROLE_USER)

    added_by_owner = await add_member(rbac_session, owner, group.id, user_id=new_user.id, role=ROLE_USER)
    removed_by_admin = await remove_member(rbac_session, admin, group.id, user_id=user.id)

    assert added_by_owner.is_active
    assert removed_by_admin.is_active is False
    with pytest.raises(PermissionError):
        await add_member(rbac_session, admin, group.id, user_id=new_admin_target.id, role=ROLE_ADMIN)
    with pytest.raises(PermissionError):
        await remove_member(rbac_session, admin, group.id, user_id=owner.id)
    with pytest.raises(PermissionError):
        await change_member_role(rbac_session, admin, group.id, user_id=owner.id, role=ROLE_USER)


@pytest.mark.asyncio
async def test_owner_cannot_remove_or_downgrade_owner_and_last_owner_is_protected(rbac_session: AsyncSession) -> None:
    creator = await create_user(rbac_session, "creator")
    owner = await create_user(rbac_session, "owner")
    superuser = await create_user(rbac_session, "super", superuser=True)
    group = await create_group(rbac_session, creator)
    await add_membership(rbac_session, group, creator, ROLE_OWNER)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)

    with pytest.raises(PermissionError):
        await remove_member(rbac_session, owner, group.id, user_id=creator.id)
    with pytest.raises(PermissionError):
        await change_member_role(rbac_session, owner, group.id, user_id=creator.id, role=ROLE_USER)

    removed_other_owner = await remove_member(rbac_session, superuser, group.id, user_id=owner.id)
    assert removed_other_owner.is_active is False
    with pytest.raises(PermissionError):
        await remove_member(rbac_session, superuser, group.id, user_id=creator.id)
    with pytest.raises(PermissionError):
        await change_member_role(rbac_session, superuser, group.id, user_id=creator.id, role=ROLE_ADMIN)


@pytest.mark.asyncio
async def test_owner_can_add_admin_and_change_admin_user_roles(rbac_session: AsyncSession) -> None:
    creator = await create_user(rbac_session, "owner-change-creator")
    owner = await create_user(rbac_session, "owner-change-owner")
    admin = await create_user(rbac_session, "owner-change-admin")
    user = await create_user(rbac_session, "owner-change-user")
    new_admin = await create_user(rbac_session, "owner-change-new-admin")
    group = await create_group(rbac_session, creator, name="owner-change-admin-user-roles")
    await add_membership(rbac_session, group, creator, ROLE_OWNER)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    admin_membership = await add_membership(rbac_session, group, admin, ROLE_ADMIN)
    user_membership = await add_membership(rbac_session, group, user, ROLE_USER)

    added_admin = await add_member(rbac_session, owner, group.id, user_id=new_admin.id, role=ROLE_ADMIN)
    user_promoted = await change_member_role(rbac_session, owner, group.id, user_id=user.id, role=ROLE_ADMIN)
    admin_demoted = await change_member_role(rbac_session, owner, group.id, user_id=admin.id, role=ROLE_USER)

    admin_role = await role(rbac_session, ROLE_ADMIN)
    user_role = await role(rbac_session, ROLE_USER)
    assert added_admin.role_id == admin_role.id
    assert user_promoted.id == user_membership.id
    assert user_promoted.role_id == admin_role.id
    assert admin_demoted.id == admin_membership.id
    assert admin_demoted.role_id == user_role.id


@pytest.mark.asyncio
async def test_owner_cannot_add_or_create_owner_membership_changes(rbac_session: AsyncSession) -> None:
    creator = await create_user(rbac_session, "owner-block-creator")
    owner = await create_user(rbac_session, "owner-block-owner")
    target_owner = await create_user(rbac_session, "owner-block-target-owner")
    target_user = await create_user(rbac_session, "owner-block-target-user")
    new_owner = await create_user(rbac_session, "owner-block-new-owner")
    group = await create_group(rbac_session, creator, name="owner-block-owner-changes")
    await add_membership(rbac_session, group, creator, ROLE_OWNER)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target_owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target_user, ROLE_USER)

    with pytest.raises(PermissionError):
        await add_member(rbac_session, owner, group.id, user_id=new_owner.id, role=ROLE_OWNER)
    with pytest.raises(PermissionError):
        await change_member_role(rbac_session, owner, group.id, user_id=target_user.id, role=ROLE_OWNER)
    with pytest.raises(PermissionError):
        await change_member_role(rbac_session, owner, group.id, user_id=target_owner.id, role=ROLE_USER)
    with pytest.raises(PermissionError):
        await remove_member(rbac_session, owner, group.id, user_id=target_owner.id)


@pytest.mark.asyncio
async def test_admin_cannot_manage_admin_or_owner_memberships(rbac_session: AsyncSession) -> None:
    creator = await create_user(rbac_session, "admin-block-creator")
    admin = await create_user(rbac_session, "admin-block-admin")
    target_admin = await create_user(rbac_session, "admin-block-target-admin")
    target_owner = await create_user(rbac_session, "admin-block-target-owner")
    new_admin = await create_user(rbac_session, "admin-block-new-admin")
    new_owner = await create_user(rbac_session, "admin-block-new-owner")
    group = await create_group(rbac_session, creator, name="admin-block-admin-owner-changes")
    await add_membership(rbac_session, group, creator, ROLE_OWNER)
    await add_membership(rbac_session, group, admin, ROLE_ADMIN)
    await add_membership(rbac_session, group, target_admin, ROLE_ADMIN)
    await add_membership(rbac_session, group, target_owner, ROLE_OWNER)

    with pytest.raises(PermissionError):
        await add_member(rbac_session, admin, group.id, user_id=new_admin.id, role=ROLE_ADMIN)
    with pytest.raises(PermissionError):
        await add_member(rbac_session, admin, group.id, user_id=new_owner.id, role=ROLE_OWNER)
    with pytest.raises(PermissionError):
        await remove_member(rbac_session, admin, group.id, user_id=target_admin.id)
    with pytest.raises(PermissionError):
        await remove_member(rbac_session, admin, group.id, user_id=target_owner.id)
    with pytest.raises(PermissionError):
        await change_member_role(rbac_session, admin, group.id, user_id=target_admin.id, role=ROLE_USER)
    with pytest.raises(PermissionError):
        await change_member_role(rbac_session, admin, group.id, user_id=target_owner.id, role=ROLE_USER)
