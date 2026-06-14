from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from langflow.api.v1.microsoft_dependencies import microsoft_repository
from langflow.services.deps import session_scope
from lfx.components.microsoft.connector_service.audit import create_audit_event
from lfx.components.microsoft.connector_service.security import INTERNAL_API_KEY_HEADER, USER_ID_HEADER

if TYPE_CHECKING:
    from httpx import AsyncClient
    from langflow.services.database.models.user.model import User

pytestmark = pytest.mark.asyncio

INTERNAL_API_KEY = "microsoft-internal-route-key"


@pytest.fixture(autouse=True)
def configure_connector(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_ENABLED", "true")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY", INTERNAL_API_KEY)


def _internal_headers(user_id: object, *, key: str = INTERNAL_API_KEY) -> dict[str, str]:
    return {INTERNAL_API_KEY_HEADER: key, USER_ID_HEADER: str(user_id)}


async def _create_connection(client: AsyncClient, logged_in_headers: dict[str, str]) -> str:
    response = await client.post(
        "/api/v1/microsoft/connections",
        headers=logged_in_headers,
        json={"service": "graph", "tenant_id": "common", "requested_scopes": ["User.Read"]},
    )
    assert response.status_code == 201
    return response.json()["connection_id"]


async def test_internal_key_protects_operations_and_owned_connection_status(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    active_user: User,
) -> None:
    connection_id = await _create_connection(client, logged_in_headers)

    operations = await client.get("/api/v1/microsoft/operations", headers={INTERNAL_API_KEY_HEADER: INTERNAL_API_KEY})
    status_response = await client.get(
        f"/api/v1/microsoft/internal/connections/{connection_id}", headers=_internal_headers(active_user.id)
    )
    wrong_key = await client.get(
        f"/api/v1/microsoft/internal/connections/{connection_id}",
        headers=_internal_headers(active_user.id, key="wrong-key"),
    )
    wrong_owner = await client.get(
        f"/api/v1/microsoft/internal/connections/{connection_id}", headers=_internal_headers(uuid4())
    )

    assert operations.status_code == 200
    assert operations.json()["operations"]
    assert {"operation", "risk_level", "phase", "required_scopes"} <= operations.json()["operations"][0].keys()
    assert status_response.status_code == 200
    assert status_response.json()["connection_id"] == connection_id
    assert wrong_key.status_code == 403
    assert wrong_owner.status_code == 404


async def test_operations_support_metadata_filters(client: AsyncClient) -> None:
    response = await client.get(
        "/api/v1/microsoft/operations",
        headers={INTERNAL_API_KEY_HEADER: INTERNAL_API_KEY},
        params={
            "application": "outlook_mail",
            "service": "graph",
            "api_family": "microsoft_graph",
            "risk_level": "read",
            "phase": "phase_1",
        },
    )
    empty_response = await client.get(
        "/api/v1/microsoft/operations",
        headers={INTERNAL_API_KEY_HEADER: INTERNAL_API_KEY},
        params={"application": "not_a_real_app", "service": "graph"},
    )

    assert response.status_code == 200
    operations = response.json()["operations"]
    assert operations
    assert all(operation["application"] == "outlook_mail" for operation in operations)
    assert all(operation["service"] == "graph" for operation in operations)
    assert all(operation["api_family"] == "microsoft_graph" for operation in operations)
    assert all(operation["risk_level"] == "read" for operation in operations)
    assert all(operation["phase"] == "phase_1" for operation in operations)
    assert empty_response.status_code == 200
    assert empty_response.json() == {"operations": []}


async def test_internal_confirmation_keeps_owner_and_approver_identity(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    active_user: User,
) -> None:
    connection_id = await _create_connection(client, logged_in_headers)
    create_response = await client.post(
        "/api/v1/microsoft/internal/confirmations",
        headers=_internal_headers(active_user.id),
        json={
            "connection_id": connection_id,
            "operation": "outlook.send_draft",
            "risk_level": "write_high",
            "payload_hash": "payload-hash",
        },
    )
    assert create_response.status_code == 201
    confirmation_id = create_response.json()["confirmation_id"]

    wrong_approver = await client.post(
        f"/api/v1/microsoft/internal/confirmations/{confirmation_id}/approve", headers=_internal_headers(uuid4())
    )
    approval = await client.post(
        f"/api/v1/microsoft/internal/confirmations/{confirmation_id}/approve",
        headers=_internal_headers(active_user.id),
    )

    assert wrong_approver.status_code == 404
    assert approval.status_code == 200
    assert approval.json()["status"] == "approved"
    assert approval.json()["context"]["approved_by"] == str(active_user.id)


async def test_internal_audit_is_scoped_to_asserted_user(
    client: AsyncClient,
    active_user: User,
) -> None:
    other_user_id = uuid4()
    async with session_scope() as session:
        for user_id, connection_id in ((active_user.id, "owned-connection"), (other_user_id, "other-connection")):
            await create_audit_event(
                microsoft_repository(session),
                request_hash="request-hash",
                operation="outlook.search_emails",
                application="microsoft_graph",
                connection_id=connection_id,
                status="success",
                risk_level="read",
                service="graph",
                api_family="users",
                user_id=user_id,
                tenant_id="tenant-id",
            )

    response = await client.get("/api/v1/microsoft/internal/audit", headers=_internal_headers(active_user.id))
    wrong_key = await client.get(
        "/api/v1/microsoft/internal/audit", headers=_internal_headers(active_user.id, key="wrong-key")
    )

    assert response.status_code == 200
    assert [event["connection_id"] for event in response.json()] == ["owned-connection"]
    assert all(event["user_id"] == str(active_user.id) for event in response.json())
    assert wrong_key.status_code == 403
