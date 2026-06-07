from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from langflow.api.v1.microsoft_dependencies import microsoft_repository
from langflow.services.database.models.microsoft_connector.model import MicrosoftConfirmation, MicrosoftConnection
from langflow.services.deps import session_scope
from lfx.components.microsoft.connector_service.confirmations import create_confirmation
from sqlmodel import select

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def enable_microsoft_connector(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_ENABLED", "true")


async def _create_connection(user_id: UUID, connection_id: str | None = None) -> str:
    connection_id = connection_id or f"test-connection-{uuid4().hex}"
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


async def _create_confirmation(connection_id: str, *, payload_hash: str = "payload-hash") -> str:
    async with session_scope() as session:
        confirmation = await create_confirmation(
            microsoft_repository(session),
            connection_id,
            "mail.send",
            "write_high",
            payload_hash,
            {},
            {}
        )
        return confirmation.confirmation_id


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
    active_user,
) -> None:
    connection_id = await _create_connection(active_user.id)

    response = await client.post(
        "/api/v1/microsoft/confirmations",
        headers=logged_in_headers,
        json={
            "connection_id": connection_id,
            "operation": "mail.send",
            "risk_level": "write_high",
            "payload_hash": "payload-hash",
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["confirmation_id"].startswith("mconf_")


async def test_create_confirmation_rejects_foreign_connection(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
) -> None:
    foreign_connection_id = await _create_connection(uuid4())

    response = await client.post(
        "/api/v1/microsoft/confirmations",
        headers=logged_in_headers,
        json={
            "connection_id": foreign_connection_id,
            "operation": "mail.send",
            "risk_level": "write_high",
            "payload_hash": "payload-hash",
        },
    )

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "OPERATION_NOT_ALLOWED"


async def test_get_confirmation_rejects_foreign_connection(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
) -> None:
    foreign_connection_id = await _create_connection(uuid4())
    confirmation_id = await _create_confirmation(foreign_connection_id)

    response = await client.get(f"/api/v1/microsoft/confirmations/{confirmation_id}", headers=logged_in_headers)

    assert response.status_code == 404
    assert response.json()["detail"] == {
        "code": "CONFIRMATION_REQUIRED",
        "message": "A valid confirmation is required.",
        "details": {},
    }


async def test_approve_confirmation_rejects_foreign_confirmation_as_confirmation_required(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
) -> None:
    foreign_connection_id = await _create_connection(uuid4())
    confirmation_id = await _create_confirmation(foreign_connection_id)

    response = await client.post(
        f"/api/v1/microsoft/confirmations/{confirmation_id}/approve",
        headers=logged_in_headers,
    )

    assert response.status_code == 404
    assert response.json()["detail"] == {
        "code": "CONFIRMATION_REQUIRED",
        "message": "A valid confirmation is required.",
        "details": {},
    }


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
    active_user,
    status: str,
    expiration_delta_seconds: int | None,
    expected_code: str,
) -> None:
    connection_id = await _create_connection(active_user.id)
    created = await client.post(
        "/api/v1/microsoft/confirmations",
        headers=logged_in_headers,
        json={
            "connection_id": connection_id,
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
