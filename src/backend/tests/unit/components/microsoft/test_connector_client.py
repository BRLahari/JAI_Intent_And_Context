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
        "operation": "outlook.search_emails",
        "ok": True,
        "audit_id": audit_id,
        "data": {"id": "user-1"},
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
        captured["user_id"] = request.headers[CONNECTOR_USER_ID_HEADER]
        captured["payload"] = json.loads(request.content)
        return httpx.Response(200, json=_invoke_success(), request=request)

    _install_mock_transport(monkeypatch, handler)
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID, "user-1")

    response = await client.invoke(operation="outlook.search_emails", params={"select": ["displayName"]})

    assert response.audit_id == "audit-success"
    assert captured == {
        "method": "POST",
        "url": "https://connector.example.invalid/api/v1/microsoft/invoke",
        "api_key": API_KEY,
        "user_id": "user-1",
        "payload": {
            "operation": "outlook.search_emails",
            "connection_id": CONNECTION_ID,
            "application": "outlook_mail",
            "service": "graph",
            "api_family": "microsoft_graph",
            "risk_level": "read",
            "required_scopes": ["Mail.Read"],
            "params": {"select": ["displayName"]},
            "body": {},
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
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID, "00000000-0000-0000-0000-000000000111")

    response = await client.invoke(operation="outlook.search_emails")

    assert response.ok is True
    assert captured["headers"][CONNECTOR_API_KEY_HEADER.lower()] == API_KEY
    assert captured["headers"][CONNECTOR_USER_ID_HEADER.lower()] == "00000000-0000-0000-0000-000000000111"
    assert captured["payload"]["connection_id"] == CONNECTION_ID


@pytest.mark.asyncio
async def test_get_connection_status_parses_route_response_and_sends_user_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["api_key"] = request.headers[CONNECTOR_API_KEY_HEADER]
        captured["user_id"] = request.headers[CONNECTOR_USER_ID_HEADER]
        return httpx.Response(
            200,
            json={
                "connection_id": CONNECTION_ID,
                "service": "graph",
                "status": "active",
                "tenant_id": "tenant-1",
                "granted_scopes": ["Mail.Read"],
                "expires_at": None,
                "revoked_at": None,
                "last_refreshed_at": None,
                "authorization_url": None,
            },
            request=request,
        )

    _install_mock_transport(monkeypatch, handler)
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID, "user-1")

    response = await client.get_connection_status()

    assert response.connection_id == CONNECTION_ID
    assert response.service == "graph"
    assert response.status == "active"
    assert response.granted_scopes == ["Mail.Read"]
    assert captured == {
        "method": "GET",
        "url": "https://connector.example.invalid/api/v1/microsoft/internal/connections/conn-1",
        "api_key": API_KEY,
        "user_id": "user-1",
    }


@pytest.mark.asyncio
async def test_invoke_sends_guardrails_and_complete_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(200, json=_invoke_success(), request=request)

    _install_mock_transport(monkeypatch, handler)
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID, "user-1")

    await client.invoke(
        operation="outlook.search_emails",
        application="outlook_mail",
        service="graph",
        api_family="microsoft_graph",
        risk_level="read",
        required_scopes=["Mail.Read"],
        confirmation={"confirmation_id": "confirmation-1", "payload_hash": "payload-hash-1"},
    )

    assert captured["application"] == "outlook_mail"
    assert captured["service"] == "graph"
    assert captured["api_family"] == "microsoft_graph"
    assert captured["risk_level"] == "read"
    assert captured["required_scopes"] == ["Mail.Read"]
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
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID, "user-1", default_context=default_context)

    await client.invoke(operation="outlook.search_emails", context=call_context)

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
                    "operation": "outlook.search_emails",
                    "ok": False,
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
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID, "user-1")

    success = await client.invoke(operation="outlook.search_emails")
    with pytest.raises(ConnectorOperationError) as exc_info:
        await client.invoke(operation="outlook.search_emails")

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
                "operation": "outlook.send_draft",
                "ok": False,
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
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID, "user-1")

    with pytest.raises(ConnectorConfirmationRequired) as exc_info:
        await client.invoke(operation="outlook.send_draft", body={"to": "person@example.invalid"})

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
                        "operation": "outlook.search_emails",
                        "application": "outlook_mail",
                        "display_name": "Outlook Mail",
                        "service": "graph",
                        "api_family": "microsoft_graph",
                        "risk_level": "read",
                        "phase": "phase_1",
                        "required_scopes": ["Mail.Read"],
                        "description": "Read the signed-in user's profile.",
                    }
                ]
            },
            request=request,
        )

    _install_mock_transport(monkeypatch, handler)
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID, "user-1")

    operations = await client.list_operations()

    assert len(operations) == 1
    assert operations[0].operation == "outlook.search_emails"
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
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID, "user-1")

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
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID, "user-1", timeout_seconds=0.01)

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
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID, "user-1")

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
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID, "user-1")

    with pytest.raises(ConnectorOperationError) as exc_info:
        await client.invoke(operation="outlook.search_emails")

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
    client = MicrosoftConnectorClient(BASE_URL, API_KEY, CONNECTION_ID, "user-1")

    assert API_KEY not in repr(client)
    with pytest.raises(ConnectorOperationError) as exc_info:
        await client.invoke(operation="outlook.search_emails")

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
