"""Dynamics 365 Microsoft Bundle components."""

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
    "dynamics.get_account_summary",
    "dynamics.create_lead",
    "dynamics.update_opportunity",
    "dynamics.create_case",
    "dynamics.add_activity",
]


class Dynamics365Operation(Component):
    display_name = "Microsoft Dynamics 365"
    name = "MicrosoftDynamics365Operation"
    icon = "Microsoft"
    description = "Run business-semantic Dynamics 365 operations through Dataverse connector mappings."
    documentation = "docs/docs/Components/microsoft-connector-service.md"
    metadata = {"keywords": ["microsoft", "dynamics", "dataverse", "crm"]}

    inputs = [
        ConnectionInput(
            name="microsoft_connection_slot",
            display_name="Microsoft Connection",
            value="default",
            options=[{"name": "default", "icon": "Microsoft", "link": ""}],
            helper_text="Connection slot/alias only; tokens and environment routing stay in connector storage.",
        ),
        StrInput(name="connection_id", display_name="Connection ID", required=True, advanced=True),
        StrInput(name="internal_user_id", display_name="Internal User ID", value="mock-user", advanced=True),
        DropdownInput(
            name="operation", display_name="Operation", options=_OPERATION_OPTIONS, value="dynamics.get_account_summary"
        ),
        StrInput(name="account_id", display_name="Account ID", advanced=True, tool_mode=True),
        StrInput(name="subject", display_name="Subject", advanced=True, tool_mode=True),
        StrInput(name="first_name", display_name="First Name", advanced=True),
        StrInput(name="last_name", display_name="Last Name", advanced=True),
        StrInput(name="company", display_name="Company", advanced=True),
        StrInput(name="email", display_name="Email", advanced=True),
        StrInput(name="opportunity_id", display_name="Opportunity ID", advanced=True, tool_mode=True),
        DictInput(name="changes", display_name="Changes", advanced=True, tool_mode=True),
        StrInput(name="customer_id", display_name="Customer ID", advanced=True),
        StrInput(name="title", display_name="Case Title", advanced=True),
        StrInput(name="description_text", display_name="Description", advanced=True),
        StrInput(name="priority", display_name="Priority", advanced=True),
        StrInput(name="regarding_id", display_name="Regarding ID", advanced=True),
        DropdownInput(
            name="activity_type",
            display_name="Activity Type",
            options=["task", "phonecall", "appointment"],
            value="task",
            advanced=True,
        ),
        BoolInput(name="include_opportunities", display_name="Include Opportunities", value=True, advanced=True),
        BoolInput(name="include_cases", display_name="Include Cases", value=True, advanced=True),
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
            "account_id": self.account_id,
            "include_opportunities": self.include_opportunities,
            "include_cases": self.include_cases,
            "subject": self.subject,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "company": self.company,
            "email": self.email,
            "opportunity_id": self.opportunity_id,
            "changes": dict(self.changes or {}),
            "customer_id": self.customer_id,
            "title": self.title,
            "description": self.description_text,
            "priority": self.priority,
            "regarding_id": self.regarding_id,
            "activity_type": self.activity_type,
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


__all__ = ["Dynamics365Operation"]
