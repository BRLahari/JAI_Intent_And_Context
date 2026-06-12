# ruff: noqa: S101
"""Group workflow read service tests."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

import pytest
from fastapi import FastAPI, status
from httpx import ASGITransport, AsyncClient
from langflow.services.database.models.flow_version.model import FlowVersion
from langflow.services.database.models.folder.model import Folder
from langflow.services.database.models.message.model import MessageTable
from langflow.services.database.models.transactions.model import TransactionTable
from lfx.services.deps import injectable_session_scope
from sqlmodel import select

from rbac.backend.api.deps import get_current_active_rbac_user
from rbac.backend.api.groups import router as groups_router
from rbac.backend.constants import ROLE_ADMIN, ROLE_OWNER, ROLE_USER
from rbac.backend.models import RbacAuditLog
from rbac.backend.services.audit import (
    ADMIN_VIEWED_WORKFLOW,
    ADMIN_VIEWED_WORKFLOW_HISTORY,
    ADMIN_VIEWED_WORKFLOW_LOGS,
    ADMIN_VIEWED_WORKFLOW_MESSAGES,
)
from rbac.backend.services.workflow_reads import (
    get_group_workflow_detail,
    get_group_workflow_history,
    get_group_workflow_logs,
    get_group_workflow_messages,
    get_group_workflow_project,
)
from rbac.backend.tests.fixtures import add_membership, assign_flow, create_flow, create_group, create_user

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from langflow.services.database.models.user.model import User
    from sqlmodel.ext.asyncio.session import AsyncSession


@asynccontextmanager
async def _workflow_read_client(rbac_session: AsyncSession, actor: User) -> AsyncGenerator[AsyncClient, None]:
    app = FastAPI()

    async def get_test_session() -> AsyncGenerator[AsyncSession, None]:
        yield rbac_session

    async def get_test_user() -> User:
        return actor

    app.include_router(groups_router)
    app.dependency_overrides[injectable_session_scope] = get_test_session
    app.dependency_overrides[get_current_active_rbac_user] = get_test_user
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        yield client
    app.dependency_overrides.clear()


EXPECTED_WORKFLOW_AUDIT_COUNT = 2


@pytest.mark.asyncio
async def test_group_workflow_reads_require_active_assignment_and_owner_admin_role(
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "owner")
    admin = await create_user(rbac_session, "admin")
    user = await create_user(rbac_session, "user")
    superuser = await create_user(rbac_session, "superuser", superuser=True)
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, admin, ROLE_ADMIN)
    await add_membership(rbac_session, group, user, ROLE_USER)
    assigned_flow = await create_flow(rbac_session, owner, data={"api_key": "owner-secret"})
    legacy_flow = await create_flow(rbac_session, owner, data={"api_key": "legacy-secret"})
    await assign_flow(rbac_session, group, assigned_flow, owner)

    with pytest.raises(PermissionError):
        await get_group_workflow_detail(rbac_session, user, group_id=group.id, flow_id=assigned_flow.id)
    with pytest.raises(LookupError):
        await get_group_workflow_detail(rbac_session, admin, group_id=group.id, flow_id=legacy_flow.id)

    admin_response = await get_group_workflow_detail(rbac_session, admin, group_id=group.id, flow_id=assigned_flow.id)
    superuser_response = await get_group_workflow_detail(
        rbac_session,
        superuser,
        group_id=group.id,
        flow_id=assigned_flow.id,
    )

    assert admin_response.workflow.data == {"api_key": "******"}
    assert superuser_response.workflow.data == {"api_key": "******"}


@pytest.mark.asyncio
async def test_cross_user_group_workflow_reads_are_sanitized_and_audited(rbac_session: AsyncSession) -> None:
    owner = await create_user(rbac_session, "owner")
    admin = await create_user(rbac_session, "admin")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, admin, ROLE_ADMIN)
    folder = Folder(name="Only This Project", user_id=owner.id, auth_settings={"api_key": "folder-secret"})
    rbac_session.add(folder)
    await rbac_session.commit()
    await rbac_session.refresh(folder)
    flow = await create_flow(rbac_session, owner, data={"api_key": "flow-secret"})
    flow.folder_id = folder.id
    rbac_session.add(flow)
    await rbac_session.commit()
    await rbac_session.refresh(flow)
    await assign_flow(rbac_session, group, flow, owner)

    message = MessageTable(
        flow_id=flow.id,
        sender="User",
        sender_name="Owner",
        session_id=str(flow.id),
        text="hello",
        files=[],
        content_blocks=[{"title": "Sensitive", "contents": [{"type": "json", "data": {"api_key": "message-secret"}}]}],
        properties={},
    )
    transaction = TransactionTable(
        flow_id=flow.id,
        vertex_id="vertex",
        status="success",
        inputs={"api_key": "input-secret"},
        outputs={"token": "output-secret"},
    )
    version = FlowVersion(
        flow_id=flow.id,
        user_id=owner.id,
        data={"api_key": "version-secret"},
        version_number=1,
    )
    rbac_session.add(message)
    rbac_session.add(transaction)
    rbac_session.add(version)
    await rbac_session.commit()

    detail = await get_group_workflow_detail(rbac_session, admin, group_id=group.id, flow_id=flow.id)
    messages = await get_group_workflow_messages(rbac_session, admin, group_id=group.id, flow_id=flow.id)
    logs = await get_group_workflow_logs(rbac_session, admin, group_id=group.id, flow_id=flow.id)
    history = await get_group_workflow_history(rbac_session, admin, group_id=group.id, flow_id=flow.id)
    project = await get_group_workflow_project(rbac_session, admin, group_id=group.id, flow_id=flow.id)

    assert detail.workflow.data == {"api_key": "******"}
    assert messages[0]["content_blocks"][0]["contents"][0]["data"] == {"api_key": "******"}
    assert logs[0]["inputs"] == {"api_key": "******"}
    assert logs[0]["outputs"] == {"token": "******"}
    assert history[0]["data"] == {"api_key": "******"}
    assert project["id"] == folder.id
    assert project["name"] == folder.name
    assert project["auth_settings"] == {"api_key": "******"}

    audit_actions = (await rbac_session.exec(select(RbacAuditLog.action))).all()
    assert audit_actions.count(ADMIN_VIEWED_WORKFLOW) == EXPECTED_WORKFLOW_AUDIT_COUNT
    assert ADMIN_VIEWED_WORKFLOW_MESSAGES in audit_actions
    assert ADMIN_VIEWED_WORKFLOW_LOGS in audit_actions
    assert ADMIN_VIEWED_WORKFLOW_HISTORY in audit_actions


@pytest.mark.asyncio
async def test_owner_reads_keep_secrets_and_do_not_write_cross_user_audit(rbac_session: AsyncSession) -> None:
    owner = await create_user(rbac_session, "owner")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    flow = await create_flow(rbac_session, owner, data={"api_key": "owner-secret"})
    await assign_flow(rbac_session, group, flow, owner)

    detail = await get_group_workflow_detail(rbac_session, owner, group_id=group.id, flow_id=flow.id)

    assert detail.workflow.data == {"api_key": "owner-secret"}
    audit_actions = (await rbac_session.exec(select(RbacAuditLog.action))).all()
    assert ADMIN_VIEWED_WORKFLOW not in audit_actions


@pytest.mark.asyncio
async def test_disabled_group_blocks_all_workflow_read_services_without_audit(rbac_session: AsyncSession) -> None:
    owner = await create_user(rbac_session, "disabled-owner")
    admin = await create_user(rbac_session, "disabled-admin")
    superuser = await create_user(rbac_session, "disabled-superuser", superuser=True)
    group = await create_group(rbac_session, owner, enabled=False)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, admin, ROLE_ADMIN)
    flow = await create_flow(rbac_session, owner, data={"api_key": "owner-secret"})
    unassigned_flow = await create_flow(rbac_session, owner, data={"api_key": "unassigned-secret"})
    await assign_flow(rbac_session, group, flow, owner)

    with pytest.raises(PermissionError, match="Disabled groups cannot be used to read workflows"):
        await get_group_workflow_detail(rbac_session, owner, group_id=group.id, flow_id=unassigned_flow.id)

    message = MessageTable(
        flow_id=flow.id,
        sender="User",
        sender_name="Owner",
        session_id=str(flow.id),
        text="hello",
        files=[],
        content_blocks=[{"title": "Sensitive", "contents": [{"type": "json", "data": {"api_key": "secret"}}]}],
        properties={},
    )
    transaction = TransactionTable(
        flow_id=flow.id,
        vertex_id="vertex",
        status="success",
        inputs={"api_key": "input-secret"},
        outputs={"token": "output-secret"},
    )
    version = FlowVersion(flow_id=flow.id, user_id=owner.id, data={"api_key": "version-secret"}, version_number=1)
    rbac_session.add(message)
    rbac_session.add(transaction)
    rbac_session.add(version)
    await rbac_session.commit()

    workflow_read_calls = [
        get_group_workflow_detail,
        get_group_workflow_messages,
        get_group_workflow_logs,
        get_group_workflow_history,
        get_group_workflow_project,
    ]

    for actor in (owner, admin, superuser):
        for workflow_read_call in workflow_read_calls:
            with pytest.raises(PermissionError, match="Disabled groups cannot be used to read workflows"):
                await workflow_read_call(rbac_session, actor, group_id=group.id, flow_id=flow.id)

    audit_actions = (await rbac_session.exec(select(RbacAuditLog.action))).all()
    assert ADMIN_VIEWED_WORKFLOW not in audit_actions
    assert ADMIN_VIEWED_WORKFLOW_MESSAGES not in audit_actions
    assert ADMIN_VIEWED_WORKFLOW_LOGS not in audit_actions
    assert ADMIN_VIEWED_WORKFLOW_HISTORY not in audit_actions


@pytest.mark.asyncio
async def test_disabled_group_workflow_read_endpoints_return_403_without_audit(rbac_session: AsyncSession) -> None:
    owner = await create_user(rbac_session, "disabled-endpoint-owner")
    admin = await create_user(rbac_session, "disabled-endpoint-admin")
    superuser = await create_user(rbac_session, "disabled-endpoint-superuser", superuser=True)
    group = await create_group(rbac_session, owner, enabled=False)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, admin, ROLE_ADMIN)
    flow = await create_flow(rbac_session, owner, data={"api_key": "owner-secret"})
    await assign_flow(rbac_session, group, flow, owner)

    endpoint_paths = [
        f"/groups/{group.id}/workflows/{flow.id}",
        f"/groups/{group.id}/workflows/{flow.id}/messages",
        f"/groups/{group.id}/workflows/{flow.id}/logs",
        f"/groups/{group.id}/workflows/{flow.id}/history",
        f"/groups/{group.id}/workflows/{flow.id}/project",
    ]

    for actor in (owner, admin, superuser):
        async with _workflow_read_client(rbac_session, actor) as client:
            for endpoint_path in endpoint_paths:
                response = await client.get(endpoint_path)
                assert response.status_code == status.HTTP_403_FORBIDDEN, response.text

    audit_actions = (await rbac_session.exec(select(RbacAuditLog.action))).all()
    assert ADMIN_VIEWED_WORKFLOW not in audit_actions
    assert ADMIN_VIEWED_WORKFLOW_MESSAGES not in audit_actions
    assert ADMIN_VIEWED_WORKFLOW_LOGS not in audit_actions
    assert ADMIN_VIEWED_WORKFLOW_HISTORY not in audit_actions
