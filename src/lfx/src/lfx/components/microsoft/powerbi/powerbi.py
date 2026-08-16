"""Power BI component backed by the Microsoft Connector Service."""

from __future__ import annotations

from typing import Any

from lfx.components.microsoft._shared.component_client import build_component_connector_client
from lfx.components.microsoft._shared.evidence import emit_operation_evidence
from lfx.components.microsoft._shared.sanitization import sanitize_secret_fields
from lfx.components.microsoft._shared.tool_metadata import microsoft_tool_description, microsoft_tool_name
from lfx.custom import Component
from lfx.io import DataInput, DictInput, DropdownInput, Output, StrInput
from lfx.schema import Data

_DEFAULT_SLOT = "default"
_POWERBI_OPERATIONS = [
    "powerbi.list_workspaces",
    "powerbi.list_reports",
    "powerbi.list_datasets",
    "powerbi.query_dataset",
    "powerbi.get_report_metadata",
    "powerbi.refresh_dataset",
]


# Reads only; see the note in calendar.py. `refresh_dataset` is a write and
# `query_dataset` returns a computed result set rather than addressable records, so
# neither is attributable in the evidence panel.
_EVIDENCE_SOURCE_TYPES = {
    "powerbi.list_workspaces": "api",
    "powerbi.list_reports": "api",
    "powerbi.list_datasets": "api",
    "powerbi.get_report_metadata": "api",
}


def _as_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, Data):
        return dict(value.data or {})
    if hasattr(value, "data") and isinstance(value.data, dict):
        return dict(value.data)
    return dict(value) if isinstance(value, dict) else {}


class MicrosoftPowerBIOperation(Component):
    display_name = "Microsoft Power BI"
    name = "MicrosoftPowerBIOperation"
    icon = "MicrosoftPowerBI"
    description = "Run approved Power BI operations through the Microsoft Connector Service."
    documentation = "docs/docs/Components/microsoft-connector-service.md"
    metadata = {"keywords": ["microsoft", "powerbi", "analytics", "dataset", "report"]}

    inputs = [
        DataInput(
            name="microsoft_connection",
            display_name="Microsoft Connection",
            info="Optional Power BI Connection object. Flow JSON should store only a slot alias.",
            advanced=False,
        ),
        StrInput(
            name="connection_slot",
            display_name="Connection Slot",
            value=_DEFAULT_SLOT,
            info="Non-secret Microsoft connection slot or alias to resolve for this flow.",
            advanced=True,
        ),
        # tool_mode marks the inputs an agent may fill, and nothing else: the connection
        # and slot identify whose Power BI tenant this is, and `confirmation` is the
        # approval token for a protected operation. Neither is the model's to choose.
        DropdownInput(
            name="operation",
            display_name="Operation",
            options=_POWERBI_OPERATIONS,
            value="powerbi.list_workspaces",
            info="Registered Power BI operation to invoke.",
            tool_mode=True,
        ),
        DictInput(
            name="params",
            display_name="Query Parameters",
            value={},
            advanced=True,
            tool_mode=True,
        ),
        DictInput(
            name="body",
            display_name="Body",
            value={},
            info="Allowed operation fields only; URLs, hosts, paths, headers, and tokens are ignored by the service.",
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
        client = getattr(self, "_microsoft_client", None) or self._client()
        response = await client.raw_invoke(
            operation=self.operation,
            params=sanitize_secret_fields(_as_dict(self.params)),
            body=sanitize_secret_fields(_as_dict(self.body)),
            confirmation=sanitize_secret_fields(_as_dict(self.confirmation)) or None,
        )
        payload = sanitize_secret_fields(response.model_dump(mode="json"))
        await emit_operation_evidence(payload, str(getattr(self, "operation", "") or ""), _EVIDENCE_SOURCE_TYPES)
        data = Data(data=payload)
        self.status = data
        return data

    async def _get_tools(self) -> list:
        # Without an explicit name every Microsoft component's tool is called
        # "run_operation", so attaching more than one to an agent produces a set of
        # identically named tools. Name and describe it from the registry instead.
        from lfx.custom.custom_component.component import get_component_toolkit

        return get_component_toolkit()(component=self).get_tools(
            tool_name=microsoft_tool_name("powerbi"),
            tool_description=microsoft_tool_description(_POWERBI_OPERATIONS),
            callbacks=self.get_langchain_callbacks(),
        )

    def _client(self):
        connection = _as_dict(getattr(self, "microsoft_connection", None))
        slot = str(getattr(self, "connection_slot", None) or _DEFAULT_SLOT)
        return build_component_connector_client(self, connection=connection, connection_slot=slot)


__all__ = ["MicrosoftPowerBIOperation"]
