from __future__ import annotations

import base64
import json
from typing import TYPE_CHECKING, Any

import pytest
from lfx.components.microsoft.connector_service.security import INTERNAL_API_KEY_HEADER, USER_ID_HEADER

if TYPE_CHECKING:
    from httpx import AsyncClient

pytestmark = pytest.mark.asyncio

INTERNAL_API_KEY = "deterministic-microsoft-connector-test-key"
READ_OPERATION = "graph.mail.messages.list"
SEND_OPERATION = "graph.mail.send"
FORBIDDEN_TOKEN_FIELDS = ("access_token", "refresh_token", "encrypted_refresh_token")


@pytest.fixture(autouse=True)
def configure_microsoft_connector(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_ENABLED", "true")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY", INTERNAL_API_KEY)


def _user_id_from_auth_headers(headers: dict[str, str]) -> str:
    token = headers["Authorization"].removeprefix("Bearer ")
    payload_segment = token.split(".", maxsplit=2)[1]
    padding = "=" * (-len(payload_segment) % 4)
    payload = json.loads(base64.urlsafe_b64decode(f"{payload_segment}{padding}"))
    return str(payload["sub"])


def _internal_headers(user_id: str) -> dict[str, str]:
    return {INTERNAL_API_KEY_HEADER: INTERNAL_API_KEY, USER_ID_HEADER: user_id}


def _connection_body(scopes: list[str]) -> dict[str, Any]:
    return {"service": "graph", "tenant_id": "common", "requested_scopes": scopes}


def _send_payload() -> dict[str, Any]:
    return {
        "to": ["person@example.invalid"],
        "subject": "Mock confirmation subject",
        "body": "Deterministic mock body",
    }


def _invoke_body(connection_id: str, operation: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {"operation": operation, "connection_id": connection_id, "payload": payload}


async def test_microsoft_connector_mock_flow_from_connection_to_audit(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
) -> None:
    response_bodies: list[Any] = []
    internal_headers = _internal_headers(_user_id_from_auth_headers(logged_in_headers))

    health_response = await client.get("/api/v1/microsoft/health")
    assert health_response.status_code == 200
    health_payload = health_response.json()
    response_bodies.append(health_payload)
    assert health_payload == {"status": "ok", "service": "microsoft-connector"}

    create_response = await client.post(
        "/api/v1/microsoft/connections",
        headers=logged_in_headers,
        json=_connection_body(["User.Read", "Mail.Read", "Mail.Send"]),
    )
    assert create_response.status_code == 201
    create_payload = create_response.json()
    response_bodies.append(create_payload)
    connection_id = create_payload["connection_id"]
    assert connection_id
    assert create_payload["status"] == "active"

    read_response = await client.post(
        "/api/v1/microsoft/invoke",
        headers=internal_headers,
        json=_invoke_body(connection_id, READ_OPERATION, {"top": 1}),
    )
    assert read_response.status_code == 200
    read_payload = read_response.json()
    response_bodies.append(read_payload)
    assert read_payload["success"] is True
    assert "messages" in read_payload["result"]
    assert read_payload["audit_id"]

    send_payload = _send_payload()
    unconfirmed_send_response = await client.post(
        "/api/v1/microsoft/invoke",
        headers=internal_headers,
        json=_invoke_body(connection_id, SEND_OPERATION, send_payload),
    )
    assert unconfirmed_send_response.status_code == 200
    unconfirmed_send_payload = unconfirmed_send_response.json()
    response_bodies.append(unconfirmed_send_payload)
    assert unconfirmed_send_payload["success"] is False
    assert unconfirmed_send_payload["error"]["code"] == "CONFIRMATION_REQUIRED"
    confirmation_id = unconfirmed_send_payload["confirmation"]["confirmation_id"]
    payload_hash = unconfirmed_send_payload["confirmation"]["payload_hash"]
    assert confirmation_id
    assert payload_hash

    approval_response = await client.post(
        f"/api/v1/microsoft/confirmations/{confirmation_id}/approve",
        headers=logged_in_headers,
    )
    assert approval_response.status_code == 200
    approval_payload = approval_response.json()
    response_bodies.append(approval_payload)
    assert approval_payload["status"] == "approved"

    confirmed_send_body = _invoke_body(connection_id, SEND_OPERATION, send_payload)
    confirmed_send_body["confirmation"] = {"confirmation_id": confirmation_id, "payload_hash": payload_hash}
    confirmed_send_response = await client.post(
        "/api/v1/microsoft/invoke",
        headers=internal_headers,
        json=confirmed_send_body,
    )
    assert confirmed_send_response.status_code == 200
    confirmed_send_payload = confirmed_send_response.json()
    response_bodies.append(confirmed_send_payload)
    assert confirmed_send_payload["success"] is True
    assert confirmed_send_payload["audit_id"]
    assert confirmed_send_payload["result"]["message_id"]

    audit_response = await client.get(
        "/api/v1/microsoft/audit",
        headers=logged_in_headers,
        params={"connection_id": connection_id},
    )
    assert audit_response.status_code == 200
    audit_payload = audit_response.json()
    response_bodies.append(audit_payload)
    audited_operations = {event["operation"] for event in audit_payload}
    assert READ_OPERATION in audited_operations
    assert SEND_OPERATION in audited_operations

    limited_create_response = await client.post(
        "/api/v1/microsoft/connections",
        headers=logged_in_headers,
        json=_connection_body(["User.Read", "Mail.Read"]),
    )
    assert limited_create_response.status_code == 201
    limited_create_payload = limited_create_response.json()
    response_bodies.append(limited_create_payload)

    missing_permission_response = await client.post(
        "/api/v1/microsoft/invoke",
        headers=internal_headers,
        json=_invoke_body(limited_create_payload["connection_id"], SEND_OPERATION, send_payload),
    )
    assert missing_permission_response.status_code == 200
    missing_permission_payload = missing_permission_response.json()
    response_bodies.append(missing_permission_payload)
    assert missing_permission_payload["success"] is False
    assert missing_permission_payload["error"]["code"] == "MISSING_PERMISSION"

    for body in response_bodies:
        serialized = json.dumps(body)
        for forbidden_field in FORBIDDEN_TOKEN_FIELDS:
            assert forbidden_field not in serialized
