"""Dataverse Microsoft Bundle components."""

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
    "dataverse.query_table",
    "dataverse.get_record",
    "dataverse.create_record",
    "dataverse.update_record",
    "dataverse.remove_record",
    "dataverse.execute_action",
]


class DataverseOperation(Component):
    display_name = "Microsoft Dataverse"
    name = "MicrosoftDataverseOperation"
    icon = "Microsoft"
    description = "Run policy-routed Dataverse operations through the Microsoft Connector Service."
    documentation = "docs/docs/Components/microsoft-connector-service.md"
    metadata = {"keywords": ["microsoft", "dataverse", "dynamics", "crm"]}

    inputs = [
        ConnectionInput(
            name="microsoft_connection_slot",
            display_name="Microsoft Connection",
            value="default",
            options=[{"name": "default", "icon": "Microsoft", "link": ""}],
            helper_text="Connection slot/alias only; tokens and Dataverse environment URL stay in connector storage.",
        ),
        StrInput(name="connection_id", display_name="Connection ID", required=True, advanced=True),
        StrInput(name="internal_user_id", display_name="Internal User ID", value="mock-user", advanced=True),
        DropdownInput(
            name="operation", display_name="Operation", options=_OPERATION_OPTIONS, value="dataverse.query_table"
        ),
        StrInput(name="table", display_name="Table", required=True, tool_mode=True),
        StrInput(name="record_id", display_name="Record ID", advanced=True, tool_mode=True),
        DictInput(name="values", display_name="Values", advanced=True, tool_mode=True),
        StrInput(name="select", display_name="Select", advanced=True),
        StrInput(name="filter", display_name="Filter", advanced=True),
        StrInput(name="top", display_name="Top", advanced=True),
        StrInput(name="action_name", display_name="Action Name", advanced=True),
        DictInput(name="parameters", display_name="Action Parameters", advanced=True),
        StrInput(name="bound_table", display_name="Bound Table", advanced=True),
        StrInput(name="bound_record_id", display_name="Bound Record ID", advanced=True),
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
        client = self._build_client()
        response = await client.raw_invoke(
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
        payload: dict[str, Any] = {
            "table": self.table,
            "record_id": self.record_id,
            "values": dict(self.values or {}),
            "select": self.select,
            "filter": self.filter,
            "top": self.top,
            "action_name": self.action_name,
            "parameters": dict(self.parameters or {}),
            "bound_table": self.bound_table,
            "bound_record_id": self.bound_record_id,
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


__all__ = ["DataverseOperation"]
