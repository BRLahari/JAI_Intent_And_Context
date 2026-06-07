from __future__ import annotations

from typing import Any, Self

import httpx
import pytest
from lfx.components.microsoft._shared.api_family import ApiFamily, ServiceName
from lfx.components.microsoft._shared.errors import MicrosoftErrorCode
from lfx.components.microsoft._shared.operation_phase import OperationPhase
from lfx.components.microsoft._shared.risk import RiskLevel
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
from lfx.components.microsoft.connector_service.adapters.base import MicrosoftAdapterError
from lfx.components.microsoft.connector_service.adapters.dataverse import DataverseAdapter, normalize_environment_url
from lfx.components.microsoft.connector_service.adapters.fabric import FabricAdapter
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
            {"method": method, "url": f"{self.base_url}{path}", "params": params, "json": json, "headers": headers}
        )
        response = self.routes[(method, path)]
        response.request = httpx.Request(method, f"{self.base_url}{path}")
        return response


def _operation_phase(service: ServiceName) -> OperationPhase:
    if service in {ServiceName.POWERBI, ServiceName.FABRIC}:
        return OperationPhase.PHASE_2
    return OperationPhase.PHASE_3


def _unmapped_spec(service: ServiceName, api_family: ApiFamily) -> OperationSpec:
    return OperationSpec(
        operation=f"{service.value}.future.operation",
        application=service.value,
        display_name=f"Microsoft {service.value}",
        service=service,
        api_family=api_family,
        risk_level=RiskLevel.READ,
        phase=_operation_phase(service),
        required_scopes=("Read.All",),
        description="Unmapped test operation.",
    )


def _invoke_request(operation: str, payload: dict[str, object] | None = None) -> MicrosoftInvokeRequest:
    spec = get_operation_spec(operation)
    return MicrosoftInvokeRequest(
        operation=operation,
        connection_id="conn-1",
        service=spec.service,
        application=spec.application,
        api_family=spec.api_family,
        risk_level=spec.risk_level,
        required_scopes=list(spec.required_scopes),
        payload=payload or {},
    )


def _invoke_request_for_spec(operation_spec: OperationSpec) -> MicrosoftInvokeRequest:
    return MicrosoftInvokeRequest(
        operation=operation_spec.operation,
        connection_id="conn-1",
        service=operation_spec.service,
        application=operation_spec.application,
        api_family=operation_spec.api_family,
        risk_level=operation_spec.risk_level,
        required_scopes=list(operation_spec.required_scopes),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("adapter", "operation_spec"),
    [
        (PowerBIAdapter(), _unmapped_spec(ServiceName.POWERBI, ApiFamily.POWERBI_REST)),
        (FabricAdapter(), _unmapped_spec(ServiceName.FABRIC, ApiFamily.FABRIC_REST)),
    ],
)
async def test_powerbi_and_fabric_missing_mappings_return_not_implemented(
    adapter: PowerBIAdapter | FabricAdapter,
    operation_spec: OperationSpec,
) -> None:
    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await adapter.execute(
            operation_spec,
            _invoke_request_for_spec(operation_spec),
            _ACCESS_TOKEN,
        )

    assert exc_info.value.code == MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED.value
    assert exc_info.value.details == {"operation": operation_spec.operation}


@pytest.mark.asyncio
async def test_powerbi_application_operations_use_fixed_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    _FakeAsyncClient.routes = {("GET", "/groups/workspace%2Fone/reports"): httpx.Response(200, json={"value": []})}
    _FakeAsyncClient.calls = []
    monkeypatch.setattr(
        "lfx.components.microsoft.connector_service.adapters.powerbi.httpx.AsyncClient", _FakeAsyncClient
    )

    result = await PowerBIAdapter().execute(
        get_operation_spec("powerbi.list_reports"),
        _invoke_request("powerbi.list_reports", {"workspace_id": "workspace/one", "url": "https://evil.example"}),
        _ACCESS_TOKEN,
    )

    assert result == {"reports": []}
    assert _FakeAsyncClient.calls[0]["url"] == "https://api.powerbi.com/v1.0/myorg/groups/workspace%2Fone/reports"
    assert _FakeAsyncClient.calls[0]["headers"] == {"Authorization": f"Bearer {_ACCESS_TOKEN}"}


@pytest.mark.asyncio
async def test_fabric_application_operations_use_fixed_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    _FakeAsyncClient.routes = {("GET", "/workspaces/workspace%2Fone/items"): httpx.Response(200, json={"value": []})}
    _FakeAsyncClient.calls = []
    monkeypatch.setattr(
        "lfx.components.microsoft.connector_service.adapters.fabric.httpx.AsyncClient", _FakeAsyncClient
    )

    result = await FabricAdapter().execute(
        get_operation_spec("fabric.list_items"),
        _invoke_request("fabric.list_items", {"workspace_id": "workspace/one", "endpoint": "/operations"}),
        _ACCESS_TOKEN,
    )

    assert result == {"items": []}
    assert _FakeAsyncClient.calls[0]["url"] == "https://api.fabric.microsoft.com/v1/workspaces/workspace%2Fone/items"


def test_dataverse_environment_url_normalization() -> None:
    assert normalize_environment_url(" HTTPS://ORG.CRM.DYNAMICS.COM/ ") == "https://org.crm.dynamics.com"
    assert DataverseAdapter("https://ORG.CRM.DYNAMICS.COM/")._environment_url == "https://org.crm.dynamics.com"


@pytest.mark.parametrize(
    "environment_url",
    [
        "http://org.crm.dynamics.com",
        "https://evil.example",
        "https://localhost",
        "https://127.0.0.1",
        "https://10.0.0.1",
        "https://169.254.169.254/latest/meta-data",
        "https://metadata.google.internal",
    ],
)
def test_dataverse_rejects_untrusted_hosts_and_metadata_endpoints(environment_url: str) -> None:
    with pytest.raises((ValueError, MicrosoftAdapterError)):
        DataverseAdapter(environment_url)
