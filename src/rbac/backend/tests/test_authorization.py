# ruff: noqa: S101, FBT001
"""Step 2 authorization role-matrix tests."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from sqlmodel import select

if TYPE_CHECKING:
    from uuid import UUID

    from sqlmodel.ext.asyncio.session import AsyncSession

from rbac.backend.constants import (
    ACTION_ASSIGN_TO_GROUP,
    ACTION_DISTRIBUTE,
    ACTION_MANAGE_MEMBERS,
    ACTION_READ,
    ACTION_READ_LINKED,
    ACTION_VIEW_HISTORY,
    ACTION_VIEW_LOGS,
    ACTION_VIEW_MESSAGES,
    DEFAULT_PERMISSION_TEMPLATE,
    OBJECT_GROUP,
    OBJECT_PROJECT,
    OBJECT_WORKFLOW,
    ROLE_ADMIN,
    ROLE_OWNER,
    ROLE_USER,
)
from rbac.backend.crud.permissions import set_permission_template
from rbac.backend.models import UserGroup, UserGroupPermission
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
    has_enabled_group_permission,
)
from rbac.backend.services.permissions import has_group_permission, require_group_permission
from rbac.backend.tests.fixtures import add_membership, assign_flow, create_flow, create_group, create_user


async def grant_default_permissions(rbac_session: AsyncSession, group: UserGroup, actor_id: UUID) -> None:
    await set_permission_template(
        rbac_session,
        group_id=group.id,
        template=DEFAULT_PERMISSION_TEMPLATE,
        actor_user_id=actor_id,
    )
    await rbac_session.commit()


async def set_group_permission_enabled(
    rbac_session: AsyncSession,
    group: UserGroup,
    object_type: str,
    action: str,
    *,
    is_enabled: bool,
) -> None:
    permission = (
        await rbac_session.exec(
            select(UserGroupPermission).where(
                UserGroupPermission.group_id == group.id,
                UserGroupPermission.object_type == object_type,
                UserGroupPermission.action == action,
            )
        )
    ).one()
    permission.is_enabled = is_enabled
    rbac_session.add(permission)
    await rbac_session.commit()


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
        (ROLE_OWNER, True, False, True, True, False, True, True),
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
    await grant_default_permissions(rbac_session, group, creator.id)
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
async def test_authorization_denies_disabled_permission_and_restores_when_enabled(rbac_session: AsyncSession) -> None:
    creator = await create_user(rbac_session, "permission-toggle-creator")
    owner = await create_user(rbac_session, "permission-toggle-owner")
    target_user = await create_user(rbac_session, "permission-toggle-target")
    group = await create_group(rbac_session, creator, name="permission-toggle-group")
    await grant_default_permissions(rbac_session, group, creator.id)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target_user, ROLE_USER)
    flow = await create_flow(rbac_session, owner)
    await assign_flow(rbac_session, group, flow, owner)

    await set_group_permission_enabled(rbac_session, group, OBJECT_GROUP, ACTION_READ, is_enabled=False)
    assert await can_view_group_page(rbac_session, owner, group.id) is False
    await set_group_permission_enabled(rbac_session, group, OBJECT_GROUP, ACTION_READ, is_enabled=True)
    assert await can_view_group_page(rbac_session, owner, group.id) is True

    await set_group_permission_enabled(rbac_session, group, OBJECT_GROUP, ACTION_MANAGE_MEMBERS, is_enabled=False)
    assert (
        await can_manage_member(rbac_session, owner, group.id, target_user_id=target_user.id, action="remove") is False
    )
    await set_group_permission_enabled(rbac_session, group, OBJECT_GROUP, ACTION_MANAGE_MEMBERS, is_enabled=True)
    assert (
        await can_manage_member(rbac_session, owner, group.id, target_user_id=target_user.id, action="remove") is True
    )

    await set_group_permission_enabled(rbac_session, group, OBJECT_WORKFLOW, ACTION_ASSIGN_TO_GROUP, is_enabled=False)
    assert await can_assign_workflow(rbac_session, owner, group.id, flow.id) is False
    await set_group_permission_enabled(rbac_session, group, OBJECT_WORKFLOW, ACTION_ASSIGN_TO_GROUP, is_enabled=True)
    assert await can_assign_workflow(rbac_session, owner, group.id, flow.id) is True

    await set_group_permission_enabled(rbac_session, group, OBJECT_WORKFLOW, ACTION_READ, is_enabled=False)
    assert await can_read_group_workflow(rbac_session, owner, group.id, flow.id) is False
    await set_group_permission_enabled(rbac_session, group, OBJECT_WORKFLOW, ACTION_READ, is_enabled=True)
    assert await can_read_group_workflow(rbac_session, owner, group.id, flow.id) is True

    await set_group_permission_enabled(rbac_session, group, OBJECT_WORKFLOW, ACTION_DISTRIBUTE, is_enabled=False)
    assert await can_distribute_workflow(rbac_session, owner, group.id, flow.id) is False
    await set_group_permission_enabled(rbac_session, group, OBJECT_WORKFLOW, ACTION_DISTRIBUTE, is_enabled=True)
    assert await can_distribute_workflow(rbac_session, owner, group.id, flow.id) is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("object_type", "action"),
    [
        (OBJECT_WORKFLOW, ACTION_READ),
        (OBJECT_WORKFLOW, ACTION_VIEW_MESSAGES),
        (OBJECT_WORKFLOW, ACTION_VIEW_LOGS),
        (OBJECT_WORKFLOW, ACTION_VIEW_HISTORY),
        (OBJECT_WORKFLOW, ACTION_ASSIGN_TO_GROUP),
        (OBJECT_WORKFLOW, ACTION_DISTRIBUTE),
        (OBJECT_PROJECT, ACTION_READ_LINKED),
        (OBJECT_GROUP, ACTION_MANAGE_MEMBERS),
    ],
)
async def test_enabled_group_permission_helper_requires_enabled_row_and_group(
    rbac_session: AsyncSession,
    object_type: str,
    action: str,
) -> None:
    creator = await create_user(rbac_session, f"enabled-helper-creator-{object_type}-{action}")
    group = await create_group(rbac_session, creator, name=f"enabled-helper-{object_type}-{action}")
    await grant_default_permissions(rbac_session, group, creator.id)

    assert await has_enabled_group_permission(rbac_session, group.id, object_type, action) is True

    await set_group_permission_enabled(rbac_session, group, object_type, action, is_enabled=False)
    assert await has_enabled_group_permission(rbac_session, group.id, object_type, action) is False
    assert await has_enabled_group_permission(rbac_session, group.id, OBJECT_GROUP, ACTION_READ) is True

    group.is_enabled = False
    rbac_session.add(group)
    await rbac_session.commit()
    assert await has_enabled_group_permission(rbac_session, group.id, OBJECT_GROUP, ACTION_READ) is False


@pytest.mark.asyncio
async def test_group_permission_helpers_normalize_and_require_enabled_permissions(rbac_session: AsyncSession) -> None:
    creator = await create_user(rbac_session, "permission-helper-creator")
    group = await create_group(rbac_session, creator, name="permission-helper-group")
    await grant_default_permissions(rbac_session, group, creator.id)

    assert await has_group_permission(rbac_session, group.id, " workflow ", " read ") is True
    await require_group_permission(rbac_session, group.id, "group", "manageMembers")

    await set_group_permission_enabled(rbac_session, group, OBJECT_GROUP, ACTION_MANAGE_MEMBERS, is_enabled=False)
    assert await has_group_permission(rbac_session, group.id, OBJECT_GROUP, ACTION_MANAGE_MEMBERS) is False
    with pytest.raises(PermissionError, match="Group:ManageMembers"):
        await require_group_permission(rbac_session, group.id, OBJECT_GROUP, ACTION_MANAGE_MEMBERS)


@pytest.mark.asyncio
async def test_disabled_group_denies_non_superusers_without_honoring_permissions(rbac_session: AsyncSession) -> None:
    creator = await create_user(rbac_session, "disabled-permission-creator")
    owner = await create_user(rbac_session, "disabled-permission-owner")
    target_user = await create_user(rbac_session, "disabled-permission-target")
    superuser = await create_user(rbac_session, "disabled-permission-super", superuser=True)
    group = await create_group(rbac_session, creator, enabled=False, name="disabled-permission-group")
    await grant_default_permissions(rbac_session, group, creator.id)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target_user, ROLE_USER)
    flow = await create_flow(rbac_session, owner)
    await assign_flow(rbac_session, group, flow, owner)

    assert await has_group_permission(rbac_session, group.id, OBJECT_GROUP, ACTION_READ) is False
    assert await can_view_group_page(rbac_session, owner, group.id) is False
    assert (
        await can_manage_member(rbac_session, owner, group.id, target_user_id=target_user.id, action="remove") is False
    )
    assert await can_assign_workflow(rbac_session, owner, group.id, flow.id) is False
    assert await can_read_group_workflow(rbac_session, owner, group.id, flow.id) is False
    assert await can_distribute_workflow(rbac_session, owner, group.id, flow.id) is False

    assert await can_view_group_page(rbac_session, superuser, group.id) is True
    assert (
        await can_manage_member(rbac_session, superuser, group.id, target_user_id=target_user.id, action="remove")
        is True
    )
    assert await can_assign_workflow(rbac_session, superuser, group.id, flow.id) is True
    assert await can_read_group_workflow(rbac_session, superuser, group.id, flow.id) is True
    assert await can_distribute_workflow(rbac_session, superuser, group.id, flow.id) is True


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
    await grant_default_permissions(rbac_session, group, creator.id)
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
    await grant_default_permissions(rbac_session, group, creator.id)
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
