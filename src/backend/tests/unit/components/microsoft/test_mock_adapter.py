from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from lfx.components.microsoft._shared.risk import RiskLevel
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
from lfx.components.microsoft.connector_service.adapters.mock import MockMicrosoftAdapter, build_mock_adapter_registry
from lfx.components.microsoft.connector_service.registry.operations import OPERATION_SPECS

_ACCESS_TOKEN = "must-not-affect-mock-results"  # noqa: S105
_STABLE_PAYLOAD: dict[str, Any] = {
    "query": "mock query",
    "message_id": "message-1",
    "draft_id": "draft-1",
    "event_id": "event-1",
    "calendar_id": "calendar-1",
    "drive_id": "drive-1",
    "item_id": "item-1",
    "folder_id": "folder-1",
    "workspace_id": "workspace-1",
    "dataset_id": "dataset-1",
    "pipeline_id": "pipeline-1",
    "task_list_id": "list-1",
    "task_id": "task-1",
    "record_id": "record-1",
    "table": "accounts",
    "title": "Mock task title",
    "subject": "Mock subject",
    "values": {"name": "Mock account"},
    "client_secret": "must-not-leak",
    "access_token": "must-not-leak",
}
_SECRET_FRAGMENTS = ("token", "secret", "password", "authorization", "api_key", "client_secret")


def _request(operation: str, payload: dict[str, Any] | None = None) -> MicrosoftInvokeRequest:
    spec = next(spec for spec in OPERATION_SPECS if spec.operation == operation)
    return MicrosoftInvokeRequest(
        operation=operation,
        connection_id="conn-1",
        service=spec.service,
        application=spec.application,
        api_family=spec.api_family,
        risk_level=spec.risk_level,
        required_scopes=list(spec.required_scopes),
        payload=payload or _STABLE_PAYLOAD,
    )


async def _execute(operation: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    spec = next(spec for spec in OPERATION_SPECS if spec.operation == operation)
    return await MockMicrosoftAdapter().execute(spec, _request(operation, payload), _ACCESS_TOKEN)


def _assert_no_secret_keys(value: Any) -> None:
    if isinstance(value, Mapping):
        for key, nested in value.items():
            normalized = str(key).lower().replace("-", "_")
            assert not any(fragment in normalized for fragment in _SECRET_FRAGMENTS), key
            _assert_no_secret_keys(nested)
    elif isinstance(value, list):
        for item in value:
            _assert_no_secret_keys(item)


async def test_mock_adapter_registry_covers_every_mockable_operation() -> None:
    registry = build_mock_adapter_registry()
    mockable_operations = {spec.operation for spec in OPERATION_SPECS if spec.supports_mock}

    assert set(registry) == mockable_operations


async def test_every_mockable_operation_returns_dict_with_registered_top_level_fields() -> None:
    adapter = MockMicrosoftAdapter()

    for operation_spec in OPERATION_SPECS:
        if not operation_spec.supports_mock:
            continue

        result = await adapter.execute(operation_spec, _request(operation_spec.operation), _ACCESS_TOKEN)

        assert isinstance(result, dict), operation_spec.operation
        assert set(result) == set(operation_spec.response_fields), operation_spec.operation
        _assert_no_secret_keys(result)
        assert _ACCESS_TOKEN not in repr(result), operation_spec.operation
        assert "must-not-leak" not in repr(result), operation_spec.operation


async def test_mock_results_are_deterministic_from_operation_and_params_body() -> None:
    spec = next(spec for spec in OPERATION_SPECS if spec.operation == "outlook.read_email")
    first = await MockMicrosoftAdapter().execute(
        spec,
        MicrosoftInvokeRequest(
            operation=spec.operation,
            connection_id="conn-1",
            service=spec.service,
            application=spec.application,
            api_family=spec.api_family,
            risk_level=spec.risk_level,
            required_scopes=list(spec.required_scopes),
            params={"select": ["subject"]},
            body={"message_id": "message-1"},
        ),
        "first-token",
    )
    second = await MockMicrosoftAdapter().execute(
        spec,
        MicrosoftInvokeRequest(
            operation=spec.operation,
            connection_id="conn-1",
            service=spec.service,
            application=spec.application,
            api_family=spec.api_family,
            risk_level=spec.risk_level,
            required_scopes=list(spec.required_scopes),
            params={"select": ["subject"]},
            body={"message_id": "message-1"},
        ),
        "second-token",
    )
    changed = await MockMicrosoftAdapter().execute(
        spec,
        MicrosoftInvokeRequest(
            operation=spec.operation,
            connection_id="conn-1",
            service=spec.service,
            application=spec.application,
            api_family=spec.api_family,
            risk_level=spec.risk_level,
            required_scopes=list(spec.required_scopes),
            params={"select": ["subject"]},
            body={"message_id": "message-2"},
        ),
        "first-token",
    )

    assert first == second
    assert first != changed


async def test_sample_application_operations_return_semantic_nested_fields() -> None:
    outlook = await _execute("outlook.search_emails")
    assert outlook["messages"][0] == {
        "message_id": outlook["messages"][0]["message_id"],
        "subject": "Mock subject",
        "from": {"email": "sender@example.invalid", "name": "Mock Sender"},
        "received_at": "2025-01-15T12:00:00Z",
        "body_preview": "Deterministic mock message body.",
    }

    calendar = await _execute("calendar.list_events")
    assert set(calendar["events"][0]) == {"event_id", "subject", "start", "end", "location"}
    assert calendar["events"][0]["location"] == "Mock location"

    todo = await _execute("todo.create_task")
    assert set(todo["task"]) == {"task_id", "list_id", "title", "status"}
    assert todo["task"]["status"] == "notStarted"

    onedrive = await _execute("onedrive.search_files")
    assert set(onedrive["files"][0]) == {
        "site_id",
        "drive_id",
        "item_id",
        "name",
        "web_url",
        "last_modified",
        "last_modified_at",
    }
    assert onedrive["files"][0]["name"] == "mock-file.txt"

    onedrive_index = await _execute("onedrive.index_folder_for_rag")
    assert set(onedrive_index) == {"indexed_files", "index_id"}
    assert set(onedrive_index["indexed_files"][0]) == {
        "site_id",
        "drive_id",
        "item_id",
        "name",
        "web_url",
        "last_modified",
        "last_modified_at",
    }
    assert onedrive_index["index_id"].startswith("mock-index-")

    powerbi = await _execute("powerbi.refresh_dataset")
    assert powerbi == {"refresh_id": powerbi["refresh_id"], "status": "requested"}
    assert powerbi["refresh_id"].startswith("mock-refresh-")

    fabric = await _execute("fabric.run_pipeline")
    assert fabric == {"operation_id": fabric["operation_id"], "status": "running"}
    assert fabric["operation_id"].startswith("mock-fabric-operation-")

    dataverse = await _execute("dataverse.update_record")
    assert dataverse["record"] == {
        "table": "accounts",
        "record_id": dataverse["record"]["record_id"],
        "updated": True,
        "changed_fields": ["name"],
    }

    powerpoint_text = await _execute("powerpoint.extract_text")
    assert set(powerpoint_text) == {"text", "slides"}
    assert "index_id" not in powerpoint_text
    assert powerpoint_text["text"] == "Mock PowerPoint slide text."
    assert set(powerpoint_text["slides"][0]) == {"slide_id", "index", "text", "images", "tables"}

    powerpoint_update = await _execute("powerpoint.update_slide")
    assert set(powerpoint_update) == {"presentation", "slides_modified", "warnings"}
    assert powerpoint_update["presentation"]["name"].endswith((".pptx", ".ppt"))
    assert powerpoint_update["slides_modified"] == 1
    assert powerpoint_update["warnings"] == []


async def test_write_high_and_destructive_operations_return_mock_success_after_confirmation_layer() -> None:
    adapter = MockMicrosoftAdapter()
    confirmed_risks = {RiskLevel.WRITE_HIGH.value, RiskLevel.DESTRUCTIVE.value}

    for operation_spec in OPERATION_SPECS:
        if operation_spec.risk_level not in confirmed_risks or not operation_spec.supports_mock:
            continue

        result = await adapter.execute(operation_spec, _request(operation_spec.operation), _ACCESS_TOKEN)

        assert isinstance(result, dict), operation_spec.operation
        assert set(result) == set(operation_spec.response_fields), operation_spec.operation
        assert result, operation_spec.operation


async def test_powerpoint_mock_responses_match_registered_response_fields() -> None:
    for spec in OPERATION_SPECS:
        if spec.application != "powerpoint":
            continue

        result = await _execute(spec.operation)

        assert set(result) == set(spec.response_fields), spec.operation
        _assert_no_secret_keys(result)
        assert "must-not-leak" not in repr(result), spec.operation
        if spec.operation == "powerpoint.extract_text":
            assert "index_id" not in result
            assert set(result) == {"text", "slides"}
