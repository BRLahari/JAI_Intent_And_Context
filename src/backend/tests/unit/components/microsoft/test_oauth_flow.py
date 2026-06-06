from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft._shared.schemas import ConnectionStatus
from lfx.components.microsoft.connector_service import token_crypto
from lfx.components.microsoft.connector_service.connections import complete_oauth_callback, create_connection
from lfx.components.microsoft.connector_service.oauth import configure_repository_factory, reset_repository_factory

pytestmark = pytest.mark.asyncio

RAW_ACCESS_TOKEN = "raw-access-token-from-microsoft"  # noqa: S105
RAW_REFRESH_TOKEN = "raw-refresh-token-from-microsoft"  # noqa: S105
TOKEN_URL = "https://login.microsoftonline.com/common/oauth2/v2.0/token"  # noqa: S105


@dataclass
class FakeRepository:
    connections: dict[str, SimpleNamespace] = field(default_factory=dict)
    token_records: dict[str, SimpleNamespace] = field(default_factory=dict)

    async def create_connection(self, **values: Any) -> SimpleNamespace:
        values.setdefault("connection_id", f"mconn_live_{len(self.connections) + 1}")
        metadata = values.pop("metadata", {})
        connection = SimpleNamespace(
            **values,
            revoked_at=None,
            updated_at=datetime.now(UTC),
            metadata_=metadata,
        )
        self.connections[connection.connection_id] = connection
        return connection

    async def get_connection(self, connection_id: str) -> SimpleNamespace | None:
        return self.connections.get(connection_id)

    async def get_token_record(self, connection_id: str) -> SimpleNamespace | None:
        return self.token_records.get(connection_id)

    async def save_refresh_token(self, connection_id: str, **values: Any) -> SimpleNamespace:
        token_record = SimpleNamespace(connection_id=connection_id, updated_at=datetime.now(UTC), **values)
        self.token_records[connection_id] = token_record
        return token_record

    async def update_connection_status(
        self,
        connection_id: str,
        status: ConnectionStatus,
        **values: Any,
    ) -> SimpleNamespace | None:
        connection = self.connections.get(connection_id)
        if connection is None:
            return None
        connection.status = status.value
        for key, value in values.items():
            setattr(connection, key, value)
        return connection

    async def _commit_refresh(self, _record: SimpleNamespace) -> None:
        return None


@pytest.fixture(autouse=True)
def reset_microsoft_oauth_state(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_ENABLED", "true")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_OAUTH_STATE_SECRET", "state-secret")
    monkeypatch.delenv("LANGFLOW_MICROSOFT_CLIENT_ID", raising=False)
    monkeypatch.delenv("LANGFLOW_MICROSOFT_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("LANGFLOW_MICROSOFT_REDIRECT_URI", raising=False)
    token_crypto.configure_refresh_token_crypto(
        encrypt=lambda token: f"encrypted::{token}",
        decrypt=lambda encrypted: encrypted.removeprefix("encrypted::"),
    )
    reset_repository_factory()
    yield
    reset_repository_factory()
    token_crypto.reset_refresh_token_crypto()


def _enable_live_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "live")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CLIENT_ID", "client-id")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CLIENT_SECRET", "client-secret")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_TENANT_MODE", "common")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_REDIRECT_URI", "https://app.example.test/oauth/callback")


def _response_text(payload: dict[str, Any]) -> str:
    return json.dumps(payload, default=str)


def _assert_raw_tokens_absent(payload: dict[str, Any]) -> None:
    serialized = _response_text(payload)
    assert RAW_ACCESS_TOKEN not in serialized
    assert RAW_REFRESH_TOKEN not in serialized


async def test_mock_mode_creates_deterministic_active_connection_with_granted_scopes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")
    repository = FakeRepository()
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
    payload = {"service": "graph", "tenant_id": "common", "requested_scopes": ["User.Read", "Mail.Read"]}

    first = await create_connection({"id": "user-1"}, payload)
    second = await create_connection({"id": "user-1"}, payload)

    assert first["connection_id"] == second["connection_id"]
    assert first["connection_id"].startswith("mconn_mock_")
    assert first["status"] == ConnectionStatus.ACTIVE.value
    assert first["granted_scopes"] == ["User.Read", "Mail.Read"]
    assert "authorization_url" not in first


async def test_live_create_connection_returns_pending_connection_and_authorization_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_live_mode(monkeypatch)
    repository = FakeRepository()
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]

    response = await create_connection(
        {"id": "user-1"},
        {"service": "graph", "tenant_id": "common", "requested_scopes": ["User.Read", "offline_access"]},
    )

    assert response["status"] == ConnectionStatus.PENDING.value
    assert response["authorization_url"].startswith("https://login.microsoftonline.com/common/oauth2/v2.0/authorize?")
    assert parse_qs(urlparse(response["authorization_url"]).query)["state"]


async def test_callback_with_invalid_state_raises_controlled_service_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_live_mode(monkeypatch)
    repository = FakeRepository()
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]

    with pytest.raises(MicrosoftConnectorError) as exc_info:
        await complete_oauth_callback("authorization-code", "invalid-state")

    assert exc_info.value.code == MicrosoftErrorCode.INVALID_OAUTH_STATE.value
    assert "state" in exc_info.value.message.casefold()


@respx.mock
async def test_callback_live_token_exchange_uses_httpx_mock_and_stores_encrypted_refresh_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_live_mode(monkeypatch)
    repository = FakeRepository()
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
    created = await create_connection(
        {"id": "user-1"},
        {"service": "graph", "tenant_id": "common", "requested_scopes": ["User.Read", "offline_access"]},
    )
    state = parse_qs(urlparse(created["authorization_url"]).query)["state"][0]
    token_route = respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "access_token": RAW_ACCESS_TOKEN,
                "refresh_token": RAW_REFRESH_TOKEN,
                "expires_in": 3600,
                "scope": "User.Read offline_access",
                "token_type": "Bearer",
            },
        )
    )

    response = await complete_oauth_callback("authorization-code", state)

    assert token_route.called
    assert response["status"] == ConnectionStatus.ACTIVE.value
    _assert_raw_tokens_absent(response)
    token_record = repository.token_records[created["connection_id"]]
    assert token_record.encrypted_refresh_token == f"encrypted::{RAW_REFRESH_TOKEN}"
    assert token_record.encrypted_refresh_token != RAW_REFRESH_TOKEN
