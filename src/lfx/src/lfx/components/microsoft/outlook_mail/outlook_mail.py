"""Outlook Mail component backed by the Microsoft Connector Service."""

from __future__ import annotations

from typing import Any

from lfx.components.microsoft._shared.component_client import build_component_connector_client
from lfx.components.microsoft._shared.sanitization import sanitize_secret_fields
from lfx.custom import Component
from lfx.io import DataInput, DictInput, DropdownInput, Output, StrInput
from lfx.schema import Data

_DEFAULT_SLOT = "default"
_OUTLOOK_OPERATIONS = [
    "outlook.search_emails",
    "outlook.read_email",
    "outlook.read_email_thread",
    "outlook.create_draft",
    "outlook.update_draft",
    "outlook.send_draft",
    "outlook.reply_email",
    "outlook.archive_email",
    "outlook.delete_email",
]


def _as_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, Data):
        return dict(value.data or {})
    if hasattr(value, "data") and isinstance(value.data, dict):
        return dict(value.data)
    return dict(value) if isinstance(value, dict) else {}


class OutlookMailComponent(Component):
    display_name = "Outlook Mail"
    name = "MicrosoftOutlookMail"
    icon = "MicrosoftOutlook"
    description = "Run approved Outlook Mail operations through the Microsoft Connector Service."
    documentation = "docs/docs/Components/microsoft-connector-service.md"

    inputs = [
        DataInput(
            name="microsoft_connection",
            display_name="Microsoft Connection",
            info="Optional Graph Connection object. Flow JSON should store only a slot alias.",
            advanced=False,
        ),
        StrInput(
            name="connection_slot",
            display_name="Connection Slot",
            value=_DEFAULT_SLOT,
            info="Non-secret Microsoft connection slot or alias to resolve for this flow.",
            advanced=True,
        ),
        DropdownInput(
            name="operation",
            display_name="Operation",
            options=_OUTLOOK_OPERATIONS,
            value="outlook.search_emails",
            info="Registered Outlook operation to invoke.",
        ),
        DictInput(
            name="params",
            display_name="Query Parameters",
            value={},
            advanced=True,
        ),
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
    outputs = [Output(display_name="JSON", name="data", method="run_operation")]

    async def run_operation(self) -> Data:
        client = getattr(self, "_microsoft_client", None) or self._client()
        response = await client.raw_invoke(
            operation=self.operation,
            params=sanitize_secret_fields(_as_dict(self.params)),
            body=sanitize_secret_fields(_as_dict(self.body)),
            confirmation=sanitize_secret_fields(_as_dict(self.confirmation)) or None,
        )
        data = Data(data=sanitize_secret_fields(response.model_dump(mode="json")))
        self.status = data
        return data

    def _client(self):
        connection = _as_dict(getattr(self, "microsoft_connection", None))
        slot = str(getattr(self, "connection_slot", None) or _DEFAULT_SLOT)
        return build_component_connector_client(self, connection=connection, connection_slot=slot)
