import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio


async def test_microsoft_connector_health(client: AsyncClient) -> None:
    response = await client.get("/api/v1/microsoft/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "microsoft-connector"}


async def test_microsoft_oauth_callback_is_public_but_rejects_disabled_connector(client: AsyncClient) -> None:
    response = await client.get("/api/v1/microsoft/oauth/callback?code=code&state=state")

    assert response.status_code == 503
    assert response.json() == {"detail": "Microsoft connector is disabled."}


async def test_create_microsoft_connection_omits_token_material(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_ENABLED", "true")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")

    response = await client.post(
        "/api/v1/microsoft/connections",
        json={"service": "graph", "requested_scopes": ["User.Read"]},
        headers=logged_in_headers,
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["connection_id"].startswith("mconn_mock_")
    assert payload["status"] == "active"
    assert "access_token" not in payload
    assert "refresh_token" not in payload
    assert "encrypted_refresh_token" not in payload
