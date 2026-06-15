from __future__ import annotations

import ast
import asyncio
from pathlib import Path
from typing import Any

from lfx.components.microsoft._shared.errors import CONFIRMATION_REQUIRED, OPERATION_NOT_ALLOWED
from lfx.components.microsoft._shared.schemas import MicrosoftError, MicrosoftInvokeResponse
from lfx.components.microsoft.connector_service.registry import list_operation_specs
from lfx.components.microsoft.powerpoint import PowerPointComponent

APP_DIR = Path(__file__).parents[5] / "src" / "lfx" / "components" / "microsoft" / "powerpoint"
OPERATIONS = [
    "powerpoint.search_presentations",
    "powerpoint.get_presentation_metadata",
    "powerpoint.download_presentation",
    "powerpoint.extract_text",
    "powerpoint.create_from_template",
    "powerpoint.add_slide",
    "powerpoint.update_slide",
    "powerpoint.upload_presentation",
    "powerpoint.replace_presentation",
    "powerpoint.delete_presentation",
]
STANDARD_ENVELOPE = {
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
SECRET_NAMES = {
    "access_token",
    "refresh_token",
    "encrypted_refresh_token",
    "client_secret",
    "connector_api_key",
    "oauth_code",
    "authorization",
    "bearer",
}


def _component(
    operation: str = "powerpoint.search_presentations",
    body: dict[str, object] | None = None,
    client: Any = None,
):
    component = PowerPointComponent()
    component.operation = operation
    component.connection_slot = "default"
    component.microsoft_connection = {"connection_id": "conn-1", "connector_api_key": "must-not-leak"}
    component.params = {}
    component.body = body or {}
    component.confirmation = {}
    component.query = "quarterly"
    component.drive_id = "drive-1"
    component.item_id = "item-1"
    component.folder_id = "folder-1"
    component.file_name = "deck.pptx"
    component.template_drive_id = "drive-1"
    component.template_item_id = "template-1"
    component.output_folder_id = "folder-2"
    component.output_file_name = "deck-copy.pptx"
    component.slide_index = 0
    component.slides = {}
    component.slide = {}
    component.updates = {}
    component.content = ""
    component.content_ref = {}
    if client is not None:
        component._microsoft_client = client
    return component


def _run(component: PowerPointComponent):
    return asyncio.run(component.run_operation())


def test_schema_exposes_powerpoint_operations_and_connection_slot() -> None:
    assert PowerPointComponent.name == "MicrosoftPowerPoint"
    assert next(item for item in PowerPointComponent.inputs if item.name == "operation").options == OPERATIONS
    assert next(item for item in PowerPointComponent.inputs if item.name == "connection_slot").value == "default"
    assert next(item for item in PowerPointComponent.inputs if item.name == "microsoft_connection").advanced is False
    assert next(item for item in PowerPointComponent.inputs if item.name == "connection_slot").advanced is True


def test_component_operations_match_registry() -> None:
    registry_operations = {spec.operation for spec in list_operation_specs() if spec.application == "powerpoint"}

    assert set(OPERATIONS) == registry_operations


def test_placeholder_payload_validation_rejects_invalid_marker_names() -> None:
    result = _run(
        _component(
            "powerpoint.update_slide",
            {
                "updates": {"text": {"{{Bad-Name}}": "Quarterly review"}},
                "slide_selector": {"slide_index": 0},
            },
        )
    )

    assert result.data["ok"] is False
    assert result.data["error"]["code"] == "INVALID_INPUT"
    assert "placeholder" in result.data["error"]["message"].lower()


def test_mock_client_success_for_read_operations_preserves_envelope() -> None:
    for operation in OPERATIONS[:4]:
        result = _run(_component(operation))

        assert result.data["ok"] is True
        assert result.data["operation"] == operation
        assert result.data["application"] == "powerpoint"
        assert set(result.data) >= STANDARD_ENVELOPE


def test_extract_text_has_no_rag_index_fields() -> None:
    result = _run(_component("powerpoint.extract_text"))

    assert result.data["ok"] is True
    assert {"text", "slides"} <= set(result.data["data"])
    assert "index_id" not in repr(result.data)
    assert "rag" not in repr(result.data).lower()


def test_confirmation_challenge_preserved_for_write_operations() -> None:
    for operation in [
        "powerpoint.create_from_template",
        "powerpoint.add_slide",
        "powerpoint.update_slide",
        "powerpoint.upload_presentation",
        "powerpoint.replace_presentation",
    ]:
        result = _run(_component(operation))

        assert result.data["ok"] is False
        assert result.data["requires_confirmation"] is True
        assert result.data["error"]["code"] == CONFIRMATION_REQUIRED
        assert result.data["confirmation"] is not None


def test_destructive_delete_blocked_policy_response_is_preserved() -> None:
    class BlockedClient:
        async def raw_invoke(self, **kwargs):
            return MicrosoftInvokeResponse(
                operation=kwargs["operation"],
                ok=False,
                service="graph",
                application="powerpoint",
                api_family="microsoft_graph",
                risk_level="destructive",
                error=MicrosoftError(code=OPERATION_NOT_ALLOWED, message="blocked", details={}),
                metadata={"policy": "destructive_disabled"},
            )

    result = _run(_component("powerpoint.delete_presentation", client=BlockedClient()))

    assert result.data["ok"] is False
    assert result.data["metadata"] == {"policy": "destructive_disabled"}
    assert result.data["error"]["code"] == OPERATION_NOT_ALLOWED


def test_missing_permission_reconsent_metadata_is_preserved() -> None:
    class MissingPermissionClient:
        async def raw_invoke(self, **kwargs):
            return MicrosoftInvokeResponse(
                operation=kwargs["operation"],
                ok=False,
                service="graph",
                application="powerpoint",
                api_family="microsoft_graph",
                risk_level="read",
                error=MicrosoftError(code="MISSING_PERMISSION", message="consent required", details={}),
                metadata={"reconsent_required": True, "missing_scopes": ["Files.Read.All"]},
            )

    result = _run(_component("powerpoint.search_presentations", client=MissingPermissionClient()))

    assert result.data["ok"] is False
    assert result.data["metadata"]["reconsent_required"] is True
    assert result.data["metadata"]["missing_scopes"] == ["Files.Read.All"]


def test_upload_rejects_large_inline_content_before_connector_invocation() -> None:
    class FailingClient:
        async def raw_invoke(self, **_kwargs):
            msg = "connector service should not be invoked for oversized inline content"
            raise AssertionError(msg)

    component = _component("powerpoint.upload_presentation", client=FailingClient())
    component.content = "x" * (64 * 1024 + 1)

    result = _run(component)

    assert result.data["ok"] is False
    assert result.data["error"]["code"] == "INVALID_INPUT"
    assert "content_ref" in result.data["error"]["message"]
    assert result.data["error"]["details"]["limit"] == 64 * 1024


def test_upload_accepts_content_ref_mapping_without_inline_content() -> None:
    captured: dict[str, Any] = {}

    class CapturingClient:
        async def raw_invoke(self, **kwargs):
            captured.update(kwargs)
            return MicrosoftInvokeResponse(
                operation=kwargs["operation"],
                ok=True,
                service="graph",
                application="powerpoint",
                api_family="microsoft_graph",
                risk_level="write",
                data={"presentation": {"item_id": "deck-1"}},
            )

    component = _component("powerpoint.upload_presentation", client=CapturingClient())
    component.content_ref = {"drive_id": "drive-1", "item_id": "deck-1"}

    result = _run(component)

    assert result.data["ok"] is True
    assert captured["body"]["content_ref"] == {"drive_id": "drive-1", "item_id": "deck-1"}
    assert "content" not in captured["body"]


def test_powerpoint_flow_json_fixture_uses_content_ref_not_inline_binary_or_base64() -> None:
    content_input = next(item for item in PowerPointComponent.inputs if item.name == "content")
    content_ref_input = next(item for item in PowerPointComponent.inputs if item.name == "content_ref")
    flow_json_fixture = {
        "data": {
            "nodes": [
                {
                    "data": {
                        "type": PowerPointComponent.name,
                        "node": {
                            "template": {
                                "operation": {"value": "powerpoint.upload_presentation"},
                                "content": {"value": getattr(content_input, "value", "")},
                                "content_ref": {"value": {"drive_id": "drive-1", "item_id": "deck-1"}},
                            }
                        },
                    }
                }
            ]
        }
    }

    serialized = str(flow_json_fixture)

    assert content_ref_input.info
    assert "Preferred" in content_ref_input.info
    assert content_input.info
    assert "must never be stored in flow JSON" in content_input.info
    assert "content_ref" in serialized
    assert "UEsDB" not in serialized
    assert "pptx-content" not in serialized
    assert flow_json_fixture["data"]["nodes"][0]["data"]["node"]["template"]["content"]["value"] == ""


def test_no_direct_http_imports() -> None:
    for path in APP_DIR.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imports = [node.names[0].name for node in ast.walk(tree) if isinstance(node, ast.Import)]
        imports += [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        assert "httpx" not in imports
        assert "requests" not in imports


def test_no_secret_inputs_or_returned_fixtures() -> None:
    input_names = {item.name.lower() for item in PowerPointComponent.inputs}
    result = _run(_component(body={"access_token": "secret", "connector_api_key": "secret"}))

    assert not (input_names & SECRET_NAMES)
    assert "secret" not in repr(result.data)
