from lfx.components.microsoft.graph_connection.connector_service_info import MicrosoftConnectorServiceInfo


def test_graph_connection_defaults_to_safe_slot_only() -> None:
    component = MicrosoftConnectorServiceInfo()

    assert component.inputs[0].name == "microsoft_connection_slot"
    assert component.inputs[0].value == "default"

    data = component.build_info().data

    assert data["microsoft_connection_slot"] == "default"
    forbidden = {
        "access_token",
        "refresh_token",
        "encrypted_refresh_token",
        "client_secret",
        "connector_api_key",
        "code",
    }
    assert forbidden.isdisjoint(data)
