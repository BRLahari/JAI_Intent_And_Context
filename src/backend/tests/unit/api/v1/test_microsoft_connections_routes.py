from __future__ import annotations

import json
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx
from httpx import AsyncClient
from langflow.services.auth.microsoft_token_crypto import install_microsoft_refresh_token_crypto
from langflow.services.database.models.microsoft_connector.model import MicrosoftConnection, MicrosoftTokenRecord
from langflow.services.deps import session_scope
from lfx.components.microsoft._shared.schemas import ConnectionStatus
from lfx.components.microsoft.connector_client.models import MicrosoftConnectionStatusResponse
from lfx.components.microsoft.connector_service.security import INTERNAL_API_KEY_HEADER, USER_ID_HEADER
from sqlmodel import select

pytestmark = pytest.mark.asyncio

RAW_ACCESS_TOKEN = "raw-api-access-token-from-microsoft"  # noqa: S105
RAW_REFRESH_TOKEN = "raw-api-refresh-token-from-microsoft"  # noqa: S105
TOKEN_URL = "https://login.microsoftonline.com/common/oauth2/v2.0/token"  # noqa: S105


@pytest.fixture(autouse=True)
def enable_microsoft_connector(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_ENABLED", "true")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_OAUTH_STATE_SECRET", "state-secret")
    install_microsoft_refresh_token_crypto()


def _enable_live_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "live")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CLIENT_ID", "client-id")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CLIENT_SECRET", "client-secret")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_TENANT_MODE", "common")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_REDIRECT_URI", "https://app.example.test/oauth/callback")


def _assert_no_token_fields(value: Any) -> None:
    if isinstance(value, dict):
        forbidden = {"access_token", "refresh_token", "encrypted_refresh_token", "token"}
        assert forbidden.isdisjoint(value)
        for nested in value.values():
            _assert_no_token_fields(nested)
    elif isinstance(value, list):
        for nested in value:
            _assert_no_token_fields(nested)


def _assert_raw_tokens_absent(value: Any) -> None:
    serialized = json.dumps(value, default=str)
    assert RAW_ACCESS_TOKEN not in serialized
    assert RAW_REFRESH_TOKEN not in serialized


async def _fetch_token_record(connection_id: str) -> MicrosoftTokenRecord | None:
    async with session_scope() as session:
        statement = select(MicrosoftTokenRecord).where(MicrosoftTokenRecord.connection_id == connection_id)
        return (await session.exec(statement)).first()


async def _fetch_connection(connection_id: str) -> MicrosoftConnection | None:
    async with session_scope() as session:
        statement = select(MicrosoftConnection).where(MicrosoftConnection.connection_id == connection_id)
        return (await session.exec(statement)).first()


async def test_create_connection_returns_mock_active_connection_with_granted_scopes_without_tokens(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")

    response = await client.post(
        "/api/v1/microsoft/connections",
        json={"service": "graph", "tenant_id": "common", "requested_scopes": ["User.Read", "Mail.Read"]},
        headers=logged_in_headers,
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["connection_id"].startswith("mconn_mock_")
    assert payload["service"] == "graph"
    assert payload["status"] == ConnectionStatus.ACTIVE.value
    assert payload["granted_scopes"] == ["User.Read", "Mail.Read"]
    assert payload["authorization_url"] is None
    _assert_no_token_fields(payload)
    _assert_raw_tokens_absent(payload)


async def test_create_connection_returns_live_pending_connection_and_authorization_url(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_live_mode(monkeypatch)

    response = await client.post(
        "/api/v1/microsoft/connections",
        json={"service": "graph", "tenant_id": "common", "requested_scopes": ["User.Read", "offline_access"]},
        headers=logged_in_headers,
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["service"] == "graph"
    assert payload["status"] == ConnectionStatus.PENDING.value
    assert payload["authorization_url"].startswith("https://login.microsoftonline.com/common/oauth2/v2.0/authorize?")
    assert parse_qs(urlparse(payload["authorization_url"]).query)["state"]
    _assert_no_token_fields(payload)


async def test_callback_with_invalid_state_fails_with_controlled_http_error(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_live_mode(monkeypatch)

    response = await client.get("/api/v1/microsoft/oauth/callback", params={"code": "code", "state": "invalid-state"})

    assert response.status_code == 400
    payload = response.json()
    assert payload["detail"]["code"] == "INVALID_OAUTH_STATE"
    assert "state" in payload["detail"]["message"].casefold()
    _assert_no_token_fields(payload)


@respx.mock
async def test_callback_with_mocked_token_response_stores_encrypted_refresh_token_without_api_token_leakage(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_live_mode(monkeypatch)
    create_response = await client.post(
        "/api/v1/microsoft/connections",
        json={"service": "graph", "tenant_id": "common", "requested_scopes": ["User.Read", "offline_access"]},
        headers=logged_in_headers,
    )
    assert create_response.status_code == 201
    created = create_response.json()
    state = parse_qs(urlparse(created["authorization_url"]).query)["state"][0]
    token_route = respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "access_token": RAW_ACCESS_TOKEN,
                "refresh_token": RAW_REFRESH_TOKEN,
                "expires_in": 3600,
                "scope": "User.Read offline_access",
                "token_type": "Bearer",
            },
        )
    )

    callback_response = await client.get(
        "/api/v1/microsoft/oauth/callback",
        params={"code": "authorization-code", "state": state},
    )

    assert token_route.called
    assert callback_response.status_code == 200
    payload = callback_response.json()
    assert payload["connection_id"] == created["connection_id"]
    assert payload["status"] == ConnectionStatus.ACTIVE.value
    _assert_no_token_fields(payload)
    _assert_raw_tokens_absent(payload)
    token_record = await _fetch_token_record(created["connection_id"])
    assert token_record is not None
    assert token_record.encrypted_refresh_token != RAW_REFRESH_TOKEN
    assert RAW_REFRESH_TOKEN not in token_record.encrypted_refresh_token

    status_response = await client.get(
        f"/api/v1/microsoft/connections/{created['connection_id']}",
        headers=logged_in_headers,
    )
    assert status_response.status_code == 200
    status_payload = status_response.json()
    assert status_payload["service"] == "graph"
    assert status_payload["last_refreshed_at"] is not None
    parsed_status = MicrosoftConnectionStatusResponse.model_validate(status_payload)
    assert parsed_status.service == "graph"
    _assert_no_token_fields(status_payload)
    _assert_raw_tokens_absent(status_payload)


async def test_delete_marks_connection_revoked_without_returning_token_material(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")
    create_response = await client.post(
        "/api/v1/microsoft/connections",
        json={"service": "graph", "tenant_id": "common", "requested_scopes": ["User.Read"]},
        headers=logged_in_headers,
    )
    assert create_response.status_code == 201
    connection_id = create_response.json()["connection_id"]

    delete_response = await client.delete(f"/api/v1/microsoft/connections/{connection_id}", headers=logged_in_headers)

    assert delete_response.status_code == 200
    payload = delete_response.json()
    assert payload["status"] == ConnectionStatus.REVOKED.value
    assert payload["revoked_at"] is not None
    _assert_no_token_fields(payload)
    connection = await _fetch_connection(connection_id)
    assert connection is not None
    assert connection.status == ConnectionStatus.REVOKED.value
    assert connection.revoked_at is not None


async def test_public_and_internal_connection_status_routes_share_schema_without_tokens(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY", "fake-ms-connector-route-key")
    create_response = await client.post(
        "/api/v1/microsoft/connections",
        json={"service": "graph", "tenant_id": "common", "requested_scopes": ["User.Read"]},
        headers=logged_in_headers,
    )
    assert create_response.status_code == 201
    connection_id = create_response.json()["connection_id"]
    connection = await _fetch_connection(connection_id)
    assert connection is not None

    public_response = await client.get(f"/api/v1/microsoft/connections/{connection_id}", headers=logged_in_headers)
    internal_response = await client.get(
        f"/api/v1/microsoft/internal/connections/{connection_id}",
        headers={
            INTERNAL_API_KEY_HEADER: "fake-ms-connector-route-key",
            USER_ID_HEADER: str(connection.user_id),
        },
    )

    assert public_response.status_code == 200
    assert internal_response.status_code == 200
    public_payload = public_response.json()
    internal_payload = internal_response.json()
    assert public_payload == internal_payload
    assert public_payload["service"] == "graph"
    parsed_status = MicrosoftConnectionStatusResponse.model_validate(internal_payload)
    assert parsed_status.connection_id == connection_id
    assert parsed_status.service == "graph"
    _assert_no_token_fields(public_payload)
    _assert_no_token_fields(internal_payload)


async def test_internal_connection_status_returns_403_for_connection_owned_by_different_user(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY", "fake-ms-connector-route-key")
    create_response = await client.post(
        "/api/v1/microsoft/connections",
        json={"service": "graph", "tenant_id": "common", "requested_scopes": ["User.Read"]},
        headers=logged_in_headers,
    )
    assert create_response.status_code == 201
    connection_id = create_response.json()["connection_id"]

    response = await client.get(
        f"/api/v1/microsoft/internal/connections/{connection_id}",
        headers={
            INTERNAL_API_KEY_HEADER: "fake-ms-connector-route-key",
            USER_ID_HEADER: "00000000-0000-0000-0000-000000000999",
        },
    )

    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "OPERATION_NOT_ALLOWED"
