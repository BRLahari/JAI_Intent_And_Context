# ruff: noqa: S101
"""Step 2 workflow assignment rule tests."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from sqlmodel.ext.asyncio.session import AsyncSession

from rbac.backend.constants import ROLE_ADMIN, ROLE_OWNER, ROLE_USER
from rbac.backend.services.workflow_assignments import assign_workflow_to_group, list_group_workflows
from rbac.backend.tests.fixtures import add_membership, create_flow, create_group, create_user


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
