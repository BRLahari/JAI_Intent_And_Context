import json

from lfx.components.microsoft.graph_connection.connector_service_info import (
    MicrosoftConnectorServiceInfo,
    MicrosoftGraphConnection,
)
from lfx.schema import Data


def test_graph_connection_defaults_to_safe_slot_only() -> None:
    component = MicrosoftGraphConnection()

    assert component.inputs[0].name == "connection_slot"
    assert component.inputs[0].value == "default"

    data = component.build_connection().data

    assert data == {"connection_slot": "default"}


def test_graph_connection_sanitizes_api_payload_to_allowed_fields_only() -> None:
    payload = {
        "connection_slot": "default",
        "connection_id": "conn-1",
        "tenant_id": "tenant-1",
        "status": "connected",
        "email": "user@example.com",
        "granted_scopes": ["User.Read"],
        "authorized_applications": ["Outlook"],
        "expires_at": "2026-01-01T00:00:00Z",
        "access_token": "secret-token",
        "refresh_token": "secret-refresh",
        "connector_api_key": "secret-key",
    }

    assert MicrosoftGraphConnection.sanitize_connection_payload(payload) == {
        "connection_slot": "default",
        "connection_id": "conn-1",
        "tenant_id": "tenant-1",
        "status": "connected",
        "email": "user@example.com",
        "granted_scopes": ["User.Read"],
        "authorized_applications": ["Outlook"],
        "expires_at": "2026-01-01T00:00:00Z",
    }


def test_connector_service_info_is_static_bundle_metadata_only() -> None:
    component = MicrosoftConnectorServiceInfo()

    assert component.inputs == []
    assert component.legacy is True
    assert component.replacement == ["MicrosoftGraphConnection"]

    data = component.build_info().data

    assert data["connection_component"] == "MicrosoftGraphConnection"
    forbidden = {
        "connection_slot",
        "microsoft_connection_slot",
        "access_token",
        "refresh_token",
        "encrypted_refresh_token",
        "client_secret",
        "connector_api_key",
        "code",
    }
    assert forbidden.isdisjoint(data)


def test_graph_connection_handles_direct_resolved_connection_id_alias() -> None:
    component = MicrosoftGraphConnection()
    component.connection_slot = {
        "connection_slot": "default",
        "resolved_connection_id": "mconn_resolved_1",
        "status": "active",
    }

    result = component.build_connection()

    assert result.data == {
        "connection_slot": "default",
        "resolved_connection_id": "mconn_resolved_1",
        "status": "active",
    }


def test_graph_connection_handles_direct_id_alias_data_wrapped_and_serialized() -> None:
    component = MicrosoftGraphConnection()
    component.connection_slot = Data(data={"connection_slot": "default", "id": "mconn_id_1", "status": "active"})

    wrapped_result = component.build_connection()

    assert wrapped_result.data == {"connection_slot": "default", "id": "mconn_id_1", "status": "active"}

    component.connection_slot = json.dumps(
        {"connection_slot": "default", "resolved_connection_id": "mconn_serialized_resolved", "status": "active"}
    )

    serialized_result = component.build_connection()

    assert serialized_result.data == {
        "connection_slot": "default",
        "resolved_connection_id": "mconn_serialized_resolved",
        "status": "active",
    }


def test_graph_connection_strips_bearer_values_from_direct_alias_payload() -> None:
    component = MicrosoftGraphConnection()
    component.connection_slot = {
        "connection_slot": "default",
        "resolved_connection_id": "Bearer super-secret",
        "id": "mconn_safe_alias",
        "status": "active",
    }

    result = component.build_connection()

    assert result.data == {"connection_slot": "default", "id": "mconn_safe_alias", "status": "active"}
    assert "Bearer super-secret" not in repr(result.data)
