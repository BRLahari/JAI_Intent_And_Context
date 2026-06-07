import json
from uuid import uuid4

import pytest
from httpx import AsyncClient
from langflow.api.v1.microsoft_dependencies import microsoft_repository
from langflow.services.deps import session_scope
from lfx.components.microsoft.connector_service.audit import create_audit_event

pytestmark = pytest.mark.asyncio

_FORBIDDEN_AUDIT_KEYS = {
    "token",
    "refresh_token",
    "bearer_token",
    "authorization_header",
    "password",
    "client_secret",
    "cookie",
    "nested_secret",
    "api_secret",
}


@pytest.fixture(autouse=True)
def enable_microsoft_connector(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_ENABLED", "true")


async def _create_event(**overrides):
    async with session_scope() as session:
        values = {
            "request_hash": "request-hash",
            "operation": "mail.send",
            "application": "outlook",
            "connection_id": "connection-id",
            "status": "success",
            "risk_level": "write_high",
            "service": "graph",
            "api_family": "mail",
            "user_id": uuid4(),
            "tenant_id": "tenant-id",
        }
        values.update(overrides)
        return await create_audit_event(microsoft_repository(session), **values)


async def test_audit_query_filters_connection_operation_application_and_status(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    active_user,
) -> None:
    suffix = uuid4().hex
    matching_values = {
        "connection_id": f"matching-connection-{suffix}",
        "operation": f"matching-operation-{suffix}",
        "application": f"matching-application-{suffix}",
        "status": f"matching-status-{suffix}",
    }
    matching = await _create_event(**matching_values, user_id=active_user.id)
    await _create_event(
        user_id=active_user.id,
        connection_id=f"other-connection-{suffix}",
        operation=f"other-operation-{suffix}",
        application=f"other-application-{suffix}",
        status=f"other-status-{suffix}",
    )

    for filter_name, filter_value in matching_values.items():
        response = await client.get(
            "/api/v1/microsoft/audit",
            headers=logged_in_headers,
            params={filter_name: filter_value},
        )

        assert response.status_code == 200
        assert [event["audit_id"] for event in response.json()] == [matching.audit_id]


async def test_audit_response_never_includes_secret_material(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    active_user,
) -> None:
    connection_id = f"secret-audit-{uuid4().hex}"
    secret_values = {
        "token": "plain-token-value",
        "refresh_token": "refresh-token-value",
        "bearer_token": "bearer-token-value",
        "authorization_header": "Bearer authorization-header-value",
        "password": "password-value",
        "client_secret": "client-secret-value",
        "cookie": "cookie-value",
        "nested_secret": "nested-secret-value",
    }
    await _create_event(
        connection_id=connection_id,
        user_id=active_user.id,
        context={
            **secret_values,
            "message": "Request used Bearer free-text-bearer-value",
            "nested": {"api_secret": "api-secret-value", "safe": "visible"},
        },
        error_message="authorization=Bearer error-bearer-value password=password-in-error",
    )

    response = await client.get(
        "/api/v1/microsoft/audit",
        headers=logged_in_headers,
        params={"connection_id": connection_id},
    )

    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 1
    serialized = json.dumps(payload).casefold()
    for secret_value in (
        *secret_values.values(),
        "free-text-bearer-value",
        "api-secret-value",
        "error-bearer-value",
        "password-in-error",
    ):
        assert secret_value.casefold() not in serialized
    assert payload[0]["context"]["nested"] == {"safe": "visible"}

    def assert_forbidden_keys_absent(value) -> None:
        if isinstance(value, dict):
            assert _FORBIDDEN_AUDIT_KEYS.isdisjoint(value)
            for nested_value in value.values():
                assert_forbidden_keys_absent(nested_value)
        elif isinstance(value, list):
            for nested_value in value:
                assert_forbidden_keys_absent(nested_value)

    assert_forbidden_keys_absent(payload)


async def test_audit_route_only_returns_logged_in_user_events(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    active_user,
) -> None:
    connection_id = f"user-scoped-audit-{uuid4().hex}"
    logged_in_event = await _create_event(
        connection_id=connection_id,
        user_id=active_user.id,
        request_hash="logged-in-user-event",
        context={"owner": "logged-in"},
    )
    other_user_event = await _create_event(
        connection_id=connection_id,
        user_id=uuid4(),
        request_hash="other-user-event",
        context={"owner": "other"},
    )

    response = await client.get(
        "/api/v1/microsoft/audit",
        headers=logged_in_headers,
        params={"connection_id": connection_id},
    )

    assert response.status_code == 200
    assert [event["audit_id"] for event in response.json()] == [logged_in_event.audit_id]
    assert other_user_event.audit_id not in {event["audit_id"] for event in response.json()}
