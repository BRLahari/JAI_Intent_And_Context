from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import pytest
from lfx.components.microsoft._shared.errors import MicrosoftErrorCode
from lfx.components.microsoft._shared.schemas import MicrosoftError, MicrosoftInvokeRequest, MicrosoftInvokeResponse
from lfx.components.microsoft.connector_service.security import INTERNAL_API_KEY_HEADER

if TYPE_CHECKING:
    from httpx import AsyncClient

pytestmark = pytest.mark.asyncio

INTERNAL_API_KEY = "fake-ms-connector-route-key"
RAW_ACCESS_TOKEN = "route-access-token-material"  # noqa: S105
RAW_REFRESH_TOKEN = "route-refresh-token-material"  # noqa: S105


@pytest.fixture(autouse=True)
def enable_microsoft_connector(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_ENABLED", "true")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY", INTERNAL_API_KEY)
    monkeypatch.setattr("langflow.api.v1.microsoft._configure_repository", lambda _: None)
    monkeypatch.setattr("langflow.api.v1.microsoft.reset_repository_factory", lambda: None)


def _headers(**extra: str) -> dict[str, str]:
    return {INTERNAL_API_KEY_HEADER: INTERNAL_API_KEY, **extra}


def _body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "operation": "graph.me.get",
        "connection_id": "mconn_fake_doc_example_00000000",
        "payload": {},
    }
    body.update(overrides)
    return body


async def test_invoke_route_requires_internal_api_key(client: AsyncClient) -> None:
    response = await client.post("/api/v1/microsoft/invoke", json=_body())

    assert response.status_code == 401
    payload = response.json()
    assert payload["detail"] == "Microsoft connector internal authentication is required."
    assert INTERNAL_API_KEY not in json.dumps(payload)


async def test_invoke_route_uses_full_endpoint_path_and_internal_api_key(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, MicrosoftInvokeRequest] = {}

    async def fake_invoke(request: MicrosoftInvokeRequest) -> MicrosoftInvokeResponse:
        captured["request"] = request
        return MicrosoftInvokeResponse(operation=request.operation, success=True, result={"id": "user-1"})

    monkeypatch.setattr("langflow.api.v1.microsoft.invoke_microsoft_operation", fake_invoke)

    response = await client.post("/api/v1/microsoft/invoke", headers=_headers(), json=_body())

    assert response.status_code == 200
    payload = response.json()
    assert payload == {
        "operation": "graph.me.get",
        "success": True,
        "audit_id": None,
        "result": {"id": "user-1"},
        "error": None,
        "confirmation": None,
        "metadata": {},
    }
    assert captured["request"].connection_id == "mconn_fake_doc_example_00000000"


async def test_body_context_takes_priority_over_headers_and_x_jai_headers_fill_missing_context(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, MicrosoftInvokeRequest] = {}

    async def fake_invoke(request: MicrosoftInvokeRequest) -> MicrosoftInvokeResponse:
        captured["request"] = request
        return MicrosoftInvokeResponse(operation=request.operation, success=True)

    monkeypatch.setattr("langflow.api.v1.microsoft.invoke_microsoft_operation", fake_invoke)

    response = await client.post(
        "/api/v1/microsoft/invoke",
        headers=_headers(
            **{
                "X-JAI-Flow-Id": "header-flow-id",
                "X-JAI-Session-Id": "header-session-id",
                "X-JAI-Component": "header-component-id",
                "X-JAI-Tool": "header-tool-name",
                "X-Request-Id": "header-request-id",
            }
        ),
        json=_body(
            context={
                "flow_id": "body-flow-id",
                "session_id": None,
                "request_id": "body-request-id",
            }
        ),
    )

    assert response.status_code == 200
    context = captured["request"].context
    assert context is not None
    assert context.flow_id == "body-flow-id"
    assert context.request_id == "body-request-id"
    assert context.session_id == "header-session-id"
    assert context.component_id == "header-component-id"
    assert context.tool == "header-tool-name"


async def test_invoke_route_returns_standard_error_response(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_invoke(request: MicrosoftInvokeRequest) -> MicrosoftInvokeResponse:
        return MicrosoftInvokeResponse(
            operation=request.operation,
            success=False,
            error=MicrosoftError(
                code=MicrosoftErrorCode.MISSING_PERMISSION.value,
                message="Permission is missing for access_token=secret-value.",
                details={"required_scopes": ["User.Read"], "refresh_token": RAW_REFRESH_TOKEN},
            ),
        )

    monkeypatch.setattr("langflow.api.v1.microsoft.invoke_microsoft_operation", fake_invoke)

    response = await client.post("/api/v1/microsoft/invoke", headers=_headers(), json=_body())

    assert response.status_code == 200
    payload = response.json()
    assert payload["operation"] == "graph.me.get"
    assert payload["success"] is False
    assert payload["error"]["code"] == MicrosoftErrorCode.MISSING_PERMISSION.value
    assert payload["error"]["details"] == {"required_scopes": ["User.Read"]}
    serialized = json.dumps(payload)
    assert "secret-value" not in serialized
    assert RAW_REFRESH_TOKEN not in serialized


async def test_invoke_route_sanitizes_token_material_from_success_response(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_invoke(request: MicrosoftInvokeRequest) -> MicrosoftInvokeResponse:
        return MicrosoftInvokeResponse(
            operation=request.operation,
            success=True,
            result={
                "displayName": "Ada Lovelace",
                "access_token": RAW_ACCESS_TOKEN,
                "nested": {"refresh_token": RAW_REFRESH_TOKEN, "token_material": "encrypted-token-value"},
                "token_expires_at": "2099-01-01T00:00:00Z",
            },
        )

    monkeypatch.setattr("langflow.api.v1.microsoft.invoke_microsoft_operation", fake_invoke)

    response = await client.post("/api/v1/microsoft/invoke", headers=_headers(), json=_body())

    assert response.status_code == 200
    payload = response.json()
    assert payload["success"] is True
    assert payload["result"] == {
        "displayName": "Ada Lovelace",
        "nested": {},
        "token_expires_at": "2099-01-01T00:00:00Z",
    }
    serialized = json.dumps(payload)
    assert RAW_ACCESS_TOKEN not in serialized
    assert RAW_REFRESH_TOKEN not in serialized
    assert "encrypted-token-value" not in serialized
