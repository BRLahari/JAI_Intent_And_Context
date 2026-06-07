from __future__ import annotations

from collections.abc import Mapping

from lfx.components.microsoft.graph_connection.connector_service_info import MicrosoftConnectorServiceInfo
from lfx.io import SecretStrInput
from lfx.schema import Data

REQUIRED_APPLICATION_FOLDERS = {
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
}

SENSITIVE_KEYS = {"token", "refresh_token", "client_secret", "connector_api_key"}

REQUIRED_RULES = {
    "Application components must live under src/lfx/src/lfx/components/microsoft/<application>/",
    "Application components must use MicrosoftConnectorClient",
    "Application components must not handle OAuth, tokens, or direct Microsoft API calls",
}


def _flatten_mapping_keys(value: object) -> set[str]:
    if isinstance(value, Mapping):
        keys = set(value)
        for nested_value in value.values():
            keys.update(_flatten_mapping_keys(nested_value))
        return keys
    if isinstance(value, list | tuple | set):
        keys: set[str] = set()
        for nested_value in value:
            keys.update(_flatten_mapping_keys(nested_value))
        return keys
    return set()


def test_microsoft_connector_service_info_instantiates_with_expected_metadata() -> None:
    component = MicrosoftConnectorServiceInfo()

    assert component.display_name == "Microsoft Connector Service"
    assert component.name == "MicrosoftConnectorServiceInfo"
    assert component.icon == "Microsoft"
    assert component.description == (
        "Microsoft Bundle entry point for Microsoft Graph Connector Service "
        "and future Microsoft application components."
    )


def test_microsoft_connector_service_info_returns_placeholder_bundle_contract() -> None:
    component = MicrosoftConnectorServiceInfo()

    data = component.build_info()

    assert isinstance(data, Data)
    assert data.data["bundle"] == "Microsoft"
    assert data.data["route_base"] == "/api/v1/microsoft"
    assert REQUIRED_APPLICATION_FOLDERS.issubset(data.data["applications"])
    assert REQUIRED_RULES.issubset(data.data["rules"])
    assert component.status == data


def test_microsoft_connector_service_info_does_not_return_sensitive_values() -> None:
    data = MicrosoftConnectorServiceInfo().build_info()

    assert SENSITIVE_KEYS.isdisjoint(_flatten_mapping_keys(data.data))


def test_microsoft_connector_service_info_inputs_do_not_include_secret_inputs() -> None:
    component = MicrosoftConnectorServiceInfo()

    assert all(not isinstance(component_input, SecretStrInput) for component_input in component.inputs)
