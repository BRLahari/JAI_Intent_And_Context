from __future__ import annotations

import json

import pytest
from lfx.components.microsoft._shared.component_connection import require_resolved_connection_id
from lfx.components.microsoft._shared.errors import CONNECTION_NOT_FOUND, MicrosoftConnectorError
from lfx.components.microsoft.excel.excel import ExcelComponent
from lfx.components.microsoft.graph_connection.connector_service_info import MicrosoftGraphConnection
from lfx.components.microsoft.powerbi import MicrosoftPowerBIOperation
from lfx.schema import Data

FORBIDDEN_SERIALIZED_VALUES = (
    "access_token",
    "refresh_token",
    "encrypted_refresh_token",
    "client_secret",
    "connector_api_key",
    "Authorization",
    "Bearer",
)

ALLOWED_RUNTIME_FIELDS = {
    "connection_slot",
    "connection_id",
    "status",
    "email",
    "granted_scopes",
    "authorized_applications",
    "tenant_id",
    "expires_at",
}


def _safe_connection_payload(connection_id: str = "conn-runtime-1") -> dict[str, object]:
    return {
        "connection_slot": "default",
        "connection_id": connection_id,
        "status": "connected",
        "email": "user@example.com",
        "granted_scopes": ["Files.Read.All"],
        "authorized_applications": ["Excel", "Power BI"],
        "tenant_id": "tenant-1",
        "expires_at": "2026-01-01T00:00:00Z",
    }


def _assert_forbidden_values_absent(value: object) -> None:
    serialized = json.dumps(value, default=str)
    assert not [forbidden for forbidden in FORBIDDEN_SERIALIZED_VALUES if forbidden in serialized]


def test_graph_connection_safe_runtime_object_feeds_microsoft_excel() -> None:
    graph_connection = MicrosoftGraphConnection()
    graph_connection.connection_slot = "default"
    graph_connection.connection_id = "conn-runtime-1"

    runtime_connection = graph_connection.build_connection()

    component = ExcelComponent()
    component.microsoft_connection = runtime_connection
    component.connection_slot = "default"

    client = component._client()

    assert runtime_connection.data == {"connection_slot": "default", "connection_id": "conn-runtime-1"}
    assert client.connection_id == "conn-runtime-1"


@pytest.mark.parametrize(
    ("component_class", "connection_id"),
    [(ExcelComponent, "conn-excel-1"), (MicrosoftPowerBIOperation, "conn-powerbi-1")],
)
def test_excel_and_powerbi_use_runtime_connection_id_when_present(component_class, connection_id: str) -> None:
    component = component_class()
    component.microsoft_connection = Data(data=_safe_connection_payload(connection_id))
    component.connection_slot = "default"

    client = component._client()

    assert client.connection_id == connection_id


@pytest.mark.parametrize("connection", [{"connection_id": "default"}, Data(data={"connection_id": "default"})])
def test_app_components_never_treat_default_as_valid_connection_id(connection: object) -> None:
    for component_class in (ExcelComponent, MicrosoftPowerBIOperation):
        component = component_class()
        component.microsoft_connection = connection
        component.connection_slot = "default"

        with pytest.raises(MicrosoftConnectorError) as exc_info:
            component._client()

        assert exc_info.value.code == CONNECTION_NOT_FOUND
        assert exc_info.value.message == "Microsoft connection required"
        assert exc_info.value.details == {"connection_slot": "default"}


def test_slot_only_execution_returns_controlled_connection_required_error() -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        require_resolved_connection_id({"connection_slot": "default"}, "default")

    assert exc_info.value.code == CONNECTION_NOT_FOUND
    assert exc_info.value.message == "Microsoft connection required"
    assert exc_info.value.details == {"connection_slot": "default"}


def test_serialized_flow_and_component_data_do_not_contain_connector_secrets() -> None:
    graph_connection = MicrosoftGraphConnection()
    graph_connection.connection_slot = "default"
    component_payloads = [
        graph_connection.to_frontend_node(),
        ExcelComponent().to_frontend_node(),
        MicrosoftPowerBIOperation().to_frontend_node(),
        graph_connection.build_connection().data,
        MicrosoftGraphConnection.sanitize_connection_payload(
            {
                **_safe_connection_payload(),
                "access_token": "Bearer token-value",
                "refresh_token": "refresh-value",
                "encrypted_refresh_token": "encrypted-value",
                "client_secret": "secret-value",
                "connector_api_key": "key-value",
                "Authorization": "Bearer token-value",
            }
        ),
    ]

    for payload in component_payloads:
        _assert_forbidden_values_absent(payload)


def test_safe_runtime_object_contains_only_allowlisted_operational_fields() -> None:
    sanitized = MicrosoftGraphConnection.sanitize_connection_payload(
        {
            **_safe_connection_payload(),
            "authorization_url": "https://login.example.test",
            "error": {"message": "not runtime connection state"},
            "connector_base_url": "mock://connector",
            "access_token": "token-value",
            "Authorization": "Bearer token-value",
        }
    )

    assert sanitized == _safe_connection_payload()
    assert set(sanitized) <= ALLOWED_RUNTIME_FIELDS
