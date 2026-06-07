from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
from lfx.components.microsoft.connector_client import (
    CONNECTOR_API_KEY_HEADER,
    CONNECTOR_USER_ID_HEADER,
    ConnectorAuthError,
    ConnectorClientError,
    ConnectorConfirmationRequired,
    ConnectorOperationError,
    MicrosoftConnectorClient,
    MicrosoftInvokeArguments,
    MockMicrosoftConnectorClient,
    build_context,
    normalize_tool_response,
    require_confirmation_response,
)
from lfx.components.microsoft.connector_service.registry import get_operation_spec, list_operation_specs
from pydantic import ValidationError

API_KEY = "fake-secret-connector-key"


def _invoke_kwargs(operation: str) -> dict[str, Any]:
    spec = get_operation_spec(operation)
    return {
        "operation": spec.operation,
        "application": spec.application,
        "service": spec.service,
        "api_family": spec.api_family,
        "risk_level": spec.risk_level,
        "required_scopes": list(spec.required_scopes),
    }


def test_invoke_arguments_merge_params_then_body_without_mutating_callers() -> None:
    params = {"shared": "params", "top": 10}
    body = {"shared": "body", "subject": "hello"}

    request = MicrosoftInvokeArguments(
        **_invoke_kwargs("outlook.send_draft"), connection_id="conn-1", params=params, body=body
    ).to_invoke_request()

    assert request.params == {"shared": "params", "top": 10}
    assert request.body == {"shared": "body", "subject": "hello"}
    assert request.payload == {"shared": "body", "top": 10, "subject": "hello"}
    assert params == {"shared": "params", "top": 10}
    assert body == {"shared": "body", "subject": "hello"}


def test_invoke_arguments_reject_complete_request_mixed_with_individual_fields() -> None:
    request = MicrosoftInvokeRequest(**_invoke_kwargs("outlook.search_emails"), connection_id="conn-1")

    with pytest.raises(ValidationError, match="request cannot be combined"):
        MicrosoftInvokeArguments(request=request, body={"unexpected": True})


def test_build_context_and_client_context_merge_do_not_mutate_callers() -> None:
    default_context = {"flow_id": "flow-1", "metadata": {"source": "default"}}
    call_context = {"session_id": "session-1", "metadata": {"source": "call"}}
    client = MicrosoftConnectorClient(
        "https://connector.test", API_KEY, "conn-1", "user-1", default_context=default_context
    )

    merged = client._merged_context(call_context)
    built = build_context("component-1", "outlook.search_emails", request_id="request-1")

    assert merged.flow_id == "flow-1"
    assert merged.session_id == "session-1"
    assert merged.metadata == {"source": "call"}
    assert default_context == {"flow_id": "flow-1", "metadata": {"source": "default"}}
    assert call_context == {"session_id": "session-1", "metadata": {"source": "call"}}
    assert built.component_id == "component-1"
    assert built.tool == "outlook.search_emails"
    assert built.request_id == "request-1"


def test_normalize_and_require_confirmation_preserve_audit_and_confirmation() -> None:
    success = {
        "operation": "outlook.search_emails",
        "ok": True,
        "audit_id": "audit-1",
        "data": {"id": "user-1"},
    }
    required = {
        "operation": "outlook.send_draft",
        "ok": False,
        "audit_id": "audit-2",
        "error": {"code": "CONFIRMATION_REQUIRED", "message": "Approval required.", "details": {}},
        "confirmation": {
            "confirmation_id": "confirmation-1",
            "status": "pending",
            "payload_hash": "hash-1",
        },
    }

    assert normalize_tool_response(success)["audit_id"] == "audit-1"
    with pytest.raises(ConnectorConfirmationRequired) as exc_info:
        require_confirmation_response(required)

    assert exc_info.value.audit_id == "audit-2"
    assert exc_info.value.confirmation is not None
    assert exc_info.value.confirmation.confirmation_id == "confirmation-1"


@pytest.mark.asyncio
async def test_invoke_builds_central_request_and_maps_envelope_error(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    async def fake_request(self: httpx.AsyncClient, method: str, url: str, **kwargs: Any) -> httpx.Response:
        captured.update(method=method, url=url, headers=dict(self.headers), kwargs=kwargs, timeout=self.timeout)
        return httpx.Response(
            200,
            json={
                "operation": "outlook.search_emails",
                "ok": False,
                "audit_id": "audit-1",
                "error": {"code": "MISSING_PERMISSION", "message": "Permission missing.", "details": {}},
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "request", fake_request)
    client = MicrosoftConnectorClient(
        "https://connector.test/api/v1/microsoft/", API_KEY, "conn-1", "user-1", timeout_seconds=12
    )

    with pytest.raises(ConnectorOperationError) as exc_info:
        await client.invoke(**_invoke_kwargs("outlook.search_emails"), params={"top": 5}, body={"top": 10})

    assert captured["method"] == "POST"
    assert captured["url"] == "https://connector.test/api/v1/microsoft/invoke"
    assert captured["headers"][CONNECTOR_API_KEY_HEADER.lower()] == API_KEY
    assert captured["kwargs"]["json"]["params"] == {"top": 5}
    assert captured["kwargs"]["json"]["body"] == {"top": 10}
    assert "payload" not in captured["kwargs"]["json"]
    assert exc_info.value.error_code == "MISSING_PERMISSION"
    assert exc_info.value.audit_id == "audit-1"
    assert API_KEY not in str(exc_info.value)


@pytest.mark.asyncio
async def test_http_auth_error_is_sanitized(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_request(_self: httpx.AsyncClient, _method: str, _url: str, **_kwargs: Any) -> httpx.Response:
        return httpx.Response(
            401,
            json={
                "detail": {
                    "code": "AUTH_FAILED",
                    "message": f"Authentication failed for {API_KEY}.",
                    "details": {"api_key": API_KEY, "reason": f"invalid {API_KEY}"},
                }
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "request", fake_request)
    client = MicrosoftConnectorClient("https://connector.test", API_KEY, "conn-1", "user-1")

    with pytest.raises(ConnectorAuthError) as exc_info:
        await client.list_operations()

    assert exc_info.value.status_code == 401
    assert exc_info.value.details == {"reason": "invalid [REDACTED]"}
    assert API_KEY not in json.dumps(exc_info.value.to_dict())
    assert API_KEY not in str(exc_info.value)


@pytest.mark.asyncio
async def test_timeout_maps_to_safe_client_error(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_request(_self: httpx.AsyncClient, _method: str, _url: str, **_kwargs: Any) -> httpx.Response:
        message = "timeout included unsafe diagnostics"
        raise httpx.ReadTimeout(message)

    monkeypatch.setattr(httpx.AsyncClient, "request", fake_request)
    client = MicrosoftConnectorClient("https://connector.test", API_KEY, "conn-1", "user-1")

    with pytest.raises(ConnectorClientError) as exc_info:
        await client.list_operations()

    assert exc_info.value.error_code == "CONNECTOR_TIMEOUT"
    assert "unsafe diagnostics" not in str(exc_info.value)


@pytest.mark.asyncio
async def test_user_scoped_methods_require_and_send_user_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ConnectorAuthError, match="user identity is required") as exc_info:
        await MicrosoftConnectorClient("https://connector.test", API_KEY, "conn-1", "").get_connection_status()
    assert exc_info.value.error_code == "CONNECTOR_USER_ID_REQUIRED"

    captured: dict[str, Any] = {}

    async def fake_request(self: httpx.AsyncClient, method: str, url: str, **kwargs: Any) -> httpx.Response:
        captured.update(method=method, url=url, headers=dict(self.headers), kwargs=kwargs)
        return httpx.Response(200, json=[])

    monkeypatch.setattr(httpx.AsyncClient, "request", fake_request)
    client = MicrosoftConnectorClient("https://connector.test/api/v1/microsoft", API_KEY, "conn-1", "user-1")
    await client.list_audit()

    assert captured["url"] == "https://connector.test/api/v1/microsoft/internal/audit"
    assert captured["headers"][CONNECTOR_API_KEY_HEADER.lower()] == API_KEY
    assert captured["headers"][CONNECTOR_USER_ID_HEADER.lower()] == "user-1"


@pytest.mark.asyncio
async def test_mock_client_lists_registry_operations_and_supports_connection_status() -> None:
    client = MockMicrosoftConnectorClient("mock://connector", API_KEY, "conn-1", "user-1")

    status = await client.get_connection_status()
    operations = await client.list_operations()

    assert status.connection_id == "conn-1"
    assert status.status == "active"
    assert [operation.operation for operation in operations] == [spec.operation for spec in list_operation_specs()]
    assert all(operation.supports_mock for operation in operations)


@pytest.mark.asyncio
async def test_mock_client_invokes_all_registry_operations_or_returns_confirmation_required() -> None:
    client = MockMicrosoftConnectorClient("mock://connector", API_KEY, "conn-1", "user-1")

    for spec in list_operation_specs():
        body = {field: f"{field}-1" for field in spec.request_fields}
        response = await client.invoke(
            operation=spec.operation,
            application=spec.application,
            service=spec.service,
            api_family=spec.api_family,
            risk_level=spec.risk_level,
            required_scopes=list(spec.required_scopes),
            body=body,
        )
        assert response.operation == spec.operation
        if spec.requires_confirmation:
            assert response.ok is False
            assert response.error is not None
            assert response.error.code == "CONFIRMATION_REQUIRED"
            assert response.confirmation is not None
            assert response.confirmation.status == "pending"
        else:
            assert response.ok is True
            assert response.audit_id is not None
            assert response.data.keys() == set(spec.response_fields)


@pytest.mark.asyncio
async def test_mock_client_confirmation_lifecycle_reinvokes_and_records_audit() -> None:
    client = MockMicrosoftConnectorClient("mock://connector", API_KEY, "conn-1", "user-1")
    payload = {"to": "person@example.invalid", "subject": "Hello", "body": "Body"}

    first_response = await client.invoke(**_invoke_kwargs("outlook.send_draft"), body=payload)
    assert first_response.ok is False
    assert first_response.confirmation is not None

    confirmation = await client.approve_confirmation(first_response.confirmation.confirmation_id)
    response = await client.invoke(
        **_invoke_kwargs("outlook.send_draft"),
        body=payload,
        confirmation_id=confirmation.confirmation_id,
        payload_hash=confirmation.payload_hash,
    )
    audit = await client.list_audit(operation="outlook.send_draft")

    assert response.ok is True
    assert response.audit_id == "mock-audit-000001"
    assert set(response.data) == {"message_id", "sent"}
    assert audit[0].audit_id == response.audit_id
    assert audit[0].status == "success"
    reuse_response = await client.invoke(
        **_invoke_kwargs("outlook.send_draft"),
        body=payload,
        confirmation_id=confirmation.confirmation_id,
        payload_hash=confirmation.payload_hash,
    )
    assert reuse_response.error is not None
    assert reuse_response.error.code == "CONFIRMATION_REQUIRED"
