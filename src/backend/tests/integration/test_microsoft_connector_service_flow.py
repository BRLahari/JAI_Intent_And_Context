from __future__ import annotations

import base64
import json
from typing import TYPE_CHECKING, Any

import pytest
from lfx.components.microsoft.connector_service.payload_hash import compute_invoke_payload_hash
from lfx.components.microsoft.connector_service.registry.operations import get_operation_spec
from lfx.components.microsoft.connector_service.security import INTERNAL_API_KEY_HEADER, USER_ID_HEADER


def _legacy_operation(*parts: str) -> str:
    return ".".join(parts)


if TYPE_CHECKING:
    from httpx import AsyncClient

pytestmark = pytest.mark.asyncio

INTERNAL_API_KEY = "deterministic-microsoft-connector-test-key"
FORBIDDEN_RESPONSE_STRINGS = (
    "access_token",
    "refresh_token",
    "encrypted_refresh_token",
    "client_secret",
    "connector_api_key",
    "Bearer fake",
)
REQUIRED_OPERATION_NAMES = {
    "outlook.search_emails",
    "calendar.create_event",
    "todo.create_task",
    "onedrive.search_files",
    "planner.assign_task",
    "excel.read_range",
    "bookings.create_appointment",
    "powerbi.refresh_dataset",
    "fabric.run_pipeline",
    "dataverse.update_record",
    "dynamics.create_lead",
}
LEGACY_OPERATION_NAMES = {
    _legacy_operation("graph", "mail", "messages", "list"),
    _legacy_operation("graph", "mail", "send"),
    _legacy_operation("dataverse", "rows", "update"),
}
ALL_SCOPES = sorted(
    {
        "User.Read",
        "Mail.Read",
        "Mail.Send",
        "Calendars.ReadWrite",
        "Files.ReadWrite.All",
        "Tasks.ReadWrite",
        "Group.ReadWrite.All",
        "Planner.ReadWrite.All",
    }
)


@pytest.fixture(autouse=True)
def configure_microsoft_connector(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_UPDATE_STARTER_PROJECTS", "false")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_ENABLED", "true")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY", INTERNAL_API_KEY)
    monkeypatch.setenv("LANGFLOW_MICROSOFT_DESTRUCTIVE_OPERATIONS_ENABLED", "false")


def _user_id_from_auth_headers(headers: dict[str, str]) -> str:
    token = headers["Authorization"].removeprefix("Bearer ")
    payload_segment = token.split(".", maxsplit=2)[1]
    padding = "=" * (-len(payload_segment) % 4)
    payload = json.loads(base64.urlsafe_b64decode(f"{payload_segment}{padding}"))
    return str(payload["sub"])


def _internal_headers(user_id: str, *, key: str = INTERNAL_API_KEY) -> dict[str, str]:
    return {INTERNAL_API_KEY_HEADER: key, USER_ID_HEADER: user_id}


def _connection_body(scopes: list[str]) -> dict[str, Any]:
    return {"service": "graph", "tenant_id": "common", "requested_scopes": scopes}


def _invoke_body(
    connection_id: str,
    operation: str,
    *,
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
    confirmation: dict[str, str] | None = None,
) -> dict[str, Any]:
    spec = get_operation_spec(operation)
    payload: dict[str, Any] = {
        "connection_id": connection_id,
        "operation": spec.operation,
        "application": spec.application,
        "service": spec.service,
        "api_family": spec.api_family,
        "risk_level": spec.risk_level,
        "required_scopes": list(spec.required_scopes),
        "params": params or {},
        "body": body or {},
    }
    if confirmation is not None:
        payload["confirmation"] = confirmation
    return payload


def _assert_no_secret_material(response_bodies: list[Any]) -> None:
    serialized = json.dumps(response_bodies, sort_keys=True)
    for forbidden in FORBIDDEN_RESPONSE_STRINGS:
        assert forbidden not in serialized


async def _create_connection(
    client: AsyncClient, logged_in_headers: dict[str, str], scopes: list[str]
) -> dict[str, Any]:
    response = await client.post(
        "/api/v1/microsoft/connections",
        headers=logged_in_headers,
        json=_connection_body(scopes),
    )
    assert response.status_code == 201
    payload = response.json()
    assert payload["status"] == "active"
    assert payload["connection_id"]
    assert not ({"access_token", "refresh_token", "encrypted_refresh_token"} & payload.keys())
    return payload


async def _approve_confirmation(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    confirmation_id: str,
) -> dict[str, Any]:
    response = await client.post(
        f"/api/v1/microsoft/confirmations/{confirmation_id}/approve",
        headers=logged_in_headers,
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "approved"
    return payload


async def test_microsoft_connector_mock_service_flow_covers_contract_boundaries(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
) -> None:
    response_bodies: list[Any] = []
    user_id = _user_id_from_auth_headers(logged_in_headers)
    internal_headers = _internal_headers(user_id)

    health_response = await client.get("/api/v1/microsoft/health")
    assert health_response.status_code == 200
    health_payload = health_response.json()
    response_bodies.append(health_payload)
    assert health_payload == {"status": "ok", "service": "microsoft-connector"}

    operations_response = await client.get("/api/v1/microsoft/operations", headers=internal_headers)
    assert operations_response.status_code == 200
    operations_payload = operations_response.json()
    response_bodies.append(operations_payload)
    operation_names = {operation["operation"] for operation in operations_payload["operations"]}
    assert operation_names >= REQUIRED_OPERATION_NAMES
    assert LEGACY_OPERATION_NAMES.isdisjoint(operation_names)

    connection_payload = await _create_connection(client, logged_in_headers, ALL_SCOPES)
    response_bodies.append(connection_payload)
    connection_id = connection_payload["connection_id"]

    read_response = await client.post(
        "/api/v1/microsoft/invoke",
        headers=internal_headers,
        json=_invoke_body(
            connection_id,
            "outlook.search_emails",
            params={"top": 1},
            body={"query": "from:sender@example.invalid"},
        ),
    )
    assert read_response.status_code == 200
    read_payload = read_response.json()
    response_bodies.append(read_payload)
    assert read_payload["ok"] is True
    assert "messages" in read_payload["data"]
    assert read_payload["audit_id"]

    calendar_body = {
        "subject": "Mock contract review",
        "start": "2026-06-08T09:00:00Z",
        "end": "2026-06-08T09:30:00Z",
        "attendees": ["person@example.invalid"],
        "body": "Bearer fake should never be echoed",
    }
    unconfirmed_calendar_response = await client.post(
        "/api/v1/microsoft/invoke",
        headers=internal_headers,
        json=_invoke_body(connection_id, "calendar.create_event", body=calendar_body),
    )
    assert unconfirmed_calendar_response.status_code == 200
    unconfirmed_calendar_payload = unconfirmed_calendar_response.json()
    response_bodies.append(unconfirmed_calendar_payload)
    assert unconfirmed_calendar_payload["ok"] is False
    assert unconfirmed_calendar_payload["requires_confirmation"] is True
    assert unconfirmed_calendar_payload["error"]["code"] == "CONFIRMATION_REQUIRED"
    confirmation = unconfirmed_calendar_payload["confirmation"]
    confirmation_id = confirmation["confirmation_id"]
    assert confirmation_id

    approval_payload = await _approve_confirmation(client, logged_in_headers, confirmation_id)
    response_bodies.append(approval_payload)

    confirmed_calendar_response = await client.post(
        "/api/v1/microsoft/invoke",
        headers=internal_headers,
        json=_invoke_body(
            connection_id,
            "calendar.create_event",
            body=calendar_body,
            confirmation={"confirmation_id": confirmation_id, "payload_hash": confirmation["payload_hash"]},
        ),
    )
    assert confirmed_calendar_response.status_code == 200
    confirmed_calendar_payload = confirmed_calendar_response.json()
    response_bodies.append(confirmed_calendar_payload)
    assert confirmed_calendar_payload["ok"] is True
    assert confirmed_calendar_payload["data"]["event"]
    assert confirmed_calendar_payload["audit_id"]

    limited_connection = await _create_connection(client, logged_in_headers, ["User.Read", "Mail.Read"])
    response_bodies.append(limited_connection)
    missing_permission_response = await client.post(
        "/api/v1/microsoft/invoke",
        headers=internal_headers,
        json=_invoke_body(limited_connection["connection_id"], "outlook.send_draft", body={"draft_id": "draft-1"}),
    )
    assert missing_permission_response.status_code == 200
    missing_permission_payload = missing_permission_response.json()
    response_bodies.append(missing_permission_payload)
    assert missing_permission_payload["ok"] is False
    assert missing_permission_payload["error"]["code"] == "MISSING_PERMISSION"

    auth_payload = _invoke_body(connection_id, "outlook.search_emails", params={"top": 1})
    missing_key_response = await client.post("/api/v1/microsoft/invoke", json=auth_payload)
    assert missing_key_response.status_code == 401
    response_bodies.append(missing_key_response.json())
    invalid_key_response = await client.post(
        "/api/v1/microsoft/invoke",
        headers=_internal_headers(user_id, key="invalid-key"),
        json=auth_payload,
    )
    assert invalid_key_response.status_code == 403
    response_bodies.append(invalid_key_response.json())
    missing_user_response = await client.post(
        "/api/v1/microsoft/invoke",
        headers={INTERNAL_API_KEY_HEADER: INTERNAL_API_KEY},
        json=auth_payload,
    )
    assert missing_user_response.status_code == 401
    response_bodies.append(missing_user_response.json())

    destructive_body = {"file_id": "drive-item-1"}
    destructive_hash = compute_invoke_payload_hash(params={}, body=destructive_body)
    confirmation_create_response = await client.post(
        "/api/v1/microsoft/confirmations",
        headers=logged_in_headers,
        json={
            "connection_id": connection_id,
            "operation": "onedrive.remove_file",
            "risk_level": "destructive",
            "payload_hash": destructive_hash,
            "preview": destructive_body,
            "context": {},
        },
    )
    assert confirmation_create_response.status_code == 201
    destructive_confirmation = confirmation_create_response.json()
    response_bodies.append(destructive_confirmation)
    destructive_approval = await _approve_confirmation(
        client, logged_in_headers, destructive_confirmation["confirmation_id"]
    )
    response_bodies.append(destructive_approval)
    destructive_response = await client.post(
        "/api/v1/microsoft/invoke",
        headers=internal_headers,
        json=_invoke_body(
            connection_id,
            "onedrive.remove_file",
            body=destructive_body,
            confirmation={
                "confirmation_id": destructive_confirmation["confirmation_id"],
                "payload_hash": destructive_hash,
            },
        ),
    )
    assert destructive_response.status_code == 200
    destructive_payload = destructive_response.json()
    response_bodies.append(destructive_payload)
    assert destructive_payload["ok"] is False
    assert destructive_payload["error"]["code"] == "OPERATION_NOT_ALLOWED"

    audit_response = await client.get(
        "/api/v1/microsoft/audit",
        headers=logged_in_headers,
        params={"connection_id": connection_id},
    )
    assert audit_response.status_code == 200
    audit_payload = audit_response.json()
    response_bodies.append(audit_payload)
    audited_operations = {event["operation"] for event in audit_payload}
    assert "outlook.search_emails" in audited_operations
    assert "calendar.create_event" in audited_operations
    assert all("access_token" not in json.dumps(event) for event in audit_payload)

    _assert_no_secret_material(response_bodies)
