# ruff: noqa: S101
"""Step 2 workflow assignment rule tests."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from sqlmodel.ext.asyncio.session import AsyncSession
from sqlmodel import select

from rbac.backend.constants import ACTION_ASSIGN_TO_GROUP, OBJECT_WORKFLOW, ROLE_ADMIN, ROLE_OWNER, ROLE_USER
from rbac.backend.models import UserGroupPermission
from rbac.backend.services.workflow_assignments import (
    assign_workflow_to_group,
    list_group_workflows,
    remove_workflow_assignment,
)
from rbac.backend.tests.fixtures import add_membership, create_flow, create_group, create_user


async def set_assign_permission_enabled(rbac_session: AsyncSession, group_id, *, is_enabled: bool) -> None:
    permission = (
        await rbac_session.exec(
            select(UserGroupPermission).where(
                UserGroupPermission.group_id == group_id,
                UserGroupPermission.object_type == OBJECT_WORKFLOW,
                UserGroupPermission.action == ACTION_ASSIGN_TO_GROUP,
            )
        )
    ).one()
    permission.is_enabled = is_enabled
    rbac_session.add(permission)
    await rbac_session.commit()


@pytest.mark.asyncio
async def test_assignment_rules_require_owner_or_admin_own_workflow_and_enabled_group(
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "owner")
    admin = await create_user(rbac_session, "admin")
    user = await create_user(rbac_session, "user")
    outsider = await create_user(rbac_session, "outsider")
    group = await create_group(rbac_session, owner)
    disabled_group = await create_group(rbac_session, owner, enabled=False)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, admin, ROLE_ADMIN)
    await add_membership(rbac_session, group, user, ROLE_USER)
    await add_membership(rbac_session, disabled_group, owner, ROLE_OWNER)
    owner_flow = await create_flow(rbac_session, owner, name="Owner Flow")
    admin_flow = await create_flow(rbac_session, admin, name="Admin Flow")
    outsider_flow = await create_flow(rbac_session, outsider)

    owner_assignment = await assign_workflow_to_group(rbac_session, owner, group_id=group.id, flow_id=owner_flow.id)
    admin_assignment = await assign_workflow_to_group(rbac_session, admin, group_id=group.id, flow_id=admin_flow.id)

    with pytest.raises(PermissionError):
        await assign_workflow_to_group(rbac_session, user, group_id=group.id, flow_id=owner_flow.id)
    with pytest.raises(PermissionError):
        await assign_workflow_to_group(rbac_session, owner, group_id=group.id, flow_id=outsider_flow.id)
    with pytest.raises(PermissionError):
        await assign_workflow_to_group(rbac_session, owner, group_id=disabled_group.id, flow_id=owner_flow.id)

    workflows = await list_group_workflows(rbac_session, owner, group_id=group.id)
    assert {record.assignment.id for record in workflows} == {owner_assignment.id, admin_assignment.id}
    assert all(record.received is False for record in workflows)


@pytest.mark.asyncio
async def test_assign_and_unassign_require_enabled_assign_to_group_permission(
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "assignment-permission-owner")
    group = await create_group(rbac_session, owner, name="assignment-permission-group")
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    flow = await create_flow(rbac_session, owner, name="Assignment Permission Flow")

    await set_assign_permission_enabled(rbac_session, group.id, is_enabled=False)
    with pytest.raises(PermissionError):
        await assign_workflow_to_group(rbac_session, owner, group_id=group.id, flow_id=flow.id)

    await set_assign_permission_enabled(rbac_session, group.id, is_enabled=True)
    assignment = await assign_workflow_to_group(rbac_session, owner, group_id=group.id, flow_id=flow.id)
    assert assignment.is_active

    await set_assign_permission_enabled(rbac_session, group.id, is_enabled=False)
    with pytest.raises(PermissionError):
        await remove_workflow_assignment(rbac_session, owner, group_id=group.id, flow_id=flow.id)

    await set_assign_permission_enabled(rbac_session, group.id, is_enabled=True)
    removed_assignment = await remove_workflow_assignment(rbac_session, owner, group_id=group.id, flow_id=flow.id)
    assert removed_assignment.id == assignment.id
    assert removed_assignment.is_active is False
