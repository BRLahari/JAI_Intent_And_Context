# ruff: noqa: S101
"""RBAC group API contract tests."""

from __future__ import annotations

from copy import deepcopy
from datetime import timedelta
from typing import TYPE_CHECKING
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from httpx import ASGITransport, AsyncClient
from langflow.services.auth.service import AuthService
from langflow.services.auth.utils import ACCESS_TOKEN_TYPE, create_token
from langflow.services.database.models.api_key.crud import hash_api_key
from langflow.services.database.models.api_key.model import ApiKey
from langflow.services.database.models.flow.model import AccessTypeEnum, Flow
from langflow.services.database.models.flow_version.model import FlowVersion
from langflow.services.database.models.folder.model import Folder
from langflow.services.database.models.message.model import MessageTable
from langflow.services.database.models.transactions.model import TransactionTable
from lfx.services.deps import injectable_session_scope
from lfx.services.manager import get_service_manager
from lfx.services.schema import ServiceType
from sqlalchemy import inspect as sqlalchemy_inspect
from sqlmodel import select

from rbac.backend.api.deps import get_current_active_rbac_user
from rbac.backend.api.groups import router as groups_router
from rbac.backend.constants import (
    ACTION_READ,
    DISTRIBUTION_MODE_COPY,
    DISTRIBUTION_STATUS_FAILED,
    DISTRIBUTION_STATUS_SKIPPED,
    DISTRIBUTION_STATUS_SUCCESS,
    OBJECT_GROUP,
    RECEIVED_WORKFLOWS_FOLDER_NAME,
    ROLE_ADMIN,
    ROLE_OWNER,
    ROLE_USER,
)
from rbac.backend.crud import distributions as distribution_crud
from rbac.backend.crud import permissions as permission_crud
from rbac.backend.models import (
    FlowDistributionTarget,
    RbacAuditLog,
    UserGroup,
    UserGroupMembership,
    UserGroupPermission,
    WorkflowGroupAssignment,
)
from rbac.backend.services.audit import (
    ADMIN_VIEWED_WORKFLOW,
    ADMIN_VIEWED_WORKFLOW_HISTORY,
    ADMIN_VIEWED_WORKFLOW_LOGS,
    ADMIN_VIEWED_WORKFLOW_MESSAGES,
    PERMISSION_GRANTED,
    PERMISSION_REVOKED,
    WORKFLOW_ASSIGNED_TO_GROUP,
)
from rbac.backend.services.distribution import distribute_workflow
from rbac.backend.tests.fixtures import add_membership, assign_flow, create_flow, create_group, create_user

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from langflow.services.database.models.user.model import User
    from sqlmodel.ext.asyncio.session import AsyncSession

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def _auth_service() -> AsyncGenerator[None, None]:
    """Install the auth service needed by JWT token creation/verification."""
    service_manager = get_service_manager()
    original_factories = service_manager.factories.copy()
    original_services = service_manager.services.copy()
    original_service_classes = service_manager.service_classes.copy()
    original_factory_registered = service_manager.factory_registered
    original_plugins_discovered = service_manager._plugins_discovered  # noqa: SLF001

    service_manager.factories.clear()
    service_manager.services.clear()
    service_manager.service_classes.clear()
    service_manager.factory_registered = False
    service_manager._plugins_discovered = True  # noqa: SLF001
    service_manager.register_service_class(ServiceType.AUTH_SERVICE, AuthService)

    yield

    service_manager.factories = original_factories
    service_manager.services = original_services
    service_manager.service_classes = original_service_classes
    service_manager.factory_registered = original_factory_registered
    service_manager._plugins_discovered = original_plugins_discovered  # noqa: SLF001


@pytest.fixture
async def rbac_api_client(rbac_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """Expose the RBAC group router against the isolated RBAC session."""
    app = FastAPI()

    async def get_test_session() -> AsyncGenerator[AsyncSession, None]:
        yield rbac_session

    app.include_router(groups_router)
    app.dependency_overrides[injectable_session_scope] = get_test_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        yield client
    app.dependency_overrides.clear()


def entity_id(model: object) -> UUID:
    return sqlalchemy_inspect(model).identity[0]


def auth_token(user: User, *, token_type: str = ACCESS_TOKEN_TYPE) -> str:
    return create_token(
        {"sub": str(entity_id(user)), "type": token_type},
        expires_delta=timedelta(minutes=5),
    )


def auth_headers(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {auth_token(user)}"}


def auth_cookies(user: User) -> dict[str, str]:
    return {"access_token_lf": auth_token(user)}


def route_depends_on(dependant, dependency) -> bool:
    return dependant.call is dependency or any(route_depends_on(child, dependency) for child in dependant.dependencies)


def role_name(membership_payload: dict) -> str:
    role = membership_payload["role"]
    return role["name"] if isinstance(role, dict) else role


def flow_integrity_snapshot(flow: Flow) -> dict[str, object]:
    return {
        "id": entity_id(flow),
        "user_id": flow.user_id,
        "data": deepcopy(flow.data),
        "persistent": sqlalchemy_inspect(flow).persistent,
        "deleted": sqlalchemy_inspect(flow).deleted,
        "detached": sqlalchemy_inspect(flow).detached,
    }


async def assert_flow_integrity_unchanged(session: AsyncSession, flow_id: UUID, expected: dict[str, object]) -> Flow:
    session.expire_all()
    flow = await session.get(Flow, flow_id)
    assert flow is not None
    inspection = sqlalchemy_inspect(flow)
    assert flow.user_id == expected["user_id"]
    assert flow.data == expected["data"]
    assert inspection.persistent is expected["persistent"]
    assert inspection.deleted is expected["deleted"]
    assert inspection.detached is expected["detached"]
    return flow


async def assert_status(response, expected_status: int) -> None:
    assert response.status_code == expected_status, response.text


async def create_test_api_key(rbac_session: AsyncSession, user: User, api_key: str) -> None:
    rbac_session.add(
        ApiKey(
            api_key=api_key,
            api_key_hash=hash_api_key(api_key),
            name="rbac-test-key",
            user_id=entity_id(user),
        )
    )
    await rbac_session.commit()


async def create_api_group(client: AsyncClient, superuser: User, owner: User, name: str = "api-group") -> UUID:
    response = await client.post(
        "/groups",
        headers=auth_headers(superuser),
        json={"name": name, "owner_user_ids": [str(entity_id(owner))]},
    )
    await assert_status(response, 201)
    return UUID(response.json()["id"])


async def set_group_read_permission(
    session: AsyncSession,
    group_id: UUID,
    actor: User,
    *,
    enabled: bool = True,
) -> UserGroupPermission:
    permissions = await permission_crud.set_permission_template(
        session,
        group_id=group_id,
        template=[(OBJECT_GROUP, ACTION_READ)],
        actor_user_id=entity_id(actor),
    )
    permission = permissions[0]
    permission.is_enabled = enabled
    permission.updated_by = entity_id(actor)
    session.add(permission)
    await session.commit()
    await session.refresh(permission)
    return permission


async def test_all_rbac_management_routes_depend_on_session_only_user() -> None:
    unsecured_routes = [
        f"{next(iter(route.methods or []))} {route.path}"
        for route in groups_router.routes
        if isinstance(route, APIRoute) and not route_depends_on(route.dependant, get_current_active_rbac_user)
    ]

    assert unsecured_routes == []


async def test_session_only_allows_cookie_access_token(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    superuser = await create_user(rbac_session, "super", superuser=True)
    owner = await create_user(rbac_session, "owner")
    await create_api_group(rbac_api_client, superuser, owner)

    response = await rbac_api_client.get("/groups", cookies=auth_cookies(superuser))

    await assert_status(response, 200)
    assert len(response.json()) == 1


async def test_session_only_requires_authentication(
    rbac_api_client: AsyncClient,
) -> None:
    response = await rbac_api_client.get("/groups")

    await assert_status(response, 403)


async def test_session_only_rejects_api_key_header_and_query_with_cookie_auth(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    superuser = await create_user(rbac_session, "super", superuser=True)
    owner = await create_user(rbac_session, "owner")
    await create_api_group(rbac_api_client, superuser, owner)
    cookies = auth_cookies(superuser)

    header_response = await rbac_api_client.get("/groups", cookies=cookies, headers={"x-api-key": "api-key-value"})
    query_response = await rbac_api_client.get("/groups", cookies=cookies, params={"x-api-key": "api-key-value"})
    capabilities_header_response = await rbac_api_client.get(
        "/groups/capabilities", cookies=cookies, headers={"x-api-key": "api-key-value"}
    )
    capabilities_query_response = await rbac_api_client.get(
        "/groups/capabilities", cookies=cookies, params={"x-api-key": "api-key-value"}
    )
    session_response = await rbac_api_client.get("/groups", cookies=cookies)

    await assert_status(header_response, 403)
    await assert_status(query_response, 403)
    await assert_status(capabilities_header_response, 403)
    await assert_status(capabilities_query_response, 403)
    await assert_status(session_response, 200)
    assert len(session_response.json()) == 1


@pytest.mark.parametrize(
    ("credential_name", "credential_value"),
    [
        ("Authorization", "Bearer not-a-jwt"),
        ("Authorization", "Bearer {api_key_jwt}"),
        ("Cookie", "not-a-jwt"),
        ("Cookie", "{api_key_jwt}"),
    ],
)
async def test_session_only_rejects_invalid_and_api_key_typed_jwt_credentials(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
    credential_name: str,
    credential_value: str,
) -> None:
    superuser = await create_user(rbac_session, "super", superuser=True)
    owner = await create_user(rbac_session, "owner")
    await create_api_group(rbac_api_client, superuser, owner)
    api_key_jwt = auth_token(superuser, token_type="api_key")  # noqa: S106
    resolved_value = credential_value.format(api_key_jwt=api_key_jwt)
    headers = {credential_name: resolved_value} if credential_name == "Authorization" else {}
    cookies = {"access_token_lf": resolved_value} if credential_name == "Cookie" else {}

    response = await rbac_api_client.get("/groups", headers=headers, cookies=cookies)

    await assert_status(response, 401)


async def test_session_only_rejects_invalid_jwt_before_api_key_fallback(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    superuser = await create_user(rbac_session, "super", superuser=True)
    owner = await create_user(rbac_session, "owner")
    await create_api_group(rbac_api_client, superuser, owner)
    api_key = "sk-valid-rbac-test-key"
    await create_test_api_key(rbac_session, superuser, api_key)

    response = await rbac_api_client.get(
        "/groups",
        headers={"Authorization": "Bearer not-a-jwt", "x-api-key": api_key},
    )

    await assert_status(response, 403)


async def test_group_crud_superuser_and_manager_visibility(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    superuser = await create_user(rbac_session, "super", superuser=True)
    owner = await create_user(rbac_session, "owner")
    admin = await create_user(rbac_session, "admin")
    outsider_owner = await create_user(rbac_session, "outsider-owner")
    group_id = await create_api_group(rbac_api_client, superuser, owner, name="managed-by-owner")
    other_group_id = await create_api_group(rbac_api_client, superuser, outsider_owner, name="not-managed")

    response = await rbac_api_client.post(
        f"/groups/{group_id}/members",
        headers=auth_headers(superuser),
        json={"user_id": str(entity_id(admin)), "role": ROLE_ADMIN},
    )
    await assert_status(response, 201)

    super_list = await rbac_api_client.get("/groups", headers=auth_headers(superuser))
    owner_list = await rbac_api_client.get("/groups", headers=auth_headers(owner))
    admin_list = await rbac_api_client.get("/groups", headers=auth_headers(admin))
    owner_detail = await rbac_api_client.get(f"/groups/{group_id}", headers=auth_headers(owner))
    admin_detail = await rbac_api_client.get(f"/groups/{group_id}", headers=auth_headers(admin))
    owner_other_detail = await rbac_api_client.get(f"/groups/{other_group_id}", headers=auth_headers(owner))

    await assert_status(super_list, 200)
    await assert_status(owner_list, 200)
    await assert_status(admin_list, 200)
    await assert_status(owner_detail, 200)
    await assert_status(admin_detail, 200)
    await assert_status(owner_other_detail, 403)
    assert {item["id"] for item in super_list.json()} == {str(group_id), str(other_group_id)}
    assert [item["id"] for item in owner_list.json()] == [str(group_id)]
    assert [item["id"] for item in admin_list.json()] == [str(group_id)]

    denied_create = await rbac_api_client.post(
        "/groups",
        headers=auth_headers(owner),
        json={"name": "owner-create-denied", "owner_user_ids": [str(entity_id(owner))]},
    )
    patch_response = await rbac_api_client.patch(
        f"/groups/{group_id}", headers=auth_headers(superuser), json={"description": "updated"}
    )
    denied_patch = await rbac_api_client.patch(
        f"/groups/{group_id}", headers=auth_headers(admin), json={"description": "denied"}
    )
    denied_delete = await rbac_api_client.delete(f"/groups/{group_id}", headers=auth_headers(owner))
    delete_response = await rbac_api_client.delete(f"/groups/{group_id}", headers=auth_headers(superuser))

    await assert_status(denied_create, 403)
    await assert_status(patch_response, 200)
    await assert_status(denied_patch, 403)
    await assert_status(denied_delete, 403)
    await assert_status(delete_response, 204)


async def test_create_group_response_includes_owner_count(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    superuser = await create_user(rbac_session, "counts-create-super", superuser=True)
    owner = await create_user(rbac_session, "counts-create-owner")

    response = await rbac_api_client.post(
        "/groups",
        headers=auth_headers(superuser),
        json={"name": "counts-create-group", "owner_user_ids": [str(entity_id(owner))]},
    )

    await assert_status(response, 201)
    payload = response.json()
    assert payload["owner_count"] == 1
    assert payload["admin_count"] == 0
    assert payload["member_count"] == 0
    assert payload["workflow_count"] == 0


async def test_group_detail_counts_active_members_by_role(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    superuser = await create_user(rbac_session, "counts-detail-super", superuser=True)
    owner = await create_user(rbac_session, "counts-detail-owner")
    admin = await create_user(rbac_session, "counts-detail-admin")
    user = await create_user(rbac_session, "counts-detail-user")
    group_id = await create_api_group(rbac_api_client, superuser, owner, name="counts-detail-group")

    admin_response = await rbac_api_client.post(
        f"/groups/{group_id}/members",
        headers=auth_headers(superuser),
        json={"user_id": str(entity_id(admin)), "role": ROLE_ADMIN},
    )
    user_response = await rbac_api_client.post(
        f"/groups/{group_id}/members",
        headers=auth_headers(superuser),
        json={"user_id": str(entity_id(user)), "role": ROLE_USER},
    )
    detail_response = await rbac_api_client.get(f"/groups/{group_id}", headers=auth_headers(superuser))

    await assert_status(admin_response, 201)
    await assert_status(user_response, 201)
    await assert_status(detail_response, 200)
    payload = detail_response.json()
    assert payload["owner_count"] == 1
    assert payload["admin_count"] == 1
    assert payload["member_count"] == 1


async def test_group_detail_counts_active_workflow_assignments(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    superuser = await create_user(rbac_session, "counts-workflow-super", superuser=True)
    owner = await create_user(rbac_session, "counts-workflow-owner")
    flow = await create_flow(rbac_session, superuser, name="counts-workflow-flow")
    group_id = await create_api_group(rbac_api_client, superuser, owner, name="counts-workflow-group")

    assign_response = await rbac_api_client.post(
        f"/groups/{group_id}/workflows/{entity_id(flow)}/assign",
        headers=auth_headers(superuser),
    )
    detail_response = await rbac_api_client.get(f"/groups/{group_id}", headers=auth_headers(superuser))

    await assert_status(assign_response, 201)
    await assert_status(detail_response, 200)
    assert detail_response.json()["workflow_count"] == 1


async def test_group_counts_exclude_inactive_members_and_assignments(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    superuser = await create_user(rbac_session, "counts-inactive-super", superuser=True)
    owner = await create_user(rbac_session, "counts-inactive-owner")
    inactive_admin = await create_user(rbac_session, "counts-inactive-admin")
    inactive_user = await create_user(rbac_session, "counts-inactive-user")
    group = await create_group(rbac_session, owner, name="counts-inactive-group")
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, inactive_admin, ROLE_ADMIN, active=False)
    await add_membership(rbac_session, group, inactive_user, ROLE_USER, active=False)
    flow = await create_flow(rbac_session, owner, name="counts-inactive-flow")
    assignment = await assign_flow(rbac_session, group, flow, owner)
    assignment.is_active = False
    assignment.removed_by = entity_id(owner)
    rbac_session.add(assignment)
    await rbac_session.commit()

    detail_response = await rbac_api_client.get(f"/groups/{entity_id(group)}", headers=auth_headers(superuser))
    list_response = await rbac_api_client.get("/groups", headers=auth_headers(superuser))

    await assert_status(detail_response, 200)
    await assert_status(list_response, 200)
    detail_payload = detail_response.json()
    listed_payload = {item["id"]: item for item in list_response.json()}[str(entity_id(group))]
    assert detail_payload["owner_count"] == 1
    assert detail_payload["admin_count"] == 0
    assert detail_payload["member_count"] == 0
    assert detail_payload["workflow_count"] == 0
    assert listed_payload["owner_count"] == 1
    assert listed_payload["admin_count"] == 0
    assert listed_payload["member_count"] == 0
    assert listed_payload["workflow_count"] == 0


@pytest.mark.parametrize("membership_role", [ROLE_OWNER, ROLE_ADMIN])
async def test_group_detail_includes_current_user_role_fields_for_frontend_guard(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
    membership_role: str,
) -> None:
    creator = await create_user(rbac_session, f"detail-role-creator-{membership_role.lower()}")
    member = await create_user(rbac_session, f"detail-role-{membership_role.lower()}")
    group = await create_group(rbac_session, creator, name=f"detail-{membership_role.lower()}-role-fields")
    await add_membership(rbac_session, group, member, membership_role)
    await set_group_read_permission(rbac_session, entity_id(group), creator)

    detail_response = await rbac_api_client.get(f"/groups/{entity_id(group)}", headers=auth_headers(member))
    list_response = await rbac_api_client.get("/groups", headers=auth_headers(member))

    await assert_status(detail_response, 200)
    await assert_status(list_response, 200)
    detail_payload = detail_response.json()
    [list_payload] = list_response.json()
    assert detail_payload["current_user_role"] == membership_role
    assert detail_payload["membership_role"] == membership_role
    assert list_payload["current_user_role"] == detail_payload["current_user_role"]
    assert list_payload["membership_role"] == detail_payload["membership_role"]


async def test_group_detail_superuser_role_fields_use_active_membership_only(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    superuser = await create_user(rbac_session, "detail-role-super", superuser=True)
    owner = await create_user(rbac_session, "detail-role-owner")
    active_group = await create_group(rbac_session, owner, name="detail-super-active-role-fields")
    unrelated_group = await create_group(rbac_session, owner, name="detail-super-unrelated-role-fields")
    await add_membership(rbac_session, active_group, superuser, ROLE_ADMIN)

    active_response = await rbac_api_client.get(f"/groups/{entity_id(active_group)}", headers=auth_headers(superuser))
    unrelated_response = await rbac_api_client.get(
        f"/groups/{entity_id(unrelated_group)}", headers=auth_headers(superuser)
    )

    await assert_status(active_response, 200)
    await assert_status(unrelated_response, 200)
    assert active_response.json()["current_user_role"] == ROLE_ADMIN
    assert active_response.json()["membership_role"] == ROLE_ADMIN
    assert unrelated_response.json()["current_user_role"] is None
    assert unrelated_response.json()["membership_role"] is None


async def test_list_groups_rejects_plain_user_memberships_without_group_page_capability(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "list-owner")
    user = await create_user(rbac_session, "list-user")
    group = await create_group(rbac_session, owner, name="plain-user-list-forbidden")
    await add_membership(rbac_session, group, user, ROLE_USER)
    await set_group_read_permission(rbac_session, entity_id(group), owner)

    response = await rbac_api_client.get("/groups", headers=auth_headers(user))
    capabilities_response = await rbac_api_client.get("/groups/capabilities", headers=auth_headers(user))

    await assert_status(response, 403)
    await assert_status(capabilities_response, 200)
    assert capabilities_response.json() == {
        "can_access_group_page": False,
        "is_superuser": False,
        "managed_group_count": 0,
        "roles": [],
    }


async def test_list_groups_returns_owner_memberships(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "list-owner")
    group = await create_group(rbac_session, owner, name="owner-list-visible")
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await set_group_read_permission(rbac_session, entity_id(group), owner)

    response = await rbac_api_client.get("/groups", headers=auth_headers(owner))

    await assert_status(response, 200)
    assert [item["id"] for item in response.json()] == [str(entity_id(group))]


async def test_list_groups_returns_admin_memberships(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "list-owner")
    admin = await create_user(rbac_session, "list-admin")
    group = await create_group(rbac_session, owner, name="admin-list-visible")
    await add_membership(rbac_session, group, admin, ROLE_ADMIN)
    await set_group_read_permission(rbac_session, entity_id(group), owner)

    response = await rbac_api_client.get("/groups", headers=auth_headers(admin))

    await assert_status(response, 200)
    assert [item["id"] for item in response.json()] == [str(entity_id(group))]


@pytest.mark.parametrize("membership_role", [ROLE_OWNER, ROLE_ADMIN])
async def test_list_groups_includes_current_user_role_fields_for_frontend_guard(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
    membership_role: str,
) -> None:
    creator = await create_user(rbac_session, "role-field-creator")
    member = await create_user(rbac_session, f"role-field-{membership_role.lower()}")
    group = await create_group(rbac_session, creator, name=f"{membership_role.lower()}-role-fields")
    await add_membership(rbac_session, group, member, membership_role)

    response = await rbac_api_client.get("/groups", headers=auth_headers(member))

    await assert_status(response, 200)
    [group_payload] = response.json()
    assert group_payload["id"] == str(entity_id(group))
    assert group_payload["current_user_role"] == membership_role
    assert group_payload["membership_role"] == membership_role


async def test_list_groups_superuser_role_fields_use_active_membership_only(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    superuser = await create_user(rbac_session, "role-field-super", superuser=True)
    owner = await create_user(rbac_session, "role-field-owner")
    active_group = await create_group(rbac_session, owner, name="super-active-role-fields")
    inactive_group = await create_group(rbac_session, owner, name="super-inactive-role-fields")
    unrelated_group = await create_group(rbac_session, owner, name="super-unrelated-role-fields")
    await add_membership(rbac_session, active_group, superuser, ROLE_ADMIN)
    await add_membership(rbac_session, inactive_group, superuser, ROLE_OWNER, active=False)

    response = await rbac_api_client.get("/groups", headers=auth_headers(superuser))

    await assert_status(response, 200)
    groups_by_id = {item["id"]: item for item in response.json()}
    assert groups_by_id[str(entity_id(active_group))]["current_user_role"] == ROLE_ADMIN
    assert groups_by_id[str(entity_id(active_group))]["membership_role"] == ROLE_ADMIN
    assert groups_by_id[str(entity_id(inactive_group))]["current_user_role"] is None
    assert groups_by_id[str(entity_id(inactive_group))]["membership_role"] is None
    assert groups_by_id[str(entity_id(unrelated_group))]["current_user_role"] is None
    assert groups_by_id[str(entity_id(unrelated_group))]["membership_role"] is None


async def test_list_groups_non_superuser_include_disabled_returns_403(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "list-owner")
    disabled_group = await create_group(rbac_session, owner, enabled=False, name="owner-disabled-hidden")
    await add_membership(rbac_session, disabled_group, owner, ROLE_OWNER)
    await set_group_read_permission(rbac_session, entity_id(disabled_group), owner)

    response = await rbac_api_client.get(
        "/groups",
        headers=auth_headers(owner),
        params={"include_disabled": "true"},
    )

    await assert_status(response, 403)


async def test_list_groups_superuser_include_disabled_returns_disabled_groups(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    superuser = await create_user(rbac_session, "list-super", superuser=True)
    owner = await create_user(rbac_session, "list-owner")
    disabled_group = await create_group(rbac_session, owner, enabled=False, name="super-disabled-visible")

    response = await rbac_api_client.get(
        "/groups",
        headers=auth_headers(superuser),
        params={"include_disabled": "true"},
    )

    await assert_status(response, 200)
    assert [item["id"] for item in response.json()] == [str(entity_id(disabled_group))]


async def test_group_page_capabilities_superuser_can_access(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    superuser = await create_user(rbac_session, "capability-super", superuser=True)
    creator = await create_user(rbac_session, "capability-super-creator")
    await create_group(rbac_session, creator, name="capability-super-group")

    response = await rbac_api_client.get("/groups/capabilities", headers=auth_headers(superuser))

    await assert_status(response, 200)
    assert response.json() == {
        "can_access_group_page": True,
        "is_superuser": True,
        "managed_group_count": 1,
        "roles": ["SUPERUSER"],
    }


@pytest.mark.parametrize("membership_role", [ROLE_OWNER, ROLE_ADMIN])
async def test_group_page_capabilities_owner_and_admin_can_access(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
    membership_role: str,
) -> None:
    creator = await create_user(rbac_session, f"capability-{membership_role.lower()}-creator")
    member = await create_user(rbac_session, f"capability-{membership_role.lower()}-member")
    group = await create_group(rbac_session, creator, name=f"capability-{membership_role.lower()}-group")
    await add_membership(rbac_session, group, member, membership_role)
    await set_group_read_permission(rbac_session, entity_id(group), creator, enabled=True)

    response = await rbac_api_client.get("/groups/capabilities", headers=auth_headers(member))

    await assert_status(response, 200)
    assert response.json() == {
        "can_access_group_page": True,
        "is_superuser": False,
        "managed_group_count": 1,
        "roles": [membership_role],
    }


@pytest.mark.parametrize("membership_role", [ROLE_OWNER, ROLE_ADMIN])
async def test_group_page_capabilities_owner_and_admin_with_disabled_group_read_are_denied(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
    membership_role: str,
) -> None:
    creator = await create_user(rbac_session, f"capability-disabled-read-{membership_role.lower()}-creator")
    member = await create_user(rbac_session, f"capability-disabled-read-{membership_role.lower()}-member")
    group = await create_group(rbac_session, creator, name=f"capability-disabled-read-{membership_role.lower()}-group")
    await add_membership(rbac_session, group, member, membership_role)
    await set_group_read_permission(rbac_session, entity_id(group), creator, enabled=False)

    response = await rbac_api_client.get("/groups/capabilities", headers=auth_headers(member))

    await assert_status(response, 200)
    assert response.json() == {
        "can_access_group_page": False,
        "is_superuser": False,
        "managed_group_count": 0,
        "roles": [],
    }


@pytest.mark.parametrize(
    ("membership_role", "has_group", "group_enabled"),
    [
        (ROLE_USER, True, True),
        (None, False, True),
        (ROLE_OWNER, True, False),
    ],
)
async def test_group_page_capabilities_denies_user_no_group_and_disabled_group_owner(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
    membership_role: str | None,
    has_group: bool,  # noqa: FBT001 - values are supplied by pytest parametrization
    group_enabled: bool,  # noqa: FBT001 - values are supplied by pytest parametrization
) -> None:
    creator = await create_user(rbac_session, "capability-denied-creator")
    member = await create_user(rbac_session, f"capability-denied-member-{membership_role or 'none'}")
    if has_group:
        group = await create_group(rbac_session, creator, enabled=group_enabled)
        await add_membership(rbac_session, group, member, membership_role or ROLE_USER)

    response = await rbac_api_client.get("/groups/capabilities", headers=auth_headers(member))

    await assert_status(response, 200)
    assert response.json() == {
        "can_access_group_page": False,
        "is_superuser": False,
        "managed_group_count": 0,
        "roles": [],
    }


async def test_role_user_member_cannot_access_group_page_apis(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "page-owner")
    user = await create_user(rbac_session, "page-user")
    group = await create_group(rbac_session, owner, name="user-page-denied")
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, user, ROLE_USER)
    source_flow = await create_flow(rbac_session, owner, name="Page API Flow")
    await assign_flow(rbac_session, group, source_flow, owner)
    distribution = await distribution_crud.create_distribution(
        rbac_session,
        source_flow_id=entity_id(source_flow),
        source_owner_id=entity_id(owner),
        group_id=entity_id(group),
        distributed_by=entity_id(owner),
        mode=DISTRIBUTION_MODE_COPY,
    )
    await rbac_session.commit()

    denied_requests = [
        ("GET", f"/groups/{entity_id(group)}"),
        ("GET", f"/groups/{entity_id(group)}/members"),
        ("GET", f"/groups/{entity_id(group)}/permissions"),
        ("GET", f"/groups/{entity_id(group)}/workflows"),
        ("GET", f"/groups/{entity_id(group)}/distributions"),
        ("GET", f"/groups/{entity_id(group)}/distributions/{entity_id(distribution)}"),
        ("GET", f"/groups/{entity_id(group)}/audit"),
    ]

    for method, path in denied_requests:
        response = await rbac_api_client.request(method, path, headers=auth_headers(user))
        await assert_status(response, 403)


async def test_owner_admin_without_group_read_cannot_access_group_page_apis(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    superuser = await create_user(rbac_session, "read-disabled-super", superuser=True)
    owner = await create_user(rbac_session, "read-disabled-owner")
    admin = await create_user(rbac_session, "read-disabled-admin")
    group_id = await create_api_group(rbac_api_client, superuser, owner, name="group-read-disabled")
    add_admin = await rbac_api_client.post(
        f"/groups/{group_id}/members",
        headers=auth_headers(superuser),
        json={"user_id": str(entity_id(admin)), "role": ROLE_ADMIN},
    )
    await assert_status(add_admin, 201)
    group = await rbac_session.get(UserGroup, group_id)
    assert group is not None
    source_flow = await create_flow(rbac_session, owner, name="Group Read Disabled Flow")
    await assign_flow(rbac_session, group, source_flow, owner)
    distribution = await distribution_crud.create_distribution(
        rbac_session,
        source_flow_id=entity_id(source_flow),
        source_owner_id=entity_id(owner),
        group_id=group_id,
        distributed_by=entity_id(owner),
        mode=DISTRIBUTION_MODE_COPY,
    )
    await set_group_read_permission(rbac_session, group_id, superuser, enabled=False)

    denied_paths = [
        f"/groups/{group_id}",
        f"/groups/{group_id}/members",
        f"/groups/{group_id}/permissions",
        f"/groups/{group_id}/workflows",
        f"/groups/{group_id}/workflows/{entity_id(source_flow)}",
        f"/groups/{group_id}/workflows/{entity_id(source_flow)}/messages",
        f"/groups/{group_id}/workflows/{entity_id(source_flow)}/logs",
        f"/groups/{group_id}/workflows/{entity_id(source_flow)}/history",
        f"/groups/{group_id}/workflows/{entity_id(source_flow)}/project",
        f"/groups/{group_id}/distributions",
        f"/groups/{group_id}/distributions/{entity_id(distribution)}",
        f"/groups/{group_id}/audit",
        "/groups/audit",
    ]

    for actor in (owner, admin):
        list_response = await rbac_api_client.get("/groups", headers=auth_headers(actor))
        await assert_status(list_response, 200)
        assert list_response.json() == []
        for path in denied_paths:
            response = await rbac_api_client.get(path, headers=auth_headers(actor))
            await assert_status(response, 403)

    for path in denied_paths:
        response = await rbac_api_client.get(path, headers=auth_headers(superuser))
        await assert_status(response, 200)


async def test_owner_admin_with_group_read_can_access_group_page_apis(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    superuser = await create_user(rbac_session, "read-enabled-super", superuser=True)
    owner = await create_user(rbac_session, "read-enabled-owner")
    admin = await create_user(rbac_session, "read-enabled-admin")
    group_id = await create_api_group(rbac_api_client, superuser, owner, name="group-read-enabled")
    add_admin = await rbac_api_client.post(
        f"/groups/{group_id}/members",
        headers=auth_headers(superuser),
        json={"user_id": str(entity_id(admin)), "role": ROLE_ADMIN},
    )
    await assert_status(add_admin, 201)
    group = await rbac_session.get(UserGroup, group_id)
    assert group is not None
    source_flow = await create_flow(rbac_session, owner, name="Group Read Enabled Flow")
    await assign_flow(rbac_session, group, source_flow, owner)
    distribution = await distribution_crud.create_distribution(
        rbac_session,
        source_flow_id=entity_id(source_flow),
        source_owner_id=entity_id(owner),
        group_id=group_id,
        distributed_by=entity_id(owner),
        mode=DISTRIBUTION_MODE_COPY,
    )
    await rbac_session.commit()

    allowed_paths = [
        f"/groups/{group_id}",
        f"/groups/{group_id}/members",
        f"/groups/{group_id}/permissions",
        f"/groups/{group_id}/workflows",
        f"/groups/{group_id}/workflows/{entity_id(source_flow)}",
        f"/groups/{group_id}/workflows/{entity_id(source_flow)}/messages",
        f"/groups/{group_id}/workflows/{entity_id(source_flow)}/logs",
        f"/groups/{group_id}/workflows/{entity_id(source_flow)}/history",
        f"/groups/{group_id}/workflows/{entity_id(source_flow)}/project",
        f"/groups/{group_id}/distributions",
        f"/groups/{group_id}/distributions/{entity_id(distribution)}",
        f"/groups/{group_id}/audit",
        "/groups/audit",
    ]

    for actor in (owner, admin):
        list_response = await rbac_api_client.get("/groups", headers=auth_headers(actor))
        await assert_status(list_response, 200)
        assert [item["id"] for item in list_response.json()] == [str(group_id)]
        for path in allowed_paths:
            response = await rbac_api_client.get(path, headers=auth_headers(actor))
            await assert_status(response, 200)


async def test_disabled_group_page_apis_are_hidden_from_non_superusers(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    superuser = await create_user(rbac_session, "disabled-super", superuser=True)
    owner = await create_user(rbac_session, "disabled-owner")
    group = await create_group(rbac_session, owner, enabled=False, name="disabled-api-group")
    await add_membership(rbac_session, group, owner, ROLE_OWNER)

    owner_detail = await rbac_api_client.get(f"/groups/{entity_id(group)}", headers=auth_headers(owner))
    owner_members = await rbac_api_client.get(f"/groups/{entity_id(group)}/members", headers=auth_headers(owner))
    super_detail = await rbac_api_client.get(f"/groups/{entity_id(group)}", headers=auth_headers(superuser))

    await assert_status(owner_detail, 403)
    await assert_status(owner_members, 403)
    await assert_status(super_detail, 200)


async def test_member_crud_boundaries_duplicate_and_owner_protection(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "owner")
    other_owner = await create_user(rbac_session, "other-owner")
    admin = await create_user(rbac_session, "admin")
    user = await create_user(rbac_session, "user")
    added_by_owner = await create_user(rbac_session, "owner-added-user")
    added_by_admin = await create_user(rbac_session, "admin-added-user")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, other_owner, ROLE_OWNER)
    await add_membership(rbac_session, group, admin, ROLE_ADMIN)
    await add_membership(rbac_session, group, user, ROLE_USER)
    admin_target = await create_user(rbac_session, "admin-target")

    owner_add_user = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/members",
        headers=auth_headers(owner),
        json={"user_id": str(entity_id(added_by_owner)), "role": ROLE_USER},
    )
    duplicate = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/members",
        headers=auth_headers(owner),
        json={"user_id": str(entity_id(added_by_owner)), "role": ROLE_USER},
    )
    promote = await rbac_api_client.patch(
        f"/groups/{entity_id(group)}/members/{entity_id(added_by_owner)}/role",
        headers=auth_headers(owner),
        json={"role": ROLE_ADMIN},
    )
    demote = await rbac_api_client.patch(
        f"/groups/{entity_id(group)}/members/{entity_id(added_by_owner)}/role",
        headers=auth_headers(owner),
        json={"role": ROLE_USER},
    )
    admin_add_user = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/members",
        headers=auth_headers(admin),
        json={"user_id": str(entity_id(added_by_admin)), "role": ROLE_USER},
    )
    admin_promote_denied = await rbac_api_client.patch(
        f"/groups/{entity_id(group)}/members/{entity_id(added_by_admin)}/role",
        headers=auth_headers(admin),
        json={"role": ROLE_ADMIN},
    )
    admin_remove_user = await rbac_api_client.delete(
        f"/groups/{entity_id(group)}/members/{entity_id(added_by_admin)}", headers=auth_headers(admin)
    )
    admin_add_admin_denied = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/members",
        headers=auth_headers(admin),
        json={"user_id": str(entity_id(admin_target)), "role": ROLE_ADMIN},
    )
    owner_remove_owner_denied = await rbac_api_client.delete(
        f"/groups/{entity_id(group)}/members/{entity_id(other_owner)}", headers=auth_headers(owner)
    )
    owner_downgrade_owner_denied = await rbac_api_client.patch(
        f"/groups/{entity_id(group)}/members/{entity_id(other_owner)}/role",
        headers=auth_headers(owner),
        json={"role": ROLE_ADMIN},
    )

    await assert_status(owner_add_user, 201)
    await assert_status(duplicate, 400)
    await assert_status(promote, 200)
    await assert_status(demote, 200)
    await assert_status(admin_add_user, 201)
    await assert_status(admin_promote_denied, 403)
    await assert_status(admin_remove_user, 204)
    await assert_status(admin_add_admin_denied, 403)
    await assert_status(owner_remove_owner_denied, 403)
    await assert_status(owner_downgrade_owner_denied, 403)
    assert role_name(promote.json()) == ROLE_ADMIN
    assert role_name(demote.json()) == ROLE_USER

    last_owner = await create_user(rbac_session, "last-owner")
    last_owner_group = await create_group(rbac_session, last_owner, name="last-owner-group")
    await add_membership(rbac_session, last_owner_group, last_owner, ROLE_OWNER)
    remove_last_owner = await rbac_api_client.delete(
        f"/groups/{entity_id(last_owner_group)}/members/{entity_id(last_owner)}", headers=auth_headers(last_owner)
    )
    downgrade_last_owner = await rbac_api_client.patch(
        f"/groups/{entity_id(last_owner_group)}/members/{entity_id(last_owner)}/role",
        headers=auth_headers(last_owner),
        json={"role": ROLE_ADMIN},
    )

    await assert_status(remove_last_owner, 403)
    await assert_status(downgrade_last_owner, 403)


async def test_permissions_get_matrix_put_superuser_only_and_audit(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    superuser = await create_user(rbac_session, "super", superuser=True)
    owner = await create_user(rbac_session, "owner")
    admin = await create_user(rbac_session, "admin")
    group_id = await create_api_group(rbac_api_client, superuser, owner, name="permission-group")
    add_admin = await rbac_api_client.post(
        f"/groups/{group_id}/members",
        headers=auth_headers(superuser),
        json={"user_id": str(entity_id(admin)), "role": ROLE_ADMIN},
    )
    await assert_status(add_admin, 201)

    for actor in (superuser, owner, admin):
        response = await rbac_api_client.get(f"/groups/{group_id}/permissions", headers=auth_headers(actor))
        await assert_status(response, 200)
        assert response.json()

    owner_update_denied = await rbac_api_client.put(
        f"/groups/{group_id}/permissions",
        headers=auth_headers(owner),
        json={"permissions": [{"object_type": "Workflow", "action": "Read", "is_enabled": True}]},
    )
    superuser_update_allowed = await rbac_api_client.put(
        f"/groups/{group_id}/permissions",
        headers=auth_headers(superuser),
        json={
            "permissions": [
                {"object_type": "Workflow", "action": "Read", "is_enabled": True},
                {"object_type": "Dataset", "action": "Read", "is_enabled": True},
                {"object_type": "Workflow", "action": "Delete", "is_enabled": False},
            ]
        },
    )

    await assert_status(owner_update_denied, 403)
    await assert_status(superuser_update_allowed, 200)
    permissions = {
        (item["object_type"], item["action"]): item["is_enabled"] for item in superuser_update_allowed.json()
    }
    assert permissions[("Workflow", "Read")] is True
    assert permissions[("Workflow", "Delete")] is False
    audit_actions = (await rbac_session.exec(select(RbacAuditLog.action))).all()
    assert PERMISSION_GRANTED in audit_actions
    assert PERMISSION_REVOKED in audit_actions


async def test_workflow_assignment_api_rules(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    superuser = await create_user(rbac_session, "super", superuser=True)
    owner = await create_user(rbac_session, "owner")
    admin = await create_user(rbac_session, "admin")
    user = await create_user(rbac_session, "user")
    outsider = await create_user(rbac_session, "outsider")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, admin, ROLE_ADMIN)
    await add_membership(rbac_session, group, user, ROLE_USER)
    owner_flow = await create_flow(rbac_session, owner, name="Owner Flow")
    admin_flow = await create_flow(rbac_session, admin, name="Admin Flow")
    outsider_flow = await create_flow(rbac_session, outsider, name="Outsider Flow")

    user_denied = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/workflows/{entity_id(owner_flow)}/assign", headers=auth_headers(user)
    )
    owner_assign = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/workflows/{entity_id(owner_flow)}/assign", headers=auth_headers(owner)
    )
    admin_assign = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/workflows/{entity_id(admin_flow)}/assign", headers=auth_headers(admin)
    )
    owner_outsider_denied = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/workflows/{entity_id(outsider_flow)}/assign", headers=auth_headers(owner)
    )
    super_outsider_assign = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/workflows/{entity_id(outsider_flow)}/assign", headers=auth_headers(superuser)
    )

    await assert_status(user_denied, 403)
    await assert_status(owner_assign, 201)
    await assert_status(admin_assign, 201)
    await assert_status(owner_outsider_denied, 403)
    await assert_status(super_outsider_assign, 201)


async def test_rbac_group_workflow_routes_do_not_mutate_or_delete_other_user_workflow(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    superuser = await create_user(rbac_session, "super", superuser=True)
    owner = await create_user(rbac_session, "owner")
    admin = await create_user(rbac_session, "admin")
    flow_owner = await create_user(rbac_session, "flow-owner")
    group = await create_group(rbac_session, owner, name="cross-user-workflow-group")
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, admin, ROLE_ADMIN)
    assigned_flow = await create_flow(
        rbac_session,
        flow_owner,
        name="Other User Assigned Flow",
        data={"nodes": [{"id": "node-1", "data": {"value": "unchanged"}}], "edges": []},
    )
    await assign_flow(rbac_session, group, assigned_flow, superuser)
    group_id = entity_id(group)
    flow_id = entity_id(assigned_flow)
    expected_flow = flow_integrity_snapshot(assigned_flow)
    attempted_update = {
        "name": "mutated-through-rbac",
        "data": {"nodes": [{"id": "node-1", "data": {"value": "mutated"}}], "edges": []},
    }

    for actor in (owner, admin, superuser):
        patch_response = await rbac_api_client.patch(
            f"/groups/{group_id}/workflows/{flow_id}",
            headers=auth_headers(actor),
            json=attempted_update,
        )
        await assert_status(patch_response, 405)
        await assert_flow_integrity_unchanged(rbac_session, flow_id, expected_flow)

        delete_response = await rbac_api_client.delete(
            f"/groups/{group_id}/workflows/{flow_id}",
            headers=auth_headers(actor),
        )
        await assert_status(delete_response, 405)
        await assert_flow_integrity_unchanged(rbac_session, flow_id, expected_flow)

    project_execute_routes = [
        route
        for route in groups_router.routes
        if isinstance(route, APIRoute)
        and route.path.startswith("/groups/{group_id}/workflows/{flow_id}/")
        and "project" in route.path
        and any(segment in route.path for segment in ("execute", "run"))
    ]
    for route in project_execute_routes:
        route_path = route.path.replace("{group_id}", str(group_id)).replace("{flow_id}", str(flow_id))
        methods = sorted((route.methods or set()) - {"HEAD", "OPTIONS"})
        for method in methods:
            for actor in (owner, admin, superuser):
                response = await rbac_api_client.request(
                    method,
                    route_path,
                    headers=auth_headers(actor),
                    json={},
                )
                assert response.status_code in {403, 404, 405}, response.text
                await assert_flow_integrity_unchanged(rbac_session, flow_id, expected_flow)


async def test_role_user_member_cannot_distribute_group_workflow(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "owner")
    user = await create_user(rbac_session, "user")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, user, ROLE_USER)
    source_flow = await create_flow(rbac_session, owner, name="Owner Shared Flow")
    await assign_flow(rbac_session, group, source_flow, owner)

    response = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/workflows/{entity_id(source_flow)}/distribute",
        headers=auth_headers(user),
        json={"target_user_ids": [str(entity_id(owner))]},
    )

    await assert_status(response, 403)


async def test_role_admin_distributes_own_assigned_workflow_but_not_another_users_workflow(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "owner")
    admin = await create_user(rbac_session, "admin")
    recipient = await create_user(rbac_session, "recipient")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, admin, ROLE_ADMIN)
    await add_membership(rbac_session, group, recipient, ROLE_USER)
    admin_flow = await create_flow(rbac_session, admin, name="Admin Flow")
    owner_flow = await create_flow(rbac_session, owner, name="Owner Flow")
    await assign_flow(rbac_session, group, admin_flow, admin)
    await assign_flow(rbac_session, group, owner_flow, owner)

    own_response = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/workflows/{entity_id(admin_flow)}/distribute",
        headers=auth_headers(admin),
        json={"target_user_ids": [str(entity_id(recipient))]},
    )
    other_response = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/workflows/{entity_id(owner_flow)}/distribute",
        headers=auth_headers(admin),
        json={"target_user_ids": [str(entity_id(recipient))]},
    )

    await assert_status(own_response, 200)
    await assert_status(other_response, 403)
    assert own_response.json()["targets"][0]["status"] == DISTRIBUTION_STATUS_SUCCESS


async def test_group_workflow_read_api_assignment_sanitization_and_audit(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "owner")
    admin = await create_user(rbac_session, "admin")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, admin, ROLE_ADMIN)
    assigned_flow = await create_flow(rbac_session, owner, data={"api_key": "flow-secret"})
    legacy_flow = await create_flow(rbac_session, owner, data={"api_key": "legacy-secret"})
    await assign_flow(rbac_session, group, assigned_flow, owner)
    message = MessageTable(
        flow_id=entity_id(assigned_flow),
        sender="User",
        sender_name="Owner",
        session_id=str(entity_id(assigned_flow)),
        text="hello",
        files=[],
        content_blocks=[{"title": "Sensitive", "contents": [{"type": "json", "data": {"api_key": "message-secret"}}]}],
        properties={},
    )
    transaction = TransactionTable(
        flow_id=entity_id(assigned_flow),
        vertex_id="vertex",
        status="success",
        inputs={"api_key": "input-secret"},
        outputs={"token": "output-secret"},
    )
    version = FlowVersion(
        flow_id=entity_id(assigned_flow),
        user_id=entity_id(owner),
        data={"api_key": "version-secret"},
        version_number=1,
    )
    rbac_session.add(message)
    rbac_session.add(transaction)
    rbac_session.add(version)
    await rbac_session.commit()

    detail = await rbac_api_client.get(
        f"/groups/{entity_id(group)}/workflows/{entity_id(assigned_flow)}", headers=auth_headers(admin)
    )
    messages = await rbac_api_client.get(
        f"/groups/{entity_id(group)}/workflows/{entity_id(assigned_flow)}/messages", headers=auth_headers(admin)
    )
    logs = await rbac_api_client.get(
        f"/groups/{entity_id(group)}/workflows/{entity_id(assigned_flow)}/logs", headers=auth_headers(admin)
    )
    history = await rbac_api_client.get(
        f"/groups/{entity_id(group)}/workflows/{entity_id(assigned_flow)}/history", headers=auth_headers(admin)
    )
    legacy = await rbac_api_client.get(
        f"/groups/{entity_id(group)}/workflows/{entity_id(legacy_flow)}", headers=auth_headers(admin)
    )

    await assert_status(detail, 200)
    await assert_status(messages, 200)
    await assert_status(logs, 200)
    await assert_status(history, 200)
    await assert_status(legacy, 404)
    assert detail.json()["workflow"]["data"] == {"api_key": "******"}
    assert messages.json()[0]["content_blocks"][0]["contents"][0]["data"] == {"api_key": "******"}
    assert logs.json()[0]["inputs"] == {"api_key": "******"}
    assert logs.json()[0]["outputs"] == {"token": "******"}
    assert history.json()[0]["data"] == {"api_key": "******"}

    audit_actions = (await rbac_session.exec(select(RbacAuditLog.action))).all()
    assert ADMIN_VIEWED_WORKFLOW in audit_actions
    assert ADMIN_VIEWED_WORKFLOW_MESSAGES in audit_actions
    assert ADMIN_VIEWED_WORKFLOW_LOGS in audit_actions
    assert ADMIN_VIEWED_WORKFLOW_HISTORY in audit_actions


async def test_distribution_api_copy_received_workflows_and_history_metadata(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await create_user(rbac_session, "owner")
    recipient = await create_user(rbac_session, "recipient")
    failed_recipient = await create_user(rbac_session, "failed-recipient")
    inactive_recipient = await create_user(rbac_session, "inactive-recipient", active=False)
    outsider = await create_user(rbac_session, "outsider")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, recipient, ROLE_USER)
    await add_membership(rbac_session, group, failed_recipient, ROLE_USER)
    await add_membership(rbac_session, group, inactive_recipient, ROLE_USER)
    existing_folder = Folder(name=RECEIVED_WORKFLOWS_FOLDER_NAME, user_id=entity_id(recipient))
    rbac_session.add(existing_folder)
    await rbac_session.commit()
    await rbac_session.refresh(existing_folder)
    source_flow = await create_flow(
        rbac_session,
        owner,
        name="Shared Flow",
        data={"nodes": [{"data": {"api_key": "secret", "safe": "visible"}}], "edges": []},
    )
    source_flow.endpoint_name = "shared-flow-endpoint"
    source_flow.access_type = AccessTypeEnum.PUBLIC
    await rbac_session.commit()
    await assign_flow(rbac_session, group, source_flow, owner)
    original_create_flow_copy = distribution_crud.create_flow_copy

    async def fail_for_one_target(session: AsyncSession, flow: Flow) -> Flow:
        if flow.user_id == entity_id(failed_recipient):
            msg = "copy failed"
            raise RuntimeError(msg)
        return await original_create_flow_copy(session, flow)

    monkeypatch.setattr(distribution_crud, "create_flow_copy", fail_for_one_target)

    response = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/workflows/{entity_id(source_flow)}/distribute",
        headers=auth_headers(owner),
        json={
            "target_user_ids": [
                str(entity_id(recipient)),
                str(entity_id(failed_recipient)),
                str(entity_id(inactive_recipient)),
                str(entity_id(outsider)),
            ]
        },
    )
    await assert_status(response, 200)
    payload = response.json()
    assert payload["source_flow_id"] == str(entity_id(source_flow))
    targets_by_user = {target["target_user_id"]: target for target in payload["targets"]}
    assert targets_by_user[str(entity_id(recipient))]["status"] == DISTRIBUTION_STATUS_SUCCESS
    assert targets_by_user[str(entity_id(failed_recipient))]["status"] == DISTRIBUTION_STATUS_FAILED
    assert targets_by_user[str(entity_id(failed_recipient))]["target_flow_id"] is None
    assert targets_by_user[str(entity_id(failed_recipient))]["error"] == "copy failed"
    assert targets_by_user[str(entity_id(inactive_recipient))]["status"] == DISTRIBUTION_STATUS_SKIPPED
    assert targets_by_user[str(entity_id(inactive_recipient))]["target_flow_id"] is None
    assert targets_by_user[str(entity_id(outsider))]["status"] == DISTRIBUTION_STATUS_SKIPPED
    assert targets_by_user[str(entity_id(outsider))]["target_flow_id"] is None

    target_flow = await rbac_session.get(Flow, UUID(targets_by_user[str(entity_id(recipient))]["target_flow_id"]))
    assert target_flow is not None
    assert target_flow.user_id == entity_id(recipient)
    assert target_flow.folder_id == existing_folder.id
    assert target_flow.access_type == AccessTypeEnum.PRIVATE
    assert target_flow.endpoint_name is None
    assert target_flow.data["nodes"][0]["data"] == {"api_key": None, "safe": "visible"}
    assert target_flow.data["nodes"][0]["data"]["api_key"] != "******"
    target_folder = await rbac_session.get(Folder, target_flow.folder_id)
    assert target_folder is not None
    assert target_folder.name == RECEIVED_WORKFLOWS_FOLDER_NAME
    assert target_folder.id == existing_folder.id

    target_flow_assignment = (
        await rbac_session.exec(
            select(WorkflowGroupAssignment).where(
                WorkflowGroupAssignment.flow_id == entity_id(target_flow),
                WorkflowGroupAssignment.group_id == entity_id(group),
                WorkflowGroupAssignment.is_active.is_(True),
            )
        )
    ).first()
    assert target_flow_assignment is None

    persisted_targets = (await rbac_session.exec(select(FlowDistributionTarget))).all()
    assert {str(target.target_user_id): target.status for target in persisted_targets} == {
        str(entity_id(recipient)): DISTRIBUTION_STATUS_SUCCESS,
        str(entity_id(failed_recipient)): DISTRIBUTION_STATUS_FAILED,
        str(entity_id(inactive_recipient)): DISTRIBUTION_STATUS_SKIPPED,
        str(entity_id(outsider)): DISTRIBUTION_STATUS_SKIPPED,
    }

    history = await rbac_api_client.get(f"/groups/{entity_id(group)}/distributions", headers=auth_headers(owner))
    received = await rbac_api_client.get("/groups/received-workflows", headers=auth_headers(recipient))
    owner_received = await rbac_api_client.get("/groups/received-workflows", headers=auth_headers(owner))

    await assert_status(history, 200)
    await assert_status(received, 200)
    await assert_status(owner_received, 200)
    history_targets_by_user = {target["target_user_id"]: target for target in history.json()[0]["targets"]}
    assert history_targets_by_user[str(entity_id(recipient))]["target_flow_id"] == str(entity_id(target_flow))
    assert history_targets_by_user[str(entity_id(recipient))]["target_username"] == recipient.username
    assert history_targets_by_user[str(entity_id(failed_recipient))]["status"] == DISTRIBUTION_STATUS_FAILED
    assert history_targets_by_user[str(entity_id(inactive_recipient))]["status"] == DISTRIBUTION_STATUS_SKIPPED
    assert received.json()[0]["target_flow_id"] == str(entity_id(target_flow))
    assert received.json()[0]["source_flow_id"] == str(entity_id(source_flow))
    assert received.json()[0]["group_name"] == group.name
    assert received.json()[0]["status"] == DISTRIBUTION_STATUS_SUCCESS
    assert owner_received.json() == []


async def test_distribution_api_empty_json_does_not_distribute_to_all_active_members(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "empty-json-owner")
    recipient = await create_user(rbac_session, "empty-json-recipient")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, recipient, ROLE_USER)
    source_flow = await create_flow(rbac_session, owner, name="Empty JSON Flow")
    await assign_flow(rbac_session, group, source_flow, owner)

    response = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/workflows/{entity_id(source_flow)}/distribute",
        headers=auth_headers(owner),
        json={},
    )

    await assert_status(response, 422)
    assert (await rbac_session.exec(select(FlowDistributionTarget))).all() == []


async def test_distribution_api_all_active_members_accepts_empty_target_user_ids(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "all-active-empty-owner")
    recipient = await create_user(rbac_session, "all-active-empty-recipient")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, recipient, ROLE_USER)
    source_flow = await create_flow(rbac_session, owner, name="All Active Empty Targets Flow")
    await assign_flow(rbac_session, group, source_flow, owner)

    response = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/workflows/{entity_id(source_flow)}/distribute",
        headers=auth_headers(owner),
        json={"all_active_members": True, "target_user_ids": []},
    )

    await assert_status(response, 200)
    assert [target["target_user_id"] for target in response.json()["targets"]] == [str(entity_id(recipient))]
    assert response.json()["targets"][0]["status"] == DISTRIBUTION_STATUS_SUCCESS


async def test_distribution_api_rejects_empty_target_user_ids_without_all_active_members(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "empty-targets-owner")
    recipient = await create_user(rbac_session, "empty-targets-recipient")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, recipient, ROLE_USER)
    source_flow = await create_flow(rbac_session, owner, name="Empty Targets Flow")
    await assign_flow(rbac_session, group, source_flow, owner)

    response = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/workflows/{entity_id(source_flow)}/distribute",
        headers=auth_headers(owner),
        json={"all_active_members": False, "target_user_ids": []},
    )

    await assert_status(response, 422)
    assert (await rbac_session.exec(select(FlowDistributionTarget))).all() == []


async def test_distribution_api_all_active_members_distributes_to_active_members(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "all-active-owner")
    recipient = await create_user(rbac_session, "all-active-recipient")
    inactive_recipient = await create_user(rbac_session, "all-active-inactive", active=False)
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, recipient, ROLE_USER)
    await add_membership(rbac_session, group, inactive_recipient, ROLE_USER)
    source_flow = await create_flow(rbac_session, owner, name="All Active Flow")
    await assign_flow(rbac_session, group, source_flow, owner)

    response = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/workflows/{entity_id(source_flow)}/distribute",
        headers=auth_headers(owner),
        json={"all_active_members": True},
    )

    await assert_status(response, 200)
    assert [target["target_user_id"] for target in response.json()["targets"]] == [str(entity_id(recipient))]
    assert response.json()["targets"][0]["status"] == DISTRIBUTION_STATUS_SUCCESS


async def test_distribution_api_auto_assign_source_audits_only_created_assignment(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "api-auto-assign-owner")
    recipient = await create_user(rbac_session, "api-auto-assign-recipient")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, recipient, ROLE_USER)
    source_flow = await create_flow(rbac_session, owner, name="API Auto Assign Flow")

    response = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/workflows/{entity_id(source_flow)}/distribute",
        headers=auth_headers(owner),
        json={"target_user_ids": [str(entity_id(recipient))]},
    )

    await assert_status(response, 200)
    assignment = (
        await rbac_session.exec(
            select(WorkflowGroupAssignment).where(
                WorkflowGroupAssignment.group_id == entity_id(group),
                WorkflowGroupAssignment.flow_id == entity_id(source_flow),
            )
        )
    ).one()
    audit_log = (
        await rbac_session.exec(
            select(RbacAuditLog).where(
                RbacAuditLog.action == WORKFLOW_ASSIGNED_TO_GROUP,
                RbacAuditLog.object_id == assignment.id,
            )
        )
    ).one()
    assert audit_log.object_type == "workflow_group_assignment"
    assert audit_log.group_id == entity_id(group)
    assert audit_log.metadata_ == {
        "flow_id": str(entity_id(source_flow)),
        "assignment_id": str(assignment.id),
        "source": "distribution_auto_assign",
    }

    second_response = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/workflows/{entity_id(source_flow)}/distribute",
        headers=auth_headers(owner),
        json={"target_user_ids": [str(entity_id(recipient))]},
    )

    await assert_status(second_response, 200)
    audit_logs = (
        await rbac_session.exec(
            select(RbacAuditLog).where(
                RbacAuditLog.action == WORKFLOW_ASSIGNED_TO_GROUP,
                RbacAuditLog.object_id == assignment.id,
            )
        )
    ).all()
    assert len(audit_logs) == 1


async def test_distribution_api_rejects_all_active_members_with_explicit_targets(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "mixed-target-owner")
    recipient = await create_user(rbac_session, "mixed-target-recipient")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, recipient, ROLE_USER)
    source_flow = await create_flow(rbac_session, owner, name="Mixed Target Flow")
    await assign_flow(rbac_session, group, source_flow, owner)

    response = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/workflows/{entity_id(source_flow)}/distribute",
        headers=auth_headers(owner),
        json={"all_active_members": True, "target_user_ids": [str(entity_id(recipient))]},
    )

    await assert_status(response, 422)


async def test_distribution_service_excludes_self_target_by_default(
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "owner")
    recipient = await create_user(rbac_session, "recipient")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, recipient, ROLE_USER)
    source_flow = await create_flow(rbac_session, owner, name="Service Shared Flow")
    await assign_flow(rbac_session, group, source_flow, owner)

    result = await distribute_workflow(
        rbac_session,
        owner,
        group_id=entity_id(group),
        flow_id=entity_id(source_flow),
        all_active_members=True,
    )
    await rbac_session.commit()

    assert [target.target_user_id for target in result.targets] == [entity_id(recipient)]


async def test_removed_member_can_be_readded_with_single_membership_row(
    rbac_api_client: AsyncClient,
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "owner")
    user = await create_user(rbac_session, "user")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)

    first_add = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/members",
        headers=auth_headers(owner),
        json={"user_id": str(entity_id(user)), "role": ROLE_USER},
    )
    remove = await rbac_api_client.delete(
        f"/groups/{entity_id(group)}/members/{entity_id(user)}", headers=auth_headers(owner)
    )
    second_add = await rbac_api_client.post(
        f"/groups/{entity_id(group)}/members",
        headers=auth_headers(owner),
        json={"user_id": str(entity_id(user)), "role": ROLE_USER},
    )

    await assert_status(first_add, 201)
    await assert_status(remove, 204)
    await assert_status(second_add, 201)
    memberships = (
        await rbac_session.exec(
            select(UserGroupMembership).where(
                UserGroupMembership.group_id == entity_id(group),
                UserGroupMembership.user_id == entity_id(user),
            )
        )
    ).all()
    assert len(memberships) == 1
    assert memberships[0].is_active is True
