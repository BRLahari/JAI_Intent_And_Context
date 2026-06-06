from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

import httpx
import pytest
from lfx.components.microsoft._shared.errors import CONFIRMATION_REQUIRED
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeResponse
from lfx.components.microsoft.connector_client import (
    CONNECTOR_API_KEY_HEADER,
    CONNECTOR_USER_ID_HEADER,
    ConnectorAuthError,
    ConnectorClientError,
    ConnectorConfirmationRequired,
    ConnectorOperationError,
    MicrosoftConnectorClient,
)

API_KEY = "secret-connector-key-value"
BASE_URL = "https://connector.example.invalid/api/v1/microsoft/"
CONNECTION_ID = "conn-1"


def _install_mock_transport(
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[httpx.Request], httpx.Response],
) -> None:
    original_init = httpx.AsyncClient.__init__

    def mock_transport_init(self: httpx.AsyncClient, *args: Any, **kwargs: Any) -> None:
        kwargs["transport"] = httpx.MockTransport(handler)
        original_init(self, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "__init__", mock_transport_init)


def _invoke_success(audit_id: str = "audit-success") -> dict[str, Any]:
    return {
        "operation": "graph.me.get",
        "success": True,
        "audit_id": audit_id,
        "result": {"id": "user-1"},
    }


@pytest.mark.asyncio
async def test_invoke_joins_base_url_sends_connector_key_and_standard_envelope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["api_key"] = request.headers[CONNECTOR_API_KEY_HEADER]
        captured["payload"] = json.loads(request.content)
        return httpx.Response(200, json=_invoke_success(), request=request)

    _install_mock_transport(monkeypatch, handler)
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID)

    response = await client.invoke(operation="graph.me.get", params={"select": ["displayName"]})

    assert response.audit_id == "audit-success"
    assert captured == {
        "method": "POST",
        "url": "https://connector.example.invalid/api/v1/microsoft/invoke",
        "api_key": API_KEY,
        "payload": {
            "operation": "graph.me.get",
            "connection_id": CONNECTION_ID,
            "application": None,
            "service": None,
            "api_family": None,
            "risk_level": None,
            "required_scopes": None,
            "payload": {"select": ["displayName"]},
            "context": {
                "user_id": None,
                "tenant_id": None,
                "workspace_id": None,
                "flow_id": None,
                "session_id": None,
                "component_id": None,
                "tool": None,
                "request_id": None,
                "mock": False,
                "metadata": {},
            },
            "confirmation": None,
        },
    }


@pytest.mark.asyncio
async def test_invoke_sends_user_identity_when_initialized_with_user_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = dict(request.headers)
        captured["payload"] = json.loads(request.content)
        return httpx.Response(200, json=_invoke_success(), request=request)

    _install_mock_transport(monkeypatch, handler)
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID, user_id="00000000-0000-0000-0000-000000000111")

    response = await client.invoke(operation="graph.me.get")

    assert response.success is True
    assert captured["headers"][CONNECTOR_API_KEY_HEADER.lower()] == API_KEY
    assert captured["headers"][CONNECTOR_USER_ID_HEADER.lower()] == "00000000-0000-0000-0000-000000000111"
    assert captured["payload"]["connection_id"] == CONNECTION_ID


@pytest.mark.asyncio
async def test_invoke_sends_guardrails_and_complete_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(200, json=_invoke_success(), request=request)

    _install_mock_transport(monkeypatch, handler)
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID)

    await client.invoke(
        operation="graph.me.get",
        application="Microsoft Graph",
        service="graph",
        api_family="microsoft_graph",
        risk_level="read",
        required_scopes=["User.Read"],
        confirmation={"confirmation_id": "confirmation-1", "payload_hash": "payload-hash-1"},
    )

    assert captured["application"] == "Microsoft Graph"
    assert captured["service"] == "graph"
    assert captured["api_family"] == "microsoft_graph"
    assert captured["risk_level"] == "read"
    assert captured["required_scopes"] == ["User.Read"]
    assert captured["confirmation"] == {"confirmation_id": "confirmation-1", "payload_hash": "payload-hash-1"}


@pytest.mark.asyncio
async def test_invoke_merges_default_context_without_mutating_callers(monkeypatch: pytest.MonkeyPatch) -> None:
    default_context = {"flow_id": "flow-1", "session_id": "default-session", "metadata": {"source": "default"}}
    call_context = {"session_id": "call-session", "request_id": "request-1"}
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["context"] = json.loads(request.content)["context"]
        return httpx.Response(200, json=_invoke_success(), request=request)

    _install_mock_transport(monkeypatch, handler)
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID, default_context=default_context)

    await client.invoke(operation="graph.me.get", context=call_context)

    assert captured["context"] == {
        "user_id": None,
        "tenant_id": None,
        "workspace_id": None,
        "flow_id": "flow-1",
        "session_id": "call-session",
        "component_id": None,
        "tool": None,
        "request_id": "request-1",
        "mock": False,
        "metadata": {"source": "default"},
    }
    assert default_context == {"flow_id": "flow-1", "session_id": "default-session", "metadata": {"source": "default"}}
    assert call_context == {"session_id": "call-session", "request_id": "request-1"}


@pytest.mark.asyncio
async def test_success_and_failure_envelopes_preserve_audit_id(monkeypatch: pytest.MonkeyPatch) -> None:
    responses = iter(
        [
            httpx.Response(200, json=_invoke_success("audit-success")),
            httpx.Response(
                200,
                json={
                    "operation": "graph.me.get",
                    "success": False,
                    "audit_id": "audit-failure",
                    "error": {"code": "MICROSOFT_API_ERROR", "message": "Microsoft API failed.", "details": {}},
                },
            ),
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        response = next(responses)
        response.request = request
        return response

    _install_mock_transport(monkeypatch, handler)
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID)

    success = await client.invoke(operation="graph.me.get")
    with pytest.raises(ConnectorOperationError) as exc_info:
        await client.invoke(operation="graph.me.get")

    assert success.audit_id == "audit-success"
    assert exc_info.value.audit_id == "audit-failure"


@pytest.mark.asyncio
async def test_confirmation_required_envelope_maps_to_exception_and_preserves_audit_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "operation": "graph.mail.send",
                "success": False,
                "audit_id": "audit-confirmation",
                "error": {
                    "code": CONFIRMATION_REQUIRED,
                    "message": "Approval required.",
                    "details": {"confirmation_id": "confirmation-1"},
                },
                "confirmation": {
                    "confirmation_id": "confirmation-1",
                    "status": "pending",
                    "payload_hash": "payload-hash-1",
                },
            },
            request=request,
        )

    _install_mock_transport(monkeypatch, handler)
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID)

    with pytest.raises(ConnectorConfirmationRequired) as exc_info:
        await client.invoke(operation="graph.mail.send", body={"to": "person@example.invalid"})

    assert exc_info.value.error_code == CONFIRMATION_REQUIRED
    assert exc_info.value.audit_id == "audit-confirmation"
    assert exc_info.value.confirmation is not None
    assert exc_info.value.confirmation.confirmation_id == "confirmation-1"


@pytest.mark.asyncio
async def test_list_operations_accepts_operations_envelope(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://connector.example.invalid/api/v1/microsoft/operations"
        return httpx.Response(
            200,
            json={
                "operations": [
                    {
                        "operation": "graph.me.get",
                        "application": "Microsoft Graph",
                        "service": "graph",
                        "api_family": "microsoft_graph",
                        "risk_level": "read",
                        "phase": "phase_1",
                        "required_scopes": ["User.Read"],
                        "description": "Read the signed-in user's profile.",
                    }
                ]
            },
            request=request,
        )

    _install_mock_transport(monkeypatch, handler)
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID)

    operations = await client.list_operations()

    assert len(operations) == 1
    assert operations[0].operation == "graph.me.get"
    assert operations[0].phase == "phase_1"


@pytest.mark.parametrize("status_code", [401, 403])
@pytest.mark.asyncio
async def test_auth_http_statuses_map_to_auth_error(monkeypatch: pytest.MonkeyPatch, status_code: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code,
            json={
                "detail": {
                    "code": "AUTH_FAILED",
                    "message": "Authentication failed.",
                    "details": {"reason": "bad key"},
                    "audit_id": "audit-auth",
                }
            },
            request=request,
        )

    _install_mock_transport(monkeypatch, handler)
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID)

    with pytest.raises(ConnectorAuthError) as exc_info:
        await client.list_operations()

    assert exc_info.value.status_code == status_code
    assert exc_info.value.error_code == "AUTH_FAILED"
    assert exc_info.value.audit_id == "audit-auth"


@pytest.mark.asyncio
async def test_timeout_maps_to_connector_client_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        message = "unsafe timeout detail"
        raise httpx.ReadTimeout(message, request=request)

    _install_mock_transport(monkeypatch, handler)
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID, timeout_seconds=0.01)

    with pytest.raises(ConnectorClientError) as exc_info:
        await client.list_operations()

    assert exc_info.value.error_code == "CONNECTOR_TIMEOUT"
    assert "unsafe timeout detail" not in str(exc_info.value)


@pytest.mark.asyncio
async def test_transport_error_maps_to_connector_client_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        message = f"could not connect with {API_KEY}"
        raise httpx.ConnectError(message, request=request)

    _install_mock_transport(monkeypatch, handler)
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID)

    with pytest.raises(ConnectorClientError) as exc_info:
        await client.list_operations()

    assert exc_info.value.error_code == "CONNECTOR_TRANSPORT_ERROR"
    assert exc_info.value.details == {"exception_type": "ConnectError"}
    assert API_KEY not in str(exc_info.value)
    assert API_KEY not in json.dumps(exc_info.value.to_dict())


@pytest.mark.asyncio
async def test_non_success_http_status_maps_to_operation_error_and_preserves_audit_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            500,
            json={
                "error": {
                    "code": "CONNECTOR_UPSTREAM_ERROR",
                    "message": "Upstream failed.",
                    "details": {"retryable": True},
                },
                "audit_id": "audit-500",
            },
            request=request,
        )

    _install_mock_transport(monkeypatch, handler)
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID)

    with pytest.raises(ConnectorOperationError) as exc_info:
        await client.invoke(operation="graph.me.get")

    assert exc_info.value.status_code == 500
    assert exc_info.value.error_code == "CONNECTOR_UPSTREAM_ERROR"
    assert exc_info.value.details == {"retryable": True}
    assert exc_info.value.audit_id == "audit-500"


@pytest.mark.asyncio
async def test_api_key_is_sanitized_from_repr_exceptions_details_and_logs(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            500,
            json={
                "error": {
                    "code": "CONNECTOR_UPSTREAM_ERROR",
                    "message": f"Upstream rejected {API_KEY}.",
                    "details": {
                        "api_key": API_KEY,
                        "nested": {"connector_api_key": API_KEY, "message": f"redact {API_KEY}"},
                    },
                },
                "audit_id": "audit-secret",
            },
            request=request,
        )

    _install_mock_transport(monkeypatch, handler)
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID)

    assert API_KEY not in repr(client)
    with pytest.raises(ConnectorOperationError) as exc_info:
        await client.invoke(operation="graph.me.get")

    logger = logging.getLogger("tests.microsoft.connector_client")
    with caplog.at_level(logging.ERROR, logger=logger.name):
        logger.exception("connector failed: %s", exc_info.value.to_dict(), exc_info=exc_info.value)

    assert API_KEY not in str(exc_info.value)
    assert API_KEY not in repr(exc_info.value)
    assert API_KEY not in json.dumps(exc_info.value.details)
    assert API_KEY not in json.dumps(exc_info.value.to_dict())
    assert API_KEY not in caplog.text
    assert exc_info.value.details == {"nested": {"message": "redact [REDACTED]"}}


def test_client_response_model_round_trip_preserves_audit_id() -> None:
    response = MicrosoftInvokeResponse.model_validate(_invoke_success("audit-model"))

    assert response.model_dump(mode="json")["audit_id"] == "audit-model"
