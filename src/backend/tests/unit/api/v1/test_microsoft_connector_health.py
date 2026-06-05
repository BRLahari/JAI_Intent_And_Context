import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio


async def test_microsoft_connector_health(client: AsyncClient) -> None:
    response = await client.get("/api/v1/microsoft/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "microsoft-connector"}
