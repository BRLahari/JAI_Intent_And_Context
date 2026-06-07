"""Live Microsoft Graph adapter for registered connector operations."""

from __future__ import annotations

import base64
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
)
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings

if TYPE_CHECKING:
    from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
    from lfx.components.microsoft.connector_service.registry.operation_spec import OperationSpec


_GRAPH_BASE_URL = "https://graph.microsoft.com/v1.0"
_HTTP_TOO_MANY_REQUESTS = 429
_REQUEST_ID_HEADERS = ("request-id", "client-request-id")


@dataclass(frozen=True)
class _GraphRequest:
    method: str
    path: str
    params: Mapping[str, Any] | None = None


_GraphRequestBuilder = Callable[[Mapping[str, Any]], _GraphRequest]
_GraphResultBuilder = Callable[[Any], dict[str, Any]]


@dataclass(frozen=True)
class _GraphOperation:
    build_request: _GraphRequestBuilder
    build_result: _GraphResultBuilder


def _segment(value: Any) -> str:
    """Return one URL path segment without allowing caller-controlled path traversal."""
    return quote(str(value), safe="")


def _optional_params(payload: Mapping[str, Any], *fields: str) -> dict[str, Any]:
    """Build a Microsoft Graph query mapping from allowed registry fields only."""
    graph_param_names = {"top": "$top", "filter": "$filter", "select": "$select"}
    return {
        graph_param_names.get(field, field): payload[field]
        for field in fields
        if payload.get(field) not in (None, "")
    }


def _get_value_collection(data: Any) -> list[Any]:
    if isinstance(data, Mapping):
        value = data.get("value", [])
        return value if isinstance(value, list) else []
    return []


def _me_result(data: Any) -> dict[str, Any]:
    if not isinstance(data, Mapping):
        return {"id": None, "displayName": None, "mail": None, "userPrincipalName": None}
    return {
        "id": data.get("id"),
        "displayName": data.get("displayName"),
        "mail": data.get("mail"),
        "userPrincipalName": data.get("userPrincipalName"),
    }


def _collection_result(field: str) -> _GraphResultBuilder:
    def build(data: Any) -> dict[str, Any]:
        return {field: _get_value_collection(data)}

    return build


def _object_result(field: str) -> _GraphResultBuilder:
    def build(data: Any) -> dict[str, Any]:
        return {field: dict(data) if isinstance(data, Mapping) else data}

    return build


def _mail_messages_list_request(payload: Mapping[str, Any]) -> _GraphRequest:
    folder_id = payload.get("folder_id")
    path = f"/me/mailFolders/{_segment(folder_id)}/messages" if folder_id else "/me/messages"
    params = _optional_params(payload, "top", "select")
    if payload.get("query") not in (None, ""):
        params["$search"] = str(payload["query"])
    return _GraphRequest("GET", path, params)


def _mail_message_get_request(payload: Mapping[str, Any]) -> _GraphRequest:
    return _GraphRequest(
        "GET",
        f"/me/messages/{_segment(payload.get('message_id'))}",
        _optional_params(payload, "select"),
    )


def _calendar_events_list_request(payload: Mapping[str, Any]) -> _GraphRequest:
    calendar_id = payload.get("calendar_id")
    path = f"/me/calendars/{_segment(calendar_id)}/events" if calendar_id else "/me/events"
    return _GraphRequest("GET", path, _optional_params(payload, "top", "start", "end"))


def _calendar_event_get_request(payload: Mapping[str, Any]) -> _GraphRequest:
    calendar_id = payload.get("calendar_id")
    event_id = _segment(payload.get("event_id"))
    path = f"/me/calendars/{_segment(calendar_id)}/events/{event_id}" if calendar_id else f"/me/events/{event_id}"
    return _GraphRequest("GET", path)


def _drive_files_list_request(payload: Mapping[str, Any]) -> _GraphRequest:
    drive_id = payload.get("drive_id")
    folder_id = payload.get("folder_id")
    if drive_id and folder_id:
        path = f"/drives/{_segment(drive_id)}/items/{_segment(folder_id)}/children"
    else:
        path = "/me/drive/root/children"
    return _GraphRequest("GET", path, _optional_params(payload, "top"))


def _drive_file_metadata_request(payload: Mapping[str, Any]) -> _GraphRequest:
    drive_id = payload.get("drive_id")
    item_id = payload.get("item_id") or payload.get("file_id")
    path = (
        f"/drives/{_segment(drive_id)}/items/{_segment(item_id)}"
        if drive_id
        else f"/me/drive/items/{_segment(item_id)}"
    )
    return _GraphRequest("GET", path)


def _drive_file_content_request(payload: Mapping[str, Any]) -> _GraphRequest:
    drive_id = payload.get("drive_id")
    item_id = payload.get("item_id") or payload.get("file_id")
    path = (
        f"/drives/{_segment(drive_id)}/items/{_segment(item_id)}/content"
        if drive_id
        else f"/me/drive/items/{_segment(item_id)}/content"
    )
    return _GraphRequest("GET", path)


def _me_request(payload: Mapping[str, Any]) -> _GraphRequest:
    del payload
    return _GraphRequest("GET", "/me")


def _sharepoint_sites_list_request(payload: Mapping[str, Any]) -> _GraphRequest:
    params = _optional_params(payload, "top")
    if payload.get("query") not in (None, ""):
        params["search"] = payload["query"]
    return _GraphRequest("GET", "/sites", params)


def _planner_tasks_list_request(payload: Mapping[str, Any]) -> _GraphRequest:
    if payload.get("bucket_id"):
        path = f"/planner/buckets/{_segment(payload.get('bucket_id'))}/tasks"
    else:
        path = f"/planner/plans/{_segment(payload.get('plan_id'))}/tasks"
    return _GraphRequest("GET", path, _optional_params(payload, "top"))


_GRAPH_OPERATIONS: Mapping[str, _GraphOperation] = {
    "graph.me.get": _GraphOperation(_me_request, _me_result),
    "graph.users.list": _GraphOperation(
        lambda payload: _GraphRequest("GET", "/users", _optional_params(payload, "top", "filter", "select")),
        _collection_result("users"),
    ),
    "outlook.search_emails": _GraphOperation(_mail_messages_list_request, _collection_result("messages")),
    "outlook.read_email": _GraphOperation(_mail_message_get_request, _object_result("message")),
    "outlook.read_email_thread": _GraphOperation(
        _mail_message_get_request,
        lambda data: {"messages": [dict(data)] if isinstance(data, Mapping) else []},
    ),
    "calendar.list_events": _GraphOperation(_calendar_events_list_request, _collection_result("events")),
    "calendar.get_event": _GraphOperation(_calendar_event_get_request, _object_result("event")),
    "onedrive.list_folder": _GraphOperation(_drive_files_list_request, _collection_result("items")),
    "onedrive.read_file": _GraphOperation(_drive_file_metadata_request, _object_result("file")),
    "teams.list_teams": _GraphOperation(
        lambda payload: _GraphRequest("GET", "/me/joinedTeams", _optional_params(payload, "top", "filter")),
        _collection_result("teams"),
    ),
    "teams.list_channels": _GraphOperation(
        lambda payload: _GraphRequest("GET", f"/teams/{_segment(payload.get('team_id'))}/channels"),
        _collection_result("channels"),
    ),
    "sharepoint.list_sites": _GraphOperation(_sharepoint_sites_list_request, _collection_result("sites")),
    "sharepoint.list_drives": _GraphOperation(
        lambda payload: _GraphRequest("GET", f"/sites/{_segment(payload.get('site_id'))}/drives"),
        _collection_result("drives"),
    ),
    "todo.list_task_lists": _GraphOperation(
        lambda payload: _GraphRequest("GET", "/me/todo/lists", _optional_params(payload, "top")),
        _collection_result("task_lists"),
    ),
    "todo.list_tasks": _GraphOperation(
        lambda payload: _GraphRequest(
            "GET",
            f"/me/todo/lists/{_segment(payload.get('list_id') or payload.get('task_list_id'))}/tasks",
            _optional_params(payload, "top"),
        ),
        _collection_result("tasks"),
    ),
    "planner.list_plans": _GraphOperation(
        lambda payload: _GraphRequest(
            "GET",
            f"/groups/{_segment(payload.get('group_id'))}/planner/plans",
            _optional_params(payload, "top"),
        ),
        _collection_result("plans"),
    ),
    "planner.list_buckets": _GraphOperation(
        lambda payload: _GraphRequest("GET", f"/planner/plans/{_segment(payload.get('plan_id'))}/buckets"),
        _collection_result("buckets"),
    ),
    "planner.list_tasks": _GraphOperation(_planner_tasks_list_request, _collection_result("tasks")),
}


class MicrosoftGraphAdapter(BaseMicrosoftAdapter):
    """Execute the implemented read-only Microsoft Graph operation mappings.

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
        """Execute a registered Microsoft Graph operation with a bearer token."""
        if operation_spec.operation in {"onedrive.download_file", "onedrive.read_file"}:
            return await self._download_drive_file(operation_spec.operation, invoke_request.payload, access_token)

        operation = _GRAPH_OPERATIONS.get(operation_spec.operation)
        if operation is None:
            raise MicrosoftAdapterError.operation_not_implemented(operation_spec.operation)

        graph_request = operation.build_request(invoke_request.payload)
        response = await self._send(operation_spec.operation, graph_request, access_token)
        return operation.build_result(response.json())

    async def _download_drive_file(
        self,
        operation: str,
        payload: Mapping[str, Any],
        access_token: str,
    ) -> dict[str, Any]:
        """Download file metadata and content through fixed Graph drive mappings."""
        metadata_response = await self._send(operation, _drive_file_metadata_request(payload), access_token)
        content_response = await self._send(operation, _drive_file_content_request(payload), access_token)
        content = base64.b64encode(content_response.content).decode("ascii")
        content_type = content_response.headers.get("content-type")
        metadata = metadata_response.json()
        safe_metadata = dict(metadata) if isinstance(metadata, Mapping) else {"value": metadata}
        safe_metadata.update(
            {
                "content_encoding": "base64",
                "content_type": content_type,
                "content_length": len(content_response.content),
            }
        )
        if operation == "onedrive.read_file":
            return {"file": safe_metadata, "content": content}
        return {"content": content, "metadata": safe_metadata}

    async def _send(self, operation: str, graph_request: _GraphRequest, access_token: str) -> httpx.Response:
        settings = MicrosoftConnectorSettings()
        headers = {"Authorization": f"Bearer {access_token}"}
        try:
            async with httpx.AsyncClient(
                base_url=_GRAPH_BASE_URL,
                timeout=settings.http_timeout_seconds,
            ) as client:
                response = await client.request(
                    graph_request.method,
                    graph_request.path,
                    params=dict(graph_request.params or {}),
                    headers=headers,
                )
        except httpx.HTTPError as exc:
            message = "Microsoft Graph request failed."
            raise MicrosoftAdapterError(
                message,
                code=MicrosoftErrorCode.MICROSOFT_API_ERROR,
                details=_http_error_details(operation, exc),
            ) from exc

        if response.status_code == _HTTP_TOO_MANY_REQUESTS:
            raise RateLimitError(details=_response_error_details(operation, response))
        if not response.is_success:
            message = "Microsoft Graph request failed."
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


__all__ = ["MicrosoftGraphAdapter"]
