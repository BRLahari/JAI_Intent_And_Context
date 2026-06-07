"""Tests for the internal Microsoft invoke API route."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi import HTTPException
from langflow.api.v1 import microsoft
from lfx.components.microsoft._shared.errors import MicrosoftErrorCode
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest, MicrosoftInvokeResponse
from lfx.components.microsoft.connector_service.registry import get_operation_spec
from lfx.components.microsoft.connector_service.security import INTERNAL_API_KEY_HEADER, USER_ID_HEADER
from starlette.requests import Request


def _request(body: Any, headers: dict[str, str] | None = None) -> Request:
    encoded_body = json.dumps(body).encode()
    raw_headers = [(key.lower().encode(), value.encode()) for key, value in (headers or {}).items()]

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": encoded_body, "more_body": False}

    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/microsoft/invoke",
            "headers": raw_headers,
        },
        receive,
    )


def _invoke_body(operation: str, **values: Any) -> dict[str, Any]:
    spec = get_operation_spec(operation)
    return {
        "operation": operation,
        "service": spec.service,
        "application": spec.application,
        "api_family": spec.api_family,
        "risk_level": spec.risk_level,
        "required_scopes": list(spec.required_scopes),
        **values,
    }


@pytest.fixture(autouse=True)
def _microsoft_connector_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_ENABLED", "true")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY", "expected-key")


@pytest.mark.asyncio
async def test_invoke_route_authenticates_merges_header_context_and_sanitizes_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, MicrosoftInvokeRequest] = {}
    configured_sessions: list[object] = []
    reset_calls: list[bool] = []

    async def fake_invoke(payload: MicrosoftInvokeRequest) -> MicrosoftInvokeResponse:
        captured["payload"] = payload
        return MicrosoftInvokeResponse(
            operation=payload.operation,
            success=True,
            result={"id": "message-1", "access_token": "secret-token", "nested": {"refresh_token": "secret-token"}},
        )

    async def fake_require_connection_owner(connection_id: str, session: object, user_id: str) -> None:
        del connection_id, session, user_id

    monkeypatch.setattr(microsoft, "invoke_microsoft_operation", fake_invoke)
    monkeypatch.setattr(microsoft, "require_connection_owner", fake_require_connection_owner)
    monkeypatch.setattr(microsoft, "configure_microsoft_repository", configured_sessions.append)
    monkeypatch.setattr(microsoft, "reset_repository_factory", lambda: reset_calls.append(True))

    response = await microsoft.invoke_microsoft_connector_operation(
        _request(
            _invoke_body(
                "outlook.search_emails",
                connection_id="conn-1",
                context={"flow_id": "body-flow", "tool": "body-tool"},
            ),
            headers={
                INTERNAL_API_KEY_HEADER: "expected-key",
                USER_ID_HEADER: "00000000-0000-0000-0000-000000000111",
                "X-JAI-Flow-Id": "header-flow",
                "X-JAI-Session-Id": "header-session",
                "X-JAI-Component": "header-component",
                "X-JAI-Tool": "header-tool",
                "X-Request-Id": "request-1",
            },
        ),
        session="db-session",
    )

    assert response.success is True
    assert response.result == {"id": "message-1", "nested": {}}
    assert configured_sessions == ["db-session"]
    assert reset_calls == [True]
    assert captured["payload"].context is not None
    assert captured["payload"].context.flow_id == "body-flow"
    assert captured["payload"].context.tool == "body-tool"
    assert captured["payload"].context.session_id == "header-session"
    assert captured["payload"].context.component_id == "header-component"
    assert captured["payload"].context.request_id == "request-1"


@pytest.mark.asyncio
async def test_invoke_route_returns_standard_response_for_validation_errors() -> None:
    response = await microsoft.invoke_microsoft_connector_operation(
        _request(
            {"connection_id": "conn-1"},
            headers={INTERNAL_API_KEY_HEADER: "expected-key", USER_ID_HEADER: "00000000-0000-0000-0000-000000000111"},
        ),
        session="db-session",
    )

    assert response.success is False
    assert response.operation == "unknown"
    assert response.error is not None
    assert response.error.code == MicrosoftErrorCode.INVALID_INPUT.value


@pytest.mark.asyncio
async def test_invoke_route_preserves_internal_auth_failures() -> None:
    with pytest.raises(HTTPException) as exc_info:
        await microsoft.invoke_microsoft_connector_operation(
            _request({"connection_id": "conn-1"}),
            session="db-session",
        )

    assert exc_info.value.status_code == 401
