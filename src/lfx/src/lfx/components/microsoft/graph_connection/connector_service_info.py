"""Microsoft connector service bundle metadata component."""

from lfx.custom import Component
from lfx.inputs.inputs import ConnectionInput
from lfx.io import Output
from lfx.schema import Data


class MicrosoftConnectorServiceInfo(Component):
    display_name = "Microsoft Connector Service"
    name = "MicrosoftConnectorServiceInfo"
    icon = "Microsoft"
    description = "Microsoft Bundle entry point for Microsoft Graph Connector Service and future Microsoft application components."  # noqa: E501
    documentation = "docs/docs/Components/microsoft-connector-service.md"

    inputs = [
        ConnectionInput(
            name="microsoft_connection_slot",
            display_name="Microsoft Connection",
            value="default",
            options=[{"name": "default", "icon": "Microsoft", "link": ""}],
            helper_text="Connect Microsoft Graph for this flow without storing tokens in flow JSON.",
            button_metadata={"variant": "primary", "icon": "Microsoft"},
        )
    ]
    outputs = [Output(display_name="Bundle Info", name="data", method="build_info")]

    def build_info(self) -> Data:
        """Return static Microsoft bundle information without touching connector runtime state."""
        bundle_info = {
            "bundle": "Microsoft",
            "category": "microsoft",
            "connector_service": "Microsoft Graph Connector Service",
            "microsoft_connection_slot": self.microsoft_connection_slot or "default",
            "route_base": "/api/v1/microsoft",
            "status": "placeholder",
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
