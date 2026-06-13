"""SharePoint component backed by the Microsoft Connector Service."""

from __future__ import annotations

import os
from typing import Any

from lfx.components.microsoft._shared.component_connection import require_resolved_connection_id
from lfx.components.microsoft.connector_client import MicrosoftConnectorClient, MockMicrosoftConnectorClient
from lfx.custom import Component
from lfx.io import DataInput, DictInput, DropdownInput, Output, StrInput
from lfx.schema import Data

_DEFAULT_SLOT = "default"
_OPERATIONS = [
    "sharepoint.list_sites",
    "sharepoint.list_drives",
    "sharepoint.search_documents",
    "sharepoint.read_file",
    "sharepoint.list_items",
    "sharepoint.create_list_item",
    "sharepoint.update_list_item",
    "sharepoint.delete_item",
]
_SECRET_KEYS = {
    "access_token",
    "refresh_token",
    "encrypted_refresh_token",
    "client_secret",
    "connector_api_key",
    "oauth_code",
    "authorization",
}


def _as_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, Data):
        return dict(value.data or {})
    if hasattr(value, "data") and isinstance(value.data, dict):
        return dict(value.data)
    return dict(value) if isinstance(value, dict) else {}


def _sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _sanitize(inner) for key, inner in value.items() if key.lower() not in _SECRET_KEYS}
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    return value


class SharePointComponent(Component):
    display_name = "SharePoint"
    name = "MicrosoftSharePoint"
    icon = "Share2"
    description = "Run approved SharePoint operations through the Microsoft Connector Service."
    documentation = "docs/docs/Components/microsoft-connector-service.md"

    inputs = [
        DataInput(
            name="microsoft_connection",
            display_name="Microsoft Connection",
            info="Optional Graph Connection object. Flow JSON should store only a slot alias.",
            advanced=True,
        ),
        StrInput(
            name="connection_slot",
            display_name="Connection Slot",
            value=_DEFAULT_SLOT,
            info="Non-secret Microsoft connection slot or alias to resolve for this flow.",
        ),
        DropdownInput(
            name="operation",
            display_name="Operation",
            options=_OPERATIONS,
            value=_OPERATIONS[0],
            info="Registered SharePoint operation to invoke.",
        ),
        DictInput(name="params", display_name="Query Parameters", value={}, advanced=True),
        DictInput(
            name="body",
            display_name="Body",
            value={},
            info="Allowed operation fields only; URLs, hosts, paths, headers, and tokens are ignored by the service.",
        ),
        DictInput(
            name="confirmation",
            display_name="Confirmation",
            value={},
            advanced=True,
            info="Confirmation challenge returned by a prior protected operation invocation.",
        ),
    ]
    outputs = [Output(display_name="Response", name="data", method="run_operation")]

    async def run_operation(self) -> Data:
        client = getattr(self, "_microsoft_client", None) or self._client()
        response = await client.raw_invoke(
            operation=self.operation,
            params=_as_dict(self.params),
            body=_as_dict(self.body),
            confirmation=_as_dict(self.confirmation) or None,
        )
        data = Data(data=_sanitize(response.model_dump(mode="json")))
        self.status = data
        return data

    def _client(self) -> MicrosoftConnectorClient | MockMicrosoftConnectorClient:
        connection = _as_dict(getattr(self, "microsoft_connection", None))
        slot = str(getattr(self, "connection_slot", None) or _DEFAULT_SLOT)
        connection_id = require_resolved_connection_id(connection, slot)
        base_url = str(
            connection.get("connector_base_url") or os.getenv("LANGFLOW_MICROSOFT_CONNECTOR_URL", "mock://connector")
        )
        user_id = str(connection.get("user_id") or os.getenv("LANGFLOW_MICROSOFT_USER_ID", "mock-user"))
        api_key = str(connection.get("connector_api_key") or os.getenv("LANGFLOW_MICROSOFT_CONNECTOR_KEY", "mock-key"))
        client_cls = MockMicrosoftConnectorClient if base_url.startswith("mock://") else MicrosoftConnectorClient
        return client_cls(base_url, api_key, connection_id, user_id)
