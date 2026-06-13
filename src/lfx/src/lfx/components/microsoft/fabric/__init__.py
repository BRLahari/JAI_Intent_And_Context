"""Microsoft Fabric Bundle components."""

from __future__ import annotations

import os
from typing import Any

from lfx.components.microsoft._shared.component_connection import require_resolved_connection_id
from lfx.components.microsoft.connector_client import MicrosoftConnectorClient, MockMicrosoftConnectorClient
from lfx.custom import Component
from lfx.inputs.inputs import ConnectionInput
from lfx.io import BoolInput, DictInput, DropdownInput, Output, StrInput
from lfx.schema import Data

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
    icon = "Microsoft"
    description = "Run Microsoft Fabric operations through the Microsoft Connector Service."
    documentation = "docs/docs/Components/microsoft-connector-service.md"
    metadata = {"keywords": ["microsoft", "fabric", "pipeline", "warehouse"]}

    inputs = [
        ConnectionInput(
            name="microsoft_connection_slot",
            display_name="Microsoft Connection",
            value="default",
            options=[{"name": "default", "icon": "Microsoft", "link": ""}],
            helper_text="Connection slot/alias only; tokens stay in connector storage.",
        ),
        StrInput(name="connection_id", display_name="Connection ID", required=True, advanced=True),
        StrInput(name="internal_user_id", display_name="Internal User ID", value="mock-user", advanced=True),
        DropdownInput(
            name="operation", display_name="Operation", options=_OPERATION_OPTIONS, value="fabric.list_workspaces"
        ),
        StrInput(name="workspace_id", display_name="Workspace ID", advanced=True, tool_mode=True),
        StrInput(name="item_id", display_name="Item ID", advanced=True, tool_mode=True),
        StrInput(name="pipeline_id", display_name="Pipeline ID", advanced=True, tool_mode=True),
        StrInput(name="operation_id", display_name="Operation ID", advanced=True, tool_mode=True),
        StrInput(name="warehouse_id", display_name="Warehouse ID", advanced=True, tool_mode=True),
        StrInput(name="query", display_name="SQL Query", advanced=True, tool_mode=True),
        StrInput(name="type", display_name="Item Type", advanced=True),
        DictInput(name="parameters", display_name="Pipeline Parameters", advanced=True, tool_mode=True),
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
    outputs = [Output(display_name="Response", name="data", method="run_operation")]

    async def run_operation(self) -> Data:
        response = await self._build_client().raw_invoke(
            operation=self.operation,
            connection_id=self._connection_id(),
            body=self._payload(),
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
        return {key: value for key, value in payload.items() if value not in (None, "", {})}

    def _connection_id(self) -> str:
        return require_resolved_connection_id(
            {"connection_id": self.connection_id},
            self.microsoft_connection_slot,
        )

    def _build_client(self) -> MicrosoftConnectorClient | MockMicrosoftConnectorClient:
        client_type = MockMicrosoftConnectorClient if self.use_mock_connector else MicrosoftConnectorClient
        return client_type(
            connector_base_url=self.connector_base_url,
            connector_api_key=os.environ.get("LANGFLOW_MICROSOFT_CONNECTOR_KEY", "mock-connector-key"),
            connection_id=self._connection_id(),
            user_id=self.internal_user_id or "mock-user",
        )


__all__ = ["MicrosoftFabricOperation"]
