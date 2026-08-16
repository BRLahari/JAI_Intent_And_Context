"""PowerPoint component backed by the Microsoft Connector Service."""

from __future__ import annotations

from typing import Any

from lfx.components.microsoft._shared.component_client import build_component_connector_client
from lfx.components.microsoft._shared.errors import INVALID_INPUT, MicrosoftConnectorError
from lfx.components.microsoft._shared.evidence import emit_operation_evidence
from lfx.components.microsoft._shared.sanitization import sanitize_secret_fields
from lfx.components.microsoft._shared.schemas import MicrosoftError, MicrosoftInvokeResponse
from lfx.components.microsoft._shared.tool_metadata import microsoft_tool_description, microsoft_tool_name
from lfx.components.microsoft.connector_service.powerpoint.placeholders import (
    extract_placeholder_names,
    validate_no_unsafe_refs,
    validate_placeholder_name,
    validate_placeholders,
)
from lfx.components.microsoft.connector_service.registry import get_operation_spec
from lfx.custom import Component
from lfx.io import DataInput, DictInput, DropdownInput, IntInput, Output, StrInput
from lfx.schema import Data

_DEFAULT_SLOT = "default"
_INLINE_CONTENT_LIMIT_BYTES = 64 * 1024
_UPLOAD_CONTENT_OPERATIONS = {"powerpoint.upload_presentation", "powerpoint.replace_presentation"}
_OPERATIONS = [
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


# Only reads become evidence: a write is not a source for an answer, and the connector's
# audit trail and confirmation handshake already cover it. Operations absent from this map
# emit nothing, so the map doubles as the allowlist.
_EVIDENCE_SOURCE_TYPES = {
    "powerpoint.search_presentations": "document",
    "powerpoint.get_presentation_metadata": "document",
    "powerpoint.extract_text": "document",
}


def _as_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, Data):
        return dict(value.data or {})
    if hasattr(value, "data") and isinstance(value.data, dict):
        return dict(value.data)
    return dict(value) if isinstance(value, dict) else {}


def _set_if_present(payload: dict[str, Any], key: str, value: Any) -> None:
    if value not in (None, "", {}, []):
        payload[key] = value


def _inline_content_size(value: Any) -> int:
    if isinstance(value, bytes):
        return len(value)
    if isinstance(value, str):
        return len(value.encode())
    return 0


def _validate_inline_content_size(value: Any, operation: str) -> None:
    size = _inline_content_size(value)
    if size > _INLINE_CONTENT_LIMIT_BYTES:
        msg = (
            "Inline PowerPoint content is limited to "
            f"{_INLINE_CONTENT_LIMIT_BYTES} bytes. Use content_ref for upload/replace operations so file "
            "bytes/base64 are not serialized into flow JSON."
        )
        raise MicrosoftConnectorError(
            code=INVALID_INPUT,
            message=msg,
            details={"operation": operation, "content_size": size, "limit": _INLINE_CONTENT_LIMIT_BYTES},
        )


def _validate_placeholder_payload(payload: Any) -> None:
    validate_placeholders(payload)
    if isinstance(payload, dict):
        for key, value in payload.items():
            for name in extract_placeholder_names(str(key)):
                validate_placeholder_name(name)
            _validate_placeholder_payload(value)
    elif isinstance(payload, list | tuple):
        for value in payload:
            _validate_placeholder_payload(value)


class PowerPointComponent(Component):
    display_name = "PowerPoint"
    name = "MicrosoftPowerPoint"
    icon = "MicrosoftPowerPoint"
    description = "Run approved PowerPoint operations through the Microsoft Connector Service."
    documentation = "docs/docs/Components/microsoft-connector-service.md"

    inputs = [
        DataInput(
            name="microsoft_connection",
            display_name="Microsoft Connection",
            info="Optional Graph Connection object. Flow JSON should store only a non-secret slot alias.",
            advanced=False,
        ),
        StrInput(
            name="connection_slot",
            display_name="Connection Slot",
            value=_DEFAULT_SLOT,
            info="Non-secret Microsoft connection slot or alias to resolve for this flow.",
            advanced=True,
        ),
        # Only the operation and its arguments are the agent's to choose. See the note in
        # outlook_mail.py. `content` additionally stays off tool mode: it is inline file bytes,
        # which this component's own guidance says must not be stored in flow JSON.
        DropdownInput(
            name="operation",
            display_name="Operation",
            options=_OPERATIONS,
            value=_OPERATIONS[0],
            info="Registered PowerPoint operation to invoke.",
            tool_mode=True,
        ),
        StrInput(name="query", display_name="Search Query", advanced=True),
        StrInput(name="drive_id", display_name="Drive ID", advanced=True),
        StrInput(name="item_id", display_name="Item ID", advanced=True),
        StrInput(name="folder_id", display_name="Folder ID", advanced=True),
        StrInput(name="file_name", display_name="File Name", advanced=True),
        StrInput(name="template_drive_id", display_name="Template Drive ID", advanced=True),
        StrInput(name="template_item_id", display_name="Template Item ID", advanced=True),
        StrInput(name="output_folder_id", display_name="Output Folder ID", advanced=True),
        StrInput(name="output_file_name", display_name="Output File Name", advanced=True),
        IntInput(name="slide_index", display_name="Slide Index", value=0, advanced=True),
        DictInput(
            name="slides",
            display_name="Slides Payload",
            value={},
            advanced=True,
            info="Template slide placeholder values using {{placeholder_name}} names.",
        ),
        DictInput(
            name="slide",
            display_name="Slide Payload",
            value={},
            advanced=True,
            info="Slide payload for add_slide.",
        ),
        DictInput(
            name="updates",
            display_name="Slide Updates",
            value={},
            advanced=True,
            info="Text, image, and table placeholder updates. Images must reference backend-fetched content only.",
        ),
        StrInput(
            name="content",
            display_name="Content",
            advanced=True,
            info=(
                "Advanced test/mock-only inline content. Use Content Reference for PowerPoint uploads and "
                "replacements; large file bytes/base64 must never be stored in flow JSON."
            ),
        ),
        DictInput(
            name="content_ref",
            display_name="Content Reference",
            value={},
            advanced=True,
            info=(
                "Preferred for upload/replace operations. Provide a drive item mapping instead of storing "
                "file bytes/base64 in flow JSON."
            ),
        ),
        DictInput(name="params", display_name="Query Parameters", value={}, advanced=True, tool_mode=True),
        DictInput(
            name="body",
            display_name="Body",
            value={},
            info="Allowed operation fields only; URLs, hosts, paths, headers, and tokens are rejected by the service.",
            tool_mode=True,
        ),
        DictInput(
            name="confirmation",
            display_name="Confirmation",
            value={},
            advanced=True,
            info="Confirmation challenge returned by a prior protected operation invocation.",
        ),
    ]
    outputs = [Output(display_name="JSON", name="data", method="run_operation")]

    async def run_operation(self) -> Data:
        body = sanitize_secret_fields(self._build_body())
        validation_error = self._validate_body(body)
        if validation_error is not None:
            data = Data(data=validation_error.model_dump(mode="json"))
            self.status = data
            return data

        client = getattr(self, "_microsoft_client", None) or self._client()
        response = await client.raw_invoke(
            operation=self.operation,
            params=sanitize_secret_fields(_as_dict(self.params)),
            body=body,
            confirmation=sanitize_secret_fields(_as_dict(self.confirmation)) or None,
        )
        payload = sanitize_secret_fields(response.model_dump(mode="json"))
        await emit_operation_evidence(payload, str(getattr(self, "operation", "") or ""), _EVIDENCE_SOURCE_TYPES)
        data = Data(data=payload)
        self.status = data
        return data

    def _build_body(self) -> dict[str, Any]:
        body = _as_dict(self.body)
        operation = str(getattr(self, "operation", ""))
        _set_if_present(body, "query", getattr(self, "query", None))
        _set_if_present(body, "drive_id", getattr(self, "drive_id", None))
        _set_if_present(body, "item_id", getattr(self, "item_id", None))
        _set_if_present(body, "folder_id", getattr(self, "folder_id", None))
        _set_if_present(body, "file_name", getattr(self, "file_name", None))
        _set_if_present(body, "content", getattr(self, "content", None))
        _set_if_present(body, "content_ref", _as_dict(getattr(self, "content_ref", None)))

        output = dict(body.get("output") or {})
        _set_if_present(output, "folder_id", getattr(self, "output_folder_id", None))
        _set_if_present(output, "file_name", getattr(self, "output_file_name", None))
        if output:
            # PowerPoint writes default to a new file in the service; the component only forwards an explicit mode.
            body["output"] = output

        if operation == "powerpoint.create_from_template":
            template = dict(body.get("template") or {})
            _set_if_present(template, "drive_id", getattr(self, "template_drive_id", None))
            _set_if_present(template, "item_id", getattr(self, "template_item_id", None))
            if template:
                body["template"] = template
            _set_if_present(body, "slides", _as_dict(getattr(self, "slides", None)))
        elif operation == "powerpoint.add_slide":
            _set_if_present(body, "slide", _as_dict(getattr(self, "slide", None)))
        elif operation == "powerpoint.update_slide":
            selector = dict(body.get("slide_selector") or {})
            if "slide_index" not in selector:
                selector["slide_index"] = int(getattr(self, "slide_index", 0) or 0)
            body["slide_selector"] = selector
            _set_if_present(body, "updates", _as_dict(getattr(self, "updates", None)))
        return body

    def _validate_body(self, body: dict[str, Any]) -> MicrosoftInvokeResponse | None:
        try:
            validate_no_unsafe_refs(body)
            operation = str(getattr(self, "operation", ""))
            if operation in _UPLOAD_CONTENT_OPERATIONS and body.get("content") not in (None, ""):
                _validate_inline_content_size(body.get("content"), operation)
            if self.operation == "powerpoint.create_from_template":
                _validate_placeholder_payload(body.get("slides") or {})
            elif self.operation == "powerpoint.update_slide":
                _validate_placeholder_payload(body.get("updates") or {})
        except MicrosoftConnectorError as exc:
            operation = str(getattr(self, "operation", ""))
            spec = get_operation_spec(operation)
            return MicrosoftInvokeResponse(
                ok=False,
                operation=operation,
                service=spec.service,
                application=spec.application,
                api_family=spec.api_family,
                risk_level=spec.risk_level,
                error=MicrosoftError(code=INVALID_INPUT, message=exc.message, details=exc.details),
            )
        return None

    async def _get_tools(self) -> list:
        # Without an explicit name every Microsoft component's tool is called
        # "run_operation", so attaching more than one to an agent produces a set of
        # identically named tools. Name and describe it from the registry instead.
        from lfx.custom.custom_component.component import get_component_toolkit

        return get_component_toolkit()(component=self).get_tools(
            tool_name=microsoft_tool_name("powerpoint"),
            tool_description=microsoft_tool_description(_OPERATIONS),
            callbacks=self.get_langchain_callbacks(),
        )

    def _client(self):
        connection = _as_dict(getattr(self, "microsoft_connection", None))
        slot = str(getattr(self, "connection_slot", None) or _DEFAULT_SLOT)
        return build_component_connector_client(self, connection=connection, connection_slot=slot)
