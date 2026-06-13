"""Live Microsoft Graph adapter for registered connector operations."""

from __future__ import annotations

import base64
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, quote_plus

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
    body: Mapping[str, Any] | None = None


_GraphRequestBuilder = Callable[[Mapping[str, Any]], _GraphRequest]
_GraphResultBuilder = Callable[[Any], dict[str, Any]]


@dataclass(frozen=True)
class _UploadSessionOperation:
    pass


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
        graph_param_names.get(field, field): payload[field] for field in fields if payload.get(field) not in (None, "")
    }


def _get_value_collection(data: Any) -> list[Any]:
    if isinstance(data, Mapping):
        value = data.get("value", [])
        return value if isinstance(value, list) else []
    return []


def _content_bytes(value: Any) -> bytes:
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        try:
            return base64.b64decode(value, validate=True)
        except ValueError:
            return value.encode()
    return b""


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


def _recipients(values: Any) -> list[dict[str, Any]]:
    if values in (None, ""):
        return []
    raw_values = values if isinstance(values, list) else [values]
    recipients = []
    for value in raw_values:
        address = value.get("email") or value.get("address") if isinstance(value, Mapping) else str(value)
        if address:
            recipients.append({"emailAddress": {"address": str(address)}})
    return recipients


def _message_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    message: dict[str, Any] = {}
    if payload.get("subject") not in (None, ""):
        message["subject"] = payload["subject"]
    if payload.get("body") not in (None, ""):
        message["body"] = {"contentType": "HTML", "content": str(payload["body"])}
    for source, target in (("to", "toRecipients"), ("cc", "ccRecipients"), ("bcc", "bccRecipients")):
        recipients = _recipients(payload.get(source))
        if recipients:
            message[target] = recipients
    return {"message": message}


def _create_draft_request(payload: Mapping[str, Any]) -> _GraphRequest:
    return _GraphRequest("POST", "/me/messages", body=_message_payload(payload)["message"])


def _update_draft_request(payload: Mapping[str, Any]) -> _GraphRequest:
    return _GraphRequest(
        "PATCH", f"/me/messages/{_segment(payload.get('draft_id'))}", body=_message_payload(payload)["message"]
    )


def _send_draft_request(payload: Mapping[str, Any]) -> _GraphRequest:
    return _GraphRequest("POST", f"/me/messages/{_segment(payload.get('draft_id'))}/send", body={})


def _reply_email_request(payload: Mapping[str, Any]) -> _GraphRequest:
    return _GraphRequest(
        "POST", f"/me/messages/{_segment(payload.get('message_id'))}/reply", body=_message_payload(payload)
    )


def _archive_email_request(payload: Mapping[str, Any]) -> _GraphRequest:
    return _GraphRequest(
        "POST", f"/me/messages/{_segment(payload.get('message_id'))}/move", body={"destinationId": "archive"}
    )


def _delete_email_request(payload: Mapping[str, Any]) -> _GraphRequest:
    return _GraphRequest("DELETE", f"/me/messages/{_segment(payload.get('message_id'))}", body={})


def _calendar_get_schedule_request(payload: Mapping[str, Any]) -> _GraphRequest:
    body = {
        "schedules": [
            str(item.get("email") or item.get("address") if isinstance(item, Mapping) else item)
            for item in payload.get("attendees", [])
        ],
        "startTime": {"dateTime": payload.get("start"), "timeZone": payload.get("time_zone", "UTC")},
        "endTime": {"dateTime": payload.get("end"), "timeZone": payload.get("time_zone", "UTC")},
    }
    return _GraphRequest("POST", "/me/calendar/getSchedule", body=body)


def _calendar_find_meeting_times_request(payload: Mapping[str, Any]) -> _GraphRequest:
    body = {
        "attendees": [
            {"emailAddress": item["emailAddress"], "type": "required"} for item in _recipients(payload.get("attendees"))
        ],
        "timeConstraint": {
            "timeslots": [
                {
                    "start": {"dateTime": payload.get("start"), "timeZone": payload.get("time_zone", "UTC")},
                    "end": {"dateTime": payload.get("end"), "timeZone": payload.get("time_zone", "UTC")},
                }
            ]
        },
    }
    if payload.get("duration") not in (None, ""):
        body["meetingDuration"] = payload["duration"]
    return _GraphRequest("POST", "/me/findMeetingTimes", body=body)


def _event_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    changes = payload.get("changes") if isinstance(payload.get("changes"), Mapping) else payload
    event: dict[str, Any] = {}
    for field in ("subject", "location"):
        if changes.get(field) not in (None, ""):
            event[field] = changes[field]
    if changes.get("body") not in (None, ""):
        event["body"] = {"contentType": "HTML", "content": str(changes["body"])}
    for field in ("start", "end"):
        if changes.get(field) not in (None, ""):
            event[field] = {
                "dateTime": changes[field],
                "timeZone": changes.get("time_zone", payload.get("time_zone", "UTC")),
            }
    attendees = _recipients(changes.get("attendees"))
    if attendees:
        event["attendees"] = [{"emailAddress": item["emailAddress"], "type": "required"} for item in attendees]
    return event


def _calendar_event_create_request(payload: Mapping[str, Any]) -> _GraphRequest:
    calendar_id = payload.get("calendar_id")
    path = f"/me/calendars/{_segment(calendar_id)}/events" if calendar_id else "/me/events"
    return _GraphRequest("POST", path, body=_event_payload(payload))


def _calendar_event_update_request(payload: Mapping[str, Any]) -> _GraphRequest:
    calendar_id = payload.get("calendar_id")
    event_id = _segment(payload.get("event_id"))
    path = f"/me/calendars/{_segment(calendar_id)}/events/{event_id}" if calendar_id else f"/me/events/{event_id}"
    return _GraphRequest("PATCH", path, body=_event_payload(payload))


def _calendar_event_cancel_request(payload: Mapping[str, Any]) -> _GraphRequest:
    calendar_id = payload.get("calendar_id")
    event_id = _segment(payload.get("event_id"))
    path = (
        f"/me/calendars/{_segment(calendar_id)}/events/{event_id}/cancel"
        if calendar_id
        else f"/me/events/{event_id}/cancel"
    )
    return _GraphRequest("POST", path, body={"comment": str(payload.get("comment", ""))})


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


def _drive_search_request(payload: Mapping[str, Any]) -> _GraphRequest:
    drive_id = payload.get("drive_id")
    folder_id = payload.get("folder_id")
    query = quote_plus(str(payload.get("query", "")))
    if drive_id and folder_id:
        path = f"/drives/{_segment(drive_id)}/items/{_segment(folder_id)}/search(q='{query}')"
    elif drive_id:
        path = f"/drives/{_segment(drive_id)}/root/search(q='{query}')"
    else:
        path = f"/me/drive/root/search(q='{query}')"
    return _GraphRequest("GET", path, _optional_params(payload, "top"))


def _drive_upload_session_request(payload: Mapping[str, Any]) -> _GraphRequest:
    drive_id = payload.get("drive_id")
    folder_id = payload.get("folder_id")
    name = _segment(payload.get("name"))
    conflict_behavior = str(payload.get("conflict_behavior") or "rename")
    if folder_id:
        path = f"/drives/{_segment(drive_id)}/items/{_segment(folder_id)}:/{name}:/createUploadSession"
    else:
        path = f"/drives/{_segment(drive_id)}/root:/{name}:/createUploadSession"
    return _GraphRequest(
        "POST",
        path,
        body={"item": {"@microsoft.graph.conflictBehavior": conflict_behavior, "name": str(payload.get("name"))}},
    )


def _drive_create_folder_request(payload: Mapping[str, Any]) -> _GraphRequest:
    drive_id = payload.get("drive_id")
    parent_id = payload.get("parent_folder_id") or "root"
    path = f"/drives/{_segment(drive_id)}/items/{_segment(parent_id)}/children"
    return _GraphRequest(
        "POST",
        path,
        body={
            "name": str(payload.get("name")),
            "folder": {},
            "@microsoft.graph.conflictBehavior": str(payload.get("conflict_behavior") or "rename"),
        },
    )


def _drive_delete_request(payload: Mapping[str, Any]) -> _GraphRequest:
    drive_id = payload.get("drive_id")
    item_id = payload.get("item_id") or payload.get("file_id")
    path = f"/drives/{_segment(drive_id)}/items/{_segment(item_id)}"
    return _GraphRequest("DELETE", path, body={})


def _me_request(payload: Mapping[str, Any]) -> _GraphRequest:
    del payload
    return _GraphRequest("GET", "/me")


def _sharepoint_sites_list_request(payload: Mapping[str, Any]) -> _GraphRequest:
    params = _optional_params(payload, "top")
    if payload.get("query") not in (None, ""):
        params["search"] = payload["query"]
    return _GraphRequest("GET", "/sites", params)


def _sharepoint_search_documents_request(payload: Mapping[str, Any]) -> _GraphRequest:
    site_id = payload.get("site_id")
    query = _segment(payload.get("query", ""))
    path = (
        f"/sites/{_segment(site_id)}/drive/root/search(q='{query}')"
        if site_id
        else f"/me/drive/root/search(q='{query}')"
    )
    return _GraphRequest("GET", path, _optional_params(payload, "top"))


def _sharepoint_list_items_request(payload: Mapping[str, Any]) -> _GraphRequest:
    return _GraphRequest(
        "GET",
        f"/sites/{_segment(payload.get('site_id'))}/lists/{_segment(payload.get('list_id'))}/items",
        _optional_params(payload, "top", "filter", "select"),
    )


def _sharepoint_create_list_item_request(payload: Mapping[str, Any]) -> _GraphRequest:
    return _GraphRequest(
        "POST",
        f"/sites/{_segment(payload.get('site_id'))}/lists/{_segment(payload.get('list_id'))}/items",
        body={"fields": dict(payload.get("fields") or {})},
    )


def _sharepoint_update_list_item_request(payload: Mapping[str, Any]) -> _GraphRequest:
    return _GraphRequest(
        "PATCH",
        f"/sites/{_segment(payload.get('site_id'))}/lists/{_segment(payload.get('list_id'))}/items/{_segment(payload.get('item_id'))}/fields",
        body=dict(payload.get("fields") or {}),
    )


def _sharepoint_delete_item_request(payload: Mapping[str, Any]) -> _GraphRequest:
    if payload.get("list_id"):
        path = (
            f"/sites/{_segment(payload.get('site_id'))}/lists/{_segment(payload.get('list_id'))}"
            f"/items/{_segment(payload.get('item_id'))}"
        )
    else:
        path = f"/drives/{_segment(payload.get('drive_id'))}/items/{_segment(payload.get('item_id'))}"
    return _GraphRequest("DELETE", path, body={})


def _chat_message_body(payload: Mapping[str, Any]) -> dict[str, Any]:
    message = payload.get("message")
    content = message.get("content") if isinstance(message, Mapping) else message
    return {"body": {"contentType": "html", "content": str(content or "")}}


def _teams_send_channel_message_request(payload: Mapping[str, Any]) -> _GraphRequest:
    return _GraphRequest(
        "POST",
        f"/teams/{_segment(payload.get('team_id'))}/channels/{_segment(payload.get('channel_id'))}/messages",
        body=_chat_message_body(payload),
    )


def _teams_send_chat_message_request(payload: Mapping[str, Any]) -> _GraphRequest:
    return _GraphRequest(
        "POST",
        f"/chats/{_segment(payload.get('chat_id'))}/messages",
        body=_chat_message_body(payload),
    )


def _teams_notify_user_request(payload: Mapping[str, Any]) -> _GraphRequest:
    return _GraphRequest(
        "POST",
        f"/users/{_segment(payload.get('user_id'))}/chats",
        body=_chat_message_body(payload),
    )


def _bookings_appointment_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    body: dict[str, Any] = {}
    for source, target in (("service_id", "serviceId"), ("start", "startDateTime"), ("end", "endDateTime")):
        if payload.get(source) not in (None, ""):
            body[target] = payload[source]
    if payload.get("staff_member_ids") not in (None, ""):
        body["staffMemberIds"] = payload["staff_member_ids"]
    if isinstance(payload.get("customer"), Mapping):
        body["customers"] = [dict(payload["customer"])]
    return body


def _bookings_cancel_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    return {"cancellationMessage": str(payload.get("reason") or "Cancelled by Langflow.")}


def _planner_tasks_list_request(payload: Mapping[str, Any]) -> _GraphRequest:
    if payload.get("bucket_id"):
        path = f"/planner/buckets/{_segment(payload.get('bucket_id'))}/tasks"
    else:
        path = f"/planner/plans/{_segment(payload.get('plan_id'))}/tasks"
    return _GraphRequest("GET", path, _optional_params(payload, "top"))


def _planner_task_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    changes = payload.get("changes") if isinstance(payload.get("changes"), Mapping) else payload
    body: dict[str, Any] = {}
    for source, target in (
        ("plan_id", "planId"),
        ("bucket_id", "bucketId"),
        ("title", "title"),
        ("due_date", "dueDateTime"),
    ):
        if changes.get(source) not in (None, ""):
            body[target] = changes[source]
    return body


def _planner_assign_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    user_id = str(payload.get("user_id"))
    return {"assignments": {user_id: {"@odata.type": "microsoft.graph.plannerAssignment", "orderHint": " !"}}}


def _workbook_item_path(payload: Mapping[str, Any]) -> str:
    return f"/drives/{_segment(payload.get('drive_id'))}/items/{_segment(payload.get('item_id'))}/workbook"


def _excel_worksheet_path(payload: Mapping[str, Any]) -> str:
    return f"{_workbook_item_path(payload)}/worksheets/{_segment(payload.get('worksheet_id'))}"


def _excel_range_path(payload: Mapping[str, Any]) -> str:
    return f"{_excel_worksheet_path(payload)}/range(address='{quote(str(payload.get('address')), safe='')}')"


def _excel_range_request(payload: Mapping[str, Any]) -> _GraphRequest:
    return _GraphRequest("GET", _excel_range_path(payload))


def _excel_append_rows_request(payload: Mapping[str, Any]) -> _GraphRequest:
    body = {"values": payload.get("values", [])}
    if payload.get("table_id") not in (None, ""):
        path = f"{_workbook_item_path(payload)}/tables/{_segment(payload.get('table_id'))}/rows/add"
        return _GraphRequest("POST", path, body=body)
    return _GraphRequest("PATCH", _excel_range_path(payload), body=body)


def _excel_update_range_request(payload: Mapping[str, Any]) -> _GraphRequest:
    body = {"values": payload.get("values", [])}
    return _GraphRequest("PATCH", _excel_range_path(payload), body=body)


def _todo_tasks_list_request(payload: Mapping[str, Any]) -> _GraphRequest:
    params = _optional_params(payload, "top")
    if payload.get("status") not in (None, ""):
        params["$filter"] = f"status eq '{quote(str(payload.get('status')), safe='')}'"
    return _GraphRequest(
        "GET",
        f"/me/todo/lists/{_segment(payload.get('list_id') or payload.get('task_list_id'))}/tasks",
        params,
    )


def _todo_task_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    changes = payload.get("changes") if isinstance(payload.get("changes"), Mapping) else payload
    body: dict[str, Any] = {}
    for source, target in (("title", "title"), ("status", "status"), ("importance", "importance")):
        if changes.get(source) not in (None, ""):
            body[target] = changes[source]
    if changes.get("body") not in (None, ""):
        body["body"] = {"content": str(changes["body"]), "contentType": "text"}
    if changes.get("due_date") not in (None, ""):
        body["dueDateTime"] = {"dateTime": changes["due_date"], "timeZone": changes.get("time_zone", "UTC")}
    return body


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
    "outlook.create_draft": _GraphOperation(
        _create_draft_request,
        lambda data: {
            "draft_id": data.get("id") if isinstance(data, Mapping) else None,
            "message": dict(data) if isinstance(data, Mapping) else data,
        },
    ),
    "outlook.update_draft": _GraphOperation(
        _update_draft_request,
        lambda data: {
            "draft_id": data.get("id") if isinstance(data, Mapping) else None,
            "message": dict(data) if isinstance(data, Mapping) else data,
        },
    ),
    "outlook.send_draft": _GraphOperation(_send_draft_request, lambda _data: {"message_id": None, "sent": True}),
    "outlook.reply_email": _GraphOperation(_reply_email_request, lambda _data: {"message_id": None, "sent": True}),
    "outlook.archive_email": _GraphOperation(
        _archive_email_request,
        lambda data: {"message_id": data.get("id") if isinstance(data, Mapping) else None, "archived": True},
    ),
    "outlook.delete_email": _GraphOperation(_delete_email_request, lambda _data: {"deleted": True}),
    "calendar.list_events": _GraphOperation(_calendar_events_list_request, _collection_result("events")),
    "calendar.get_event": _GraphOperation(_calendar_event_get_request, _object_result("event")),
    "calendar.find_free_busy": _GraphOperation(_calendar_get_schedule_request, _collection_result("availability")),
    "calendar.suggest_meeting_times": _GraphOperation(
        _calendar_find_meeting_times_request, _collection_result("suggestions")
    ),
    "calendar.create_event": _GraphOperation(_calendar_event_create_request, _object_result("event")),
    "calendar.update_event": _GraphOperation(_calendar_event_update_request, _object_result("event")),
    "calendar.cancel_event": _GraphOperation(_calendar_event_cancel_request, lambda _data: {"cancelled": True}),
    "onedrive.search_files": _GraphOperation(_drive_search_request, _collection_result("files")),
    "onedrive.list_folder": _GraphOperation(_drive_files_list_request, _collection_result("items")),
    "onedrive.read_file": _GraphOperation(_drive_file_metadata_request, _object_result("file")),
    "onedrive.upload_file": _UploadSessionOperation(),
    "onedrive.create_folder": _GraphOperation(_drive_create_folder_request, _object_result("folder")),
    "onedrive.remove_file": _GraphOperation(_drive_delete_request, lambda _data: {"removed": True}),
    "teams.list_teams": _GraphOperation(
        lambda payload: _GraphRequest("GET", "/me/joinedTeams", _optional_params(payload, "top", "filter")),
        _collection_result("teams"),
    ),
    "teams.list_channels": _GraphOperation(
        lambda payload: _GraphRequest("GET", f"/teams/{_segment(payload.get('team_id'))}/channels"),
        _collection_result("channels"),
    ),
    "teams.list_chats": _GraphOperation(
        lambda payload: _GraphRequest("GET", "/me/chats", _optional_params(payload, "top", "filter")),
        _collection_result("chats"),
    ),
    "teams.send_channel_message": _GraphOperation(
        _teams_send_channel_message_request,
        lambda data: {"message_id": data.get("id") if isinstance(data, Mapping) else None, "sent": True},
    ),
    "teams.send_chat_message": _GraphOperation(
        _teams_send_chat_message_request,
        lambda data: {"message_id": data.get("id") if isinstance(data, Mapping) else None, "sent": True},
    ),
    "teams.notify_user": _GraphOperation(
        _teams_notify_user_request,
        lambda data: {"message_id": data.get("id") if isinstance(data, Mapping) else None, "sent": True},
    ),
    "sharepoint.list_sites": _GraphOperation(_sharepoint_sites_list_request, _collection_result("sites")),
    "sharepoint.list_drives": _GraphOperation(
        lambda payload: _GraphRequest("GET", f"/sites/{_segment(payload.get('site_id'))}/drives"),
        _collection_result("drives"),
    ),
    "sharepoint.search_documents": _GraphOperation(
        _sharepoint_search_documents_request,
        _collection_result("documents"),
    ),
    "sharepoint.read_file": _GraphOperation(_drive_file_metadata_request, _object_result("file")),
    "sharepoint.list_items": _GraphOperation(_sharepoint_list_items_request, _collection_result("items")),
    "sharepoint.create_list_item": _GraphOperation(_sharepoint_create_list_item_request, _object_result("item")),
    "sharepoint.update_list_item": _GraphOperation(_sharepoint_update_list_item_request, _object_result("item")),
    "sharepoint.delete_item": _GraphOperation(_sharepoint_delete_item_request, lambda _data: {"deleted": True}),
    "todo.list_task_lists": _GraphOperation(
        lambda payload: _GraphRequest("GET", "/me/todo/lists", _optional_params(payload, "top")),
        _collection_result("task_lists"),
    ),
    "todo.list_tasks": _GraphOperation(
        _todo_tasks_list_request,
        _collection_result("tasks"),
    ),
    "todo.create_task": _GraphOperation(
        lambda payload: _GraphRequest(
            "POST",
            f"/me/todo/lists/{_segment(payload.get('task_list_id'))}/tasks",
            body=_todo_task_payload(payload),
        ),
        _object_result("task"),
    ),
    "todo.update_task": _GraphOperation(
        lambda payload: _GraphRequest(
            "PATCH",
            f"/me/todo/lists/{_segment(payload.get('task_list_id'))}/tasks/{_segment(payload.get('task_id'))}",
            body=_todo_task_payload(payload),
        ),
        _object_result("task"),
    ),
    "todo.complete_task": _GraphOperation(
        lambda payload: _GraphRequest(
            "PATCH",
            f"/me/todo/lists/{_segment(payload.get('task_list_id'))}/tasks/{_segment(payload.get('task_id'))}",
            body={"status": "completed"},
        ),
        _object_result("task"),
    ),
    "todo.remove_task": _GraphOperation(
        lambda payload: _GraphRequest(
            "DELETE",
            f"/me/todo/lists/{_segment(payload.get('task_list_id'))}/tasks/{_segment(payload.get('task_id'))}",
            body={},
        ),
        lambda _data: {"removed": True},
    ),
    "excel.read_workbook": _GraphOperation(
        lambda payload: _GraphRequest("GET", _workbook_item_path(payload)),
        _object_result("workbook"),
    ),
    "excel.read_worksheet": _GraphOperation(
        lambda payload: _GraphRequest("GET", _excel_worksheet_path(payload)),
        _object_result("worksheet"),
    ),
    "excel.read_table": _GraphOperation(
        lambda payload: _GraphRequest(
            "GET", f"{_workbook_item_path(payload)}/tables/{_segment(payload.get('table_id'))}"
        ),
        _object_result("table"),
    ),
    "excel.read_range": _GraphOperation(_excel_range_request, _object_result("range")),
    "excel.append_rows": _GraphOperation(
        _excel_append_rows_request,
        lambda data: {
            "updated_range": dict(data) if isinstance(data, Mapping) else data,
            "row_count": len(data.get("values", []))
            if isinstance(data, Mapping) and isinstance(data.get("values"), list)
            else None,
        },
    ),
    "excel.update_range": _GraphOperation(_excel_update_range_request, _object_result("updated_range")),
    "excel.analyze_workbook": _GraphOperation(
        lambda payload: _GraphRequest("GET", f"{_workbook_item_path(payload)}/worksheets"),
        lambda data: {"analysis": {"worksheets": _get_value_collection(data)}},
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
    "planner.create_task": _GraphOperation(
        lambda payload: _GraphRequest("POST", "/planner/tasks", body=_planner_task_payload(payload)),
        _object_result("task"),
    ),
    "planner.update_task": _GraphOperation(
        lambda payload: _GraphRequest(
            "PATCH",
            f"/planner/tasks/{_segment(payload.get('task_id'))}",
            body=_planner_task_payload(payload),
        ),
        _object_result("task"),
    ),
    "planner.assign_task": _GraphOperation(
        lambda payload: _GraphRequest(
            "PATCH",
            f"/planner/tasks/{_segment(payload.get('task_id'))}",
            body=_planner_assign_payload(payload),
        ),
        _object_result("task"),
    ),
    "planner.remove_task": _GraphOperation(
        lambda payload: _GraphRequest("DELETE", f"/planner/tasks/{_segment(payload.get('task_id'))}", body={}),
        lambda _data: {"removed": True},
    ),
    "bookings.list_businesses": _GraphOperation(
        lambda payload: _GraphRequest("GET", "/solutions/bookingBusinesses", _optional_params(payload, "top")),
        _collection_result("businesses"),
    ),
    "bookings.list_services": _GraphOperation(
        lambda payload: _GraphRequest(
            "GET", f"/solutions/bookingBusinesses/{_segment(payload.get('business_id'))}/services"
        ),
        _collection_result("services"),
    ),
    "bookings.list_staff": _GraphOperation(
        lambda payload: _GraphRequest(
            "GET", f"/solutions/bookingBusinesses/{_segment(payload.get('business_id'))}/staffMembers"
        ),
        _collection_result("staff"),
    ),
    "bookings.create_appointment": _GraphOperation(
        lambda payload: _GraphRequest(
            "POST",
            f"/solutions/bookingBusinesses/{_segment(payload.get('business_id'))}/appointments",
            body=_bookings_appointment_payload(payload),
        ),
        _object_result("appointment"),
    ),
    "bookings.cancel_appointment": _GraphOperation(
        lambda payload: _GraphRequest(
            "POST",
            f"/solutions/bookingBusinesses/{_segment(payload.get('business_id'))}/appointments/{_segment(payload.get('appointment_id'))}/cancel",
            body=_bookings_cancel_payload(payload),
        ),
        lambda _data: {"cancelled": True},
    ),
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
        if operation_spec.operation in {"onedrive.download_file", "onedrive.read_file", "sharepoint.read_file"}:
            return await self._download_drive_file(operation_spec.operation, invoke_request.payload, access_token)

        operation = _GRAPH_OPERATIONS.get(operation_spec.operation)
        if operation is None:
            raise MicrosoftAdapterError.operation_not_implemented(operation_spec.operation)
        if isinstance(operation, _UploadSessionOperation):
            return await self._upload_drive_file(invoke_request.payload, access_token)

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
        if operation in {"onedrive.read_file", "sharepoint.read_file"}:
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
                    json=dict(graph_request.body) if graph_request.body is not None else None,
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

    async def _upload_drive_file(self, payload: Mapping[str, Any], access_token: str) -> dict[str, Any]:
        """Upload OneDrive content via a fixed Graph upload-session route.

        The session URL is returned by Microsoft Graph after the adapter chooses the
        registered createUploadSession path; callers never provide arbitrary URLs.
        """
        session_response = await self._send(
            "onedrive.upload_file", _drive_upload_session_request(payload), access_token
        )
        upload_url = session_response.json().get("uploadUrl")
        if not isinstance(upload_url, str) or not upload_url.startswith("https://"):
            message = "Microsoft Graph upload session did not return a usable upload URL."
            raise MicrosoftAdapterError(
                message,
                code=MicrosoftErrorCode.MICROSOFT_API_ERROR,
                details={"operation": "onedrive.upload_file"},
            )
        content = _content_bytes(payload.get("content", b""))
        headers = {
            "Content-Length": str(len(content)),
            "Content-Range": f"bytes 0-{max(len(content) - 1, 0)}/{len(content)}",
        }
        try:
            async with httpx.AsyncClient(timeout=MicrosoftConnectorSettings().http_timeout_seconds) as client:
                response = await client.put(upload_url, content=content, headers=headers)
        except httpx.HTTPError as exc:
            message = "Microsoft Graph upload session request failed."
            raise MicrosoftAdapterError(
                message,
                code=MicrosoftErrorCode.MICROSOFT_API_ERROR,
                details=_http_error_details("onedrive.upload_file", exc),
            ) from exc
        if response.status_code == _HTTP_TOO_MANY_REQUESTS:
            raise RateLimitError(details=_response_error_details("onedrive.upload_file", response))
        if not response.is_success:
            message = "Microsoft Graph upload session request failed."
            raise MicrosoftAdapterError(
                message,
                code=MicrosoftErrorCode.MICROSOFT_API_ERROR,
                details=_response_error_details("onedrive.upload_file", response),
            )
        return {"file": response.json()}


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
