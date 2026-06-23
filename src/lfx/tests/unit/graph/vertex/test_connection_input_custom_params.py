from __future__ import annotations

from unittest.mock import MagicMock

from lfx.components.microsoft.graph_connection.connector_service_info import MicrosoftGraphConnection
from lfx.graph.vertex.param_handler import ParameterHandler
from lfx.interface.initialize.loading import get_params


def _browser_params() -> dict:
    return {
        "connection_slot": {
            "tool_mode": False,
            "trace_as_metadata": True,
            "load_from_db": False,
            "name": "connection_slot",
            "show": True,
            "value": "default",
            "display_name": "Microsoft Connection",
            "type": "connect",
            "_input_type": "ConnectionInput",
            "connection": {
                "connection_slot": "default",
                "connection_id": "mconn_browser_123",
                "tenant_id": "tenant-browser-1",
                "status": "active",
                "email": "tester@example.com",
                "granted_scopes": ["offline_access", "User.Read", "Files.Read.All"],
                "authorized_applications": ["excel"],
                "expires_at": "2026-01-01T00:00:00Z",
            },
        }
    }


def test_vertex_build_param_extraction_preserves_connection_input_connection_object() -> None:
    custom_params = get_params(_browser_params())

    assert isinstance(custom_params["connection_slot"], dict)
    assert custom_params["connection_slot"]["value"] == "default"
    assert custom_params["connection_slot"]["connection"]["connection_id"] == "mconn_browser_123"


def test_graph_build_receives_composite_connection_input_value() -> None:
    custom_params = get_params(_browser_params())
    component = MicrosoftGraphConnection()
    component.connection_slot = custom_params["connection_slot"]

    result = component.build_connection()

    assert result.data["connection_id"] == "mconn_browser_123"
    assert result.data["connection_slot"] == "default"


def test_parameter_handler_preserves_connection_input_before_value_flattening() -> None:
    vertex = MagicMock()
    vertex.display_name = "Microsoft Graph Connection"
    vertex.data = {"node": {"template": _browser_params()}}
    vertex.get_incoming_edge_by_target_param.return_value = None
    handler = ParameterHandler(vertex, storage_service=None)

    custom_params, load_from_db_fields = handler.process_field_parameters()

    assert load_from_db_fields == []
    assert custom_params["connection_slot"]["value"] == "default"
    assert custom_params["connection_slot"]["connection"]["connection_id"] == "mconn_browser_123"


def test_parameter_handler_sanitizes_composite_connection_input_value() -> None:
    vertex = MagicMock()
    vertex.display_name = "Microsoft Graph Connection"
    vertex.data = {
        "node": {
            "template": {
                "connection_slot": {
                    "name": "connection_slot",
                    "show": True,
                    "value": {
                        "value": "default",
                        "connection": {
                            "connection_slot": "default",
                            "connection_id": "mconn_composite_browser_123",
                            "status": "active",
                            "access_token": "secret-access",
                            "headers": {"Authorization": "Bearer super-secret"},
                        },
                    },
                    "type": "connect",
                    "_input_type": "ConnectionInput",
                }
            }
        }
    }
    vertex.get_incoming_edge_by_target_param.return_value = None
    handler = ParameterHandler(vertex, storage_service=None)

    custom_params, _ = handler.process_field_parameters()

    assert custom_params["connection_slot"] == {
        "value": "default",
        "connection": {
            "connection_slot": "default",
            "connection_id": "mconn_composite_browser_123",
            "status": "active",
        },
    }
    assert "secret-access" not in repr(custom_params)
    assert "Bearer super-secret" not in repr(custom_params)
