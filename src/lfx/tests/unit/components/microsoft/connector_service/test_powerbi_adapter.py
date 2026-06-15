"""Tests for the live Power BI REST adapter."""

from __future__ import annotations

from typing import Any, Self

import httpx
import pytest
from lfx.components.microsoft._shared.api_family import ApiFamily, ServiceName
from lfx.components.microsoft._shared.errors import MicrosoftErrorCode
from lfx.components.microsoft._shared.operation_phase import OperationPhase
from lfx.components.microsoft._shared.risk import RiskLevel
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
from lfx.components.microsoft.connector_service.adapters.base import MicrosoftAdapterError, RateLimitError
from lfx.components.microsoft.connector_service.adapters.powerbi import PowerBIAdapter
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
def fake_powerbi_client(monkeypatch: pytest.MonkeyPatch) -> type[_FakeAsyncClient]:
    _FakeAsyncClient.routes = {}
    _FakeAsyncClient.calls = []
    monkeypatch.setattr(
        "lfx.components.microsoft.connector_service.adapters.powerbi.httpx.AsyncClient", _FakeAsyncClient
    )
    return _FakeAsyncClient


async def _execute(operation: str, payload: dict[str, object] | None = None) -> dict[str, object]:
    spec = get_operation_spec(operation)
    return await PowerBIAdapter().execute(
        spec,
        MicrosoftInvokeRequest(
            connection_id="conn-1",
            service=spec.service,
            application=spec.application,
            operation=operation,
            api_family=spec.api_family,
            risk_level=spec.risk_level,
            required_scopes=list(spec.required_scopes),
            body=payload or {},
        ),
        access_token=_ACCESS_TOKEN,
    )


@pytest.mark.asyncio
async def test_powerbi_adapter_uses_fixed_operation_mapping_and_authorization_header(
    fake_powerbi_client: type[_FakeAsyncClient],
) -> None:
    fake_powerbi_client.routes[("GET", "/groups")] = httpx.Response(200, json={"value": [{"id": "workspace-1"}]})

    result = await _execute(
        "powerbi.list_workspaces",
        {"url": "https://evil.example/groups", "path": "/reports", "endpoint": "/groups"},
    )

    assert result == {"workspaces": [{"id": "workspace-1"}]}
    assert fake_powerbi_client.calls == [
        {
            "method": "GET",
            "url": "https://api.powerbi.com/v1.0/myorg/groups",
            "params": {},
            "json": {},
            "headers": {"Authorization": f"Bearer {_ACCESS_TOKEN}"},
        }
    ]


@pytest.mark.asyncio
async def test_powerbi_adapter_encodes_payload_identifiers_as_path_segments(
    fake_powerbi_client: type[_FakeAsyncClient],
) -> None:
    fake_powerbi_client.routes[("GET", "/groups/workspace%2Fone/reports")] = httpx.Response(200, json={"value": []})

    result = await _execute("powerbi.list_reports", {"workspace_id": "workspace/one"})

    assert result == {"reports": []}
    assert fake_powerbi_client.calls[0]["url"] == "https://api.powerbi.com/v1.0/myorg/groups/workspace%2Fone/reports"


@pytest.mark.asyncio
async def test_powerbi_adapter_unmapped_operation_is_not_implemented() -> None:
    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await PowerBIAdapter().execute(
            OperationSpec(
                operation="powerbi.dashboard.tiles.list",
                application="power_bi",
                display_name="Power BI",
                service=ServiceName.POWERBI,
                api_family=ApiFamily.POWERBI_REST,
                risk_level=RiskLevel.READ,
                phase=OperationPhase.PHASE_3,
                required_scopes=("Workspace.Read.All",),
                description="Unmapped test operation.",
            ),
            MicrosoftInvokeRequest(
                connection_id="conn-1",
                service=ServiceName.POWERBI,
                application="power_bi",
                operation="powerbi.dashboard.tiles.list",
                api_family=ApiFamily.POWERBI_REST,
                risk_level=RiskLevel.READ,
                required_scopes=["Workspace.Read.All"],
            ),
            access_token=_ACCESS_TOKEN,
        )

    assert exc_info.value.code == MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED.value
    assert exc_info.value.details == {"operation": "powerbi.dashboard.tiles.list"}


@pytest.mark.asyncio
async def test_powerbi_adapter_maps_429_to_rate_limit_error_without_token_leak(
    fake_powerbi_client: type[_FakeAsyncClient],
) -> None:
    fake_powerbi_client.routes[("GET", "/groups")] = httpx.Response(
        429, json={"error": {"message": _ACCESS_TOKEN}}, headers={"request-id": "req-1"}
    )

    with pytest.raises(RateLimitError) as exc_info:
        await _execute("powerbi.list_workspaces")

    assert exc_info.value.code == MicrosoftErrorCode.RATE_LIMITED.value
    assert exc_info.value.details == {"operation": "powerbi.list_workspaces", "status_code": 429, "request_id": "req-1"}
    assert _ACCESS_TOKEN not in str(exc_info.value.to_dict())


@pytest.mark.asyncio
async def test_powerbi_adapter_sends_refresh_body_from_allowed_fields_only(
    fake_powerbi_client: type[_FakeAsyncClient],
) -> None:
    fake_powerbi_client.routes[("POST", "/groups/workspace-1/datasets/dataset-1/refreshes")] = httpx.Response(
        202, headers={"x-ms-request-id": "refresh-1"}
    )

    result = await _execute(
        "powerbi.refresh_dataset",
        {"workspace_id": "workspace-1", "dataset_id": "dataset-1", "notify_option": "MailOnFailure", "url": "x"},
    )

    assert result == {"refresh_id": "refresh-1", "status": "requested"}
    assert fake_powerbi_client.calls[0]["json"] == {"notifyOption": "MailOnFailure"}


@pytest.mark.asyncio
async def test_powerbi_adapter_queries_dataset_with_fixed_execute_queries_mapping(
    fake_powerbi_client: type[_FakeAsyncClient],
) -> None:
    fake_powerbi_client.routes[("POST", "/groups/workspace-1/datasets/dataset-1/executeQueries")] = httpx.Response(
        200, json={"results": [{"tables": []}], "access_token": _ACCESS_TOKEN}
    )

    result = await _execute(
        "powerbi.query_dataset",
        {"workspace_id": "workspace-1", "dataset_id": "dataset-1", "query": 'EVALUATE ROW("value", 1)', "url": "x"},
    )

    assert result == {"results": [{"tables": []}]}
    assert fake_powerbi_client.calls[0]["url"] == (
        "https://api.powerbi.com/v1.0/myorg/groups/workspace-1/datasets/dataset-1/executeQueries"
    )
    assert fake_powerbi_client.calls[0]["json"] == {"queries": [{"query": 'EVALUATE ROW("value", 1)'}]}
    assert _ACCESS_TOKEN not in str(result)
