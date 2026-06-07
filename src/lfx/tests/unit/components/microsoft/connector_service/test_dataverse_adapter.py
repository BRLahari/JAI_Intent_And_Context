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
from lfx.components.microsoft.connector_service.registry.operation_spec import OperationSpec
from lfx.components.microsoft.connector_service.registry.operations import get_operation_spec

_ACCESS_TOKEN = "secret-access-token"  # noqa: S105
_ENVIRONMENT_URL = "https://org.crm.dynamics.com"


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


@pytest.fixture(autouse=True)
def fake_dataverse_client(monkeypatch: pytest.MonkeyPatch) -> type[_FakeAsyncClient]:
    _FakeAsyncClient.routes = {}
    _FakeAsyncClient.calls = []
    monkeypatch.setattr(
        "lfx.components.microsoft.connector_service.adapters.dataverse.httpx.AsyncClient", _FakeAsyncClient
    )
    return _FakeAsyncClient


async def _execute(operation: str, payload: dict[str, object] | None = None) -> dict[str, object]:
    spec = get_operation_spec(operation)
    return await DataverseAdapter(connection_metadata={"environment_url": _ENVIRONMENT_URL}).execute(
        spec,
        MicrosoftInvokeRequest(
            operation=operation,
            connection_id="conn-1",
            service=spec.service,
            application=spec.application,
            api_family=spec.api_family,
            risk_level=spec.risk_level,
            required_scopes=list(spec.required_scopes),
            payload=payload or {},
        ),
        access_token=_ACCESS_TOKEN,
    )


def test_normalize_environment_url_requires_safe_https_origin() -> None:
    assert normalize_environment_url("https://ORG.CRM.DYNAMICS.COM/") == _ENVIRONMENT_URL

    for unsafe_url in (
        "http://org.crm.dynamics.com",
        "https://user@org.crm.dynamics.com",
        "https://org.crm.dynamics.com?x=1",
        "https://org.crm.dynamics.com/#fragment",
        "https://org.crm.dynamics.com/api/data",
        "https://localhost",
        "https://169.254.169.254",
        "https://metadata.google.internal",
    ):
        with pytest.raises(ValueError, match="Dataverse environment URL"):
            normalize_environment_url(unsafe_url)


@pytest.mark.parametrize(
    "environment_url",
    [
        "https://org.crm.dynamics.com",
        "https://org.crm11.dynamics.com",
        "https://org.crm.dynamics.cn",
        "https://org.crm.microsoftdynamics.us",
        "https://org.crm.microsoftdynamics.de",
        "https://org.crm.appsplatform.us",
    ],
)
def test_dataverse_adapter_allows_microsoft_dataverse_hosts(environment_url: str) -> None:
    DataverseAdapter(environment_url)


def test_dataverse_adapter_rejects_non_microsoft_host_unless_explicitly_allowed() -> None:
    with pytest.raises(MicrosoftAdapterError) as exc_info:
        DataverseAdapter("https://dataverse.example.com")

    assert exc_info.value.code == MicrosoftErrorCode.TENANT_NOT_ALLOWED.value

    DataverseAdapter(
        "https://dataverse.example.com",
        allow_non_microsoft_hosts=True,
        allowed_environment_hosts=("dataverse.example.com",),
    )


@pytest.mark.asyncio
async def test_dataverse_adapter_uses_trusted_environment_and_internal_operation_path(
    fake_dataverse_client: type[_FakeAsyncClient],
) -> None:
    fake_dataverse_client.routes[("GET", "/accounts")] = httpx.Response(200, json={"value": [{"accountid": "1"}]})

    result = await _execute(
        "dataverse.query_table",
        {
            "table": "accounts",
            "select": "name",
            "url": "https://evil.example/steal",
            "path": "/steal",
            "environment_url": "https://evil.example",
        },
    )

    assert result == {"records": [{"accountid": "1"}]}
    assert fake_dataverse_client.calls == [
        {
            "method": "GET",
            "url": f"{_ENVIRONMENT_URL}/api/data/v9.2/accounts",
            "params": {"$select": "name"},
            "json": {},
            "headers": {"Authorization": f"Bearer {_ACCESS_TOKEN}"},
        }
    ]


@pytest.mark.asyncio
async def test_dataverse_adapter_encodes_payload_identifiers_as_path_segments(
    fake_dataverse_client: type[_FakeAsyncClient],
) -> None:
    fake_dataverse_client.routes[("GET", "/accounts%2Fsecret(row%2Fone)")] = httpx.Response(200, json={"id": "row-1"})

    result = await _execute("dataverse.get_record", {"table": "accounts/secret", "record_id": "row/one"})

    assert result == {"record": {"id": "row-1"}}
    assert fake_dataverse_client.calls[0]["url"] == f"{_ENVIRONMENT_URL}/api/data/v9.2/accounts%2Fsecret(row%2Fone)"


@pytest.mark.asyncio
async def test_dataverse_adapter_unmapped_operation_is_not_implemented() -> None:
    operation = "dataverse.future.operation"
    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await DataverseAdapter(_ENVIRONMENT_URL).execute(
            OperationSpec(
                operation=operation,
                application="dataverse",
                display_name="Dataverse",
                service=ServiceName.DATAVERSE,
                api_family=ApiFamily.DATAVERSE_WEB_API,
                risk_level=RiskLevel.READ,
                phase=OperationPhase.PHASE_3,
                required_scopes=("user_impersonation",),
                description="Unmapped test operation.",
            ),
            MicrosoftInvokeRequest(
                operation=operation,
                connection_id="conn-1",
                service=ServiceName.DATAVERSE,
                application="dataverse",
                api_family=ApiFamily.DATAVERSE_WEB_API,
                risk_level=RiskLevel.READ,
                required_scopes=["user_impersonation"],
            ),
            _ACCESS_TOKEN,
        )

    assert exc_info.value.code == MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED.value
    assert exc_info.value.details == {"operation": operation}
