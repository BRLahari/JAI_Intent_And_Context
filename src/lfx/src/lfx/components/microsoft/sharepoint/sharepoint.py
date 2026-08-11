"""SharePoint component backed by the Microsoft Connector Service."""

from __future__ import annotations

from typing import Any

from lfx.components.microsoft._shared.component_client import build_component_connector_client
from lfx.components.microsoft._shared.sanitization import sanitize_secret_fields
from lfx.components.microsoft._shared.tool_metadata import microsoft_tool_description, microsoft_tool_name
from lfx.custom import Component
from lfx.io import DataInput, DictInput, DropdownInput, Output, StrInput
from lfx.observability.workspace import emit_evidence_source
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


def _as_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, Data):
        return dict(value.data or {})
    if hasattr(value, "data") and isinstance(value.data, dict):
        return dict(value.data)
    return dict(value) if isinstance(value, dict) else {}


# Only reads become evidence. Evidence answers "where did this answer come from", so a write is not
# a source: creating or deleting a list item informs nothing the assistant then tells the user.
# Writes are already covered by the connector's own audit trail and confirmation handshake.
_EVIDENCE_SOURCE_TYPES = {
    "sharepoint.list_sites": "api",
    "sharepoint.list_drives": "api",
    "sharepoint.list_items": "api",
    "sharepoint.search_documents": "document",
    "sharepoint.read_file": "document",
}
# Matches the cap used by Knowledge Base retrieval: a broad search should not flood the panel.
_MAX_EVIDENCE_SOURCES = 10
_EVIDENCE_NAME_FIELDS = ("name", "title", "display_name", "displayName", "file_name", "subject")
_EVIDENCE_ID_FIELDS = ("site_id", "drive_id", "item_id", "document_id", "list_id", "id")
_EVIDENCE_URL_FIELDS = ("web_url", "webUrl", "url")


def _first_string(item: dict[str, Any], field_names: tuple[str, ...]) -> str | None:
    """Return the first non-empty string among the given fields."""
    for field_name in field_names:
        value = item.get(field_name)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _evidence_items(response_data: Any) -> list[dict[str, Any]]:
    """Return the business records a read operation returned, from the envelope's `data` block.

    Each operation nests its records under a different key (`sites`, `drives`, `documents`,
    `items`), so this finds the first list of records rather than hard-coding a key per operation.
    A single-record response, such as read_file, is treated as a one-item list.
    """
    if not isinstance(response_data, dict):
        return []
    for value in response_data.values():
        if isinstance(value, list) and any(isinstance(entry, dict) for entry in value):
            return [entry for entry in value if isinstance(entry, dict)][:_MAX_EVIDENCE_SOURCES]
    # read_file and similar return the record directly rather than wrapped in a list.
    if any(_first_string(response_data, fields) for fields in (_EVIDENCE_NAME_FIELDS, _EVIDENCE_ID_FIELDS)):
        return [response_data]
    return []


class SharePointComponent(Component):
    display_name = "SharePoint"
    name = "MicrosoftSharePoint"
    icon = "MicrosoftSharePoint"
    description = "Run approved SharePoint operations through the Microsoft Connector Service."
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
            info="Registered SharePoint operation to invoke.",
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
        await self._emit_operation_evidence(payload)
        data = Data(data=payload)
        self.status = data
        return data

    async def _emit_operation_evidence(self, payload: dict[str, Any]) -> None:
        """Record which SharePoint records informed this answer.

        Without this the Evidence panel reports "no company data was referenced" for an answer built
        entirely from SharePoint, which is worse than silence: only SQL and Knowledge Base recorded
        sources, so every Microsoft read looked like the assistant had used nothing.

        Emission is deliberately narrow. Only successful reads are recorded, only allowlisted
        identifiers are attached, and no file content, message body, token or connector key is ever
        included. `emit_evidence_source` is a no-op outside a workspace run, so Playground and
        direct API executions are unaffected.
        """
        operation = str(getattr(self, "operation", "") or "")
        source_type = _EVIDENCE_SOURCE_TYPES.get(operation)
        if source_type is None or not payload.get("ok"):
            return

        for item in _evidence_items(payload.get("data")):
            metadata: dict[str, Any] = {"toolName": operation}
            source_id = _first_string(item, _EVIDENCE_ID_FIELDS)
            if source_id:
                metadata["sourceId"] = source_id
            url = _first_string(item, _EVIDENCE_URL_FIELDS)
            if url:
                metadata["url"] = url
            await emit_evidence_source(
                source_type=source_type,
                name=_first_string(item, _EVIDENCE_NAME_FIELDS),
                metadata=metadata,
            )

    async def _get_tools(self) -> list:
        # Without an explicit name every Microsoft component's tool is called
        # "run_operation", so attaching more than one to an agent produces a set of
        # identically named tools. Name and describe it from the registry instead.
        from lfx.custom.custom_component.component import get_component_toolkit

        return get_component_toolkit()(component=self).get_tools(
            tool_name=microsoft_tool_name("sharepoint"),
            tool_description=microsoft_tool_description(_OPERATIONS),
            callbacks=self.get_langchain_callbacks(),
        )

    def _client(self):
        connection = _as_dict(getattr(self, "microsoft_connection", None))
        slot = str(getattr(self, "connection_slot", None) or _DEFAULT_SLOT)
        return build_component_connector_client(self, connection=connection, connection_slot=slot)
