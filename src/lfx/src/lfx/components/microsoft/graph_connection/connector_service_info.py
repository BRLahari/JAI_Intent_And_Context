"""Microsoft connector service bundle metadata component."""

from lfx.custom import Component
from lfx.io import Output
from lfx.schema import Data


class MicrosoftConnectorServiceInfo(Component):
    display_name = "Microsoft Connector Service"
    name = "MicrosoftConnectorServiceInfo"
    icon = "Microsoft"
    description = "Microsoft Bundle entry point for Microsoft Graph Connector Service and future Microsoft application components."  # noqa: E501
    documentation = "docs/docs/Components/microsoft-connector-service.md"

    inputs = []
    outputs = [Output(display_name="Bundle Info", name="data", method="build_info")]

    def build_info(self) -> Data:
        """Return static Microsoft bundle information without touching connector runtime state."""
        bundle_info = {
            "bundle": "Microsoft",
            "category": "microsoft",
            "connector_service": "Microsoft Graph Connector Service",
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
                "powerbi",
                "fabric",
                "dataverse",
                "dynamics",
            ],
            "rules": [
                "Application components must not call Microsoft APIs directly.",
                (
                    "Application components must not process OAuth codes, access tokens, refresh "
                    "tokens, token refresh, token storage, or token encryption."
                ),
                "All tools call MicrosoftConnectorClient; tests may use MockMicrosoftConnectorClient.",
            ],
        }
        data = Data(data=bundle_info)
        self.status = data
        return data
