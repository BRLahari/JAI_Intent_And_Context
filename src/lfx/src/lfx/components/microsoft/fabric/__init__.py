"""Microsoft Fabric Bundle components."""

from __future__ import annotations

from typing import Any

from lfx.components.microsoft._shared.component_connection import require_resolved_connection_id
from lfx.components.microsoft.connector_client import build_connector_client
from lfx.custom import Component
from lfx.io import BoolInput, DataInput, DictInput, DropdownInput, Output, StrInput
from lfx.schema import Data

_DEFAULT_SLOT = "default"


def _as_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, Data):
        return dict(value.data or {})
    if hasattr(value, "data") and isinstance(value.data, dict):
        return dict(value.data)
    return dict(value) if isinstance(value, dict) else {}


_OPERATION_OPTIONS = [
    "fabric.list_workspaces",
    "fabric.list_items",
    "fabric.get_item_definition",
    "fabric.run_pipeline",
    "fabric.get_operation_status",
    "fabric.query_warehouse",
]


class MicrosoftFabricOperation(Component):
    display_name = "Microsoft Fabric"
    name = "MicrosoftFabricOperation"
    icon = "MicrosoftFabric"
    description = "Run Microsoft Fabric operations through the Microsoft Connector Service."
    documentation = "docs/docs/Components/microsoft-connector-service.md"
    metadata = {"keywords": ["microsoft", "fabric", "pipeline", "warehouse"]}

    inputs = [
        DataInput(name="microsoft_connection", display_name="Microsoft Connection", advanced=False),
        StrInput(name="connection_slot", display_name="Connection Slot", value=_DEFAULT_SLOT, advanced=True),
        StrInput(name="connection_id", display_name="Connection ID", advanced=True),
        StrInput(name="internal_user_id", display_name="Internal User ID", value="mock-user", advanced=True),
        DropdownInput(
            name="operation", display_name="Operation", options=_OPERATION_OPTIONS, value="fabric.list_workspaces"
        ),
        DictInput(name="params", display_name="Query Parameters", value={}, advanced=True),
        DictInput(name="body", display_name="Body", value={}),
        DictInput(name="confirmation", display_name="Confirmation", value={}, advanced=True),
        StrInput(name="workspace_id", display_name="Workspace ID", advanced=True, tool_mode=True),
        StrInput(name="item_id", display_name="Item ID", advanced=True, tool_mode=True),
        StrInput(name="pipeline_id", display_name="Pipeline ID", advanced=True, tool_mode=True),
        StrInput(name="operation_id", display_name="Operation ID", advanced=True, tool_mode=True),
        StrInput(name="warehouse_id", display_name="Warehouse ID", advanced=True, tool_mode=True),
        StrInput(name="query", display_name="SQL Query", advanced=True, tool_mode=True),
        StrInput(name="type", display_name="Item Type", advanced=True),
        DictInput(name="parameters", display_name="Pipeline Parameters", value={}, advanced=True, tool_mode=True),
        StrInput(name="confirmation_id", display_name="Confirmation ID", advanced=True),
        StrInput(name="payload_hash", display_name="Payload Hash", advanced=True),
        BoolInput(name="use_mock_connector", display_name="Use Mock Connector", value=True, advanced=True),
        StrInput(
            name="connector_base_url",
            display_name="Connector Base URL",
            value="http://localhost:7860/api/v1/microsoft",
            advanced=True,
        ),
    ]
    outputs = [Output(display_name="JSON", name="data", method="run_operation")]

    async def run_operation(self) -> Data:
        response = await self._build_client().raw_invoke(
            operation=self.operation,
            connection_id=self._connection_id(),
            params=_as_dict(self.params),
            body=self._payload(),
            confirmation=_as_dict(self.confirmation) or None,
            confirmation_id=self.confirmation_id or None,
            payload_hash=self.payload_hash or None,
        )
        data = Data(data=response.model_dump(mode="json"))
        self.status = data
        return data

    def _payload(self) -> dict[str, Any]:
        payload = {
            "workspace_id": self.workspace_id,
            "item_id": self.item_id,
            "pipeline_id": self.pipeline_id,
            "operation_id": self.operation_id,
            "warehouse_id": self.warehouse_id,
            "query": self.query,
            "type": self.type,
            "parameters": dict(self.parameters or {}),
        }
        payload.update(_as_dict(self.body))
        return {key: value for key, value in payload.items() if value not in (None, "", {})}

    def _connection(self) -> dict[str, Any]:
        connection = _as_dict(getattr(self, "microsoft_connection", None))
        legacy_connection_id = getattr(self, "connection_id", None)
        if legacy_connection_id and "connection_id" not in connection:
            connection["connection_id"] = legacy_connection_id
        return connection

    def _connection_id(self) -> str:
        return require_resolved_connection_id(
            self._connection(),
            getattr(self, "connection_slot", None) or _DEFAULT_SLOT,
        )

    def _build_client(self):
        connection = self._connection()
        base_url = "mock://connector" if self.use_mock_connector else self.connector_base_url
        return build_connector_client(
            connection=connection,
            connection_slot=getattr(self, "connection_slot", None) or _DEFAULT_SLOT,
            connector_base_url=base_url,
            user_id=self.internal_user_id or "mock-user",
        )


__all__ = ["MicrosoftFabricOperation"]
