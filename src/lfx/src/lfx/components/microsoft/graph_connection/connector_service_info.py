"""Microsoft Graph connection component and bundle metadata."""

from __future__ import annotations

from typing import Any

from lfx.custom import Component
from lfx.inputs.inputs import ConnectionInput
from lfx.io import Output
from lfx.schema import Data

_DEFAULT_SLOT = "default"
_ALLOWED_CONNECTION_FIELDS = {
    "connection_slot",
    "connection_id",
    "tenant_id",
    "status",
    "email",
    "granted_scopes",
    "authorized_applications",
    "expires_at",
}


class MicrosoftGraphConnection(Component):
    display_name = "Microsoft Graph Connection"
    name = "MicrosoftGraphConnection"
    icon = "Microsoft"
    description = "Connect Microsoft Graph for this flow without storing tokens in flow JSON."
    documentation = "docs/docs/Components/microsoft-connector-service.md"
    metadata = {
        "keywords": ["microsoft", "graph", "connection", "oauth"],
        "frontend_renderer": "microsoft_graph_connection",
        "connection_kind": "microsoft_graph",
    }

    inputs = [
        ConnectionInput(
            name="connection_slot",
            display_name="Microsoft Connection",
            value=_DEFAULT_SLOT,
            options=[{"name": _DEFAULT_SLOT, "icon": "Microsoft", "link": ""}],
            helper_text="Connection slot/alias only; tokens stay in connector storage.",
            button_metadata={"variant": "primary", "icon": "Microsoft"},
        )
    ]
    outputs = [Output(display_name="JSON", name="data", method="build_connection")]

    def build_connection(self) -> Data:
        """Return the safe connection contract stored with the flow."""
        connection_data = {"connection_slot": self.connection_slot or _DEFAULT_SLOT}
        connection_id = str(getattr(self, "connection_id", "") or "").strip()
        if connection_id and connection_id != _DEFAULT_SLOT:
            connection_data["connection_id"] = connection_id
        data = Data(data=connection_data)
        self.status = data
        return data

    @staticmethod
    def sanitize_connection_payload(payload: dict[str, Any]) -> dict[str, Any]:
        """Keep only frontend-safe Microsoft connection response fields."""
        return {key: value for key, value in payload.items() if key in _ALLOWED_CONNECTION_FIELDS}


class MicrosoftConnectorServiceInfo(Component):
    display_name = "Microsoft Connector Service"
    name = "MicrosoftConnectorServiceInfo"
    icon = "Microsoft"
    description = "Static Microsoft Bundle metadata. Use Microsoft Graph Connection for flow connections."
    documentation = "docs/docs/Components/microsoft-connector-service.md"
    hidden = True
    internal = True
    legacy = True
    replacement = ["MicrosoftGraphConnection"]

    inputs = []
    outputs = [Output(display_name="Bundle Info", name="data", method="build_info")]

    def build_info(self) -> Data:
        """Return static Microsoft bundle information without connector runtime state."""
        bundle_info = {
            "bundle": "Microsoft",
            "category": "microsoft",
            "connector_service": "Microsoft Graph Connector Service",
            "route_base": "/api/v1/microsoft",
            "status": "metadata",
            "connection_component": "MicrosoftGraphConnection",
            "applications": [
                "outlook_mail",
                "calendar",
                "sharepoint",
                "teams",
                "excel",
                "todo",
                "onedrive",
                "planner",
                "onenote",
                "bookings",
                "powerpoint",
                "powerbi",
                "fabric",
                "dataverse",
                "dynamics",
            ],
            "rules": [
                "Application components must live under src/lfx/src/lfx/components/microsoft/<application>/",
                "Application components must use MicrosoftConnectorClient",
                "Application components must not handle OAuth, tokens, or direct Microsoft API calls",
            ],
        }
        data = Data(data=bundle_info)
        self.status = data
        return data
