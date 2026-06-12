# ruff: noqa: S101
"""Step 2 group service tests."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from sqlmodel.ext.asyncio.session import AsyncSession

from rbac.backend.constants import ROLE_OWNER
from rbac.backend.services.groups import create_group, disable_group, update_group
from rbac.backend.tests.fixtures import create_user, role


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
