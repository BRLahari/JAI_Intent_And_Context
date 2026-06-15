"""Dataverse Microsoft Bundle components."""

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
    icon = "MicrosoftDataverse"
    description = "Run policy-routed Dataverse operations through the Microsoft Connector Service."
    documentation = "docs/docs/Components/microsoft-connector-service.md"
    metadata = {"keywords": ["microsoft", "dataverse", "dynamics", "crm"]}

    inputs = [
        DataInput(name="microsoft_connection", display_name="Microsoft Connection", advanced=False),
        StrInput(name="connection_slot", display_name="Connection Slot", value=_DEFAULT_SLOT, advanced=True),
        StrInput(name="connection_id", display_name="Connection ID", advanced=True),
        StrInput(name="internal_user_id", display_name="Internal User ID", value="mock-user", advanced=True),
        DropdownInput(
            name="operation", display_name="Operation", options=_OPERATION_OPTIONS, value="dataverse.query_table"
        ),
        DictInput(name="params", display_name="Query Parameters", value={}, advanced=True),
        DictInput(name="body", display_name="Body", value={}),
        DictInput(name="confirmation", display_name="Confirmation", value={}, advanced=True),
        StrInput(name="table", display_name="Table", required=True, tool_mode=True),
        StrInput(name="record_id", display_name="Record ID", advanced=True, tool_mode=True),
        DictInput(name="values", display_name="Values", value={}, advanced=True, tool_mode=True),
        StrInput(name="select", display_name="Select", advanced=True),
        StrInput(name="filter", display_name="Filter", advanced=True),
        StrInput(name="top", display_name="Top", advanced=True),
        StrInput(name="action_name", display_name="Action Name", advanced=True),
        DictInput(name="parameters", display_name="Action Parameters", value={}, advanced=True),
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
    outputs = [Output(display_name="JSON", name="data", method="run_operation")]

    async def run_operation(self) -> Data:
        client = self._build_client()
        response = await client.raw_invoke(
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


__all__ = ["DataverseOperation"]
