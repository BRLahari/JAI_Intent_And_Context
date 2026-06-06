from __future__ import annotations

from typing import Any

from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
from lfx.components.microsoft.connector_service.adapters.mock import MockMicrosoftAdapter, get_mock_operation_spec
from lfx.components.microsoft.connector_service.registry.operations import OPERATION_SPECS


async def _execute(operation: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    spec = get_mock_operation_spec(operation)
    return await MockMicrosoftAdapter().execute(
        operation_spec=spec,
        invoke_request=MicrosoftInvokeRequest(operation=operation, connection_id="conn-1", payload=payload or {}),
        access_token="must-be-ignored",  # noqa: S106
    )


async def test_mock_adapter_returns_only_registered_response_fields_for_every_operation() -> None:
    adapter = MockMicrosoftAdapter()

    for operation_spec in OPERATION_SPECS:
        result = await adapter.execute(
            operation_spec=operation_spec,
            invoke_request=MicrosoftInvokeRequest(
                operation=operation_spec.operation,
                connection_id="conn-1",
                payload={"id": "stable-id", "message_id": "message-1", "event_id": "event-1", "row_id": "row-1"},
            ),
            access_token="must-not-affect-result",  # noqa: S106
        )

        assert set(result) == set(operation_spec.response_fields)
        assert "must-not-affect-result" not in repr(result)


async def test_graph_me_get_returns_stable_profile_fields() -> None:
    first = await _execute("graph.me.get", {"user_id": "user-123", "ignored": "first"})
    second = await _execute("graph.me.get", {"user_id": "user-123", "ignored": "second"})

    assert first == second
    assert set(first) == {"id", "displayName", "mail", "userPrincipalName"}
    assert first["id"].startswith("mock-user-")
    assert first["displayName"] == "Mock Microsoft User"
    assert first["mail"] == f"{first['id']}@example.invalid"
    assert first["userPrincipalName"] == f"{first['id']}@example.invalid"


async def test_list_operations_return_corresponding_collection_fields() -> None:
    expectations = {
        "graph.users.list": "users",
        "graph.mail.messages.list": "messages",
        "graph.calendar.events.list": "events",
        "graph.drive.files.list": "files",
        "powerbi.workspaces.list": "workspaces",
        "powerbi.reports.list": "reports",
        "powerbi.datasets.list": "datasets",
        "fabric.items.list": "items",
        "dataverse.tables.list": "tables",
        "dataverse.rows.list": "rows",
    }

    for operation, collection_field in expectations.items():
        result = await _execute(operation, {"workspace_id": "workspace-1", "table": "accounts"})

        assert set(result) == {collection_field}
        assert isinstance(result[collection_field], list)
        assert result[collection_field][0]["id"].startswith(f"mock-{collection_field.removesuffix('s')}-")


async def test_get_create_update_operations_return_corresponding_object_fields() -> None:
    expectations = {
        "graph.mail.messages.get": "message",
        "graph.calendar.events.create": "event",
        "graph.calendar.events.update": "event",
        "graph.drive.files.upload": "file",
        "graph.teams.messages.send": "message",
        "fabric.items.create": "item",
        "dataverse.rows.get": "row",
        "dataverse.rows.create": "row",
        "dataverse.rows.update": "row",
    }

    for operation, object_field in expectations.items():
        result = await _execute(operation, {"message_id": "message-1", "event_id": "event-1", "row_id": "row-1"})

        assert set(result) == {object_field}
        assert result[object_field]["id"].startswith(f"mock-{object_field}-")


async def test_write_high_and_destructive_operations_return_mock_success_after_confirmation_layer() -> None:
    sent_message = await _execute("graph.mail.send", {"message_id": "existing-message"})
    deleted_event = await _execute("graph.calendar.events.delete", {"event_id": "event-1"})
    deleted_file = await _execute("graph.drive.files.delete", {"file_id": "file-1"})
    deleted_item = await _execute("fabric.items.delete", {"item_id": "item-1"})
    updated_row = await _execute("dataverse.rows.update", {"row_id": "row-1"})
    deleted_row = await _execute("dataverse.rows.delete", {"row_id": "row-1"})

    assert sent_message == {"message_id": sent_message["message_id"]}
    assert sent_message["message_id"].startswith("mock-message-")
    assert deleted_event == {"deleted": True}
    assert deleted_file == {"deleted": True}
    assert deleted_item == {"deleted": True}
    assert updated_row["row"]["id"].startswith("mock-row-")
    assert deleted_row == {"deleted": True}


async def test_mock_ids_are_deterministic_from_operation_and_payload_ids_only() -> None:
    first = await _execute("graph.mail.messages.get", {"message_id": "message-1", "subject": "first"})
    second = await _execute("graph.mail.messages.get", {"message_id": "message-1", "subject": "second"})
    different_id = await _execute("graph.mail.messages.get", {"message_id": "message-2", "subject": "first"})
    different_operation = await _execute("graph.teams.messages.send", {"message_id": "message-1", "subject": "first"})

    assert first == second
    assert first["message"]["id"] != different_id["message"]["id"]
    assert first["message"]["id"] != different_operation["message"]["id"]
