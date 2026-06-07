from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import pytest
from langflow.api.v1.microsoft import _http_error_from_confirmation_error
from langflow.api.v1.microsoft_dependencies import microsoft_repository
from langflow.services.database.models.microsoft_connector.model import MicrosoftConfirmation, MicrosoftConnection
from langflow.services.deps import session_scope
from lfx.components.microsoft.connector_service.audit import create_audit_event
from lfx.components.microsoft.connector_service.confirmations import ConfirmationError
from sqlmodel import select

if TYPE_CHECKING:
    from httpx import AsyncClient

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def enable_microsoft_connector(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_ENABLED", "true")


def _assert_secrets_absent(value: Any) -> None:
    serialized = json.dumps(value, default=str)
    for secret in ("preview-token", "context-secret", "audit-token", "Bearer audit-secret"):
        assert secret not in serialized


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


async def _set_confirmation_state(confirmation_id: str, *, state: str, expired: bool = False) -> None:
    async with session_scope() as session:
        confirmation = (
            await session.exec(
                select(MicrosoftConfirmation).where(MicrosoftConfirmation.confirmation_id == confirmation_id)
            )
        ).first()
        assert confirmation is not None
        confirmation.status = state
        if expired:
            confirmation.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        session.add(confirmation)
        await session.commit()


async def test_confirmation_routes_create_retrieve_approve_and_sanitize(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    active_user,
) -> None:
    connection_id = await _create_connection(active_user.id)
    create_response = await client.post(
        "/api/v1/microsoft/confirmations",
        headers=logged_in_headers,
        json={
            "connection_id": connection_id,
            "operation": "mail.send",
            "risk_level": "write_high",
            "payload_hash": "payload-hash",
            "preview": {"subject": "keep", "access_token": "preview-token"},
            "context": {"request_id": "keep", "client_secret": "context-secret"},
        },
    )

    assert create_response.status_code == 201
    created = create_response.json()
    assert created["status"] == "pending"
    assert created["preview"] == {"subject": "keep"}
    assert created["context"] == {"request_id": "keep"}
    _assert_secrets_absent(created)

    confirmation_id = created["confirmation_id"]
    get_response = await client.get(f"/api/v1/microsoft/confirmations/{confirmation_id}", headers=logged_in_headers)
    assert get_response.status_code == 200
    assert get_response.json() == created

    approval_response = await client.post(
        f"/api/v1/microsoft/confirmations/{confirmation_id}/approve",
        headers=logged_in_headers,
    )
    assert approval_response.status_code == 200
    approved = approval_response.json()
    assert approved["status"] == "approved"
    _assert_secrets_absent(approved)


async def test_confirmation_routes_return_stable_missing_expired_and_consumed_errors(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    active_user,
) -> None:
    missing = await client.get("/api/v1/microsoft/confirmations/missing", headers=logged_in_headers)
    assert missing.status_code == 404
    assert missing.json()["detail"] == {
        "code": "CONFIRMATION_REQUIRED",
        "message": "A valid confirmation is required.",
        "details": {},
    }

    for expected_code, expected_message, state, expired in (
        ("CONFIRMATION_EXPIRED", "The confirmation has expired.", "pending", True),
        ("CONFIRMATION_CONSUMED", "The confirmation has already been consumed.", "consumed", False),
    ):
        connection_id = await _create_connection(active_user.id)
        created = await client.post(
            "/api/v1/microsoft/confirmations",
            headers=logged_in_headers,
            json={
                "connection_id": connection_id,
                "operation": "mail.send",
                "risk_level": "write_high",
                "payload_hash": expected_code,
            },
        )
        confirmation_id = created.json()["confirmation_id"]
        await _set_confirmation_state(confirmation_id, state=state, expired=expired)

        response = await client.post(
            f"/api/v1/microsoft/confirmations/{confirmation_id}/approve",
            headers=logged_in_headers,
        )
        assert response.status_code == 409
        assert response.json()["detail"] == {"code": expected_code, "message": expected_message, "details": {}}


async def test_confirmation_error_mapping_uses_explicit_code() -> None:
    error = _http_error_from_confirmation_error(
        ConfirmationError("Implementation detail that callers must not parse.", code="PAYLOAD_HASH_MISMATCH")
    )

    assert error.status_code == 409
    assert error.detail == {
        "code": "PAYLOAD_HASH_MISMATCH",
        "message": "The confirmation payload hash does not match.",
        "details": {},
    }


@pytest.mark.parametrize(
    ("service_message", "code", "message", "status_code"),
    [
        (
            "Confirmation payload hash does not match the invocation payload hash.",
            "PAYLOAD_HASH_MISMATCH",
            "The confirmation payload hash does not match.",
            409,
        ),
        (
            "Confirmation operation does not match the invocation operation.",
            "OPERATION_MISMATCH",
            "The confirmation operation does not match.",
            409,
        ),
        (
            "Destructive operation blocked by policy.",
            "DESTRUCTIVE_OPERATION_BLOCKED",
            "The destructive operation is blocked by policy.",
            403,
        ),
    ],
)
async def test_confirmation_error_mapping_is_stable(
    service_message: str,
    code: str,
    message: str,
    status_code: int,
) -> None:
    error = _http_error_from_confirmation_error(ConfirmationError(service_message))
    assert error.status_code == status_code
    assert error.detail == {"code": code, "message": message, "details": {}}


async def test_audit_route_filters_pages_and_sanitizes(
    client: AsyncClient,
    logged_in_headers: dict[str, str],
    active_user,
) -> None:
    async with session_scope() as session:
        common = {
            "request_hash": "hash",
            "operation": "mail.send",
            "application": "outlook",
            "connection_id": "conn-audit",
            "risk_level": "write_high",
            "service": "graph",
            "api_family": "mail",
            "user_id": active_user.id,
            "tenant_id": "tenant",
        }
        await create_audit_event(
            microsoft_repository(session),
            **common,
            status="success",
            context={
                "request_id": "keep",
                "access_token": "audit-token",
                "message": "Bearer audit-secret",
                "request_payload": {"client_secret": "context-secret", "subject": "keep"},
            },
        )
        await create_audit_event(microsoft_repository(session), **common, status="failed")

    response = await client.get(
        "/api/v1/microsoft/audit",
        headers=logged_in_headers,
        params={
            "connection_id": "conn-audit",
            "operation": "mail.send",
            "application": "outlook",
            "status": "success",
            "limit": 1,
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 1
    assert payload[0]["status"] == "success"
    assert payload[0]["context"] == {
        "request_id": "keep",
        "message": "Bearer [REDACTED]",
        "request_payload": {"subject": "keep"},
    }
    _assert_secrets_absent(payload)

    first_page = await client.get(
        "/api/v1/microsoft/audit",
        headers=logged_in_headers,
        params={"connection_id": "conn-audit", "limit": 1},
    )
    cursor_page = await client.get(
        "/api/v1/microsoft/audit",
        headers=logged_in_headers,
        params={"connection_id": "conn-audit", "limit": 1, "cursor": first_page.json()[0]["audit_id"]},
    )
    offset_page = await client.get(
        "/api/v1/microsoft/audit",
        headers=logged_in_headers,
        params={"connection_id": "conn-audit", "limit": 1, "offset": 1},
    )
    assert cursor_page.status_code == 200
    assert offset_page.status_code == 200
    assert cursor_page.json() == offset_page.json()

    invalid = await client.get(
        "/api/v1/microsoft/audit",
        headers=logged_in_headers,
        params={"cursor": payload[0]["audit_id"], "offset": 0},
    )
    assert invalid.status_code == 400
    assert invalid.json()["detail"]["code"] == "INVALID_INPUT"
