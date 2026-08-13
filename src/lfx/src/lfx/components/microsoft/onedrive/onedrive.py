"""OneDrive component backed by the Microsoft Connector Service."""

from __future__ import annotations

from typing import Any

from lfx.components.microsoft._shared.component_client import build_component_connector_client
from lfx.components.microsoft._shared.evidence import emit_operation_evidence
from lfx.components.microsoft._shared.sanitization import sanitize_secret_fields
from lfx.components.microsoft._shared.tool_metadata import microsoft_tool_description, microsoft_tool_name
from lfx.custom import Component
from lfx.io import DataInput, DictInput, DropdownInput, Output, StrInput
from lfx.schema import Data

_DEFAULT_SLOT = "default"
_OPERATIONS = [
    "onedrive.search_files",
    "onedrive.read_file",
    "onedrive.list_folder",
    "onedrive.download_file",
    "onedrive.upload_file",
    "onedrive.create_folder",
    "onedrive.remove_file",
    "onedrive.index_folder_for_rag",
]


# Only reads become evidence: a write is not a source for an answer, and the connector's
# audit trail and confirmation handshake already cover it. Operations absent from this map
# emit nothing, so the map doubles as the allowlist.
_EVIDENCE_SOURCE_TYPES = {
    "onedrive.list_folder": "api",
    "onedrive.search_files": "document",
    "onedrive.read_file": "document",
}


def _as_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, Data):
        return dict(value.data or {})
    if hasattr(value, "data") and isinstance(value.data, dict):
        return dict(value.data)
    return dict(value) if isinstance(value, dict) else {}


class OneDriveComponent(Component):
    display_name = "OneDrive"
    name = "MicrosoftOneDrive"
    icon = "MicrosoftOneDrive"
    description = "Run approved OneDrive operations through the Microsoft Connector Service."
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
        # Only the operation and its arguments are the agent's to choose. See the note in
        # outlook_mail.py: connection, slot, and confirmation stay off tool mode on purpose.
        DropdownInput(
            name="operation",
            display_name="Operation",
            options=_OPERATIONS,
            value=_OPERATIONS[0],
            info="Registered OneDrive operation to invoke.",
            tool_mode=True,
        ),
        DictInput(name="params", display_name="Query Parameters", value={}, advanced=True, tool_mode=True),
        DictInput(
            name="body",
            display_name="Body",
            value={},
            info="Allowed operation fields only; URLs, hosts, paths, headers, and tokens are ignored by the service.",
            tool_mode=True,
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
        payload = sanitize_secret_fields(response.model_dump(mode="json"))
        await emit_operation_evidence(payload, str(getattr(self, "operation", "") or ""), _EVIDENCE_SOURCE_TYPES)
        data = Data(data=payload)
        self.status = data
        return data

    async def _get_tools(self) -> list:
        # Without an explicit name every Microsoft component's tool is called
        # "run_operation", so attaching more than one to an agent produces a set of
        # identically named tools. Name and describe it from the registry instead.
        from lfx.custom.custom_component.component import get_component_toolkit

        return get_component_toolkit()(component=self).get_tools(
            tool_name=microsoft_tool_name("onedrive"),
            tool_description=microsoft_tool_description(_OPERATIONS),
            callbacks=self.get_langchain_callbacks(),
        )

    def _client(self):
        connection = _as_dict(getattr(self, "microsoft_connection", None))
        slot = str(getattr(self, "connection_slot", None) or _DEFAULT_SLOT)
        return build_component_connector_client(self, connection=connection, connection_slot=slot)
