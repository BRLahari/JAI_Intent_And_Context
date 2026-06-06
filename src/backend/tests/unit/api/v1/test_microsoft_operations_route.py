from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from lfx.components.microsoft.connector_service.security import INTERNAL_API_KEY_HEADER

if TYPE_CHECKING:
    from httpx import AsyncClient

pytestmark = pytest.mark.asyncio

INTERNAL_API_KEY = "microsoft-operations-route-key"
EXPECTED_OPERATION_KEYS = {
    "operation",
    "application",
    "service",
    "api_family",
    "risk_level",
    "phase",
    "required_scopes",
    "requires_confirmation",
    "supports_mock",
    "description",
    "request_fields",
    "response_fields",
}


@pytest.fixture(autouse=True)
def configure_connector(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_ENABLED", "true")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY", INTERNAL_API_KEY)


def _internal_headers() -> dict[str, str]:
    return {INTERNAL_API_KEY_HEADER: INTERNAL_API_KEY}


async def test_returns_all_operations(client: AsyncClient) -> None:
    response = await client.get("/api/v1/microsoft/operations", headers=_internal_headers())

    assert response.status_code == 200
    payload = response.json()
    assert "operations" in payload
    assert payload["operations"]
    assert all(operation.keys() >= EXPECTED_OPERATION_KEYS for operation in payload["operations"])


async def test_filter_by_application_works(client: AsyncClient) -> None:
    response = await client.get(
        "/api/v1/microsoft/operations",
        headers=_internal_headers(),
        params={"application": "Outlook Mail"},
    )

    assert response.status_code == 200
    operations = response.json()["operations"]
    assert operations
    assert all(operation["application"] == "Outlook Mail" for operation in operations)


async def test_filter_by_risk_level_works(client: AsyncClient) -> None:
    response = await client.get(
        "/api/v1/microsoft/operations",
        headers=_internal_headers(),
        params={"risk_level": "write_high"},
    )

    assert response.status_code == 200
    operations = response.json()["operations"]
    assert operations
    assert all(operation["risk_level"] == "write_high" for operation in operations)


async def test_write_high_operations_show_requires_confirmation_true(client: AsyncClient) -> None:
    response = await client.get(
        "/api/v1/microsoft/operations",
        headers=_internal_headers(),
        params={"risk_level": "write_high"},
    )

    assert response.status_code == 200
    operations = response.json()["operations"]
    assert operations
    assert all(operation["requires_confirmation"] is True for operation in operations)


async def test_no_secrets_in_response(client: AsyncClient) -> None:
    response = await client.get("/api/v1/microsoft/operations", headers=_internal_headers())

    assert response.status_code == 200
    response_text = json.dumps(response.json())
    forbidden_values = (
        "access_token",
        "refresh_token",
        "encrypted_refresh_token",
        "encrypted_token",
        "token_material",
        "Bearer ",
        "bearer ",
        "client_secret",
        "clientSecret",
        "client secrets",
        INTERNAL_API_KEY,
    )
    assert all(forbidden_value not in response_text for forbidden_value in forbidden_values)
