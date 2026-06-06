from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft._shared.schemas import ConnectionStatus
from lfx.components.microsoft.connector_service.connections import (
    create_connection,
    get_connection_status,
    revoke_connection,
)
from lfx.components.microsoft.connector_service.oauth import configure_repository_factory, reset_repository_factory


@dataclass
class FakeRepository:
    connections: dict[str, SimpleNamespace] = field(default_factory=dict)
    token_records: dict[str, SimpleNamespace] = field(default_factory=dict)

    async def create_connection(self, **values: Any) -> SimpleNamespace:
        connection = SimpleNamespace(
            **values, revoked_at=None, updated_at=datetime.now(UTC), metadata_=values.get("metadata", {})
        )
        self.connections[connection.connection_id] = connection
        return connection

    async def get_connection(self, connection_id: str) -> SimpleNamespace | None:
        return self.connections.get(connection_id)

    async def get_token_record(self, connection_id: str) -> SimpleNamespace | None:
        return self.token_records.get(connection_id)

    async def update_connection_status(
        self, connection_id: str, status: ConnectionStatus, **values: Any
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
def microsoft_connection_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")
    monkeypatch.delenv("LANGFLOW_MICROSOFT_CLIENT_ID", raising=False)
    monkeypatch.delenv("LANGFLOW_MICROSOFT_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("LANGFLOW_MICROSOFT_TENANT_ID", raising=False)
    reset_repository_factory()
    yield
    reset_repository_factory()


async def test_create_connection_mock_mode_creates_deterministic_active_connection() -> None:
    repository = FakeRepository()
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
    payload = {"service": "graph", "tenant_id": "common", "requested_scopes": ["User.Read", "Mail.Read"]}

    first = await create_connection({"id": "user-1"}, payload)
    second = await create_connection({"id": "user-1"}, payload)

    assert first["connection_id"] == second["connection_id"]
    assert first["status"] == ConnectionStatus.ACTIVE.value
    assert first["granted_scopes"] == ["User.Read", "Mail.Read"]
    assert "authorization_url" not in first


async def test_get_connection_status_enforces_connection_ownership() -> None:
    repository = FakeRepository()
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
    connection = await repository.create_connection(
        connection_id="conn-1",
        user_id="owner-1",
        tenant_id="common",
        microsoft_user_id="mock-owner-1",
        user_principal_name="owner-1@mock.microsoft.local",
        status=ConnectionStatus.ACTIVE,
        granted_scopes=["User.Read"],
    )
    repository.token_records[connection.connection_id] = SimpleNamespace(
        connection_id="conn-1", updated_at=datetime(2026, 1, 1, tzinfo=UTC)
    )

    status = await get_connection_status("conn-1", {"id": "owner-1"})

    assert status["status"] == ConnectionStatus.ACTIVE.value
    assert status["last_refreshed_at"] == datetime(2026, 1, 1, tzinfo=UTC)

    with pytest.raises(MicrosoftConnectorError) as exc_info:
        await get_connection_status("conn-1", {"id": "other-user"})

    assert exc_info.value.code == MicrosoftErrorCode.OPERATION_NOT_ALLOWED.value


async def test_revoke_connection_marks_revoked_without_decrypting_tokens() -> None:
    repository = FakeRepository()
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
    await repository.create_connection(
        connection_id="conn-1",
        user_id="owner-1",
        tenant_id="common",
        microsoft_user_id="mock-owner-1",
        user_principal_name="owner-1@mock.microsoft.local",
        status=ConnectionStatus.ACTIVE,
        granted_scopes=["User.Read"],
    )

    response = await revoke_connection("conn-1", {"id": "owner-1"})

    assert response["status"] == ConnectionStatus.REVOKED.value
    assert response["revoked_at"] is not None
    assert "refresh_token" not in response
    assert "access_token" not in response
