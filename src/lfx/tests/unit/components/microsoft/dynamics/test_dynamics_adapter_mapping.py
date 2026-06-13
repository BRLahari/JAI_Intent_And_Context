from __future__ import annotations

from typing import Any, Self

import httpx
import pytest
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
from lfx.components.microsoft.connector_service.adapters.dataverse import DataverseAdapter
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
        self, method: str, path: str, *, params: dict[str, Any], json: dict[str, Any], headers: dict[str, str]
    ) -> httpx.Response:
        self.calls.append(
            {"method": method, "url": f"{self.base_url}{path}", "params": params, "json": json, "headers": headers}
        )
        response = self.routes[(method, path)]
        response.request = httpx.Request(method, f"{self.base_url}{path}")
        return response


async def _execute(operation: str, payload: dict[str, object]) -> dict[str, object]:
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
            body=payload,
        ),
        _ACCESS_TOKEN,
    )


@pytest.fixture(autouse=True)
def fake_dataverse_client(monkeypatch: pytest.MonkeyPatch) -> type[_FakeAsyncClient]:
    _FakeAsyncClient.routes = {}
    _FakeAsyncClient.calls = []
    monkeypatch.setattr(
        "lfx.components.microsoft.connector_service.adapters.dataverse.httpx.AsyncClient", _FakeAsyncClient
    )
    return _FakeAsyncClient


@pytest.mark.asyncio
async def test_dynamics_create_lead_maps_to_dataverse_leads(fake_dataverse_client: type[_FakeAsyncClient]) -> None:
    fake_dataverse_client.routes[("POST", "/leads")] = httpx.Response(201, json={"leadid": "lead-1"})

    result = await _execute(
        "dynamics.create_lead",
        {
            "subject": "New",
            "first_name": "Ada",
            "last_name": "Lovelace",
            "company": "Contoso",
            "email": "ada@example.com",
            "url": "https://evil.example",
        },
    )

    assert result == {"lead": {"leadid": "lead-1"}}
    assert fake_dataverse_client.calls[0]["url"] == f"{_ENVIRONMENT_URL}/api/data/v9.2/leads"
    assert fake_dataverse_client.calls[0]["json"] == {
        "subject": "New",
        "firstname": "Ada",
        "lastname": "Lovelace",
        "companyname": "Contoso",
        "emailaddress1": "ada@example.com",
    }


@pytest.mark.asyncio
async def test_dynamics_update_opportunity_maps_to_fixed_entity_path(
    fake_dataverse_client: type[_FakeAsyncClient],
) -> None:
    fake_dataverse_client.routes[("PATCH", "/opportunities(opp%2F1)")] = httpx.Response(
        200, json={"opportunityid": "opp/1"}
    )

    result = await _execute(
        "dynamics.update_opportunity", {"opportunity_id": "opp/1", "changes": {"name": "Updated"}, "path": "/evil"}
    )

    assert result == {"opportunity": {"opportunityid": "opp/1"}}
    assert fake_dataverse_client.calls[0]["url"] == f"{_ENVIRONMENT_URL}/api/data/v9.2/opportunities(opp%2F1)"
