from __future__ import annotations

import json

from lfx.components.microsoft.excel import ExcelComponent
from lfx.components.microsoft.graph_connection.connector_service_info import MicrosoftGraphConnection
from lfx.schema import Data


def test_graph_connection_emits_safe_runtime_connection_from_nested_frontend_payload() -> None:
    component = MicrosoftGraphConnection()
    component.connection_slot = {
        "value": "default",
        "connection": {
            "connection_slot": "default",
            "connection_id": "mconn_123",
            "tenant_id": "tenant-1",
            "status": "active",
            "email": "tester@example.com",
            "granted_scopes": ["Files.Read.All"],
            "authorized_applications": ["Excel"],
            "expires_at": "2026-01-01T00:00:00Z",
        },
    }

    result = component.build_connection()

    assert result.data["connection_slot"] == "default"
    assert result.data["connection_id"] == "mconn_123"
    assert result.data["tenant_id"] == "tenant-1"
    assert result.data["status"] == "active"
    assert result.data["email"] == "tester@example.com"
    assert result.data["granted_scopes"] == ["Files.Read.All"]
    assert result.data["authorized_applications"] == ["Excel"]
    assert result.data["expires_at"] == "2026-01-01T00:00:00Z"
    assert "value" not in result.data
    assert "connection" not in result.data


def test_graph_connection_strips_secrets_from_nested_connection() -> None:
    component = MicrosoftGraphConnection()
    component.connection_slot = {
        "value": "default",
        "connection": {
            "connection_slot": "default",
            "connection_id": "mconn_123",
            "status": "active",
            "authorized_applications": ["Excel"],
            "access_token": "secret-access-token",
            "refresh_token": "secret-refresh-token",
            "encrypted_refresh_token": "secret-encrypted-refresh-token",
            "client_secret": "secret-client-secret",
            "authorization_code": "secret-oauth-code",
            "connector_api_key": "secret-connector-key",
            "Authorization": "Bearer secret-authorization",
            "headers": {"Authorization": "Bearer secret-header"},
            "bearer": "Bearer secret-bearer",
        },
    }

    result = component.build_connection()
    serialized = json.dumps(result.data)

    for forbidden in [
        "access_token",
        "refresh_token",
        "encrypted_refresh_token",
        "client_secret",
        "authorization_code",
        "connector_api_key",
        "Authorization",
        "headers",
        "bearer",
        "secret-access-token",
        "secret-refresh-token",
        "secret-encrypted-refresh-token",
        "secret-client-secret",
        "secret-oauth-code",
        "secret-connector-key",
        "secret-authorization",
        "secret-header",
        "secret-bearer",
    ]:
        assert forbidden not in result.data
        assert forbidden not in serialized
        assert forbidden not in repr(result.data)


def test_graph_connection_preserves_slot_only_legacy_output() -> None:
    component = MicrosoftGraphConnection()
    component.connection_slot = "default"

    result = component.build_connection()

    assert result.data == {"connection_slot": "default"}


def test_graph_connection_handles_direct_safe_connection_object() -> None:
    component = MicrosoftGraphConnection()
    component.connection_slot = {
        "connection_slot": "default",
        "connection_id": "mconn_direct",
        "status": "active",
        "authorized_applications": ["Excel"],
    }

    result = component.build_connection()

    assert result.data == {
        "connection_slot": "default",
        "connection_id": "mconn_direct",
        "status": "active",
        "authorized_applications": ["Excel"],
    }


def test_graph_connection_handles_data_wrapped_and_serialized_frontend_payloads() -> None:
    component = MicrosoftGraphConnection()
    component.connection_slot = Data(
        data={
            "value": "default",
            "connection": {
                "connection_slot": "default",
                "connection_id": "mconn_wrapped",
                "status": "active",
                "authorized_applications": ["Excel"],
            },
        }
    )

    wrapped_result = component.build_connection()
    assert wrapped_result.data["connection_id"] == "mconn_wrapped"

    component.connection_slot = json.dumps(
        {
            "value": "default",
            "connection": {
                "connection_slot": "default",
                "connection_id": "mconn_serialized",
                "status": "active",
                "authorized_applications": ["Excel"],
            },
        }
    )

    serialized_result = component.build_connection()
    assert serialized_result.data["connection_id"] == "mconn_serialized"


def test_graph_connection_emits_missing_safe_connection_object() -> None:
    component = MicrosoftGraphConnection()
    component.connection_slot = {
        "value": "default",
        "connection": {
            "connection_slot": "default",
            "connection_id": None,
            "status": "missing",
            "authorized_applications": [],
        },
    }

    result = component.build_connection()

    assert result.data == {
        "connection_slot": "default",
        "connection_id": None,
        "status": "missing",
        "authorized_applications": [],
    }


def test_graph_connection_to_excel_wiring_uses_safe_runtime_connection_id() -> None:
    graph = MicrosoftGraphConnection()
    graph.connection_slot = {
        "value": "default",
        "connection": {
            "connection_slot": "default",
            "connection_id": "mconn_wired_1",
            "status": "active",
            "authorized_applications": ["Excel"],
        },
    }
    graph_output = graph.build_connection()

    excel = ExcelComponent()
    excel.connection_slot = "default"
    excel.microsoft_connection = graph_output

    client = excel._client()

    assert client.connection_id == "mconn_wired_1"
