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
    "display_name",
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
FORBIDDEN_SECRET_KEYS = (
    "client_secret",
    "access_token",
    "refresh_token",
    "connector_api_key",
)


@pytest.fixture(autouse=True)
def configure_connector(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_ENABLED", "true")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY", INTERNAL_API_KEY)


def _internal_headers(*, key: str = INTERNAL_API_KEY) -> dict[str, str]:
    return {INTERNAL_API_KEY_HEADER: key}


async def test_returns_all_operations(client: AsyncClient) -> None:
    response = await client.get("/api/v1/microsoft/operations", headers=_internal_headers())

    assert response.status_code == 200
    payload = response.json()
    assert "operations" in payload
    assert payload["operations"]
    assert all(operation.keys() >= EXPECTED_OPERATION_KEYS for operation in payload["operations"])
    assert all(not operation["operation"].startswith("graph.") for operation in payload["operations"])
    assert any(
        operation
        == {
            "operation": "outlook.search_emails",
            "application": "outlook_mail",
            "display_name": "Outlook Mail",
            "service": "graph",
            "api_family": "microsoft_graph",
            "risk_level": "read",
            "phase": "phase_1",
            "required_scopes": ["Mail.Read"],
            "requires_confirmation": False,
            "supports_mock": True,
            "description": "Search Outlook mail messages for the connected mailbox.",
            "request_fields": ["query", "folder_id", "top", "select"],
            "response_fields": ["messages", "next_link"],
        }
        for operation in payload["operations"]
    )


async def test_filter_by_application_uses_snake_case_and_returns_outlook_mail(client: AsyncClient) -> None:
    response = await client.get(
        "/api/v1/microsoft/operations",
        headers=_internal_headers(),
        params={"application": "outlook_mail"},
    )

    assert response.status_code == 200
    operations = response.json()["operations"]
    assert operations
    assert all(operation["application"] == "outlook_mail" for operation in operations)
    assert all(operation["display_name"] == "Outlook Mail" for operation in operations)


async def test_filter_by_phase_two_returns_excel_todo_onedrive_and_planner(client: AsyncClient) -> None:
    response = await client.get(
        "/api/v1/microsoft/operations",
        headers=_internal_headers(),
        params={"phase": "phase_2"},
    )

    assert response.status_code == 200
    operations = response.json()["operations"]
    assert operations
    assert all(operation["phase"] == "phase_2" for operation in operations)
    applications = {operation["application"] for operation in operations}
    assert {"excel", "todo", "onedrive", "planner"} <= applications


async def test_filter_by_risk_level_write_high_requires_confirmation(client: AsyncClient) -> None:
    response = await client.get(
        "/api/v1/microsoft/operations",
        headers=_internal_headers(),
        params={"risk_level": "write_high"},
    )

    assert response.status_code == 200
    operations = response.json()["operations"]
    assert operations
    assert all(operation["risk_level"] == "write_high" for operation in operations)
    assert all(operation["requires_confirmation"] is True for operation in operations)


@pytest.mark.parametrize(
    ("filter_name", "filter_value"),
    [
        ("service", "graph"),
        ("api_family", "microsoft_graph"),
        ("phase", "phase_1"),
    ],
)
async def test_supports_metadata_filters(client: AsyncClient, filter_name: str, filter_value: str) -> None:
    response = await client.get(
        "/api/v1/microsoft/operations",
        headers=_internal_headers(),
        params={filter_name: filter_value},
    )

    assert response.status_code == 200
    operations = response.json()["operations"]
    assert operations
    assert all(operation[filter_name] == filter_value for operation in operations)


async def test_no_secrets_in_response(client: AsyncClient) -> None:
    response = await client.get("/api/v1/microsoft/operations", headers=_internal_headers())

    assert response.status_code == 200
    response_text = json.dumps(response.json())
    assert all(secret_key not in response_text for secret_key in FORBIDDEN_SECRET_KEYS)
    assert INTERNAL_API_KEY not in response_text


async def test_wrong_internal_key_returns_403(client: AsyncClient) -> None:
    response = await client.get("/api/v1/microsoft/operations", headers=_internal_headers(key="wrong-key"))

    assert response.status_code == 403


async def test_missing_internal_key_returns_401(client: AsyncClient) -> None:
    response = await client.get("/api/v1/microsoft/operations")

    assert response.status_code == 401
