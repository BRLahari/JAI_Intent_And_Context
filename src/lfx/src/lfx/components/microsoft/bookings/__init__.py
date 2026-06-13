"""Microsoft Bookings Bundle components."""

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
    "bookings.list_businesses",
    "bookings.list_services",
    "bookings.list_staff",
    "bookings.create_appointment",
    "bookings.cancel_appointment",
]


class MicrosoftBookingsOperation(Component):
    display_name = "Microsoft Bookings"
    name = "MicrosoftBookingsOperation"
    icon = "Microsoft"
    description = "Run Microsoft Bookings operations through the Microsoft Connector Service."
    documentation = "docs/docs/Components/microsoft-connector-service.md"
    metadata = {"keywords": ["microsoft", "bookings", "appointments", "calendar"]}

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
            name="operation", display_name="Operation", options=_OPERATION_OPTIONS, value="bookings.list_businesses"
        ),
        StrInput(name="business_id", display_name="Business ID", advanced=True, tool_mode=True),
        StrInput(name="service_id", display_name="Service ID", advanced=True, tool_mode=True),
        StrInput(name="appointment_id", display_name="Appointment ID", advanced=True, tool_mode=True),
        DictInput(name="customer", display_name="Customer", advanced=True, tool_mode=True),
        DictInput(name="staff_member_ids", display_name="Staff Member IDs", advanced=True, tool_mode=True),
        StrInput(name="start", display_name="Start", advanced=True),
        StrInput(name="end", display_name="End", advanced=True),
        StrInput(name="reason", display_name="Cancel Reason", advanced=True),
        StrInput(name="top", display_name="Top", advanced=True),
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
        payload: dict[str, Any] = {
            "business_id": self.business_id,
            "service_id": self.service_id,
            "appointment_id": self.appointment_id,
            "customer": dict(self.customer or {}),
            "staff_member_ids": list((self.staff_member_ids or {}).values()),
            "start": self.start,
            "end": self.end,
            "reason": self.reason,
            "top": self.top,
        }
        return {key: value for key, value in payload.items() if value not in (None, "", {}, [])}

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


__all__ = ["MicrosoftBookingsOperation"]
