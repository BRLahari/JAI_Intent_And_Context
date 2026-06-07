from __future__ import annotations

import base64
import json
from typing import TYPE_CHECKING, Any

import pytest
from lfx.components.microsoft.connector_service.registry.operations import get_operation_spec
from lfx.components.microsoft.connector_service.security import INTERNAL_API_KEY_HEADER, USER_ID_HEADER


def _legacy_operation(*parts: str) -> str:
    return ".".join(parts)


if TYPE_CHECKING:
    from httpx import AsyncClient

pytestmark = pytest.mark.asyncio

INTERNAL_API_KEY = "deterministic-microsoft-connector-contract-key"
CONTRACT_OPERATION_NAMES = {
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
REMOVED_LEGACY_OPERATION_NAMES = {
    _legacy_operation("graph", "mail", "messages", "list"),
    _legacy_operation("graph", "mail", "send"),
    _legacy_operation("dataverse", "rows", "update"),
}
SECRET_RESPONSE_FRAGMENTS = (
    "access_token",
    "refresh_token",
    "encrypted_refresh_token",
    "client_secret",
    "connector_api_key",
    "Bearer fake",
)


@pytest.fixture(autouse=True)
def configure_microsoft_connector(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_ENABLED", "true")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY", INTERNAL_API_KEY)
    monkeypatch.setenv("LANGFLOW_MICROSOFT_DESTRUCTIVE_OPERATIONS_ENABLED", "false")


def _user_id(headers: dict[str, str]) -> str:
    token = headers["Authorization"].removeprefix("Bearer ")
    payload_segment = token.split(".", maxsplit=2)[1]
    padding = "=" * (-len(payload_segment) % 4)
    return str(json.loads(base64.urlsafe_b64decode(f"{payload_segment}{padding}"))["sub"])


def _internal_headers(headers: dict[str, str]) -> dict[str, str]:
    return {INTERNAL_API_KEY_HEADER: INTERNAL_API_KEY, USER_ID_HEADER: _user_id(headers)}


def _invoke_payload(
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
        "operation": operation,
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


def _assert_no_secrets(payloads: list[Any]) -> None:
    serialized = json.dumps(payloads, sort_keys=True)
    for fragment in SECRET_RESPONSE_FRAGMENTS:
        assert fragment not in serialized


async def test_contract_discovery_connection_invoke_confirmation_and_audit_are_component_safe(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
) -> None:
    responses: list[Any] = []
    internal_headers = _internal_headers(logged_in_headers)

    health_response = await client.get("/api/v1/microsoft/health")
    assert health_response.status_code == 200
    responses.append(health_response.json())

    operations_response = await client.get("/api/v1/microsoft/operations", headers=internal_headers)
    assert operations_response.status_code == 200
    operations_payload = operations_response.json()
    responses.append(operations_payload)
    operation_names = {operation["operation"] for operation in operations_payload["operations"]}
    assert operation_names >= CONTRACT_OPERATION_NAMES
    assert operation_names.isdisjoint(REMOVED_LEGACY_OPERATION_NAMES)

    create_response = await client.post(
        "/api/v1/microsoft/connections",
        headers=logged_in_headers,
        json={
            "service": "graph",
            "tenant_id": "common",
            "requested_scopes": ["User.Read", "Mail.Read", "Calendars.ReadWrite"],
        },
    )
    assert create_response.status_code == 201
    connection = create_response.json()
    responses.append(connection)
    assert connection["status"] == "active"
    assert not ({"access_token", "refresh_token", "encrypted_refresh_token"} & connection.keys())

    read_response = await client.post(
        "/api/v1/microsoft/invoke",
        headers=internal_headers,
        json=_invoke_payload(
            connection["connection_id"],
            "outlook.search_emails",
            params={"top": 1},
            body={"query": "contract smoke"},
        ),
    )
    assert read_response.status_code == 200
    read_payload = read_response.json()
    responses.append(read_payload)
    assert read_payload["ok"] is True
    assert read_payload["data"]["messages"]
    assert read_payload["audit_id"]

    event_body = {
        "subject": "Contract E2E",
        "start": "2026-06-08T10:00:00Z",
        "end": "2026-06-08T10:30:00Z",
        "attendees": ["person@example.invalid"],
        "body": "Bearer fake should be redacted from every response",
    }
    confirmation_response = await client.post(
        "/api/v1/microsoft/invoke",
        headers=internal_headers,
        json=_invoke_payload(connection["connection_id"], "calendar.create_event", body=event_body),
    )
    assert confirmation_response.status_code == 200
    confirmation_payload = confirmation_response.json()
    responses.append(confirmation_payload)
    assert confirmation_payload["ok"] is False
    assert confirmation_payload["requires_confirmation"] is True
    assert confirmation_payload["confirmation"]["confirmation_id"]
    assert confirmation_payload["audit_id"]

    approve_response = await client.post(
        f"/api/v1/microsoft/confirmations/{confirmation_payload['confirmation']['confirmation_id']}/approve",
        headers=logged_in_headers,
    )
    assert approve_response.status_code == 200
    responses.append(approve_response.json())

    confirmed_response = await client.post(
        "/api/v1/microsoft/invoke",
        headers=internal_headers,
        json=_invoke_payload(
            connection["connection_id"],
            "calendar.create_event",
            body=event_body,
            confirmation={
                "confirmation_id": confirmation_payload["confirmation"]["confirmation_id"],
                "payload_hash": confirmation_payload["confirmation"]["payload_hash"],
            },
        ),
    )
    assert confirmed_response.status_code == 200
    confirmed_payload = confirmed_response.json()
    responses.append(confirmed_payload)
    assert confirmed_payload["ok"] is True
    assert confirmed_payload["data"]["event"]
    assert confirmed_payload["audit_id"]
    assert confirmed_payload["audit_id"] != confirmation_payload["audit_id"]

    audit_response = await client.get(
        "/api/v1/microsoft/internal/audit",
        headers=internal_headers,
        params={"connection_id": connection["connection_id"]},
    )
    assert audit_response.status_code == 200
    audit_payload = audit_response.json()
    responses.append(audit_payload)
    audited_operations = {event["operation"] for event in audit_payload}
    assert {"outlook.search_emails", "calendar.create_event"} <= audited_operations
    calendar_events = [event for event in audit_payload if event["operation"] == "calendar.create_event"]
    assert {event["status"] for event in calendar_events} == {"confirmation_required", "success"}
    confirmation_audits = [event for event in calendar_events if event["status"] == "confirmation_required"]
    success_audits = [event for event in calendar_events if event["status"] == "success"]
    assert [event["audit_id"] for event in confirmation_audits] == [confirmation_payload["audit_id"]]
    assert [event["audit_id"] for event in success_audits] == [confirmed_payload["audit_id"]]
    assert (
        confirmation_audits[0]["context"]["confirmation_id"] == confirmation_payload["confirmation"]["confirmation_id"]
    )

    confirmation_audit_response = await client.get(
        "/api/v1/microsoft/internal/audit",
        headers=internal_headers,
        params={"connection_id": connection["connection_id"], "status": "confirmation_required"},
    )
    assert confirmation_audit_response.status_code == 200
    responses.append(confirmation_audit_response.json())
    assert [event["audit_id"] for event in confirmation_audit_response.json()] == [confirmation_payload["audit_id"]]

    success_audit_response = await client.get(
        "/api/v1/microsoft/internal/audit",
        headers=internal_headers,
        params={"connection_id": connection["connection_id"], "status": "success"},
    )
    assert success_audit_response.status_code == 200
    responses.append(success_audit_response.json())
    success_audit_ids = {event["audit_id"] for event in success_audit_response.json()}
    assert confirmed_payload["audit_id"] in success_audit_ids
    assert read_payload["audit_id"] in success_audit_ids

    _assert_no_secrets(responses)


async def test_contract_internal_auth_errors_are_http_status_codes(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
) -> None:
    invoke_payload = _invoke_payload("missing-connection", "outlook.search_emails", params={"top": 1})

    missing_key_response = await client.post("/api/v1/microsoft/invoke", json=invoke_payload)
    assert missing_key_response.status_code == 401

    invalid_key_response = await client.post(
        "/api/v1/microsoft/invoke",
        headers={INTERNAL_API_KEY_HEADER: "wrong", USER_ID_HEADER: _user_id(logged_in_headers)},
        json=invoke_payload,
    )
    assert invalid_key_response.status_code == 403

    missing_user_response = await client.post(
        "/api/v1/microsoft/invoke",
        headers={INTERNAL_API_KEY_HEADER: INTERNAL_API_KEY},
        json=invoke_payload,
    )
    assert missing_user_response.status_code == 401
