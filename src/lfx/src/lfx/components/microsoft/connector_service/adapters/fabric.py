"""Live Microsoft Fabric REST adapter for registered connector operations."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

import httpx

from lfx.components.microsoft._shared.errors import MicrosoftErrorCode
from lfx.components.microsoft.connector_service.adapters.base import (
    BaseMicrosoftAdapter,
    MicrosoftAdapterError,
    RateLimitError,
    require_field,
)
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings

if TYPE_CHECKING:
    from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
    from lfx.components.microsoft.connector_service.registry.operation_spec import OperationSpec


WORKSPACE_HINT = "Call fabric.list_workspaces to get one."
ITEM_HINT = "Call fabric.list_items to get one."
_FABRIC_BASE_URL = "https://api.fabric.microsoft.com/v1"
_HTTP_TOO_MANY_REQUESTS = 429
_REQUEST_ID_HEADERS = ("request-id", "client-request-id", "x-ms-request-id", "x-ms-correlation-id")

_SECRET_NAME_FRAGMENTS = ("token", "secret", "password", "authorization", "api_key", "client_secret")


@dataclass(frozen=True)
class _FabricRequest:
    method: str
    path: str
    params: Mapping[str, Any] | None = None
    json: Mapping[str, Any] | None = None


_FabricRequestBuilder = Callable[[Mapping[str, Any]], _FabricRequest]
_FabricResultBuilder = Callable[[httpx.Response], dict[str, Any]]


@dataclass(frozen=True)
class _FabricOperation:
    build_request: _FabricRequestBuilder
    build_result: _FabricResultBuilder
    # Names the result collection that an advertised ``top`` should truncate. Fabric
    # cannot page by row count server-side, so honouring the field at all means doing it
    # here -- and advertising a field that nothing reads is how a limit gets silently
    # ignored.
    limit_field: str | None = None


def _segment(value: Any) -> str:
    """Return one URL path segment without allowing caller-controlled path traversal."""
    return quote(str(value), safe="")


def _optional_params(payload: Mapping[str, Any], *fields: str) -> dict[str, Any]:
    """Build Fabric query params from allow-listed registry fields only."""
    return {field: payload[field] for field in fields if payload.get(field) not in (None, "")}


def _item_create_body(payload: Mapping[str, Any]) -> dict[str, Any]:
    body = {"displayName": payload.get("display_name"), "type": payload.get("type")}
    if payload.get("definition") not in (None, ""):
        body["definition"] = payload["definition"]
    return {key: value for key, value in body.items() if value not in (None, "")}


def _get_value_collection(data: Any) -> list[Any]:
    if isinstance(data, Mapping):
        value = data.get("value", [])
        return value if isinstance(value, list) else []
    return []


def _json_or_empty(response: httpx.Response) -> Any:
    if not response.content:
        return {}
    try:
        return response.json()
    except ValueError:
        return {}


def _collection_result(field: str) -> _FabricResultBuilder:
    def build(response: httpx.Response) -> dict[str, Any]:
        return {field: _get_value_collection(_json_or_empty(response))}

    return build


def _item_result(response: httpx.Response) -> dict[str, Any]:
    body = _json_or_empty(response)
    if isinstance(body, Mapping) and body:
        return {"item": dict(body)}
    return {
        "item": {
            "operation_id": _operation_id(response),
            "status": "accepted" if response.status_code == httpx.codes.ACCEPTED else "created",
        }
    }


def _delete_result(response: httpx.Response) -> dict[str, Any]:
    del response
    return {"deleted": True}


def _operation_id(response: httpx.Response) -> str | None:
    for header in ("x-ms-operation-id", "x-ms-request-id", "request-id", "location"):
        value = response.headers.get(header)
        if value:
            return value.rsplit("/", maxsplit=1)[-1]
    return None


def _items_list_request(payload: Mapping[str, Any]) -> _FabricRequest:
    workspace = require_field(payload, "workspace_id", "fabric.list_items", hint=WORKSPACE_HINT)
    return _FabricRequest("GET", f"/workspaces/{_segment(workspace)}/items", _optional_params(payload, "type"))


def _items_create_request(payload: Mapping[str, Any]) -> _FabricRequest:
    return _FabricRequest(
        "POST", f"/workspaces/{_segment(payload.get('workspace_id'))}/items", json=_item_create_body(payload)
    )


def _item_definition_request(payload: Mapping[str, Any]) -> _FabricRequest:
    workspace = require_field(payload, "workspace_id", "fabric.get_item_definition", hint=WORKSPACE_HINT)
    item = require_field(payload, "item_id", "fabric.get_item_definition", hint=ITEM_HINT)
    return _FabricRequest("POST", f"/workspaces/{_segment(workspace)}/items/{_segment(item)}/getDefinition")


def _sanitize_definition(value: Any) -> Any:
    if isinstance(value, Mapping):
        sanitized = {}
        for key, item in value.items():
            if any(part in str(key).lower() for part in _SECRET_NAME_FRAGMENTS):
                sanitized[key] = "[REDACTED]"
            else:
                sanitized[key] = _sanitize_definition(item)
        return sanitized
    if isinstance(value, list):
        return [_sanitize_definition(item) for item in value]
    return value


def _definition_result(response: httpx.Response) -> dict[str, Any]:
    # Fabric item definitions can include embedded connection material; redact by key before returning to flows.
    return {"definition": _sanitize_definition(_json_or_empty(response))}


def _warehouse_query_request(payload: Mapping[str, Any]) -> _FabricRequest:
    # SQL text is confined to this fixed Warehouse query endpoint and is not copied into adapter errors.
    workspace = require_field(payload, "workspace_id", "fabric.query_warehouse", hint=WORKSPACE_HINT)
    warehouse = require_field(payload, "warehouse_id", "fabric.query_warehouse", hint=ITEM_HINT)
    return _FabricRequest(
        "POST",
        f"/workspaces/{_segment(workspace)}/warehouses/{_segment(warehouse)}/query",
        json={"query": str(payload.get("query") or "")},
    )


def _query_result(response: httpx.Response) -> dict[str, Any]:
    body = _json_or_empty(response)
    return {"results": body.get("results", body) if isinstance(body, Mapping) else body}


def _items_delete_request(payload: Mapping[str, Any]) -> _FabricRequest:
    return _FabricRequest(
        "DELETE", f"/workspaces/{_segment(payload.get('workspace_id'))}/items/{_segment(payload.get('item_id'))}"
    )


def _operation_status_request(payload: Mapping[str, Any]) -> _FabricRequest:
    operation_id = require_field(
        payload, "operation_id", "fabric.get_operation_status", hint="It is returned by fabric.run_pipeline."
    )
    return _FabricRequest("GET", f"/operations/{_segment(operation_id)}")


def _pipeline_run_request(payload: Mapping[str, Any]) -> _FabricRequest:
    parameters = payload.get("parameters")
    body = {"executionData": {"parameters": parameters}} if isinstance(parameters, Mapping) else {}
    workspace = require_field(payload, "workspace_id", "fabric.run_pipeline", hint=WORKSPACE_HINT)
    pipeline = require_field(payload, "pipeline_id", "fabric.run_pipeline", hint=ITEM_HINT)
    return _FabricRequest(
        "POST",
        f"/workspaces/{_segment(workspace)}/items/{_segment(pipeline)}/jobs/instances",
        params={"jobType": "Pipeline"},
        json=body,
    )


def _status_result(response: httpx.Response) -> dict[str, Any]:
    body = _json_or_empty(response)
    if isinstance(body, Mapping) and body:
        return {"status": dict(body)}
    return {"status": {"operation_id": _operation_id(response)}}


def _pipeline_run_result(response: httpx.Response) -> dict[str, Any]:
    return {
        "operation_id": _operation_id(response),
        "status": "accepted" if response.status_code == httpx.codes.ACCEPTED else "started",
    }


def _positive_limit(value: Any) -> int | None:
    """Interpret an advertised ``top`` as a row limit, ignoring values that are not one."""
    try:
        limit = int(value)
    except (TypeError, ValueError):
        return None
    return limit if limit > 0 else None


def _apply_limit(result: dict[str, Any], limit_field: str | None, top: Any) -> dict[str, Any]:
    """Truncate ``limit_field`` to ``top`` rows when both are present."""
    limit = _positive_limit(top)
    if limit_field is None or limit is None:
        return result
    rows = result.get(limit_field)
    if isinstance(rows, list):
        result[limit_field] = rows[:limit]
    return result


def _workspaces_list_request(payload: Mapping[str, Any]) -> _FabricRequest:
    # Fabric's list endpoints page with a continuationToken and reject OData "$top", so
    # the advertised limit cannot be pushed down. It was previously discarded outright
    # (``del payload``), which meant "show me 5 workspaces" listed all of them; it is now
    # applied to the response instead. Same shape as teams.list_teams.
    del payload
    return _FabricRequest("GET", "/workspaces")


_FABRIC_OPERATIONS: Mapping[str, _FabricOperation] = {
    "fabric.list_workspaces": _FabricOperation(
        _workspaces_list_request, _collection_result("workspaces"), limit_field="workspaces"
    ),
    "fabric.list_items": _FabricOperation(_items_list_request, _collection_result("items")),
    "fabric.get_item_definition": _FabricOperation(_item_definition_request, _definition_result),
    "fabric.get_operation_status": _FabricOperation(_operation_status_request, _status_result),
    "fabric.run_pipeline": _FabricOperation(_pipeline_run_request, _pipeline_run_result),
    "fabric.query_warehouse": _FabricOperation(_warehouse_query_request, _query_result),
}


class FabricAdapter(BaseMicrosoftAdapter):
    """Execute implemented Microsoft Fabric REST operation mappings.

    Request targets are selected exclusively from the internal operation mapping.
    Caller-provided payload fields named ``url``, ``path``, or ``endpoint`` are
    never used to construct the request destination.
    """

    async def execute(
        self,
        operation_spec: OperationSpec,
        invoke_request: MicrosoftInvokeRequest,
        access_token: str,
    ) -> dict[str, Any]:
        """Execute a registered Fabric REST operation with a bearer token."""
        operation = _FABRIC_OPERATIONS.get(operation_spec.operation)
        if operation is None:
            raise MicrosoftAdapterError.operation_not_implemented(operation_spec.operation)

        fabric_request = operation.build_request(invoke_request.payload)
        response = await self._send(operation_spec.operation, fabric_request, access_token)
        result = operation.build_result(response)
        return _apply_limit(result, operation.limit_field, invoke_request.payload.get("top"))

    async def _send(self, operation: str, fabric_request: _FabricRequest, access_token: str) -> httpx.Response:
        settings = MicrosoftConnectorSettings()
        headers = {"Authorization": f"Bearer {access_token}"}
        try:
            async with httpx.AsyncClient(
                base_url=_FABRIC_BASE_URL,
                timeout=settings.http_timeout_seconds,
            ) as client:
                response = await client.request(
                    fabric_request.method,
                    fabric_request.path,
                    params=dict(fabric_request.params or {}),
                    # Only send a body when there is one; an empty ``{}`` still sets
                    # Content-Type: application/json and a body on a GET. Same fix as
                    # Power BI and Dataverse.
                    json=dict(fabric_request.json) if fabric_request.json else None,
                    headers=headers,
                )
        except httpx.HTTPError as exc:
            message = "Microsoft Fabric REST request failed."
            raise MicrosoftAdapterError(
                message,
                code=MicrosoftErrorCode.MICROSOFT_API_ERROR,
                details=_http_error_details(operation, exc),
            ) from exc

        if response.status_code == _HTTP_TOO_MANY_REQUESTS:
            raise RateLimitError(details=_response_error_details(operation, response))
        if not response.is_success:
            message = "Microsoft Fabric REST request failed."
            raise MicrosoftAdapterError(
                message,
                code=MicrosoftErrorCode.MICROSOFT_API_ERROR,
                details=_response_error_details(operation, response),
            )
        return response


def _http_error_details(operation: str, exc: httpx.HTTPError) -> dict[str, Any]:
    response = getattr(exc, "response", None)
    if isinstance(response, httpx.Response):
        return _response_error_details(operation, response)
    return {"operation": operation}


def _response_error_details(operation: str, response: httpx.Response) -> dict[str, Any]:
    details: dict[str, Any] = {"operation": operation, "status_code": response.status_code}
    for header in _REQUEST_ID_HEADERS:
        value = response.headers.get(header)
        if value:
            details[header.replace("-", "_")] = value
    if not {"request_id", "client_request_id"}.issubset(details):
        _add_request_ids_from_body(details, response)
    return details


def _add_request_ids_from_body(details: dict[str, Any], response: httpx.Response) -> None:
    try:
        body = response.json()
    except ValueError:
        return
    if not isinstance(body, Mapping):
        return
    error = body.get("error")
    if not isinstance(error, Mapping):
        return
    more_details = error.get("moreDetails")
    sources: list[Mapping[str, Any]] = [error]
    if isinstance(more_details, list):
        sources.extend(item for item in more_details if isinstance(item, Mapping))
    for source in sources:
        request_id = source.get("request-id") or source.get("request_id")
        client_request_id = source.get("client-request-id") or source.get("client_request_id")
        if request_id and "request_id" not in details:
            details["request_id"] = str(request_id)
        if client_request_id and "client_request_id" not in details:
            details["client_request_id"] = str(client_request_id)


__all__ = ["FabricAdapter"]
