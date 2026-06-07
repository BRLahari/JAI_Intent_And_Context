from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import pytest
from langflow.services.database.models.microsoft_connector.model import MicrosoftConnection
from langflow.services.deps import session_scope
from lfx.components.microsoft._shared.errors import MicrosoftErrorCode
from lfx.components.microsoft._shared.schemas import (
    MicrosoftConfirmationInfo,
    MicrosoftError,
    MicrosoftInvokeRequest,
    MicrosoftInvokeResponse,
)
from lfx.components.microsoft.connector_service.registry import operations
from lfx.components.microsoft.connector_service.security import INTERNAL_API_KEY_HEADER, USER_ID_HEADER

if TYPE_CHECKING:
    from httpx import AsyncClient

pytestmark = pytest.mark.asyncio

INTERNAL_API_KEY = "fake-ms-connector-route-key"
RAW_ACCESS_TOKEN = "route-access-token-material"  # noqa: S105
RAW_REFRESH_TOKEN = "route-refresh-token-material"  # noqa: S105
RAW_CLIENT_SECRET = "route-client-secret-material"  # noqa: S105
RAW_AUTHORIZATION_HEADER = "Bearer route-authorization-header-material"
RAW_CONNECTOR_API_KEY = "route-connector-api-key-material"
OWNER_USER_ID = UUID("00000000-0000-0000-0000-000000000111")
FOREIGN_USER_ID = UUID("00000000-0000-0000-0000-000000000222")


@pytest.fixture(autouse=True)
def enable_microsoft_connector(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_ENABLED", "true")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY", INTERNAL_API_KEY)
    monkeypatch.setattr("langflow.api.v1.microsoft.configure_microsoft_repository", lambda _: None)
    monkeypatch.setattr("langflow.api.v1.microsoft.reset_repository_factory", lambda: None)


def _headers(user_id: UUID | str = OWNER_USER_ID, **extra: str) -> dict[str, str]:
    return {INTERNAL_API_KEY_HEADER: INTERNAL_API_KEY, USER_ID_HEADER: str(user_id), **extra}


async def _create_connection(user_id: UUID, connection_id: str | None = None) -> str:
    connection_id = connection_id or f"test-invoke-connection-{uuid4().hex}"
    async with session_scope() as session:
        connection = MicrosoftConnection(
            connection_id=connection_id,
            user_id=user_id,
            tenant_id="tenant-id",
            microsoft_user_id=f"microsoft-user-{uuid4().hex}",
            user_principal_name=f"{connection_id}@example.test",
            status="active",
            granted_scopes=["User.Read", "Mail.Send"],
            metadata={},
        )
        session.add(connection)
        await session.commit()
    return connection_id


def _body(**overrides: Any) -> dict[str, Any]:
    spec = operations.get_operation_spec("outlook.search_emails")
    body: dict[str, Any] = {
        "operation": spec.operation,
        "connection_id": "mconn_fake_doc_example_00000000",
        "service": spec.service,
        "application": spec.application,
        "api_family": spec.api_family,
        "risk_level": spec.risk_level,
        "required_scopes": list(spec.required_scopes),
        "params": {},
        "body": {},
    }
    body.update(overrides)
    return body


async def test_invoke_route_requires_internal_api_key(client: AsyncClient) -> None:
    response = await client.post("/api/v1/microsoft/invoke", json=_body())

    assert response.status_code == 401
    payload = response.json()
    assert payload["detail"] == "Microsoft connector internal authentication is required."
    assert INTERNAL_API_KEY not in json.dumps(payload)


async def test_invoke_route_rejects_invalid_internal_api_key(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/microsoft/invoke",
        headers={INTERNAL_API_KEY_HEADER: "wrong-key", USER_ID_HEADER: str(OWNER_USER_ID)},
        json=_body(),
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Microsoft connector internal authentication failed."


async def test_invoke_route_requires_internal_user_id(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/microsoft/invoke",
        headers={INTERNAL_API_KEY_HEADER: INTERNAL_API_KEY},
        json=_body(),
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Microsoft connector internal user identity is required."


async def test_invoke_route_rejects_invalid_internal_user_id(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/microsoft/invoke",
        headers=_headers(user_id="not-a-uuid"),
        json=_body(),
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Microsoft connector internal user identity is invalid."


async def test_invoke_route_rejects_connection_owned_by_different_user(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection_id = await _create_connection(FOREIGN_USER_ID)
    invoked = False

    async def fake_invoke(request: MicrosoftInvokeRequest) -> MicrosoftInvokeResponse:
        nonlocal invoked
        invoked = True
        return MicrosoftInvokeResponse(operation=request.operation, ok=True)

    monkeypatch.setattr("langflow.api.v1.microsoft.invoke_microsoft_operation", fake_invoke)

    response = await client.post(
        "/api/v1/microsoft/invoke", headers=_headers(), json=_body(connection_id=connection_id)
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is False
    assert payload["error"]["code"] == MicrosoftErrorCode.OPERATION_NOT_ALLOWED.value
    assert payload["error"]["message"] == "Microsoft connection belongs to a different user."
    assert invoked is False


async def test_invoke_route_allows_connection_owned_by_internal_user(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection_id = await _create_connection(OWNER_USER_ID)
    captured: dict[str, MicrosoftInvokeRequest] = {}

    async def fake_invoke(request: MicrosoftInvokeRequest) -> MicrosoftInvokeResponse:
        captured["request"] = request
        return MicrosoftInvokeResponse(operation=request.operation, ok=True, data={"id": "user-1"})

    monkeypatch.setattr("langflow.api.v1.microsoft.invoke_microsoft_operation", fake_invoke)

    response = await client.post(
        "/api/v1/microsoft/invoke", headers=_headers(), json=_body(connection_id=connection_id)
    )

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert captured["request"].connection_id == connection_id


async def test_invoke_route_uses_full_endpoint_path_and_internal_api_key(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection_id = await _create_connection(OWNER_USER_ID)
    captured: dict[str, MicrosoftInvokeRequest] = {}

    async def fake_invoke(request: MicrosoftInvokeRequest) -> MicrosoftInvokeResponse:
        captured["request"] = request
        return MicrosoftInvokeResponse(operation=request.operation, ok=True, data={"id": "user-1"})

    monkeypatch.setattr("langflow.api.v1.microsoft.invoke_microsoft_operation", fake_invoke)

    response = await client.post(
        "/api/v1/microsoft/invoke", headers=_headers(), json=_body(connection_id=connection_id)
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload == {
        "operation": "outlook.search_emails",
        "ok": True,
        "service": None,
        "application": None,
        "api_family": None,
        "risk_level": None,
        "data": {"id": "user-1"},
        "requires_confirmation": False,
        "confirmation": None,
        "audit_id": None,
        "warnings": [],
        "error": None,
        "metadata": {},
    }
    assert captured["request"].connection_id == connection_id


async def test_body_context_takes_priority_over_headers_and_x_jai_headers_fill_missing_context(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection_id = await _create_connection(OWNER_USER_ID)
    captured: dict[str, MicrosoftInvokeRequest] = {}

    async def fake_invoke(request: MicrosoftInvokeRequest) -> MicrosoftInvokeResponse:
        captured["request"] = request
        return MicrosoftInvokeResponse(operation=request.operation, ok=True)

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
            connection_id=connection_id,
            context={
                "flow_id": "body-flow-id",
                "session_id": None,
                "request_id": "body-request-id",
            },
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
    connection_id = await _create_connection(OWNER_USER_ID)

    async def fake_invoke(request: MicrosoftInvokeRequest) -> MicrosoftInvokeResponse:
        return MicrosoftInvokeResponse(
            operation=request.operation,
            ok=False,
            error=MicrosoftError(
                code=MicrosoftErrorCode.MISSING_PERMISSION.value,
                message=(
                    "Permission is missing for access_token=secret-value "
                    f"authorization_header={RAW_AUTHORIZATION_HEADER} connector_api_key={RAW_CONNECTOR_API_KEY}."
                ),
                details={
                    "required_scopes": ["User.Read"],
                    "refresh_token": RAW_REFRESH_TOKEN,
                    "client_secret": RAW_CLIENT_SECRET,
                    "authorization_header": RAW_AUTHORIZATION_HEADER,
                    "connector_api_key": RAW_CONNECTOR_API_KEY,
                },
            ),
        )

    monkeypatch.setattr("langflow.api.v1.microsoft.invoke_microsoft_operation", fake_invoke)

    response = await client.post(
        "/api/v1/microsoft/invoke", headers=_headers(), json=_body(connection_id=connection_id)
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["operation"] == "outlook.search_emails"
    assert payload["ok"] is False
    assert payload["error"]["code"] == MicrosoftErrorCode.MISSING_PERMISSION.value
    assert payload["error"]["details"] == {"required_scopes": ["User.Read"]}
    serialized = json.dumps(payload)
    assert "secret-value" not in serialized
    assert RAW_REFRESH_TOKEN not in serialized
    assert RAW_CLIENT_SECRET not in serialized
    assert RAW_AUTHORIZATION_HEADER not in serialized
    assert RAW_CONNECTOR_API_KEY not in serialized


async def test_invoke_route_sanitizes_confirmation_required_response(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection_id = await _create_connection(OWNER_USER_ID)

    async def fake_invoke(request: MicrosoftInvokeRequest) -> MicrosoftInvokeResponse:
        return MicrosoftInvokeResponse(
            operation=request.operation,
            ok=False,
            requires_confirmation=True,
            audit_id="audit-confirmation-required",
            confirmation=MicrosoftConfirmationInfo(
                confirmation_id="mconf-route-1",
                status="pending",
                payload_hash="payload-hash",
                expires_at="2099-01-01T00:00:00Z",
            ),
            error=MicrosoftError(
                code=MicrosoftErrorCode.CONFIRMATION_REQUIRED.value,
                message=f"Approve request before using authorization_header={RAW_AUTHORIZATION_HEADER}.",
                details={
                    "confirmation_id": "mconf-route-1",
                    "refresh_token": RAW_REFRESH_TOKEN,
                    "connector_api_key": RAW_CONNECTOR_API_KEY,
                    "client_secret": RAW_CLIENT_SECRET,
                },
            ),
            metadata={"note": f"Bearer {RAW_ACCESS_TOKEN}"},
        )

    monkeypatch.setattr("langflow.api.v1.microsoft.invoke_microsoft_operation", fake_invoke)

    response = await client.post(
        "/api/v1/microsoft/invoke",
        headers=_headers(),
        json=_body(
            connection_id=connection_id,
            body={
                "access_token": RAW_ACCESS_TOKEN,
                "refresh_token": RAW_REFRESH_TOKEN,
                "connector_api_key": RAW_CONNECTOR_API_KEY,
                "client_secret": RAW_CLIENT_SECRET,
            },
        ),
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is False
    assert payload["audit_id"] == "audit-confirmation-required"
    assert payload["requires_confirmation"] is True
    assert payload["confirmation"]["confirmation_id"] == "mconf-route-1"
    assert payload["error"]["code"] == MicrosoftErrorCode.CONFIRMATION_REQUIRED.value
    assert payload["error"]["details"] == {"confirmation_id": "mconf-route-1"}
    serialized = json.dumps(payload)
    assert RAW_ACCESS_TOKEN not in serialized
    assert RAW_REFRESH_TOKEN not in serialized
    assert RAW_CLIENT_SECRET not in serialized
    assert RAW_AUTHORIZATION_HEADER not in serialized
    assert RAW_CONNECTOR_API_KEY not in serialized


async def test_invoke_route_sanitizes_token_material_from_success_response(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection_id = await _create_connection(OWNER_USER_ID)

    async def fake_invoke(request: MicrosoftInvokeRequest) -> MicrosoftInvokeResponse:
        return MicrosoftInvokeResponse(
            operation=request.operation,
            ok=True,
            data={
                "displayName": "Ada Lovelace",
                "access_token": RAW_ACCESS_TOKEN,
                "client_secret": RAW_CLIENT_SECRET,
                "clientSecret": RAW_CLIENT_SECRET,
                "authorization_header": RAW_AUTHORIZATION_HEADER,
                "connector_api_key": RAW_CONNECTOR_API_KEY,
                "x-langflow-microsoft-connector-key": RAW_CONNECTOR_API_KEY,
                "nested": {"refresh_token": RAW_REFRESH_TOKEN, "token_material": "encrypted-token-value"},
                "token_expires_at": "2099-01-01T00:00:00Z",
            },
        )

    monkeypatch.setattr("langflow.api.v1.microsoft.invoke_microsoft_operation", fake_invoke)

    response = await client.post(
        "/api/v1/microsoft/invoke", headers=_headers(), json=_body(connection_id=connection_id)
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"] == {
        "displayName": "Ada Lovelace",
        "nested": {},
        "token_expires_at": "2099-01-01T00:00:00Z",
    }
    serialized = json.dumps(payload)
    assert RAW_ACCESS_TOKEN not in serialized
    assert RAW_REFRESH_TOKEN not in serialized
    assert RAW_CLIENT_SECRET not in serialized
    assert RAW_AUTHORIZATION_HEADER not in serialized
    assert RAW_CONNECTOR_API_KEY not in serialized
    assert "encrypted-token-value" not in serialized
