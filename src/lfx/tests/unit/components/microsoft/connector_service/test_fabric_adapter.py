"""Tests for the live Microsoft Fabric REST adapter."""

from __future__ import annotations

from typing import Any, Self

import httpx
import pytest
from lfx.components.microsoft._shared.api_family import ApiFamily, ServiceName
from lfx.components.microsoft._shared.errors import MicrosoftErrorCode
from lfx.components.microsoft._shared.risk import RiskLevel
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
from lfx.components.microsoft.connector_service.adapters.base import MicrosoftAdapterError, RateLimitError
from lfx.components.microsoft.connector_service.adapters.fabric import FabricAdapter
from lfx.components.microsoft.connector_service.registry.operation_spec import OperationSpec
from lfx.components.microsoft.connector_service.registry.operations import get_operation_spec

_ACCESS_TOKEN = "secret-access-token"  # noqa: S105


class _FakeAsyncClient:
    routes: dict[tuple[str, str], httpx.Response] = {}
    calls: list[dict[str, Any]] = []

    def __init__(self, *, base_url: str, timeout: float) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any],
        json: dict[str, Any],
        headers: dict[str, str],
    ) -> httpx.Response:
        self.calls.append(
            {
                "method": method,
                "url": f"{self.base_url}{path}",
                "params": params,
                "json": json,
                "headers": dict(headers),
            }
        )
        response = self.routes[(method, path)]
        response.request = httpx.Request(method, f"{self.base_url}{path}")
        return response


@pytest.fixture(autouse=True)
def fake_fabric_client(monkeypatch: pytest.MonkeyPatch) -> type[_FakeAsyncClient]:
    _FakeAsyncClient.routes = {}
    _FakeAsyncClient.calls = []
    monkeypatch.setattr(
        "lfx.components.microsoft.connector_service.adapters.fabric.httpx.AsyncClient", _FakeAsyncClient
    )
    return _FakeAsyncClient


async def _execute(operation: str, payload: dict[str, object] | None = None) -> dict[str, object]:
    return await FabricAdapter().execute(
        get_operation_spec(operation),
        MicrosoftInvokeRequest(operation=operation, connection_id="conn-1", payload=payload or {}),
        access_token=_ACCESS_TOKEN,
    )


@pytest.mark.asyncio
async def test_fabric_adapter_uses_fixed_operation_mapping_and_authorization_header(
    fake_fabric_client: type[_FakeAsyncClient],
) -> None:
    fake_fabric_client.routes[("GET", "/workspaces")] = httpx.Response(200, json={"value": [{"id": "workspace-1"}]})

    result = await _execute(
        "fabric.workspaces.list",
        {"url": "https://evil.example/workspaces", "path": "/items", "endpoint": "/workspaces"},
    )

    assert result == {"workspaces": [{"id": "workspace-1"}]}
    assert fake_fabric_client.calls == [
        {
            "method": "GET",
            "url": "https://api.fabric.microsoft.com/v1/workspaces",
            "params": {},
            "json": {},
            "headers": {"Authorization": f"Bearer {_ACCESS_TOKEN}"},
        }
    ]


@pytest.mark.asyncio
async def test_fabric_adapter_encodes_payload_identifiers_as_path_segments(
    fake_fabric_client: type[_FakeAsyncClient],
) -> None:
    fake_fabric_client.routes[("GET", "/workspaces/workspace%2Fone/items")] = httpx.Response(200, json={"value": []})

    result = await _execute("fabric.items.list", {"workspace_id": "workspace/one"})

    assert result == {"items": []}
    assert fake_fabric_client.calls[0]["url"] == "https://api.fabric.microsoft.com/v1/workspaces/workspace%2Fone/items"


@pytest.mark.asyncio
async def test_fabric_adapter_unmapped_operation_is_not_implemented() -> None:
    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await FabricAdapter().execute(
            OperationSpec(
                operation="fabric.lakehouses.list",
                application="Microsoft Fabric",
                service=ServiceName.FABRIC,
                api_family=ApiFamily.FABRIC_REST,
                risk_level=RiskLevel.READ,
                required_scopes=("Fabric.Read.All",),
                description="Unmapped test operation.",
            ),
            MicrosoftInvokeRequest(operation="fabric.lakehouses.list", connection_id="conn-1", payload={}),
            access_token=_ACCESS_TOKEN,
        )

    assert exc_info.value.code == MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED.value
    assert exc_info.value.details == {"operation": "fabric.lakehouses.list"}


@pytest.mark.asyncio
async def test_fabric_adapter_maps_429_to_rate_limit_error_without_token_leak(
    fake_fabric_client: type[_FakeAsyncClient],
) -> None:
    fake_fabric_client.routes[("GET", "/workspaces")] = httpx.Response(
        429, json={"error": {"message": _ACCESS_TOKEN}}, headers={"request-id": "req-1"}
    )

    with pytest.raises(RateLimitError) as exc_info:
        await _execute("fabric.workspaces.list")

    assert exc_info.value.code == MicrosoftErrorCode.RATE_LIMITED.value
    assert exc_info.value.details == {"operation": "fabric.workspaces.list", "status_code": 429, "request_id": "req-1"}
    assert _ACCESS_TOKEN not in str(exc_info.value.to_dict())


@pytest.mark.asyncio
async def test_fabric_adapter_sends_create_body_from_allowed_fields_only(
    fake_fabric_client: type[_FakeAsyncClient],
) -> None:
    fake_fabric_client.routes[("POST", "/workspaces/workspace-1/items")] = httpx.Response(
        201, json={"id": "item-1", "displayName": "Lakehouse 1"}
    )

    result = await _execute(
        "fabric.items.create",
        {
            "workspace_id": "workspace-1",
            "type": "Lakehouse",
            "display_name": "Lakehouse 1",
            "definition": {"parts": []},
            "url": "x",
        },
    )

    assert result == {"item": {"id": "item-1", "displayName": "Lakehouse 1"}}
    assert fake_fabric_client.calls[0]["json"] == {
        "displayName": "Lakehouse 1",
        "type": "Lakehouse",
        "definition": {"parts": []},
    }
