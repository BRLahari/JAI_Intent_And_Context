"""Factory helpers for Microsoft connector clients."""

from __future__ import annotations

import os
from collections.abc import Mapping  # noqa: TC003
from typing import Any

from lfx.components.microsoft._shared.component_connection import require_resolved_connection_id
from lfx.components.microsoft.connector_client.client import MicrosoftConnectorClient
from lfx.components.microsoft.connector_client.exceptions import ConnectorAuthError
from lfx.components.microsoft.connector_client.mock_client import MockMicrosoftConnectorClient
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings

_DEFAULT_CONNECTOR_URL = "mock://connector"
_DEFAULT_USER_ID = "mock-user"
_DEFAULT_MOCK_INTERNAL_KEY = "mock-key"
_USER_ID_REQUIRED_MESSAGE = "Microsoft connector user identity is required for live connector calls."


def _internal_api_key() -> str:
    settings = MicrosoftConnectorSettings()
    if settings.connector_internal_api_key is not None:
        return settings.connector_internal_api_key.get_secret_value()
    return _DEFAULT_MOCK_INTERNAL_KEY


def _clean_user_id(value: Any) -> str | None:
    if value is None:
        return None
    candidate = str(value).strip()
    return candidate or None


def _is_mock_connector_url(base_url: str) -> bool:
    return base_url.startswith("mock://")


def _resolve_user_id(
    *,
    connection: Mapping[str, Any],
    user_id: str | None,
    is_mock_connector: bool,
) -> str:
    candidate = (
        _clean_user_id(user_id)
        or _clean_user_id(connection.get("user_id"))
        or _clean_user_id(os.getenv("LANGFLOW_MICROSOFT_USER_ID"))
    )
    if candidate:
        return candidate
    if is_mock_connector:
        return _DEFAULT_USER_ID
    raise ConnectorAuthError(
        _USER_ID_REQUIRED_MESSAGE,
        status_code=401,
        error_code="CONNECTOR_USER_ID_REQUIRED",
    )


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
    is_mock_connector = _is_mock_connector_url(base_url)
    resolved_user_id = _resolve_user_id(
        connection=connection,
        user_id=user_id,
        is_mock_connector=is_mock_connector,
    )
    client_cls = MockMicrosoftConnectorClient if is_mock_connector else MicrosoftConnectorClient
    return client_cls(base_url, _internal_api_key(), connection_id, resolved_user_id, **client_kwargs)
