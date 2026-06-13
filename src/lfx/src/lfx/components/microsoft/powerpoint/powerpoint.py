"""PowerPoint component backed by the Microsoft Connector Service."""

from __future__ import annotations

import os
from typing import Any

from lfx.components.microsoft._shared.errors import INVALID_INPUT, MicrosoftConnectorError
from lfx.components.microsoft._shared.schemas import MicrosoftError, MicrosoftInvokeResponse
from lfx.components.microsoft._shared.component_connection import require_resolved_connection_id
from lfx.components.microsoft.connector_client import MicrosoftConnectorClient, MockMicrosoftConnectorClient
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
_SECRET_KEYS = {
    "access_token",
    "refresh_token",
    "encrypted_refresh_token",
    "client_secret",
    "connector_api_key",
    "oauth_code",
    "authorization_code",
    "authorization",
    "bearer",
}


def _as_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, Data):
        return dict(value.data or {})
    if hasattr(value, "data") and isinstance(value.data, dict):
        return dict(value.data)
    return dict(value) if isinstance(value, dict) else {}


def _sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _sanitize(inner) for key, inner in value.items() if key.lower() not in _SECRET_KEYS}
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    return value


def _set_if_present(payload: dict[str, Any], key: str, value: Any) -> None:
    if value not in (None, "", {}, []):
        payload[key] = value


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
            advanced=True,
        ),
        StrInput(
            name="connection_slot",
            display_name="Connection Slot",
            value=_DEFAULT_SLOT,
            info="Non-secret Microsoft connection slot or alias to resolve for this flow.",
        ),
        DropdownInput(
            name="operation",
            display_name="Operation",
            options=_OPERATIONS,
            value=_OPERATIONS[0],
            info="Registered PowerPoint operation to invoke.",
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
        StrInput(name="content", display_name="Content", advanced=True),
        DictInput(name="content_ref", display_name="Content Reference", value={}, advanced=True),
        DictInput(name="params", display_name="Query Parameters", value={}, advanced=True),
        DictInput(
            name="body",
            display_name="Body",
            value={},
            info="Allowed operation fields only; URLs, hosts, paths, headers, and tokens are rejected by the service.",
        ),
        DictInput(
            name="confirmation",
            display_name="Confirmation",
            value={},
            advanced=True,
            info="Confirmation challenge returned by a prior protected operation invocation.",
        ),
    ]
    outputs = [Output(display_name="Response", name="data", method="run_operation")]

    async def run_operation(self) -> Data:
        body = self._build_body()
        validation_error = self._validate_body(body)
        if validation_error is not None:
            data = Data(data=validation_error.model_dump(mode="json"))
            self.status = data
            return data

        client = getattr(self, "_microsoft_client", None) or self._client()
        response = await client.raw_invoke(
            operation=self.operation,
            params=_as_dict(self.params),
            body=body,
            confirmation=_as_dict(self.confirmation) or None,
        )
        data = Data(data=_sanitize(response.model_dump(mode="json")))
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

    def _client(self) -> MicrosoftConnectorClient | MockMicrosoftConnectorClient:
        connection = _as_dict(getattr(self, "microsoft_connection", None))
        slot = str(getattr(self, "connection_slot", None) or _DEFAULT_SLOT)
        connection_id = require_resolved_connection_id(connection, slot)
        base_url = os.getenv("LANGFLOW_MICROSOFT_CONNECTOR_URL", "mock://connector")
        user_id = str(connection.get("user_id") or os.getenv("LANGFLOW_MICROSOFT_USER_ID", "mock-user"))
        api_key = os.getenv("LANGFLOW_MICROSOFT_CONNECTOR_KEY", "mock-key")
        client_cls = MockMicrosoftConnectorClient if base_url.startswith("mock://") else MicrosoftConnectorClient
        return client_cls(base_url, api_key, connection_id, user_id)
