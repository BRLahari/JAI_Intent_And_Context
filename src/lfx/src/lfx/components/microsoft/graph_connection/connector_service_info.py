"""Microsoft Graph connection component and bundle metadata."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from lfx.custom import Component
from lfx.inputs.inputs import ConnectionInput
from lfx.io import Output
from lfx.schema import Data

_DEFAULT_SLOT = "default"
_CONNECTION_ID_FIELDS = ("connection_id", "resolved_connection_id", "id")
_ALLOWED_CONNECTION_FIELDS = {
    "connection_slot",
    "connection_id",
    "resolved_connection_id",
    "id",
    "tenant_id",
    "status",
    "email",
    "user_principal_name",
    "granted_scopes",
    "authorized_applications",
    "expires_at",
    "admin_consent",
}


class MicrosoftGraphConnection(Component):
    display_name = "Microsoft Graph Connection"
    name = "MicrosoftGraphConnection"
    icon = "Microsoft"
    description = "Connect Microsoft Graph for this flow without storing tokens in flow JSON."
    documentation = "docs/docs/Components/microsoft-connector-service.md"
    metadata = {
        "keywords": ["microsoft", "graph", "connection", "oauth"],
        "frontend_renderer": "microsoft_graph_connection",
        "connection_kind": "microsoft_graph",
    }

    inputs = [
        ConnectionInput(
            name="connection_slot",
            display_name="Microsoft Connection",
            value=_DEFAULT_SLOT,
            options=[{"name": _DEFAULT_SLOT, "icon": "Microsoft", "link": ""}],
            helper_text="Connection slot/alias only; tokens stay in connector storage.",
            button_metadata={"variant": "primary", "icon": "Microsoft"},
        )
    ]
    outputs = [Output(display_name="JSON", name="data", method="build_connection")]

    def build_connection(self) -> Data:
        """Return the safe runtime connection contract for downstream Microsoft components."""
        connection_slot, safe_connection = self.extract_slot_and_connection(self.connection_slot)
        connection_data = safe_connection or {"connection_slot": connection_slot}

        legacy_connection_id = str(getattr(self, "connection_id", "") or "").strip()
        if safe_connection is None and legacy_connection_id and legacy_connection_id != _DEFAULT_SLOT:
            connection_data["connection_id"] = legacy_connection_id

        data = Data(data=connection_data)
        self.status = data
        return data

    @classmethod
    def extract_slot_and_connection(cls, raw_value: Any) -> tuple[str, dict[str, Any] | None]:
        """Extract a UI slot and optional sanitized connection from runtime input shapes."""
        normalized = cls._normalize_runtime_value(raw_value)

        if isinstance(normalized, Mapping):
            raw_slot = cls._string_or_none(normalized.get("connection_slot"))
            value_slot = cls._string_or_none(normalized.get("value"))
            connection = normalized.get("connection")

            if isinstance(connection, Mapping):
                safe_connection = cls.sanitize_connection_payload(connection)
                slot = cls._slot_from_values(safe_connection.get("connection_slot"), raw_slot, value_slot)
                safe_connection["connection_slot"] = slot
                return slot, safe_connection

            if any(field in normalized for field in _CONNECTION_ID_FIELDS):
                safe_connection = cls.sanitize_connection_payload(normalized)
                slot = cls._slot_from_values(safe_connection.get("connection_slot"), raw_slot, value_slot)
                safe_connection["connection_slot"] = slot
                return slot, safe_connection

            return cls._slot_from_values(raw_slot, value_slot), None

        return cls._slot_from_values(normalized), None

    @classmethod
    def _normalize_runtime_value(cls, raw_value: Any) -> Any:
        """Unwrap Data/JSON-like values and parse serialized JSON payloads when present."""
        if hasattr(raw_value, "data"):
            return cls._normalize_runtime_value(raw_value.data)

        if isinstance(raw_value, str):
            candidate = raw_value.strip()
            if candidate.startswith("{") and candidate.endswith("}"):
                try:
                    return cls._normalize_runtime_value(json.loads(candidate))
                except json.JSONDecodeError:
                    return raw_value

        return raw_value

    @staticmethod
    def _string_or_none(value: Any) -> str | None:
        if value is None:
            return None
        candidate = str(value).strip()
        return candidate or None

    @classmethod
    def _slot_from_values(cls, *values: Any) -> str:
        for value in values:
            candidate = cls._string_or_none(value)
            if candidate:
                return candidate
        return _DEFAULT_SLOT

    @staticmethod
    def _contains_bearer_token(value: Any) -> bool:
        return isinstance(value, str) and ("Bearer " in value or "bearer " in value)

    @classmethod
    def sanitize_connection_payload(cls, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Keep only frontend-safe Microsoft connection response fields."""
        return {
            key: value
            for key, value in payload.items()
            if key in _ALLOWED_CONNECTION_FIELDS and not cls._contains_bearer_token(value)
        }


class MicrosoftConnectorServiceInfo(Component):
    display_name = "Microsoft Connector Service"
    name = "MicrosoftConnectorServiceInfo"
    icon = "Microsoft"
    description = "Static Microsoft Bundle metadata. Use Microsoft Graph Connection for flow connections."
    documentation = "docs/docs/Components/microsoft-connector-service.md"
    hidden = True
    internal = True
    legacy = True
    replacement = ["MicrosoftGraphConnection"]

    inputs = []
    outputs = [Output(display_name="Bundle Info", name="data", method="build_info")]

    def build_info(self) -> Data:
        """Return static Microsoft bundle information without connector runtime state."""
        bundle_info = {
            "bundle": "Microsoft",
            "category": "microsoft",
            "connector_service": "Microsoft Graph Connector Service",
            "route_base": "/api/v1/microsoft",
            "status": "metadata",
            "connection_component": "MicrosoftGraphConnection",
            "applications": [
                "outlook_mail",
                "calendar",
                "sharepoint",
                "teams",
                "excel",
                "todo",
                "onedrive",
                "planner",
                "onenote",
                "bookings",
                "powerpoint",
                "powerbi",
                "fabric",
                "dataverse",
                "dynamics",
            ],
            "rules": [
                "Application components must live under src/lfx/src/lfx/components/microsoft/<application>/",
                "Application components must use MicrosoftConnectorClient",
                "Application components must not handle OAuth, tokens, or direct Microsoft API calls",
            ],
        }
        data = Data(data=bundle_info)
        self.status = data
        return data
