"""Microsoft Bookings Bundle components."""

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
    "bookings.list_businesses",
    "bookings.list_services",
    "bookings.list_staff",
    "bookings.create_appointment",
    "bookings.cancel_appointment",
]


class MicrosoftBookingsOperation(Component):
    display_name = "Microsoft Bookings"
    name = "MicrosoftBookingsOperation"
    icon = "MicrosoftBookings"
    description = "Run Microsoft Bookings operations through the Microsoft Connector Service."
    documentation = "docs/docs/Components/microsoft-connector-service.md"
    metadata = {"keywords": ["microsoft", "bookings", "appointments", "calendar"]}

    inputs = [
        DataInput(name="microsoft_connection", display_name="Microsoft Connection", advanced=False),
        StrInput(name="connection_slot", display_name="Connection Slot", value=_DEFAULT_SLOT, advanced=True),
        StrInput(name="connection_id", display_name="Connection ID", advanced=True),
        StrInput(name="internal_user_id", display_name="Internal User ID", value="mock-user", advanced=True),
        DropdownInput(
            name="operation", display_name="Operation", options=_OPERATION_OPTIONS, value="bookings.list_businesses"
        ),
        DictInput(name="params", display_name="Query Parameters", value={}, advanced=True),
        DictInput(name="body", display_name="Body", value={}),
        DictInput(name="confirmation", display_name="Confirmation", value={}, advanced=True),
        StrInput(name="business_id", display_name="Business ID", advanced=True, tool_mode=True),
        StrInput(name="service_id", display_name="Service ID", advanced=True, tool_mode=True),
        StrInput(name="appointment_id", display_name="Appointment ID", advanced=True, tool_mode=True),
        DictInput(name="customer", display_name="Customer", value={}, advanced=True, tool_mode=True),
        DictInput(name="staff_member_ids", display_name="Staff Member IDs", value={}, advanced=True, tool_mode=True),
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
        payload.update(_as_dict(self.body))
        return {key: value for key, value in payload.items() if value not in (None, "", {}, [])}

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


__all__ = ["MicrosoftBookingsOperation"]
