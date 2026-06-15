from __future__ import annotations

import ast
from pathlib import Path

import pytest
from lfx.components.microsoft._shared.errors import CONFIRMATION_REQUIRED
from lfx.components.microsoft.connector_client import MockMicrosoftConnectorClient
from lfx.components.microsoft.outlook_mail import OutlookMailComponent

APP_DIR = Path(__file__).parents[5] / "src" / "lfx" / "components" / "microsoft" / "outlook_mail"
OPERATIONS = [
    "outlook.search_emails",
    "outlook.read_email",
    "outlook.read_email_thread",
    "outlook.create_draft",
    "outlook.update_draft",
    "outlook.send_draft",
    "outlook.reply_email",
    "outlook.archive_email",
    "outlook.delete_email",
]


def _component(
    operation: str = "outlook.search_emails",
    body: dict[str, object] | None = None,
    client: MockMicrosoftConnectorClient | None = None,
) -> OutlookMailComponent:
    component = OutlookMailComponent()
    component.operation = operation
    component.connection_slot = "default"
    component.microsoft_connection = {"connection_id": "conn-1", "connector_base_url": "mock://connector"}
    component.params = {}
    component.body = body or {}
    component.confirmation = {}
    if client is not None:
        component._microsoft_client = client
    return component


def test_schema_exposes_outlook_operations_and_connection_slot() -> None:
    assert OutlookMailComponent.name == "MicrosoftOutlookMail"
    assert next(item for item in OutlookMailComponent.inputs if item.name == "operation").options == OPERATIONS
    assert next(item for item in OutlookMailComponent.inputs if item.name == "connection_slot").value == "default"
    assert next(item for item in OutlookMailComponent.inputs if item.name == "microsoft_connection").advanced is False
    assert next(item for item in OutlookMailComponent.inputs if item.name == "connection_slot").advanced is True


@pytest.mark.asyncio
async def test_success_preserves_connector_envelope() -> None:
    result = await _component(body={"query": "from:person"}).run_operation()

    assert result.data["ok"] is True
    assert result.data["operation"] == "outlook.search_emails"
    assert result.data["application"] == "outlook_mail"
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
    result = await _component("outlook.send_draft", {"draft_id": "draft-1"}).run_operation()

    assert result.data["ok"] is False
    assert result.data["requires_confirmation"] is True
    assert result.data["error"]["code"] == CONFIRMATION_REQUIRED
    assert result.data["confirmation"]["status"] == "pending"


@pytest.mark.asyncio
async def test_confirmed_execution_succeeds() -> None:
    client = MockMicrosoftConnectorClient("mock://connector", "mock-key", "conn-1", "mock-user")
    first = await _component("outlook.send_draft", {"draft_id": "draft-1"}, client).run_operation()
    confirmation = first.data["confirmation"]
    await client.approve_confirmation(confirmation["confirmation_id"])
    confirmed = _component("outlook.send_draft", {"draft_id": "draft-1"}, client)
    confirmed.confirmation = {
        "confirmation_id": confirmation["confirmation_id"],
        "payload_hash": confirmation["payload_hash"],
    }

    result = await confirmed.run_operation()

    assert result.data["ok"] is True
    assert result.data["data"]["sent"] is True


def test_no_direct_http_imports() -> None:
    for path in APP_DIR.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imports = [node.names[0].name for node in ast.walk(tree) if isinstance(node, ast.Import)]
        imports += [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        assert "httpx" not in imports
        assert "requests" not in imports


@pytest.mark.asyncio
async def test_secret_fields_are_not_returned() -> None:
    result = await _component(
        body={"query": "x", "access_token": "secret", "connector_api_key": "secret"}
    ).run_operation()

    assert "secret" not in repr(result.data)
