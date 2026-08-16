"""Live Power BI REST adapter for registered connector operations."""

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


REPORT_HINT = "Call powerbi.list_reports to get one."
DATASET_HINT = "Call powerbi.list_datasets to get one."
_POWERBI_BASE_URL = "https://api.powerbi.com/v1.0/myorg"
_HTTP_TOO_MANY_REQUESTS = 429
_REQUEST_ID_HEADERS = ("request-id", "client-request-id", "x-ms-request-id", "x-ms-correlation-id")


@dataclass(frozen=True)
class _PowerBIRequest:
    method: str
    path: str
    params: Mapping[str, Any] | None = None
    json: Mapping[str, Any] | None = None


_PowerBIRequestBuilder = Callable[[Mapping[str, Any]], _PowerBIRequest]
_PowerBIResultBuilder = Callable[[httpx.Response], dict[str, Any]]


@dataclass(frozen=True)
class _PowerBIOperation:
    build_request: _PowerBIRequestBuilder
    build_result: _PowerBIResultBuilder


def _segment(value: Any) -> str:
    """Return one URL path segment without allowing caller-controlled path traversal."""
    return quote(str(value), safe="")


# Power BI's REST surface is OData, so paging and filtering are "$top"/"$filter". The
# registry advertises them without the "$", and forwarding the bare names sent Power BI a
# parameter it does not recognise and silently drops -- so "list my first 5 workspaces"
# returned every workspace and the model reported the first five as if that were all.
_POWERBI_QUERY_NAMES = {"top": "$top", "filter": "$filter", "skip": "$skip"}


def _optional_params(payload: Mapping[str, Any], *fields: str) -> dict[str, Any]:
    """Build Power BI query params from allow-listed registry fields only."""
    return {
        _POWERBI_QUERY_NAMES.get(field, field): payload[field]
        for field in fields
        if payload.get(field) not in (None, "")
    }


def _optional_json(payload: Mapping[str, Any], *fields: str) -> dict[str, Any]:
    """Build a JSON body from allow-listed registry fields only."""
    powerbi_body_names = {"notify_option": "notifyOption"}
    return {
        powerbi_body_names.get(field, field): payload[field] for field in fields if payload.get(field) not in (None, "")
    }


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


def _collection_result(field: str) -> _PowerBIResultBuilder:
    def build(response: httpx.Response) -> dict[str, Any]:
        return {field: _get_value_collection(_json_or_empty(response))}

    return build


def _operation_id(response: httpx.Response, *body_fields: str) -> str | None:
    body = _json_or_empty(response)
    if isinstance(body, Mapping):
        for field in body_fields:
            value = body.get(field)
            if value:
                return str(value)
    for header in ("x-ms-request-id", "request-id", "location"):
        value = response.headers.get(header)
        if value:
            return value.rsplit("/", maxsplit=1)[-1]
    return None


def _refresh_result(response: httpx.Response) -> dict[str, Any]:
    body = _json_or_empty(response)
    status = body.get("status") if isinstance(body, Mapping) else None
    return {"refresh_id": _operation_id(response, "id", "refreshId"), "status": status or "requested"}


def _export_result(response: httpx.Response) -> dict[str, Any]:
    body = _json_or_empty(response)
    status = body.get("status") if isinstance(body, Mapping) else None
    return {"export_id": _operation_id(response, "id", "exportId"), "status": status or "started"}


def _workspace_path(payload: Mapping[str, Any]) -> str:
    workspace_id = payload.get("workspace_id")
    return f"/groups/{_segment(workspace_id)}" if workspace_id else ""


def _reports_list_request(payload: Mapping[str, Any]) -> _PowerBIRequest:
    return _PowerBIRequest("GET", f"{_workspace_path(payload)}/reports")


def _datasets_list_request(payload: Mapping[str, Any]) -> _PowerBIRequest:
    return _PowerBIRequest("GET", f"{_workspace_path(payload)}/datasets")


def _report_metadata_request(payload: Mapping[str, Any]) -> _PowerBIRequest:
    report_id = require_field(payload, "report_id", "powerbi.get_report_metadata", hint=REPORT_HINT)
    return _PowerBIRequest("GET", f"{_workspace_path(payload)}/reports/{_segment(report_id)}")


def _report_result(response: httpx.Response) -> dict[str, Any]:
    body = _json_or_empty(response)
    return {"report": dict(body) if isinstance(body, Mapping) else {}}


def _dataset_query_request(payload: Mapping[str, Any]) -> _PowerBIRequest:
    # Query text is only forwarded in the request body to the fixed executeQueries mapping; it is never logged here.
    dataset_id = require_field(payload, "dataset_id", "powerbi.query_dataset", hint=DATASET_HINT)
    query = payload.get("query")
    queries = query if isinstance(query, list) else [{"query": str(query or "")}]
    # A dataset in the caller's own "My workspace" has no group id, and list_datasets
    # returns dataset ids without one. Hardcoding /groups/ built "/groups/None/..." for
    # exactly the datasets a personal user is most likely to ask about.
    return _PowerBIRequest(
        "POST",
        f"{_workspace_path(payload)}/datasets/{_segment(dataset_id)}/executeQueries",
        json={"queries": queries},
    )


def _query_result(response: httpx.Response) -> dict[str, Any]:
    body = _json_or_empty(response)
    return {"results": body.get("results", []) if isinstance(body, Mapping) else []}


def _dataset_refresh_request(payload: Mapping[str, Any]) -> _PowerBIRequest:
    dataset_id = require_field(payload, "dataset_id", "powerbi.refresh_dataset", hint=DATASET_HINT)
    return _PowerBIRequest(
        "POST",
        f"{_workspace_path(payload)}/datasets/{_segment(dataset_id)}/refreshes",
        json=_optional_json(payload, "notify_option"),
    )


def _report_export_request(payload: Mapping[str, Any]) -> _PowerBIRequest:
    return _PowerBIRequest(
        "POST",
        f"/groups/{_segment(payload.get('workspace_id'))}/reports/{_segment(payload.get('report_id'))}/ExportTo",
        json=_optional_json(payload, "format"),
    )


_POWERBI_OPERATIONS: Mapping[str, _PowerBIOperation] = {
    "powerbi.list_workspaces": _PowerBIOperation(
        lambda payload: _PowerBIRequest("GET", "/groups", _optional_params(payload, "top", "filter")),
        _collection_result("workspaces"),
    ),
    "powerbi.list_reports": _PowerBIOperation(_reports_list_request, _collection_result("reports")),
    "powerbi.list_datasets": _PowerBIOperation(_datasets_list_request, _collection_result("datasets")),
    "powerbi.query_dataset": _PowerBIOperation(_dataset_query_request, _query_result),
    "powerbi.get_report_metadata": _PowerBIOperation(_report_metadata_request, _report_result),
    "powerbi.refresh_dataset": _PowerBIOperation(_dataset_refresh_request, _refresh_result),
}


class PowerBIAdapter(BaseMicrosoftAdapter):
    """Execute implemented Power BI REST operation mappings.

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
        """Execute a registered Power BI REST operation with a bearer token."""
        operation = _POWERBI_OPERATIONS.get(operation_spec.operation)
        if operation is None:
            raise MicrosoftAdapterError.operation_not_implemented(operation_spec.operation)

        powerbi_request = operation.build_request(invoke_request.payload)
        response = await self._send(operation_spec.operation, powerbi_request, access_token)
        return operation.build_result(response)

    async def _send(self, operation: str, powerbi_request: _PowerBIRequest, access_token: str) -> httpx.Response:
        settings = MicrosoftConnectorSettings()
        headers = {"Authorization": f"Bearer {access_token}"}
        try:
            async with httpx.AsyncClient(
                base_url=_POWERBI_BASE_URL,
                timeout=settings.http_timeout_seconds,
            ) as client:
                response = await client.request(
                    powerbi_request.method,
                    powerbi_request.path,
                    params=dict(powerbi_request.params or {}),
                    # Only send a body when there is one. An empty ``{}`` still sets
                    # Content-Type: application/json and a request body on a GET, which
                    # Power BI's gateway answers with 404 -- an error that reads like a
                    # wrong URL rather than a malformed request.
                    json=dict(powerbi_request.json) if powerbi_request.json else None,
                    headers=headers,
                )
        except httpx.HTTPError as exc:
            message = "Power BI REST request failed."
            raise MicrosoftAdapterError(
                message,
                code=MicrosoftErrorCode.MICROSOFT_API_ERROR,
                details=_http_error_details(operation, exc),
            ) from exc

        if response.status_code == _HTTP_TOO_MANY_REQUESTS:
            raise RateLimitError(details=_response_error_details(operation, response))
        if not response.is_success:
            message = "Power BI REST request failed."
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
    inner_error = error.get("innerError") or error.get("innererror")
    for source in (error, inner_error):
        if not isinstance(source, Mapping):
            continue
        request_id = source.get("request-id") or source.get("request_id")
        client_request_id = source.get("client-request-id") or source.get("client_request_id")
        if request_id and "request_id" not in details:
            details["request_id"] = str(request_id)
        if client_request_id and "client_request_id" not in details:
            details["client_request_id"] = str(client_request_id)


__all__ = ["PowerBIAdapter"]
