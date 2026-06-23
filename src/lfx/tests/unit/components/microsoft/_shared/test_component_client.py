from __future__ import annotations

import pytest
from lfx.components.microsoft._shared.component_client import build_component_connector_client
from lfx.components.microsoft.connector_client import MicrosoftConnectorClient
from lfx.components.microsoft.connector_client.exceptions import ConnectorAuthError

LIVE_URL = "http://localhost:7860/api/v1/microsoft"


def test_helper_extracts_private_user_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LANGFLOW_MICROSOFT_USER_ID", raising=False)

    class DummyComponent:
        _user_id = "user-component-123"

    client = build_component_connector_client(
        DummyComponent(),
        connection={"connection_id": "mconn_component"},
        connection_slot="default",
        connector_base_url=LIVE_URL,
    )

    assert isinstance(client, MicrosoftConnectorClient)
    assert client.user_id == "user-component-123"


def test_helper_falls_back_to_public_user_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LANGFLOW_MICROSOFT_USER_ID", raising=False)

    class DummyComponent:
        user_id = "user-public-123"

    client = build_component_connector_client(
        DummyComponent(),
        connection={"connection_id": "mconn_component"},
        connection_slot="default",
        connector_base_url=LIVE_URL,
    )

    assert client.user_id == "user-public-123"


def test_helper_passes_through_additional_kwargs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LANGFLOW_MICROSOFT_USER_ID", raising=False)

    class DummyComponent:
        _user_id = "user-component-123"

    client = build_component_connector_client(
        DummyComponent(),
        connection={"connection_id": "mconn_component"},
        connection_slot="default",
        connector_base_url=LIVE_URL,
        timeout_seconds=12,
        default_context={"flow_id": "flow-1"},
    )

    assert client.timeout_seconds == 12
    assert client.default_context.flow_id == "flow-1"


def test_helper_missing_user_id_with_live_url_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LANGFLOW_MICROSOFT_USER_ID", raising=False)

    class DummyComponent:
        pass

    with pytest.raises(ConnectorAuthError) as exc_info:
        build_component_connector_client(
            DummyComponent(),
            connection={"connection_id": "mconn_component"},
            connection_slot="default",
            connector_base_url=LIVE_URL,
        )

    assert exc_info.value.error_code == "CONNECTOR_USER_ID_REQUIRED"
