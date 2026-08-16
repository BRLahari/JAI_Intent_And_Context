from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx
from httpx import AsyncClient
from langflow.api.v1.microsoft import _authorized_applications, _requested_application_summaries
from langflow.services.auth.microsoft_token_crypto import install_microsoft_refresh_token_crypto
from langflow.services.database.models.microsoft_connector.model import (
    MicrosoftConnection,
    MicrosoftConnectionSlot,
    MicrosoftTokenRecord,
)
from langflow.services.deps import session_scope
from lfx.components.microsoft._shared.schemas import ConnectionStatus
from lfx.components.microsoft.connector_client.models import MicrosoftConnectionStatusResponse
from lfx.components.microsoft.connector_service.security import INTERNAL_API_KEY_HEADER, USER_ID_HEADER
from sqlmodel import select

pytestmark = pytest.mark.asyncio

RAW_ACCESS_TOKEN = "raw-api-access-token-from-microsoft"  # noqa: S105
RAW_REFRESH_TOKEN = "raw-api-refresh-token-from-microsoft"  # noqa: S105
TOKEN_URL = "https://login.microsoftonline.com/common/oauth2/v2.0/token"  # noqa: S105
GRAPH_ME_URL = "https://graph.microsoft.com/v1.0/me?$select=id,userPrincipalName,mail"


@pytest.fixture(autouse=True)
def enable_microsoft_connector(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_UPDATE_STARTER_PROJECTS", "false")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_ENABLED", "true")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_OAUTH_STATE_SECRET", "state-secret")
    install_microsoft_refresh_token_crypto()


def _enable_live_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "live")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CLIENT_ID", "client-id")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CLIENT_SECRET", "client-secret")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_TENANT_MODE", "common")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_REDIRECT_URI", "https://app.example.test/oauth/callback")


def _mock_graph_me(
    *,
    microsoft_user_id: str = "ms-user-123",
    user_principal_name: str = "tester@example.com",
    mail: str = "tester@example.com",
) -> respx.Route:
    return respx.get(GRAPH_ME_URL).mock(
        return_value=httpx.Response(
            200,
            json={"id": microsoft_user_id, "userPrincipalName": user_principal_name, "mail": mail},
        )
    )


def _assert_no_token_fields(value: Any) -> None:
    if isinstance(value, dict):
        forbidden = {"access_token", "refresh_token", "encrypted_refresh_token", "token"}
        assert forbidden.isdisjoint(value)
        assert not any("secret" in key.casefold() or "key" in key.casefold() for key in value)
        for nested in value.values():
            _assert_no_token_fields(nested)
    elif isinstance(value, list):
        for nested in value:
            _assert_no_token_fields(nested)


def _assert_raw_tokens_absent(value: Any) -> None:
    serialized = json.dumps(value, default=str)
    assert RAW_ACCESS_TOKEN not in serialized
    assert RAW_REFRESH_TOKEN not in serialized


async def test_authorized_applications_honor_implied_microsoft_scopes() -> None:
    assert "powerpoint" in _authorized_applications(["Files.ReadWrite.All"])
    assert "onedrive" in _authorized_applications(["Files.ReadWrite.All"])

    files_read_all_applications = _authorized_applications(["Files.Read.All"])
    assert "excel" in files_read_all_applications
    assert "onedrive" in files_read_all_applications

    assert "powerbi" in _authorized_applications(["Dataset.ReadWrite.All"])
    # Fabric's permissions are item-shaped. This previously asserted "Fabric.ReadWrite.All",
    # a scope Entra does not publish, so it pinned a consent request that could never be
    # granted -- and Item.ReadWrite.All must imply Item.Execute.All for run_pipeline.
    assert "fabric" in _authorized_applications(["Item.ReadWrite.All"])
    assert "fabric" in _authorized_applications(["Workspace.Read.All"])

    user_impersonation_applications = _authorized_applications(["user_impersonation"])
    assert "dataverse" in user_impersonation_applications
    assert "dynamics" in user_impersonation_applications


async def test_requested_application_summaries_use_display_names() -> None:
    assert _requested_application_summaries(["powerpoint", "onedrive", "powerbi", "fabric"]) == [
        "PowerPoint",
        "OneDrive",
        "Power BI",
        "Microsoft Fabric",
    ]


async def _fetch_token_record(connection_id: str) -> MicrosoftTokenRecord | None:
    async with session_scope() as session:
        statement = select(MicrosoftTokenRecord).where(MicrosoftTokenRecord.connection_id == connection_id)
        return (await session.exec(statement)).first()


async def _fetch_slot_bindings(flow_id: str, connection_slot: str) -> list[MicrosoftConnectionSlot]:
    async with session_scope() as session:
        statement = select(MicrosoftConnectionSlot).where(
            MicrosoftConnectionSlot.flow_id == flow_id,
            MicrosoftConnectionSlot.connection_slot == connection_slot,
        )
        return list((await session.exec(statement)).all())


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
                "scope": "User.Read Mail.Read Mail.Send Calendars.ReadWrite Files.ReadWrite.All openid profile email",
                "token_type": "Bearer",
            },
        )
    )
    _mock_graph_me()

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
    assert token_record.scope_snapshot == [
        "User.Read",
        "Mail.Read",
        "Mail.Send",
        "Calendars.ReadWrite",
        "Files.ReadWrite.All",
        "openid",
        "profile",
        "email",
    ]
    connection = await _fetch_connection(created["connection_id"])
    assert connection is not None
    assert connection.granted_scopes != ["User.Read", "offline_access"]
    assert "Mail.Read" in connection.granted_scopes
    assert "Mail.Send" in connection.granted_scopes
    assert "Calendars.ReadWrite" in connection.granted_scopes
    assert "Files.ReadWrite.All" in connection.granted_scopes
    assert "offline_access" in connection.granted_scopes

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


@respx.mock
async def test_callback_binds_slot_from_signed_connection_metadata(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_live_mode(monkeypatch)
    create_response = await client.post(
        "/api/v1/microsoft/connection-slots/default/authorize",
        json={
            "flow_id": "signed-flow",
            "requested_scopes": ["User.Read", "offline_access"],
            "return_url": "/flows/signed-flow",
        },
        headers=logged_in_headers,
    )
    assert create_response.status_code == 201
    created = create_response.json()
    state = parse_qs(urlparse(created["authorization_url"]).query)["state"][0]
    respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "access_token": RAW_ACCESS_TOKEN,
                "refresh_token": RAW_REFRESH_TOKEN,
                "expires_in": 3600,
                "scope": "User.Read Mail.Read Mail.Send Calendars.ReadWrite Files.ReadWrite.All openid profile email",
                "token_type": "Bearer",
            },
        )
    )
    _mock_graph_me()

    callback_response = await client.get(
        "/api/v1/microsoft/oauth/callback",
        params={"code": "authorization-code", "state": state, "response_mode": "json"},
    )

    assert callback_response.status_code == 200
    slot_response = await client.get(
        "/api/v1/microsoft/connection-slots/default",
        params={"flow_id": "signed-flow"},
        headers=logged_in_headers,
    )
    assert slot_response.status_code == 200
    slot_payload = slot_response.json()
    assert slot_payload["status"] == "active"
    assert slot_payload["connection_id"] == created["connection_id"]
    assert "Mail.Read" in slot_payload["granted_scopes"]
    assert "Mail.Send" in slot_payload["granted_scopes"]
    assert "Calendars.ReadWrite" in slot_payload["granted_scopes"]
    assert "Files.ReadWrite.All" in slot_payload["granted_scopes"]
    assert "offline_access" in slot_payload["granted_scopes"]
    assert slot_payload["authorized_applications"]
    _assert_no_token_fields(slot_payload)
    _assert_raw_tokens_absent(slot_payload)


@respx.mock
async def test_browser_callback_redirects_to_original_canvas_return_url(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_live_mode(monkeypatch)
    create_response = await client.post(
        "/api/v1/microsoft/connection-slots/default/authorize",
        json={
            "flow_id": "redirect-flow",
            "requested_scopes": ["User.Read", "offline_access"],
            "return_url": "/flows/redirect-flow?panel=microsoft",
        },
        headers=logged_in_headers,
    )
    assert create_response.status_code == 201
    state = parse_qs(urlparse(create_response.json()["authorization_url"]).query)["state"][0]
    respx.post(TOKEN_URL).mock(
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
    _mock_graph_me()

    callback_response = await client.get(
        "/api/v1/microsoft/oauth/callback",
        params={"code": "authorization-code", "state": state},
        headers={"accept": "text/html"},
    )

    assert callback_response.status_code == 303
    assert callback_response.headers["location"] == "/flows/redirect-flow?panel=microsoft"


@respx.mock
async def test_forged_callback_query_params_cannot_alter_slot_binding_metadata(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_live_mode(monkeypatch)
    create_response = await client.post(
        "/api/v1/microsoft/connection-slots/default/authorize",
        json={"flow_id": "original-flow", "requested_scopes": ["User.Read", "offline_access"]},
        headers=logged_in_headers,
    )
    assert create_response.status_code == 201
    created = create_response.json()
    state = parse_qs(urlparse(created["authorization_url"]).query)["state"][0]
    respx.post(TOKEN_URL).mock(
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
    _mock_graph_me()

    callback_response = await client.get(
        "/api/v1/microsoft/oauth/callback",
        params={
            "code": "authorization-code",
            "state": state,
            "response_mode": "json",
            "flow_id": "forged-flow",
            "connection_slot": "forged_slot",
            "user_id": "00000000-0000-0000-0000-000000000999",
        },
    )

    assert callback_response.status_code == 200
    original_slot_response = await client.get(
        "/api/v1/microsoft/connection-slots/default",
        params={"flow_id": "original-flow"},
        headers=logged_in_headers,
    )
    forged_flow_response = await client.get(
        "/api/v1/microsoft/connection-slots/default",
        params={"flow_id": "forged-flow"},
        headers=logged_in_headers,
    )
    forged_slot_response = await client.get(
        "/api/v1/microsoft/connection-slots/forged_slot",
        params={"flow_id": "original-flow"},
        headers=logged_in_headers,
    )
    assert original_slot_response.json()["connection_id"] == created["connection_id"]
    assert original_slot_response.json()["status"] == "active"
    assert forged_flow_response.json()["status"] == "missing"
    assert forged_slot_response.json()["status"] == "missing"


@respx.mock
async def test_json_callback_mode_still_returns_connection_payload_when_explicitly_requested(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_live_mode(monkeypatch)
    create_response = await client.post(
        "/api/v1/microsoft/connection-slots/default/authorize",
        json={
            "flow_id": "json-flow",
            "requested_scopes": ["User.Read", "offline_access"],
            "return_url": "/flows/json-flow",
        },
        headers=logged_in_headers,
    )
    assert create_response.status_code == 201
    created = create_response.json()
    state = parse_qs(urlparse(created["authorization_url"]).query)["state"][0]
    respx.post(TOKEN_URL).mock(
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
    _mock_graph_me()

    callback_response = await client.get(
        "/api/v1/microsoft/oauth/callback",
        params={"code": "authorization-code", "state": state, "response_mode": "json"},
        headers={"accept": "text/html"},
    )

    assert callback_response.status_code == 200
    payload = callback_response.json()
    assert payload["connection_id"] == created["connection_id"]
    assert payload["status"] == ConnectionStatus.ACTIVE.value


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


async def test_authorize_connection_slot_adds_application_scopes_without_explicit_scopes(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")

    response = await client.post(
        "/api/v1/microsoft/connection-slots/default/authorize",
        json={"flow_id": "flow-slot-1", "requested_applications": ["powerpoint"]},
        headers=logged_in_headers,
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["connection_slot"] == "default"
    assert payload["status"] == "active"
    assert payload["connection_id"].startswith("mconn_mock_")
    assert "powerpoint" in payload["authorized_applications"]
    assert "offline_access" in payload["granted_scopes"]
    _assert_no_token_fields(payload)
    _assert_raw_tokens_absent(payload)


async def test_authorize_connection_slot_preserves_explicit_scopes_and_adds_application_scopes(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")

    response = await client.post(
        "/api/v1/microsoft/connection-slots/default/authorize",
        json={
            "flow_id": "flow-slot-2",
            "requested_applications": ["powerpoint"],
            "requested_scopes": ["Files.ReadWrite.All"],
        },
        headers=logged_in_headers,
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["connection_slot"] == "default"
    assert payload["status"] == "active"
    assert "Files.ReadWrite.All" in payload["granted_scopes"]
    assert "powerpoint" in payload["authorized_applications"]
    _assert_no_token_fields(payload)
    _assert_raw_tokens_absent(payload)


async def test_connection_slot_get_returns_missing_when_not_connected(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
) -> None:
    response = await client.get(
        "/api/v1/microsoft/connection-slots/default",
        params={"flow_id": "missing-flow"},
        headers=logged_in_headers,
    )

    assert response.status_code == 200
    assert response.json()["status"] == "missing"
    assert response.json()["connection_id"] is None


async def test_connection_slot_is_scoped_by_flow_id_and_has_no_secret_strings(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")
    create_response = await client.post(
        "/api/v1/microsoft/connection-slots/default/authorize",
        json={"flow_id": "owner-flow", "requested_scopes": ["User.Read", "Files.ReadWrite"]},
        headers=logged_in_headers,
    )
    assert create_response.status_code == 201

    owner_response = await client.get(
        "/api/v1/microsoft/connection-slots/default",
        params={"flow_id": "owner-flow"},
        headers=logged_in_headers,
    )
    other_flow_response = await client.get(
        "/api/v1/microsoft/connection-slots/default",
        params={"flow_id": "other-flow"},
        headers=logged_in_headers,
    )

    assert owner_response.status_code == 200
    assert owner_response.json()["status"] == "active"
    assert other_flow_response.status_code == 200
    assert other_flow_response.json()["status"] == "missing"
    serialized = json.dumps(owner_response.json(), default=str)
    for forbidden in ("access_token", "refresh_token", "encrypted_refresh_token", "client_secret", "connector_api_key"):
        assert forbidden not in serialized


async def test_connection_slot_resolution_returns_newest_active_binding_and_ignores_stale_duplicates(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")
    first = await client.post(
        "/api/v1/microsoft/connection-slots/default/authorize",
        json={"flow_id": "duplicate-active-flow", "requested_scopes": ["User.Read"]},
        headers=logged_in_headers,
    )
    assert first.status_code == 201
    old_connection_id = first.json()["connection_id"]

    second = await client.post(
        "/api/v1/microsoft/connection-slots/default/authorize",
        json={"flow_id": "duplicate-active-flow", "requested_scopes": ["Mail.Read"]},
        headers=logged_in_headers,
    )
    assert second.status_code == 201
    newest_connection_id = second.json()["connection_id"]

    old_created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    newest_created_at = old_created_at + timedelta(minutes=1)
    async with session_scope() as session:
        old_binding = (
            await session.exec(
                select(MicrosoftConnectionSlot).where(MicrosoftConnectionSlot.connection_id == old_connection_id)
            )
        ).one()
        newest_binding = (
            await session.exec(
                select(MicrosoftConnectionSlot).where(MicrosoftConnectionSlot.connection_id == newest_connection_id)
            )
        ).one()
        old_binding.status = "active"
        old_binding.created_at = old_created_at
        old_binding.updated_at = old_created_at
        old_binding.superseded_at = None
        newest_binding.status = "active"
        newest_binding.created_at = newest_created_at
        newest_binding.updated_at = newest_created_at
        session.add(old_binding)
        session.add(newest_binding)
        await session.commit()

    slot_bindings = await _fetch_slot_bindings("duplicate-active-flow", "default")
    active_bindings = [binding for binding in slot_bindings if binding.status == "active"]
    assert {binding.connection_id for binding in active_bindings} == {old_connection_id, newest_connection_id}

    response = await client.get(
        "/api/v1/microsoft/connection-slots/default",
        params={"flow_id": "duplicate-active-flow"},
        headers=logged_in_headers,
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "active"
    assert payload["connection_id"] == newest_connection_id
    assert "Mail.Read" in payload["granted_scopes"]


async def test_reconsent_retains_existing_scopes_adds_requested_application_scopes_and_replaces_slot(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")
    first = await client.post(
        "/api/v1/microsoft/connection-slots/default/authorize",
        json={"flow_id": "reconsent-flow", "requested_scopes": ["User.Read", "Mail.Read"]},
        headers=logged_in_headers,
    )
    assert first.status_code == 201
    old_connection_id = first.json()["connection_id"]

    second = await client.post(
        "/api/v1/microsoft/connection-slots/default/reconsent",
        json={
            "flow_id": "reconsent-flow",
            "missing_scopes": ["Files.ReadWrite.All"],
            "applications": ["powerpoint"],
            "return_url": "/flows/reconsent-flow?panel=microsoft",
        },
        headers=logged_in_headers,
    )

    assert second.status_code == 200
    payload = second.json()
    assert payload["connection_id"] != old_connection_id
    assert "Mail.Read" in payload["granted_scopes"]
    assert "Files.ReadWrite.All" in payload["granted_scopes"]
    assert "offline_access" in payload["granted_scopes"]
    assert "User.Read" in payload["granted_scopes"]
    assert "powerpoint" in payload["authorized_applications"]
    _assert_no_token_fields(payload)

    new_connection = await _fetch_connection(payload["connection_id"])
    assert new_connection is not None
    assert new_connection.metadata_["return_url"] == "/flows/reconsent-flow?panel=microsoft"

    old_connection = await _fetch_connection(old_connection_id)
    assert old_connection is not None
    assert old_connection.status == ConnectionStatus.REVOKED.value
    assert old_connection.revoked_at is not None

    slot_bindings = await _fetch_slot_bindings("reconsent-flow", "default")
    old_slots = [slot for slot in slot_bindings if slot.connection_id == old_connection_id]
    new_slots = [slot for slot in slot_bindings if slot.connection_id == payload["connection_id"]]
    assert len(old_slots) == 1
    assert old_slots[0].status == "superseded"
    assert old_slots[0].superseded_at is not None
    assert len(new_slots) == 1
    assert new_slots[0].status == "active"

    slot_response = await client.get(
        "/api/v1/microsoft/connection-slots/default",
        params={"flow_id": "reconsent-flow"},
        headers=logged_in_headers,
    )
    assert slot_response.status_code == 200
    assert slot_response.json()["connection_id"] == payload["connection_id"]
    _assert_no_token_fields(slot_response.json())


async def test_legacy_connections_route_remains_backwards_compatible(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")

    response = await client.post(
        "/api/v1/microsoft/connections",
        json={"service": "graph", "tenant_id": "common", "requested_scopes": ["User.Read"]},
        headers=logged_in_headers,
    )

    assert response.status_code == 201
    assert set(response.json()) >= {"connection_id", "service", "status", "tenant_id", "granted_scopes"}
