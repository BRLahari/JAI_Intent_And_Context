"""Microsoft Fabric component backed by the Microsoft Connector Service."""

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
_FABRIC_OPERATIONS = [
    "fabric.list_workspaces",
    "fabric.list_items",
    "fabric.get_item_definition",
    "fabric.get_operation_status",
    "fabric.query_warehouse",
    "fabric.run_pipeline",
]


# Reads only; see the note in calendar.py. `run_pipeline` is a write, and
# `get_operation_status` reports on one rather than sourcing an answer.
_EVIDENCE_SOURCE_TYPES = {
    "fabric.list_workspaces": "api",
    "fabric.list_items": "api",
    "fabric.get_item_definition": "api",
    "fabric.query_warehouse": "api",
}


def _as_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, Data):
        return dict(value.data or {})
    if hasattr(value, "data") and isinstance(value.data, dict):
        return dict(value.data)
    return dict(value) if isinstance(value, dict) else {}


class MicrosoftFabricOperation(Component):
    display_name = "Microsoft Fabric"
    name = "MicrosoftFabricOperation"
    icon = "MicrosoftFabric"
    description = "Run Microsoft Fabric operations through the Microsoft Connector Service."
    documentation = "docs/docs/Components/microsoft-connector-service.md"
    metadata = {"keywords": ["microsoft", "fabric", "pipeline", "warehouse"]}

    # This component previously exposed one input per Fabric field (workspace_id, item_id,
    # pipeline_id, warehouse_id, query, ...) and assembled them into the body itself. That
    # duplicated the registry's request_fields in a second place that could drift from it,
    # and the per-field inputs were tool_mode'd while `operation` was not -- so an agent
    # could fill in a pipeline id but never choose which operation to run. The body is now
    # the single carrier, described to the model from the registry.
    inputs = [
        DataInput(
            name="microsoft_connection",
            display_name="Microsoft Connection",
            info="Optional Fabric Connection object. Flow JSON should store only a slot alias.",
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
            options=_FABRIC_OPERATIONS,
            value="fabric.list_workspaces",
            info="Registered Microsoft Fabric operation to invoke.",
            tool_mode=True,
        ),
        DictInput(
            name="params",
            display_name="Query Parameters",
            value={},
            advanced=True,
            tool_mode=True,
        ),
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
        from lfx.custom.custom_component.component import get_component_toolkit

        return get_component_toolkit()(component=self).get_tools(
            tool_name=microsoft_tool_name("fabric"),
            tool_description=microsoft_tool_description(_FABRIC_OPERATIONS),
            callbacks=self.get_langchain_callbacks(),
        )

    def _client(self):
        connection = _as_dict(getattr(self, "microsoft_connection", None))
        slot = str(getattr(self, "connection_slot", None) or _DEFAULT_SLOT)
        return build_component_connector_client(self, connection=connection, connection_slot=slot)


__all__ = ["MicrosoftFabricOperation"]
