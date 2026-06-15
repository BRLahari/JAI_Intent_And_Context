from __future__ import annotations

import ast
from pathlib import Path

import pytest
from lfx.components.microsoft._shared.errors import CONFIRMATION_REQUIRED, MISSING_PERMISSION
from lfx.components.microsoft._shared.schemas import MicrosoftError, MicrosoftInvokeResponse
from lfx.components.microsoft.connector_client import MockMicrosoftConnectorClient
from lfx.components.microsoft.teams import MicrosoftTeamsComponent

APP_DIR = Path(__file__).parents[5] / "src" / "lfx" / "components" / "microsoft" / "teams"
OPERATIONS = [
    "teams.list_teams",
    "teams.list_channels",
    "teams.list_chats",
    "teams.send_channel_message",
    "teams.send_chat_message",
    "teams.notify_user",
]


def _component(operation: str = "teams.list_teams", body: dict[str, object] | None = None, client=None):
    component = MicrosoftTeamsComponent()
    component.operation = operation
    component.connection_slot = "default"
    component.microsoft_connection = {"connection_id": "conn-1", "connector_base_url": "mock://connector"}
    component.params = {}
    component.body = body or {}
    component.confirmation = {}
    if client is not None:
        component._microsoft_client = client
    return component


def test_schema_exposes_teams_operations_and_connection_slot() -> None:
    assert MicrosoftTeamsComponent.name == "MicrosoftTeams"
    assert next(item for item in MicrosoftTeamsComponent.inputs if item.name == "operation").options == OPERATIONS
    assert next(item for item in MicrosoftTeamsComponent.inputs if item.name == "connection_slot").value == "default"
    assert next(item for item in MicrosoftTeamsComponent.inputs if item.name == "microsoft_connection").advanced is False
    assert next(item for item in MicrosoftTeamsComponent.inputs if item.name == "connection_slot").advanced is True


@pytest.mark.asyncio
async def test_success_preserves_connector_envelope() -> None:
    result = await _component("teams.list_teams").run_operation()

    assert result.data["ok"] is True
    assert result.data["operation"] == "teams.list_teams"
    assert result.data["application"] == "teams"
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
async def test_write_high_confirmation_challenge_is_preserved() -> None:
    result = await _component(
        "teams.send_channel_message", {"team_id": "team-1", "channel_id": "chan-1", "message": "Hi"}
    ).run_operation()

    assert result.data["ok"] is False
    assert result.data["requires_confirmation"] is True
    assert result.data["error"]["code"] == CONFIRMATION_REQUIRED
    assert result.data["confirmation"]["status"] == "pending"


@pytest.mark.asyncio
async def test_confirmed_send_chat_message_succeeds() -> None:
    client = MockMicrosoftConnectorClient("mock://connector", "mock-key", "conn-1", "mock-user")
    first = await _component("teams.send_chat_message", {"chat_id": "chat-1", "message": "Hi"}, client).run_operation()
    confirmation = first.data["confirmation"]
    await client.approve_confirmation(confirmation["confirmation_id"])
    confirmed = _component("teams.send_chat_message", {"chat_id": "chat-1", "message": "Hi"}, client)
    confirmed.confirmation = {
        "confirmation_id": confirmation["confirmation_id"],
        "payload_hash": confirmation["payload_hash"],
    }

    result = await confirmed.run_operation()

    assert result.data["ok"] is True
    assert result.data["data"]["sent"] is True


@pytest.mark.asyncio
async def test_missing_permission_returns_reconsent_metadata() -> None:
    class MissingScopeClient:
        async def raw_invoke(self, **kwargs):
            return MicrosoftInvokeResponse(
                operation=kwargs["operation"],
                ok=False,
                service="graph",
                application="teams",
                api_family="microsoft_graph",
                risk_level="read",
                error=MicrosoftError(
                    code=MISSING_PERMISSION, message="missing", details={"missing_scopes": ["Chat.Read"]}
                ),
                metadata={"reconsent_required": True, "missing_scopes": ["Chat.Read"]},
            )

    result = await _component("teams.list_chats", client=MissingScopeClient()).run_operation()

    assert result.data["ok"] is False
    assert result.data["error"]["code"] == MISSING_PERMISSION
    assert result.data["metadata"] == {"reconsent_required": True, "missing_scopes": ["Chat.Read"]}


def test_no_direct_http_imports() -> None:
    for path in APP_DIR.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imports = [node.names[0].name for node in ast.walk(tree) if isinstance(node, ast.Import)]
        imports += [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        assert "httpx" not in imports
        assert "requests" not in imports


@pytest.mark.asyncio
async def test_secret_fields_are_not_returned() -> None:
    result = await _component(body={"access_token": "secret", "connector_api_key": "secret"}).run_operation()

    assert "secret" not in repr(result.data)
