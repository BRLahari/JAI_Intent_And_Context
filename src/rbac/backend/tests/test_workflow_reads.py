# ruff: noqa: S101
"""Group workflow read service tests."""

from __future__ import annotations

import json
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
from rbac.backend.constants import (
    ACTION_READ,
    ACTION_READ_LINKED,
    ACTION_VIEW_HISTORY,
    ACTION_VIEW_LOGS,
    ACTION_VIEW_MESSAGES,
    DEFAULT_PERMISSION_TEMPLATE,
    OBJECT_PROJECT,
    OBJECT_WORKFLOW,
    ROLE_ADMIN,
    ROLE_OWNER,
    ROLE_USER,
)
from rbac.backend.crud.permissions import set_permission_template
from rbac.backend.models import RbacAuditLog, UserGroup, UserGroupPermission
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
        await rbac_session.refresh(actor)
        return actor

    app.include_router(groups_router)
    app.dependency_overrides[injectable_session_scope] = get_test_session
    app.dependency_overrides[get_current_active_rbac_user] = get_test_user
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        yield client
    app.dependency_overrides.clear()


async def _grant_default_permissions(rbac_session: AsyncSession, group: UserGroup, actor: User) -> None:
    await set_permission_template(
        rbac_session,
        group_id=group.id,
        template=DEFAULT_PERMISSION_TEMPLATE,
        actor_user_id=actor.id,
    )
    await rbac_session.commit()


async def _set_group_permission_enabled(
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
    await _grant_default_permissions(rbac_session, group, owner)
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
    await _grant_default_permissions(rbac_session, group, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, admin, ROLE_ADMIN)
    folder = Folder(name="Only This Project", user_id=owner.id, auth_settings={"api_key": "folder-secret"})
    rbac_session.add(folder)
    await rbac_session.commit()
    await rbac_session.refresh(folder)
    langflow_template_payload = {
        "nodes": [
            {
                "data": {
                    "node": {
                        "template": {
                            "openai_api_key": {
                                "name": "OPENAI_API_KEY",
                                "display_name": "OpenAI API Key",
                                "value": "sk-live",
                                "password": True,
                                "load_from_db": True,
                            },
                            "plain_input": {"name": "plain_input", "value": "visible", "password": False},
                        }
                    }
                }
            }
        ]
    }
    flow = await create_flow(rbac_session, owner, data=langflow_template_payload)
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
        content_blocks=[{"title": "Sensitive", "contents": [{"type": "json", "data": langflow_template_payload}]}],
        properties={"control": {"value": "visible"}},
        session_metadata={"nodes": langflow_template_payload["nodes"], "api_key": "message-meta-secret"},
    )
    transaction = TransactionTable(
        flow_id=flow.id,
        vertex_id="vertex",
        status="success",
        inputs=langflow_template_payload,
        outputs=langflow_template_payload,
    )
    version = FlowVersion(
        flow_id=flow.id,
        user_id=owner.id,
        data=langflow_template_payload,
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

    assert detail.workflow.data["nodes"][0]["data"]["node"]["template"]["openai_api_key"] == {
        "name": "OPENAI_API_KEY",
        "display_name": "OpenAI API Key",
        "value": "******",
        "password": True,
        "load_from_db": True,
    }
    assert detail.workflow.data["nodes"][0]["data"]["node"]["template"]["plain_input"] == {
        "name": "plain_input",
        "value": "visible",
        "password": False,
    }
    assert "sk-live" not in json.dumps(detail.workflow.data)
    message_template = messages[0]["content_blocks"][0]["contents"][0]["data"]["nodes"][0]["data"]["node"]["template"]
    assert message_template["openai_api_key"]["value"] == "******"
    assert message_template["openai_api_key"]["name"] == "OPENAI_API_KEY"
    assert message_template["openai_api_key"]["password"] is True
    assert message_template["plain_input"]["value"] == "visible"
    assert messages[0]["properties"]["control"] == {"value": "visible"}
    assert (
        messages[0]["session_metadata"]["nodes"][0]["data"]["node"]["template"]["openai_api_key"]["value"] == "******"
    )
    assert messages[0]["session_metadata"]["api_key"] == "******"
    assert "message-meta-secret" not in json.dumps(messages, default=str)
    assert "sk-live" not in json.dumps(logs[0]["inputs"])
    assert "sk-live" not in json.dumps(logs[0]["outputs"])
    assert history[0]["data"]["nodes"][0]["data"]["node"]["template"]["openai_api_key"]["value"] == "******"
    assert history[0]["data"]["nodes"][0]["data"]["node"]["template"]["plain_input"]["value"] == "visible"
    assert "sk-live" not in json.dumps(messages, default=str)
    assert "sk-live" not in json.dumps(logs, default=str)
    assert "sk-live" not in json.dumps(history, default=str)
    assert project["id"] == folder.id
    assert project["name"] == folder.name
    assert project["auth_settings"] == {"api_key": "******"}

    audit_actions = (await rbac_session.exec(select(RbacAuditLog.action))).all()
    assert audit_actions.count(ADMIN_VIEWED_WORKFLOW) == EXPECTED_WORKFLOW_AUDIT_COUNT
    assert ADMIN_VIEWED_WORKFLOW_MESSAGES in audit_actions
    assert ADMIN_VIEWED_WORKFLOW_LOGS in audit_actions
    assert ADMIN_VIEWED_WORKFLOW_HISTORY in audit_actions


@pytest.mark.asyncio
async def test_group_workflow_list_sanitizes_cross_user_data_and_owner_only_flows_remain_hidden(
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "list-owner")
    admin = await create_user(rbac_session, "list-admin")
    group = await create_group(rbac_session, owner)
    await _grant_default_permissions(rbac_session, group, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, admin, ROLE_ADMIN)
    assigned_flow = await create_flow(
        rbac_session,
        owner,
        data={
            "nodes": [
                {
                    "data": {
                        "node": {
                            "template": {
                                "openai_api_key": {
                                    "name": "OPENAI_API_KEY",
                                    "value": "sk-assigned-list",
                                    "password": True,
                                }
                            }
                        }
                    }
                }
            ]
        },
    )
    owner_only_flow = await create_flow(rbac_session, owner, data={"api_key": "owner-only-secret"})
    await assign_flow(rbac_session, group, assigned_flow, owner)
    group_id = group.id
    assigned_flow_id = assigned_flow.id
    owner_only_flow_id = owner_only_flow.id

    async with _workflow_read_client(rbac_session, admin) as client:
        list_response = await client.get(f"/groups/{group_id}/workflows")
        detail_response = await client.get(f"/groups/{group_id}/workflows/{assigned_flow_id}")
        owner_only_response = await client.get(f"/groups/{group_id}/workflows/{owner_only_flow_id}")

    assert list_response.status_code == status.HTTP_200_OK, list_response.text
    workflows = list_response.json()
    assert [item["workflow"]["id"] for item in workflows] == [str(assigned_flow_id)]
    template = workflows[0]["workflow"]["data"]["nodes"][0]["data"]["node"]["template"]
    assert template["openai_api_key"]["value"] == "******"
    assert "sk-assigned-list" not in json.dumps(workflows)
    assert "owner-only-secret" not in json.dumps(workflows)

    assert detail_response.status_code == status.HTTP_200_OK, detail_response.text
    assert "sk-assigned-list" not in detail_response.text
    assert owner_only_response.status_code == status.HTTP_404_NOT_FOUND, owner_only_response.text


@pytest.mark.asyncio
async def test_group_workflow_list_enforces_workflow_read_permission_and_assignment_boundary(
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "list-permission-owner")
    admin = await create_user(rbac_session, "list-permission-admin")
    superuser = await create_user(rbac_session, "list-permission-superuser", superuser=True)
    outsider = await create_user(rbac_session, "list-permission-outsider")
    group = await create_group(rbac_session, owner)
    await _grant_default_permissions(rbac_session, group, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, admin, ROLE_ADMIN)

    assigned_flow = await create_flow(rbac_session, owner, data={"api_key": "assigned-secret"})
    owner_only_flow = await create_flow(rbac_session, owner, data={"api_key": "owner-only-secret"})
    unassigned_flow = await create_flow(rbac_session, outsider, data={"api_key": "unassigned-secret"})
    await assign_flow(rbac_session, group, assigned_flow, owner)

    endpoint_path = f"/groups/{group.id}/workflows"
    await _set_group_permission_enabled(rbac_session, group, OBJECT_WORKFLOW, ACTION_READ, is_enabled=False)

    for actor in (owner, admin):
        await rbac_session.refresh(actor)
        async with _workflow_read_client(rbac_session, actor) as client:
            response = await client.get(endpoint_path)
            assert response.status_code == status.HTTP_403_FORBIDDEN, response.text

    await rbac_session.refresh(superuser)
    async with _workflow_read_client(rbac_session, superuser) as client:
        superuser_response = await client.get(endpoint_path)

    assert superuser_response.status_code == status.HTTP_200_OK, superuser_response.text
    superuser_workflows = superuser_response.json()
    assert [item["workflow"]["id"] for item in superuser_workflows] == [str(assigned_flow.id)]
    assert str(owner_only_flow.id) not in json.dumps(superuser_workflows)
    assert str(unassigned_flow.id) not in json.dumps(superuser_workflows)
    assert "owner-only-secret" not in json.dumps(superuser_workflows)
    assert "unassigned-secret" not in json.dumps(superuser_workflows)

    await _set_group_permission_enabled(rbac_session, group, OBJECT_WORKFLOW, ACTION_READ, is_enabled=True)

    for actor in (owner, admin):
        await rbac_session.refresh(actor)
        async with _workflow_read_client(rbac_session, actor) as client:
            response = await client.get(endpoint_path)
            assert response.status_code == status.HTTP_200_OK, response.text
            workflows = response.json()
            assert [item["workflow"]["id"] for item in workflows] == [str(assigned_flow.id)]
            assert str(owner_only_flow.id) not in json.dumps(workflows)
            assert str(unassigned_flow.id) not in json.dumps(workflows)
            assert "owner-only-secret" not in json.dumps(workflows)
            assert "unassigned-secret" not in json.dumps(workflows)


@pytest.mark.asyncio
async def test_owner_reads_keep_secrets_and_do_not_write_cross_user_audit(rbac_session: AsyncSession) -> None:
    owner = await create_user(rbac_session, "owner")
    group = await create_group(rbac_session, owner)
    await _grant_default_permissions(rbac_session, group, owner)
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
    await _grant_default_permissions(rbac_session, group, owner)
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
    await _grant_default_permissions(rbac_session, group, owner)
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


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("endpoint_suffix", "object_type", "action"),
    [
        ("", OBJECT_WORKFLOW, ACTION_READ),
        ("/messages", OBJECT_WORKFLOW, ACTION_VIEW_MESSAGES),
        ("/logs", OBJECT_WORKFLOW, ACTION_VIEW_LOGS),
        ("/history", OBJECT_WORKFLOW, ACTION_VIEW_HISTORY),
        ("/project", OBJECT_PROJECT, ACTION_READ_LINKED),
    ],
)
async def test_group_workflow_read_endpoints_enforce_resource_permissions(
    rbac_session: AsyncSession,
    endpoint_suffix: str,
    object_type: str,
    action: str,
) -> None:
    owner = await create_user(rbac_session, f"permission-endpoint-owner-{action}")
    admin = await create_user(rbac_session, f"permission-endpoint-admin-{action}")
    superuser = await create_user(rbac_session, f"permission-endpoint-superuser-{action}", superuser=True)
    group = await create_group(rbac_session, owner)
    await _grant_default_permissions(rbac_session, group, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, admin, ROLE_ADMIN)
    flow = await create_flow(rbac_session, owner, data={"nodes": [], "edges": []})
    await assign_flow(rbac_session, group, flow, owner)

    group_id = group.id
    flow_id = flow.id
    endpoint_path = f"/groups/{group_id}/workflows/{flow_id}{endpoint_suffix}"
    await _set_group_permission_enabled(rbac_session, group, object_type, action, is_enabled=False)
    for actor in (owner, admin, superuser):
        await rbac_session.refresh(actor)

    for actor in (owner, admin):
        await rbac_session.refresh(actor)
        async with _workflow_read_client(rbac_session, actor) as client:
            response = await client.get(endpoint_path)
            assert response.status_code == status.HTTP_403_FORBIDDEN, response.text
            unrelated_path = f"/groups/{group_id}/workflows/{flow_id}/project"
            if endpoint_suffix != "/project" and action != ACTION_READ:
                unrelated_response = await client.get(unrelated_path)
                assert unrelated_response.status_code == status.HTTP_200_OK, unrelated_response.text

    await rbac_session.refresh(superuser)
    async with _workflow_read_client(rbac_session, superuser) as client:
        response = await client.get(endpoint_path)
        assert response.status_code == status.HTTP_200_OK, response.text

    await _set_group_permission_enabled(rbac_session, group, object_type, action, is_enabled=True)
    for actor in (owner, admin):
        await rbac_session.refresh(actor)

    for actor in (owner, admin):
        await rbac_session.refresh(actor)
        async with _workflow_read_client(rbac_session, actor) as client:
            response = await client.get(endpoint_path)
            assert response.status_code == status.HTTP_200_OK, response.text
