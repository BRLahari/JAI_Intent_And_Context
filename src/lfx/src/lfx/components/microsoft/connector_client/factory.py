"""Factory helpers for Microsoft connector clients."""

from __future__ import annotations

import os
from collections.abc import Mapping  # noqa: TC003
from typing import Any

from lfx.components.microsoft._shared.component_connection import require_resolved_connection_id
from lfx.components.microsoft.connector_client.client import MicrosoftConnectorClient
from lfx.components.microsoft.connector_client.mock_client import MockMicrosoftConnectorClient
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings

_DEFAULT_CONNECTOR_URL = "mock://connector"
_DEFAULT_USER_ID = "mock-user"
_DEFAULT_MOCK_INTERNAL_KEY = "mock-key"


def _internal_api_key() -> str:
    settings = MicrosoftConnectorSettings()
    if settings.connector_internal_api_key is not None:
        return settings.connector_internal_api_key.get_secret_value()
    return _DEFAULT_MOCK_INTERNAL_KEY


def build_connector_client(
    *,
    connection: Mapping[str, Any],
    connection_slot: str,
    connector_base_url: str | None = None,
    user_id: str | None = None,
    **client_kwargs: Any,
):
    """Build a connector client from a sanitized connection and backend-owned settings."""
    connection_id = require_resolved_connection_id(connection, connection_slot)
    base_url = str(
        connector_base_url
        or connection.get("connector_base_url")
        or os.getenv("LANGFLOW_MICROSOFT_CONNECTOR_URL", _DEFAULT_CONNECTOR_URL)
    )
    resolved_user_id = str(
        user_id or connection.get("user_id") or os.getenv("LANGFLOW_MICROSOFT_USER_ID", _DEFAULT_USER_ID)
    )
    client_cls = MockMicrosoftConnectorClient if base_url.startswith("mock://") else MicrosoftConnectorClient
    return client_cls(base_url, _internal_api_key(), connection_id, resolved_user_id, **client_kwargs)
