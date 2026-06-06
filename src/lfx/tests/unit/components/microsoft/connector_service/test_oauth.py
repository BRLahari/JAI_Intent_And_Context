from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Self
from urllib.parse import parse_qs, urlparse

import pytest
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft.connector_service import token_crypto
from lfx.components.microsoft.connector_service.oauth import (
    build_authorization_url,
    configure_repository_factory,
    get_configured_repository,
    normalize_token_response,
    refresh_access_token,
    reset_repository_factory,
)


@dataclass
class FakeRepository:
    connection: SimpleNamespace | None = None
    token_record: SimpleNamespace | None = None
    saved_tokens: list[dict[str, object]] = field(default_factory=list)

    async def get_connection(self, connection_id: str) -> SimpleNamespace | None:
        if self.connection and self.connection.connection_id == connection_id:
            return self.connection
        return None

    async def get_token_record(self, connection_id: str) -> SimpleNamespace | None:
        if self.token_record and self.token_record.connection_id == connection_id:
            return self.token_record
        return None

    async def save_refresh_token(self, connection_id: str, **values: object) -> SimpleNamespace:
        self.saved_tokens.append({"connection_id": connection_id, **values})
        self.token_record = SimpleNamespace(connection_id=connection_id, updated_at=datetime.now(UTC), **values)
        return self.token_record


class FakeResponse:
    status_code = 200

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, object]:
        return {
            "access_token": "runtime-access-token",
            "refresh_token": "rotated-refresh-token",
            "expires_in": 120,
            "scope": "User.Read Mail.Read",
            "token_type": "Bearer",
        }


class FakeAsyncClient:
    def __init__(self, *, timeout: float) -> None:
        self.timeout = timeout

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def post(self, url: str, data: dict[str, str]) -> FakeResponse:
        self.url = url
        self.data = data
        return FakeResponse()


@pytest.fixture(autouse=True)
def microsoft_oauth_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "live")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CLIENT_ID", "client-id")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CLIENT_SECRET", "client-secret")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_TENANT_MODE", "tenant")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_TENANT_ID", "tenant-id")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_REDIRECT_URI", "https://example.test/callback")
    reset_repository_factory()
    token_crypto.reset_refresh_token_crypto()
    yield
    reset_repository_factory()
    token_crypto.reset_refresh_token_crypto()


def test_build_authorization_url_includes_required_microsoft_query_fields() -> None:
    url = build_authorization_url("user-1", ["User.Read", "Mail.Read"], None, None, "signed-state")

    parsed = urlparse(url)
    query = parse_qs(parsed.query)

    assert parsed.scheme == "https"
    assert parsed.netloc == "login.microsoftonline.com"
    assert parsed.path == "/tenant-id/oauth2/v2.0/authorize"
    assert query == {
        "client_id": ["client-id"],
        "response_type": ["code"],
        "redirect_uri": ["https://example.test/callback"],
        "response_mode": ["query"],
        "scope": ["User.Read Mail.Read"],
        "state": ["signed-state"],
    }


def test_normalize_token_response_validates_required_fields() -> None:
    normalized = normalize_token_response(
        {
            "access_token": "access-token",
            "refresh_token": "refresh-token",
            "expires_in": "60",
            "scope": "User.Read Mail.Read",
            "token_type": "Bearer",
        },
        require_refresh_token=True,
        now=datetime(2026, 1, 1, tzinfo=UTC),
    )

    assert normalized.access_token == "access-token"  # noqa: S105
    assert normalized.refresh_token == "refresh-token"  # noqa: S105
    assert normalized.expires_in == 60
    assert normalized.scope == ["User.Read", "Mail.Read"]
    assert normalized.access_token_expires_at == datetime(2026, 1, 1, 0, 1, tzinfo=UTC)


def test_normalize_token_response_raises_controlled_error_for_malformed_response() -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        normalize_token_response({"refresh_token": "refresh-token", "expires_in": 60})

    assert exc_info.value.code == MicrosoftErrorCode.TOKEN_REFRESH_FAILED.value
    assert "access" in exc_info.value.message


async def test_refresh_access_token_rotates_encrypted_refresh_token(monkeypatch: pytest.MonkeyPatch) -> None:
    repository = FakeRepository(
        connection=SimpleNamespace(connection_id="conn-1", tenant_id="tenant-id"),
        token_record=SimpleNamespace(
            connection_id="conn-1",
            encrypted_refresh_token="encrypted::old-refresh-token",  # noqa: S106
        ),
    )
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
    token_crypto.configure_refresh_token_crypto(
        encrypt=lambda token: f"encrypted::{token}",
        decrypt=lambda encrypted: encrypted.removeprefix("encrypted::"),
    )
    monkeypatch.setattr("lfx.components.microsoft.connector_service.oauth.httpx.AsyncClient", FakeAsyncClient)

    access_token = await refresh_access_token("conn-1")

    assert access_token == "runtime-access-token"  # noqa: S105
    assert repository.saved_tokens[0]["encrypted_refresh_token"] == "encrypted::rotated-refresh-token"  # noqa: S105
    assert repository.saved_tokens[0]["scope_snapshot"] == ["User.Read", "Mail.Read"]


async def test_repository_factory_is_context_local_for_concurrent_requests() -> None:
    repository_a = FakeRepository(connection=SimpleNamespace(connection_id="conn-a", tenant_id="tenant-id"))
    repository_b = FakeRepository(connection=SimpleNamespace(connection_id="conn-b", tenant_id="tenant-id"))
    both_configured = asyncio.Event()
    configured_count = 0

    async def configure_and_read(repository: FakeRepository) -> FakeRepository:
        nonlocal configured_count
        configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
        configured_count += 1
        if configured_count == 2:
            both_configured.set()
        await both_configured.wait()
        return get_configured_repository()  # type: ignore[return-value]

    selected_a, selected_b = await asyncio.gather(configure_and_read(repository_a), configure_and_read(repository_b))

    assert selected_a is repository_a
    assert selected_b is repository_b
