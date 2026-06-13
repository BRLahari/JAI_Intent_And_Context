from __future__ import annotations

import asyncio
import json
import tempfile
from contextlib import suppress
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import anyio
import pytest
from asgi_lifespan import LifespanManager
from fastapi import status
from httpx import ASGITransport, AsyncClient
from langflow.main import create_app
from langflow.services.auth.utils import get_auth_service
from langflow.services.database.models.api_key.model import ApiKey, UnmaskedApiKeyRead
from langflow.services.database.models.flow.model import Flow, FlowCreate
from langflow.services.database.models.message.model import MessageTable
from langflow.services.database.models.transactions.model import TransactionTable
from langflow.services.database.models.user.model import User, UserRead
from langflow.services.deps import get_db_service, session_scope
from sqlmodel import select

from rbac.backend.constants import ROLE_OWNER, ROLE_USER
from rbac.backend.models import Role, UserGroup, UserGroupMembership, WorkflowGroupAssignment
from rbac.backend.services.roles import ensure_system_roles

_BACKEND_ROOT = Path(__file__).resolve().parents[5]
_SIMPLE_API_TEST_FLOW = _BACKEND_ROOT / "tests/data/SimpleAPITest.json"

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator


@pytest.fixture(name="client")
async def client_fixture(monkeypatch) -> AsyncGenerator[AsyncClient, None]:
    def init_app():
        db_dir = tempfile.mkdtemp()
        db_path = Path(db_dir) / "test.db"
        monkeypatch.setenv("LANGFLOW_DATABASE_URL", f"sqlite:///{db_path}")
        monkeypatch.setenv("LANGFLOW_AUTO_LOGIN", "false")

        from lfx.services.manager import get_service_manager

        service_manager = get_service_manager()
        service_manager.factories.clear()
        service_manager.services.clear()
        app = create_app()
        db_service = get_db_service()
        db_service.database_url = f"sqlite:///{db_path}"
        db_service.reload_engine()
        return app, db_path

    app, db_path = await asyncio.to_thread(init_app)
    async with (
        LifespanManager(app, startup_timeout=None, shutdown_timeout=60) as manager,
        ASGITransport(app=manager.app) as transport,
        AsyncClient(transport=transport, base_url="http://testserver/", http2=True) as test_client,
    ):
        yield test_client
    monkeypatch.undo()
    with suppress(FileNotFoundError):
        await anyio.Path(db_path).unlink()


@pytest.fixture
async def active_user(client: AsyncClient) -> AsyncGenerator[UserRead, None]:  # noqa: ARG001
    user_id = uuid4()
    async with session_scope() as session:
        user = User(
            id=user_id,
            username=f"rbac-regression-user-a-{user_id.hex}",
            password=get_auth_service().get_password_hash("testpassword"),
            is_active=True,
            is_superuser=False,
        )
        session.add(user)
        await session.flush()
        await session.refresh(user)
        user_read = UserRead.model_validate(user, from_attributes=True)

    yield user_read

    async with session_scope() as session:
        db_user = await session.get(User, user_id)
        if db_user:
            await session.delete(db_user)


@pytest.fixture
async def logged_in_headers(client: AsyncClient, active_user: UserRead) -> dict[str, str]:
    response = await client.post("api/v1/login", data={"username": active_user.username, "password": "testpassword"})
    assert response.status_code == status.HTTP_200_OK, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
async def rbac_user_b(client: AsyncClient):  # noqa: ARG001
    user_id = uuid4()
    password = "testpassword"  # noqa: S105
    async with session_scope() as session:
        user = User(
            id=user_id,
            username=f"rbac-regression-user-b-{user_id.hex}",
            password=get_auth_service().get_password_hash(password),
            is_active=True,
            is_superuser=False,
        )
        session.add(user)
        await session.flush()
        await session.refresh(user)
        user_read = UserRead.model_validate(user, from_attributes=True)

    yield user_read

    async with session_scope() as session:
        db_user = await session.get(User, user_id)
        if db_user:
            await session.delete(db_user)


@pytest.fixture
async def rbac_user_b_headers(client: AsyncClient, rbac_user_b: UserRead) -> dict[str, str]:
    response = await client.post("api/v1/login", data={"username": rbac_user_b.username, "password": "testpassword"})
    assert response.status_code == status.HTTP_200_OK, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def _role_id(role_name: str) -> UUID:
    async with session_scope() as session:
        await ensure_system_roles(session)
        await session.flush()
        role_row = (await session.exec(select(Role).where(Role.name == role_name))).one()
        return role_row.id


async def _put_users_in_shared_group(owner: UserRead, member: UserRead) -> UUID:
    owner_role_id = await _role_id(ROLE_OWNER)
    member_role_id = await _role_id(ROLE_USER)
    async with session_scope() as session:
        group = UserGroup(name=f"rbac-regression-group-{uuid4().hex}", created_by=owner.id)
        session.add(group)
        await session.flush()
        session.add_all(
            [
                UserGroupMembership(group_id=group.id, user_id=owner.id, role_id=owner_role_id, added_by=owner.id),
                UserGroupMembership(group_id=group.id, user_id=member.id, role_id=member_role_id, added_by=owner.id),
            ]
        )
        await session.flush()
        return group.id


async def _assign_flow_to_group(flow_id: str, group_id: UUID, assigned_by: UserRead) -> None:
    async with session_scope() as session:
        session.add(WorkflowGroupAssignment(flow_id=UUID(flow_id), group_id=group_id, assigned_by=assigned_by.id))
        await session.flush()


def _flow_payload(name: str) -> dict:
    return {
        "name": name,
        "description": "RBAC regression test workflow",
        "data": {"nodes": [], "edges": []},
        "is_component": False,
        "webhook": False,
        "tags": ["rbac-regression"],
    }


async def test_owner_can_crud_own_legacy_flow(client: AsyncClient, logged_in_headers: dict[str, str]) -> None:
    create_response = await client.post(
        "api/v1/flows/", json=_flow_payload("owner legacy workflow"), headers=logged_in_headers
    )
    assert create_response.status_code == status.HTTP_201_CREATED, create_response.text
    flow_id = create_response.json()["id"]

    read_response = await client.get(f"api/v1/flows/{flow_id}", headers=logged_in_headers)
    assert read_response.status_code == status.HTTP_200_OK, read_response.text
    assert read_response.json()["name"] == "owner legacy workflow"

    update_response = await client.patch(
        f"api/v1/flows/{flow_id}", json={"name": "owner legacy workflow updated"}, headers=logged_in_headers
    )
    assert update_response.status_code == status.HTTP_200_OK, update_response.text
    assert update_response.json()["name"] == "owner legacy workflow updated"

    delete_response = await client.delete(f"api/v1/flows/{flow_id}", headers=logged_in_headers)
    assert delete_response.status_code == status.HTTP_200_OK, delete_response.text

    missing_response = await client.get(f"api/v1/flows/{flow_id}", headers=logged_in_headers)
    assert missing_response.status_code == status.HTTP_404_NOT_FOUND, missing_response.text


async def test_shared_rbac_group_does_not_allow_original_flow_read(
    client: AsyncClient,
    active_user: UserRead,
    logged_in_headers: dict[str, str],
    rbac_user_b: UserRead,
    rbac_user_b_headers: dict[str, str],
) -> None:
    group_id = await _put_users_in_shared_group(owner=rbac_user_b, member=active_user)

    create_response = await client.post(
        "api/v1/flows/", json=_flow_payload("user b private workflow"), headers=rbac_user_b_headers
    )
    assert create_response.status_code == status.HTTP_201_CREATED, create_response.text
    flow_id = create_response.json()["id"]

    shared_group_response = await client.get(f"api/v1/flows/{flow_id}", headers=logged_in_headers)
    assert shared_group_response.status_code == status.HTTP_404_NOT_FOUND, shared_group_response.text

    await _assign_flow_to_group(flow_id, group_id, assigned_by=rbac_user_b)

    assigned_response = await client.get(f"api/v1/flows/{flow_id}", headers=logged_in_headers)
    assert assigned_response.status_code == status.HTTP_404_NOT_FOUND, assigned_response.text

    owner_response = await client.get(f"api/v1/flows/{flow_id}", headers=rbac_user_b_headers)
    assert owner_response.status_code == status.HTTP_200_OK, owner_response.text


@pytest.fixture
async def rbac_monitor_records(active_user: UserRead, rbac_user_b: UserRead) -> dict[str, str]:
    async with session_scope() as session:
        user_a_flow = Flow(
            name=f"user-a-monitor-{uuid4().hex}", user_id=active_user.id, data={"nodes": [], "edges": []}
        )
        user_b_flow = Flow(
            name=f"user-b-monitor-{uuid4().hex}", user_id=rbac_user_b.id, data={"nodes": [], "edges": []}
        )
        session.add(user_a_flow)
        session.add(user_b_flow)
        await session.flush()

        session.add_all(
            [
                MessageTable(
                    flow_id=user_a_flow.id,
                    session_id="user-a-session",
                    sender="User",
                    sender_name="User A",
                    text="message owned by user A",
                    files=[],
                    content_blocks=[],
                    category="message",
                ),
                MessageTable(
                    flow_id=user_b_flow.id,
                    session_id="user-b-session",
                    sender="User",
                    sender_name="User B",
                    text="message owned by user B",
                    files=[],
                    content_blocks=[],
                    category="message",
                ),
                TransactionTable(
                    vertex_id="user-a-vertex",
                    inputs={"owner": "A"},
                    outputs={"owner": "A"},
                    status="success",
                    flow_id=user_a_flow.id,
                ),
                TransactionTable(
                    vertex_id="user-b-vertex",
                    inputs={"owner": "B"},
                    outputs={"owner": "B"},
                    status="success",
                    flow_id=user_b_flow.id,
                ),
            ]
        )
        await session.flush()
        return {"user_a_flow_id": str(user_a_flow.id), "user_b_flow_id": str(user_b_flow.id)}


async def test_original_monitor_messages_and_logs_filter_by_flow_owner(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    rbac_user_b_headers: dict[str, str],
    rbac_monitor_records: dict[str, str],
) -> None:
    user_a_messages = await client.get(
        "api/v1/monitor/messages",
        params={"flow_id": rbac_monitor_records["user_a_flow_id"]},
        headers=logged_in_headers,
    )
    assert user_a_messages.status_code == status.HTTP_200_OK, user_a_messages.text
    assert [message["text"] for message in user_a_messages.json()] == ["message owned by user A"]

    user_b_messages_as_a = await client.get(
        "api/v1/monitor/messages",
        params={"flow_id": rbac_monitor_records["user_b_flow_id"]},
        headers=logged_in_headers,
    )
    assert user_b_messages_as_a.status_code == status.HTTP_200_OK, user_b_messages_as_a.text
    assert user_b_messages_as_a.json() == []

    user_b_sessions_as_a = await client.get(
        "api/v1/monitor/messages/sessions",
        params={"flow_id": rbac_monitor_records["user_b_flow_id"]},
        headers=logged_in_headers,
    )
    assert user_b_sessions_as_a.status_code == status.HTTP_200_OK, user_b_sessions_as_a.text
    assert user_b_sessions_as_a.json() == []

    user_b_logs_as_a = await client.get(
        "api/v1/monitor/transactions",
        params={"flow_id": rbac_monitor_records["user_b_flow_id"]},
        headers=logged_in_headers,
    )
    assert user_b_logs_as_a.status_code == status.HTTP_200_OK, user_b_logs_as_a.text
    assert user_b_logs_as_a.json()["items"] == []
    assert user_b_logs_as_a.json()["total"] == 0

    user_b_owner_messages = await client.get(
        "api/v1/monitor/messages",
        params={"flow_id": rbac_monitor_records["user_b_flow_id"]},
        headers=rbac_user_b_headers,
    )
    assert user_b_owner_messages.status_code == status.HTTP_200_OK, user_b_owner_messages.text
    assert [message["text"] for message in user_b_owner_messages.json()] == ["message owned by user B"]

    user_b_owner_logs = await client.get(
        "api/v1/monitor/transactions",
        params={"flow_id": rbac_monitor_records["user_b_flow_id"]},
        headers=rbac_user_b_headers,
    )
    assert user_b_owner_logs.status_code == status.HTTP_200_OK, user_b_owner_logs.text
    assert len(user_b_owner_logs.json()["items"]) == 1


@pytest.fixture
async def user_a_api_key(active_user: UserRead) -> AsyncGenerator[UnmaskedApiKeyRead, None]:
    raw_key = f"user-a-key-{uuid4()}"
    api_key = ApiKey(
        name="RBAC regression user A key",
        user_id=active_user.id,
        api_key=raw_key,
        hashed_api_key=get_auth_service().get_password_hash(raw_key),
    )
    async with session_scope() as session:
        session.add(api_key)
        await session.flush()
        await session.refresh(api_key)
        api_key_read = UnmaskedApiKeyRead.model_validate(api_key, from_attributes=True)

    yield api_key_read

    async with session_scope() as session:
        db_key = await session.get(ApiKey, api_key_read.id)
        if db_key:
            await session.delete(db_key)


@pytest.fixture
async def user_b_api_key(rbac_user_b: UserRead) -> AsyncGenerator[str, None]:
    raw_key = f"user-b-key-{uuid4()}"
    api_key = ApiKey(
        name="RBAC regression user B key",
        user_id=rbac_user_b.id,
        api_key=raw_key,
        hashed_api_key=get_auth_service().get_password_hash(raw_key),
    )
    async with session_scope() as session:
        session.add(api_key)
        await session.flush()
        await session.refresh(api_key)
        api_key_id = api_key.id

    yield raw_key

    async with session_scope() as session:
        db_key = await session.get(ApiKey, api_key_id)
        if db_key:
            await session.delete(db_key)


@pytest.fixture
async def simple_api_flow(client: AsyncClient, logged_in_headers: dict[str, str]) -> AsyncGenerator[dict, None]:
    if not _SIMPLE_API_TEST_FLOW.exists():
        pytest.fail(f"Simple API test flow fixture not found: {_SIMPLE_API_TEST_FLOW}")
    flow_json = json.loads(_SIMPLE_API_TEST_FLOW.read_text())
    flow = FlowCreate(name=flow_json["name"], data=flow_json["data"], description=flow_json["description"])
    response = await client.post("api/v1/flows/", json=flow.model_dump(), headers=logged_in_headers)
    assert response.status_code == status.HTTP_201_CREATED, response.text
    flow_data = response.json()

    yield flow_data

    await client.delete(f"api/v1/flows/{flow_data['id']}", headers=logged_in_headers)


async def test_existing_api_key_run_route_still_uses_owner_only_flow_lookup(
    client: AsyncClient,
    simple_api_flow: dict,
    user_a_api_key: UnmaskedApiKeyRead,
    user_b_api_key: str,
) -> None:
    flow_id = simple_api_flow["id"]

    owner_response = await client.post(f"/api/v1/run/{flow_id}", headers={"x-api-key": user_a_api_key.api_key})
    assert owner_response.status_code == status.HTTP_200_OK, owner_response.text

    non_owner_response = await client.post(f"/api/v1/run/{flow_id}", headers={"x-api-key": user_b_api_key})
    assert non_owner_response.status_code == status.HTTP_404_NOT_FOUND, non_owner_response.text
    assert "permission" not in non_owner_response.text.lower()
