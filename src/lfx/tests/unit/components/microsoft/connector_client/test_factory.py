from __future__ import annotations

import pytest
from lfx.components.microsoft.connector_client import (
    MicrosoftConnectorClient,
    MockMicrosoftConnectorClient,
    build_connector_client,
)
from lfx.components.microsoft.connector_client.exceptions import ConnectorAuthError

LIVE_URL = "http://localhost:7860/api/v1/microsoft"


def test_mock_url_defaults_to_mock_user(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LANGFLOW_MICROSOFT_USER_ID", raising=False)
    client = build_connector_client(
        connection={"connection_id": "mconn_mock"},
        connection_slot="default",
        connector_base_url="mock://connector",
    )

    assert isinstance(client, MockMicrosoftConnectorClient)
    assert client.connection_id == "mconn_mock"
    assert client.user_id == "mock-user"


def test_mock_url_uses_explicit_user_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LANGFLOW_MICROSOFT_USER_ID", raising=False)
    client = build_connector_client(
        connection={"connection_id": "mconn_mock"},
        connection_slot="default",
        connector_base_url="mock://connector",
        user_id="user-123",
    )

    assert isinstance(client, MockMicrosoftConnectorClient)
    assert client.user_id == "user-123"


def test_live_url_requires_user_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LANGFLOW_MICROSOFT_USER_ID", raising=False)

    with pytest.raises(ConnectorAuthError, match="user identity is required") as exc_info:
        build_connector_client(
            connection={"connection_id": "mconn_live"},
            connection_slot="default",
            connector_base_url=LIVE_URL,
            user_id=None,
        )

    assert exc_info.value.error_code == "CONNECTOR_USER_ID_REQUIRED"
    assert exc_info.value.status_code == 401


def test_live_url_uses_explicit_user_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LANGFLOW_MICROSOFT_USER_ID", raising=False)
    client = build_connector_client(
        connection={"connection_id": "mconn_live"},
        connection_slot="default",
        connector_base_url=LIVE_URL,
        user_id="user-live-123",
    )

    assert isinstance(client, MicrosoftConnectorClient)
    assert client.connection_id == "mconn_live"
    assert client.user_id == "user-live-123"
    assert client.connector_base_url == LIVE_URL


def test_live_url_uses_explicit_env_user_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_USER_ID", "user-env-123")

    client = build_connector_client(
        connection={"connection_id": "mconn_live"},
        connection_slot="default",
        connector_base_url=LIVE_URL,
    )

    assert isinstance(client, MicrosoftConnectorClient)
    assert client.user_id == "user-env-123"


def test_live_url_does_not_fallback_to_mock_user(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LANGFLOW_MICROSOFT_USER_ID", raising=False)

    with pytest.raises(ConnectorAuthError) as exc_info:
        build_connector_client(
            connection={"connection_id": "mconn_live"},
            connection_slot="default",
            connector_base_url=LIVE_URL,
        )

    assert exc_info.value.error_code == "CONNECTOR_USER_ID_REQUIRED"


def test_live_url_uses_connection_user_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LANGFLOW_MICROSOFT_USER_ID", raising=False)
    client = build_connector_client(
        connection={"connection_id": "mconn_live", "user_id": "user-from-connection"},
        connection_slot="default",
        connector_base_url=LIVE_URL,
    )

    assert isinstance(client, MicrosoftConnectorClient)
    assert client.user_id == "user-from-connection"
