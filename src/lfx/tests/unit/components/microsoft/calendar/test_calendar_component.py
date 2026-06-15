from __future__ import annotations

import ast
from pathlib import Path

import pytest
from lfx.components.microsoft._shared.errors import CONFIRMATION_REQUIRED
from lfx.components.microsoft.calendar import OutlookCalendarComponent

APP_DIR = Path(__file__).parents[5] / "src" / "lfx" / "components" / "microsoft" / "calendar"
OPERATIONS = [
    "calendar.list_events",
    "calendar.get_event",
    "calendar.find_free_busy",
    "calendar.suggest_meeting_times",
    "calendar.create_event",
    "calendar.update_event",
    "calendar.cancel_event",
]


def _component(
    operation: str = "calendar.list_events", body: dict[str, object] | None = None
) -> OutlookCalendarComponent:
    component = OutlookCalendarComponent()
    component.operation = operation
    component.connection_slot = "default"
    component.microsoft_connection = {"connection_id": "conn-1", "connector_base_url": "mock://connector"}
    component.params = {}
    component.body = body or {}
    component.confirmation = {}
    return component


def test_schema_exposes_calendar_operations_and_connection_slot() -> None:
    assert OutlookCalendarComponent.name == "MicrosoftOutlookCalendar"
    assert next(item for item in OutlookCalendarComponent.inputs if item.name == "operation").options == OPERATIONS
    assert next(item for item in OutlookCalendarComponent.inputs if item.name == "connection_slot").value == "default"
    assert next(item for item in OutlookCalendarComponent.inputs if item.name == "microsoft_connection").advanced is False
    assert next(item for item in OutlookCalendarComponent.inputs if item.name == "connection_slot").advanced is True


@pytest.mark.asyncio
async def test_success_preserves_connector_envelope() -> None:
    result = await _component(body={"top": 1}).run_operation()

    assert result.data["ok"] is True
    assert result.data["operation"] == "calendar.list_events"
    assert result.data["application"] == "calendar"
    assert set(result.data) >= {
        "ok",
        "service",
        "application",
        "operation",
        "api_family",
        "risk_level",
        "data",
        "requires_confirmation",
        "confirmation",
        "audit_id",
        "warnings",
        "error",
        "metadata",
    }


@pytest.mark.asyncio
async def test_confirmation_required_is_returned_not_raised() -> None:
    result = await _component(
        "calendar.create_event", {"subject": "Demo", "start": "2025-01-15T12:00:00Z", "end": "2025-01-15T13:00:00Z"}
    ).run_operation()

    assert result.data["ok"] is False
    assert result.data["requires_confirmation"] is True
    assert result.data["error"]["code"] == CONFIRMATION_REQUIRED
    assert result.data["confirmation"]["status"] == "pending"


@pytest.mark.asyncio
async def test_destructive_block_preserved() -> None:
    result = await _component("calendar.cancel_event", {"event_id": "event-1"}).run_operation()

    assert result.data["ok"] is False
    assert result.data["operation"] == "calendar.cancel_event"
    assert result.data["requires_confirmation"] is True


def test_no_direct_http_imports() -> None:
    for path in APP_DIR.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imports = [node.names[0].name for node in ast.walk(tree) if isinstance(node, ast.Import)]
        imports += [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        assert "httpx" not in imports
        assert "requests" not in imports


@pytest.mark.asyncio
async def test_secret_fields_are_not_returned() -> None:
    result = await _component(body={"top": 1, "refresh_token": "secret", "connector_api_key": "secret"}).run_operation()

    assert "secret" not in repr(result.data)
