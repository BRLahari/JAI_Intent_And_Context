"""Deterministic mock adapter for registered Microsoft connector operations."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from lfx.components.microsoft.connector_service.adapters.base import BaseMicrosoftAdapter
from lfx.components.microsoft.connector_service.registry.operations import OPERATION_SPECS, get_operation_spec

if TYPE_CHECKING:
    from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
    from lfx.components.microsoft.connector_service.registry.operation_spec import OperationSpec

_COLLECTION_FIELDS = {
    "users",
    "messages",
    "events",
    "files",
    "workspaces",
    "reports",
    "datasets",
    "items",
    "tables",
    "rows",
}
_OBJECT_FIELDS = {"message", "event", "file", "item", "row"}
_ID_FIELDS = {"message_id", "refresh_id", "export_id"}
_BOOLEAN_SUCCESS_FIELDS = {"deleted", "success"}
_FIELD_ID_PREFIXES = {
    "users": "user",
    "messages": "message",
    "events": "event",
    "files": "file",
    "workspaces": "workspace",
    "reports": "report",
    "datasets": "dataset",
    "items": "item",
    "tables": "table",
    "rows": "row",
    "message": "message",
    "event": "event",
    "file": "file",
    "item": "item",
    "row": "row",
    "message_id": "message",
    "refresh_id": "refresh",
    "export_id": "export",
    "id": "user",
}


def get_mock_operation_spec(operation: str) -> OperationSpec:
    """Resolve a mockable operation from the authoritative registry."""
    return get_operation_spec(operation)


class MockMicrosoftAdapter(BaseMicrosoftAdapter):
    """Generate deterministic mock results for registered Microsoft operations.

    The returned mapping is intentionally limited to ``operation_spec.response_fields`` so mock responses
    cannot introduce result top-level fields outside the Phase 1/2/3 response contract.
    """

    async def execute(
        self,
        operation_spec: OperationSpec,
        invoke_request: MicrosoftInvokeRequest,
        access_token: str,
    ) -> dict[str, Any]:
        """Return a deterministic mock response for ``operation_spec`` and ignore ``access_token``."""
        del access_token
        return {
            field: self._value_for_field(field, operation_spec, invoke_request)
            for field in operation_spec.response_fields
        }

    def _value_for_field(
        self,
        field: str,
        operation_spec: OperationSpec,
        invoke_request: MicrosoftInvokeRequest,
    ) -> Any:
        if operation_spec.operation == "graph.me.get":
            return _mock_me_profile(operation_spec, invoke_request)[field]
        if field in _COLLECTION_FIELDS:
            return [_mock_resource(field, operation_spec, invoke_request)]
        if field in _OBJECT_FIELDS:
            return _mock_resource(field, operation_spec, invoke_request)
        if field in _BOOLEAN_SUCCESS_FIELDS:
            return True
        if field in _ID_FIELDS or field.endswith("_id"):
            return _mock_id(_FIELD_ID_PREFIXES.get(field, field.removesuffix("_id")), operation_spec, invoke_request)
        if field == "content":
            return f"Mock content for {operation_spec.operation}"
        if field == "metadata":
            return {"id": _mock_id("metadata", operation_spec, invoke_request), "name": "Mock metadata"}
        if field == "status":
            return "succeeded"
        return f"mock-{field}-{_digest(operation_spec, invoke_request)}"


def build_mock_adapter_registry() -> dict[str, MockMicrosoftAdapter]:
    """Return one mock adapter instance per registered operation name."""
    return {operation_spec.operation: MockMicrosoftAdapter() for operation_spec in OPERATION_SPECS}


def _mock_me_profile(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, str]:
    user_id = _mock_id("user", operation_spec, invoke_request)
    return {
        "id": user_id,
        "displayName": "Mock Microsoft User",
        "mail": f"{user_id}@example.invalid",
        "userPrincipalName": f"{user_id}@example.invalid",
    }


def _mock_resource(field: str, operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    singular = field.removesuffix("s")
    prefix = _FIELD_ID_PREFIXES.get(field, singular)
    resource_id = _mock_id(prefix, operation_spec, invoke_request)
    resource: dict[str, Any] = {"id": resource_id, "displayName": f"Mock {singular.replace('_', ' ').title()}"}

    if field in {"message", "messages"}:
        resource.update({"subject": "Mock message", "bodyPreview": "Deterministic mock message body."})
    elif field in {"event", "events"}:
        resource.update({"subject": "Mock event", "location": {"displayName": "Mock location"}})
    elif field in {"file", "files"}:
        resource.update({"name": "mock-file.txt", "size": 128})
    elif field in {"workspace", "workspaces"}:
        resource.update({"name": "Mock workspace"})
    elif field in {"report", "reports"}:
        resource.update({"name": "Mock report"})
    elif field in {"dataset", "datasets"}:
        resource.update({"name": "Mock dataset"})
    elif field in {"item", "items"}:
        resource.update({
            "displayName": "Mock item",
            "type": _payload_value(invoke_request.payload, "type", "Mock.Item"),
        })
    elif field in {"table", "tables"}:
        resource.update({"name": _payload_value(invoke_request.payload, "table", "mock_table")})
    elif field in {"row", "rows"}:
        resource.update({"table": _payload_value(invoke_request.payload, "table", "mock_table"), "values": {}})

    return resource


def _mock_id(prefix: str, operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> str:
    return f"mock-{prefix}-{_digest(operation_spec, invoke_request)}"


def _digest(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> str:
    payload_ids = _stable_payload_ids(invoke_request.payload)
    material = {"operation": operation_spec.operation, "payload_ids": payload_ids}
    serialized = json.dumps(material, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(serialized.encode()).hexdigest()[:12]


def _stable_payload_ids(payload: Mapping[str, Any]) -> dict[str, Any]:
    return {key: _normalize_stable_value(value) for key, value in sorted(payload.items()) if _is_stable_id_key(key)}


def _is_stable_id_key(key: str) -> bool:
    normalized = key.lower().replace("-", "_")
    return normalized == "id" or normalized.endswith("_id")


def _normalize_stable_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): _normalize_stable_value(nested)
            for key, nested in sorted(value.items(), key=lambda item: str(item[0]))
        }
    if isinstance(value, list):
        return [_normalize_stable_value(item) for item in value]
    if isinstance(value, tuple):
        return [_normalize_stable_value(item) for item in value]
    return value


def _payload_value(payload: Mapping[str, Any], key: str, default: str) -> Any:
    value = payload.get(key)
    return default if value in (None, "") else value


__all__ = ["MockMicrosoftAdapter", "build_mock_adapter_registry", "get_mock_operation_spec"]
