from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from langflow.services.database.models.microsoft_connector.model import MicrosoftConfirmation
from langflow.services.deps import session_scope
from sqlmodel import select

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def enable_microsoft_connector(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_ENABLED", "true")


async def _set_confirmation_state(confirmation_id: str, *, status: str, expired: bool = False) -> None:
    async with session_scope() as session:
        confirmation = (
            await session.exec(
                select(MicrosoftConfirmation).where(MicrosoftConfirmation.confirmation_id == confirmation_id)
            )
        ).first()
        assert confirmation is not None
        confirmation.status = status
        if expired:
            confirmation.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        session.add(confirmation)
        await session.commit()


async def test_create_confirmation_returns_confirmation_id(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
) -> None:
    response = await client.post(
        "/api/v1/microsoft/confirmations",
        headers=logged_in_headers,
        json={
            "connection_id": "connection-id",
            "operation": "mail.send",
            "risk_level": "write_high",
            "payload_hash": "payload-hash",
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["confirmation_id"].startswith("mconf_")


@pytest.mark.parametrize(
    ("status", "expiration_delta_seconds", "expected_code"),
    [
        ("approved", -1, "CONFIRMATION_EXPIRED"),
        ("consumed", None, "CONFIRMATION_CONSUMED"),
    ],
)
async def test_approve_confirmation_rejects_unusable_confirmation(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    status: str,
    expiration_delta_seconds: int | None,
    expected_code: str,
) -> None:
    created = await client.post(
        "/api/v1/microsoft/confirmations",
        headers=logged_in_headers,
        json={
            "connection_id": "connection-id",
            "operation": "mail.send",
            "risk_level": "write_high",
            "payload_hash": "payload-hash",
        },
    )
    assert created.status_code == 201
    confirmation_id = created.json()["confirmation_id"]
    await _set_confirmation_state(confirmation_id, status=status, expired=expiration_delta_seconds is not None)

    response = await client.post(
        f"/api/v1/microsoft/confirmations/{confirmation_id}/approve",
        headers=logged_in_headers,
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == expected_code
