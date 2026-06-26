from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft._shared.schemas import ConnectionStatus
from lfx.components.microsoft.connector_service.connections import (
    _effective_granted_scopes,
    complete_oauth_callback,
    create_connection,
    get_connection_status,
    revoke_connection,
)
from lfx.components.microsoft.connector_service.oauth import (
    NormalizedTokenResponse,
    configure_repository_factory,
    reset_repository_factory,
)


@dataclass
class FakeRepository:
    connections: dict[str, SimpleNamespace] = field(default_factory=dict)
    token_records: dict[str, SimpleNamespace] = field(default_factory=dict)

    async def create_connection(self, **values: Any) -> SimpleNamespace:
        values.setdefault("connection_id", f"conn-{len(self.connections) + 1}")
        connection = SimpleNamespace(
            **values, revoked_at=None, updated_at=datetime.now(UTC), metadata_=values.get("metadata", {})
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


def test_effective_granted_scopes_prefers_token_scopes_and_preserves_offline_access() -> None:
    scopes = _effective_granted_scopes(
        ["offline_access", "User.Read", "Mail.Read"],
        ["User.Read", "Mail.Read", "Mail.Read", "Mail.Send", "Calendars.ReadWrite", "Files.ReadWrite.All"],
    )

    assert scopes == [
        "User.Read",
        "Mail.Read",
        "Mail.Send",
        "Calendars.ReadWrite",
        "Files.ReadWrite.All",
        "offline_access",
    ]


def test_effective_granted_scopes_falls_back_to_requested_scopes_when_token_scopes_are_absent() -> None:
    assert _effective_granted_scopes(
        ["offline_access", "User.Read", "Mail.Read", "Mail.Read"],
        [],
    ) == ["offline_access", "User.Read", "Mail.Read"]


def test_effective_granted_scopes_does_not_preserve_offline_access_without_refresh_token() -> None:
    assert _effective_granted_scopes(["offline_access", "User.Read"], ["User.Read"], refresh_token_issued=False) == [
        "User.Read"
    ]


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


async def test_complete_oauth_callback_rejects_scope_binding_mismatch_before_token_exchange(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "live")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CLIENT_ID", "client-id")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CLIENT_SECRET", "client-secret")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_TENANT_MODE", "tenant")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_TENANT_ID", "tenant-id")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_REDIRECT_URI", "https://example.test/callback")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_OAUTH_STATE_SECRET", "state-secret")
    repository = FakeRepository()
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
    response = await create_connection(
        {"id": "user-1"},
        {"service": "graph", "tenant_id": "tenant-id", "requested_scopes": ["User.Read", "Mail.Read"]},
    )
    state = parse_qs(urlparse(response["authorization_url"]).query)["state"][0]
    connection = repository.connections[response["connection_id"]]
    connection.granted_scopes = ["User.Read"]
    token_exchange_called = False

    async def fake_exchange_code_for_token(_code: str, _redirect_uri: str | None) -> NormalizedTokenResponse:
        nonlocal token_exchange_called
        token_exchange_called = True
        return NormalizedTokenResponse(
            access_token="access-token",  # noqa: S106
            refresh_token="refresh-token",  # noqa: S106
            expires_in=60,
            scope=["User.Read"],
            token_type="Bearer",  # noqa: S106
            access_token_expires_at=datetime.now(UTC) + timedelta(minutes=1),
        )

    monkeypatch.setattr(
        "lfx.components.microsoft.connector_service.connections.exchange_code_for_token", fake_exchange_code_for_token
    )

    with pytest.raises(MicrosoftConnectorError) as exc_info:
        await complete_oauth_callback("code", state)

    assert exc_info.value.code == MicrosoftErrorCode.INVALID_OAUTH_STATE.value
    assert token_exchange_called is False


async def test_complete_oauth_callback_syncs_connection_granted_scopes_from_token_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "live")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CLIENT_ID", "client-id")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CLIENT_SECRET", "client-secret")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_TENANT_MODE", "tenant")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_TENANT_ID", "tenant-id")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_REDIRECT_URI", "https://example.test/callback")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_OAUTH_STATE_SECRET", "state-secret")
    repository = FakeRepository()
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
    response = await create_connection(
        {"id": "user-1"},
        {"service": "graph", "tenant_id": "tenant-id", "requested_scopes": ["offline_access", "User.Read"]},
    )
    state = parse_qs(urlparse(response["authorization_url"]).query)["state"][0]
    token_scopes = [
        "User.Read",
        "Mail.Read",
        "Mail.Send",
        "Calendars.ReadWrite",
        "Files.ReadWrite.All",
        "openid",
        "profile",
        "email",
    ]

    async def fake_exchange_code_for_token(_code: str, _redirect_uri: str | None) -> NormalizedTokenResponse:
        return NormalizedTokenResponse(
            access_token="access-token",  # noqa: S106
            refresh_token="refresh-token",  # noqa: S106
            expires_in=60,
            scope=token_scopes,
            token_type="Bearer",  # noqa: S106
            access_token_expires_at=datetime.now(UTC) + timedelta(minutes=1),
        )

    monkeypatch.setattr(
        "lfx.components.microsoft.connector_service.connections.exchange_code_for_token", fake_exchange_code_for_token
    )

    async def fake_fetch_signed_in_profile_identity(*_args: Any, **_kwargs: Any) -> None:
        return None

    monkeypatch.setattr(
        "lfx.components.microsoft.connector_service.connections._fetch_signed_in_profile_identity",
        fake_fetch_signed_in_profile_identity,
    )

    callback_response = await complete_oauth_callback("code", state)

    token_record = repository.token_records[response["connection_id"]]
    assert token_record.scope_snapshot == token_scopes
    connection_scopes = repository.connections[response["connection_id"]].granted_scopes
    assert connection_scopes != ["offline_access", "User.Read"]
    assert connection_scopes == [*token_scopes, "offline_access"]
    assert callback_response["granted_scopes"] == [*token_scopes, "offline_access"]
    assert "access_token" not in callback_response
    assert "refresh_token" not in callback_response
