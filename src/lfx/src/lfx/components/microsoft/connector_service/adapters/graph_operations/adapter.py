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
    require_field,
)
from lfx.components.microsoft.connector_service.adapters.graph_operations import upload_session
from lfx.components.microsoft.connector_service.adapters.graph_operations.base import (
    GraphExecutionContext,
    GraphOperationHandler,
    GraphRequest,
    SimpleGraphOperation,
)
from lfx.components.microsoft.connector_service.adapters.graph_operations.base import (
    _response_body as _graph_response_body,
)
from lfx.components.microsoft.connector_service.adapters.graph_operations.registry import (
    get_graph_operation_handler,
    list_graph_live_operation_names,
    register_graph_operations,
)
from lfx.components.microsoft.connector_service.powerpoint import engine as powerpoint_engine
from lfx.components.microsoft.connector_service.powerpoint.models import (
    PowerPointAddSlideRequest,
    PowerPointTemplateRequest,
    PowerPointUpdateSlideRequest,
)
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings

if TYPE_CHECKING:
    from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
    from lfx.components.microsoft.connector_service.registry.operation_spec import OperationSpec


_GRAPH_BASE_URL = "https://graph.microsoft.com/v1.0"
_HTTP_TOO_MANY_REQUESTS = 429
_REQUEST_ID_HEADERS = ("request-id", "client-request-id")
_POWERPOINT_INLINE_CONTENT_LIMIT_BYTES = 64 * 1024

_FORBIDDEN_REQUEST_CONTROL_FIELDS = {"url", "host", "path", "endpoint", "headers", "authorization"}
_GraphResultBuilder = Callable[[Any], dict[str, Any]]


def _reject_request_control_fields(payload: Mapping[str, Any], operation: str) -> None:
    forbidden = _FORBIDDEN_REQUEST_CONTROL_FIELDS.intersection(str(key).lower() for key in payload)
    if forbidden:
        message = (
            "Microsoft Graph operations do not accept arbitrary URL, host, path, endpoint, header, "
            "or authorization fields."
        )
        raise MicrosoftAdapterError(
            message,
            code=MicrosoftErrorCode.INVALID_INPUT,
            details={"operation": operation, "fields": sorted(forbidden)},
        )


@dataclass(frozen=True)
class _DownloadedDriveItem:
    content: bytes
    metadata: dict[str, Any]
    content_type: str


@dataclass(frozen=True)
class _UploadSessionOperation:
    pass


def _segment(value: Any) -> str:
    """Return one URL path segment without allowing caller-controlled path traversal."""
    return quote(str(value), safe="")


def _graph_param_value(value: Any) -> Any:
    """Render one query value the way Graph expects it.

    Graph takes a list-valued option such as ``$select`` as a single comma-separated
    string. Passed through as a Python list it is encoded as a repeated parameter --
    ``$select=id&$select=subject`` -- which Graph rejects with 400.

    A list is the obvious way to express "these fields", and an agent filling the
    schema sends one, so joining here is the right place to be liberal: the caller's
    meaning is unambiguous and only the wire format differs.
    """
    if isinstance(value, (list, tuple, set)):
        return ",".join(str(item).strip() for item in value if str(item).strip())
    return value


def _optional_params(payload: Mapping[str, Any], *fields: str) -> dict[str, Any]:
    """Build a Microsoft Graph query mapping from allowed registry fields only."""
    graph_param_names = {"top": "$top", "filter": "$filter", "select": "$select"}
    params: dict[str, Any] = {}
    for field in fields:
        raw = payload.get(field)
        if raw is None or raw == "":
            continue
        rendered = _graph_param_value(raw)
        # An empty list renders to an empty string, which Graph rejects the same way a
        # blank $select would; drop it rather than send a valueless option.
        if rendered == "":
            continue
        params[graph_param_names.get(field, field)] = rendered
    return params


def _get_value_collection(data: Any) -> list[Any]:
    if isinstance(data, Mapping):
        value = data.get("value", [])
        return value if isinstance(value, list) else []
    return []


def _inline_content_length(value: Any) -> int:
    if isinstance(value, bytes):
        return len(value)
    if isinstance(value, str):
        return len(value.encode())
    return 0


def _content_bytes(value: Any) -> bytes:
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        try:
            return base64.b64decode(value, validate=True)
        except ValueError:
            return value.encode()
    return b""


def _collection_result(field: str) -> _GraphResultBuilder:
    def build(data: Any) -> dict[str, Any]:
        return {field: _get_value_collection(data)}

    return build


@dataclass(frozen=True)
class _JoinedTeamsOperation:
    """List the caller's teams, limiting the result here rather than at Graph.

    ``/me/joinedTeams`` is a navigation property, not a queryable collection: it rejects
    OData options outright instead of ignoring them, so a request carrying ``$top`` came
    back 400. That made "what teams am I in?" fail for any caller who supplied a limit --
    which an agent does by default, since the operation advertises the field.

    Dropping the field from the registry was the obvious fix and the wrong one: every
    operation is required to declare its request fields, and an operation that quietly
    accepts a limit it never applies is worse than one that has none. So the limit is
    honoured after the response instead. The list is a single user's team memberships, so
    it arrives whole regardless and slicing locally costs nothing.
    """

    async def execute(self, context: GraphExecutionContext) -> dict[str, Any]:
        response = await context.send(context.operation, GraphRequest("GET", "/me/joinedTeams"), context.access_token)
        teams = _get_value_collection(_graph_response_body(response))
        limit = context.payload.get("top")
        try:
            count = int(limit)
        except (TypeError, ValueError):
            count = 0
        if count > 0:
            teams = teams[:count]
        return {"teams": teams}


def _object_result(field: str) -> _GraphResultBuilder:
    def build(data: Any) -> dict[str, Any]:
        return {field: dict(data) if isinstance(data, Mapping) else data}

    return build


def _quoted_search_value(value: Any) -> str | None:
    """Wrap a mail search term the way Graph's ``$search`` requires.

    Graph rejects an unquoted ``$search`` value that uses KQL field syntax: a bare word
    such as ``Sriram`` is accepted, but ``from:Sriram`` returns 400. Quoting is therefore
    not cosmetic, and it cannot be left to the caller -- ``from:someone`` is exactly what
    a human or an agent naturally writes into a mail search box.

    Quoting unconditionally is safe because Graph accepts a quoted bare word too. An
    already-quoted value is unwrapped first so callers who did quote it are not punished
    with a doubly-quoted term that matches nothing, and any interior quote is escaped so
    it cannot terminate the string early.
    """
    shortest_quoted_value = 2  # a pair of quotes with nothing between them
    text = str(value).strip()
    if len(text) >= shortest_quoted_value and text.startswith('"') and text.endswith('"'):
        text = text[1:-1].strip()
    if not text:
        # Nothing to search for. Graph rejects an empty $search, so the term is dropped
        # rather than sent blank: asked for "my latest 5 emails" an agent has no search
        # term to give and may pass a space or empty quotes, which must mean "no filter",
        # not a failed request.
        return None
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _mail_messages_list_request(payload: Mapping[str, Any]) -> GraphRequest:
    folder_id = payload.get("folder_id")
    path = f"/me/mailFolders/{_segment(folder_id)}/messages" if folder_id else "/me/messages"
    params = _optional_params(payload, "top", "select")
    # Emptiness is decided after normalisation, not before: a query of " " or '""' passes
    # a bare `not in (None, "")` check but carries no search term.
    search = _quoted_search_value(payload.get("query")) if payload.get("query") is not None else None
    if search:
        params["$search"] = search
    return GraphRequest("GET", path, params)


def _mail_message_get_request(payload: Mapping[str, Any]) -> GraphRequest:
    return GraphRequest(
        "GET",
        f"/me/messages/{_required_segment(payload, 'message_id', 'outlook.read_email', _MESSAGE_HINT)}",
        _optional_params(payload, "select"),
    )


def _odata_string(value: Any) -> str:
    """Quote a value for an OData string comparison, escaping any interior quote."""
    return "'" + str(value).replace("'", "''") + "'"


def _mail_thread_request(payload: Mapping[str, Any]) -> GraphRequest:
    """Read a conversation, which needs the collection endpoint rather than a single message.

    This operation was wired to the single-message builder, so ``conversation_id`` -- the
    field its whole purpose depends on -- was never read. Supplying only that id left
    message_id unset and produced ``GET /me/messages/None``; supplying both returned exactly
    one message wrapped as ``{"messages": [...]}``, indistinguishable from a genuine
    one-message thread. "Summarise this thread" was answered from a single email, silently.

    Graph exposes a conversation as a filter over the message collection, so that is what is
    used. With only a message id there is nothing to filter on yet -- the conversation id has
    to be read off the message first -- and saying so beats returning one message and calling
    it a thread.
    """
    conversation_id = payload.get("conversation_id")
    if conversation_id in (None, "") or not str(conversation_id).strip():
        message = (
            "conversation_id is required to read a thread. Call outlook.read_email for the "
            "message first and use its conversationId."
        )
        raise MicrosoftAdapterError(
            message, code=MicrosoftErrorCode.INVALID_INPUT, details={"operation": "outlook.read_email_thread"}
        )
    params: dict[str, Any] = {
        "$filter": f"conversationId eq {_odata_string(str(conversation_id).strip())}",
        "$orderby": "receivedDateTime",
    }
    params.update(_optional_params(payload, "top", "select"))
    return GraphRequest("GET", "/me/messages", params)


# Words a caller uses to mean "the default calendar" rather than to identify one. An agent
# reaches for "primary" in particular because that is Google Calendar's id for the default
# calendar; Microsoft Graph has no such id and rejects it with ErrorInvalidIdMalformed, so
# "what is on my calendar this week" failed outright. A real Graph calendar id is a long
# opaque string, never one of these words, so treating them as "unspecified" cannot shadow
# a genuine calendar.
_DEFAULT_CALENDAR_ALIASES = frozenset(
    {"primary", "default", "defaultcalendar", "default calendar", "calendar", "me", "my", "mine", "my calendar"}
)


def _optional_calendar_id(payload: Mapping[str, Any]) -> str | None:
    """Return the caller's calendar id, or None to address the signed-in user's default.

    Returning None routes to ``/me/events``, which is what the caller meant. Anything that
    is not a recognised placeholder is passed through untouched, so a caller who supplies a
    real id -- or a wrong one -- still gets Graph's own answer rather than a silent
    redirection to the wrong calendar.
    """
    raw = payload.get("calendar_id")
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or text.casefold() in _DEFAULT_CALENDAR_ALIASES:
        return None
    return text


def _calendar_datetime(value: Any) -> str | None:
    """Normalise one end of a requested date range for Graph."""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _calendar_events_list_request(payload: Mapping[str, Any]) -> GraphRequest:
    """List events, filtering by date range on the server when one is given.

    ``start`` and ``end`` used to be handed to ``_optional_params``, which knows how to
    render ``top``/``filter``/``select`` and passes anything else through under its own
    name. Graph's ``/me/events`` has no ``start`` or ``end`` option, so it ignored both and
    returned an arbitrary page of the mailbox: asking for one day returned events spanning
    three months. Nothing errored, so the caller could only tell by reading the dates --
    and an agent summarising the result would confidently answer from the wrong events, or
    miss real ones that fell outside the page entirely.

    A range therefore goes to ``/calendarView``, which is the endpoint that accepts one.
    It also expands a recurring series into its individual instances; ``/me/events``
    returns only the series master, so a weekly stand-up was previously invisible on any
    given day. Results are ordered by start time because the question behind this operation
    is almost always chronological.

    With only one bound there is no valid ``calendarView`` call -- it requires both -- so
    that case filters ``/me/events`` instead rather than inventing the missing side.
    """
    calendar_id = _optional_calendar_id(payload)
    base = f"/me/calendars/{_segment(calendar_id)}" if calendar_id else "/me"
    start = _calendar_datetime(payload.get("start"))
    end = _calendar_datetime(payload.get("end"))
    params = _optional_params(payload, "top", "select")

    if start and end:
        return GraphRequest(
            "GET",
            f"{base}/calendarView",
            {"startDateTime": start, "endDateTime": end, "$orderby": "start/dateTime", **params},
        )

    if start or end:
        field, operator, bound = ("start", "ge", start) if start else ("end", "le", end)
        # Graph compares the naked local datetime here, so a trailing zone marker is dropped.
        params["$filter"] = f"{field}/dateTime {operator} '{str(bound).rstrip('Zz')}'"
        params["$orderby"] = "start/dateTime"

    return GraphRequest("GET", f"{base}/events", params)


def _calendar_event_get_request(payload: Mapping[str, Any]) -> GraphRequest:
    calendar_id = _optional_calendar_id(payload)
    event_id = _required_segment(payload, "event_id", "calendar.get_event", _EVENT_HINT)
    path = f"/me/calendars/{_segment(calendar_id)}/events/{event_id}" if calendar_id else f"/me/events/{event_id}"
    return GraphRequest("GET", path)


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


def _create_draft_request(payload: Mapping[str, Any]) -> GraphRequest:
    return GraphRequest("POST", "/me/messages", body=_message_payload(payload)["message"])


def _update_draft_request(payload: Mapping[str, Any]) -> GraphRequest:
    return GraphRequest(
        "PATCH",
        f"/me/messages/{_required_segment(payload, 'draft_id', 'outlook.update_draft', _DRAFT_HINT)}",
        body=_message_payload(payload)["message"],
    )


def _send_draft_request(payload: Mapping[str, Any]) -> GraphRequest:
    return GraphRequest(
        "POST",
        f"/me/messages/{_required_segment(payload, 'draft_id', 'outlook.send_draft', _DRAFT_HINT)}/send",
        body={},
    )


def _reply_email_request(payload: Mapping[str, Any]) -> GraphRequest:
    return GraphRequest(
        "POST",
        f"/me/messages/{_required_segment(payload, 'message_id', 'outlook.reply_email', _MESSAGE_HINT)}/reply",
        body=_message_payload(payload),
    )


def _archive_email_request(payload: Mapping[str, Any]) -> GraphRequest:
    return GraphRequest(
        "POST",
        f"/me/messages/{_required_segment(payload, 'message_id', 'outlook.archive_email', _MESSAGE_HINT)}/move",
        body={"destinationId": "archive"},
    )


def _delete_email_request(payload: Mapping[str, Any]) -> GraphRequest:
    return GraphRequest(
        "DELETE",
        f"/me/messages/{_required_segment(payload, 'message_id', 'outlook.delete_email', _MESSAGE_HINT)}",
        body={},
    )


def _calendar_get_schedule_request(payload: Mapping[str, Any]) -> GraphRequest:
    body = {
        "schedules": [
            str(item.get("email") or item.get("address") if isinstance(item, Mapping) else item)
            for item in payload.get("attendees", [])
        ],
        "startTime": {"dateTime": payload.get("start"), "timeZone": payload.get("time_zone", "UTC")},
        "endTime": {"dateTime": payload.get("end"), "timeZone": payload.get("time_zone", "UTC")},
    }
    return GraphRequest("POST", "/me/calendar/getSchedule", body=body)


def _calendar_find_meeting_times_request(payload: Mapping[str, Any]) -> GraphRequest:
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
    return GraphRequest("POST", "/me/findMeetingTimes", body=body)


def _meeting_time_suggestions_result(data: Any) -> dict[str, Any]:
    """Unwrap a meetingTimeSuggestionsResult, keeping Graph's reason when there is nothing to suggest.

    ``emptySuggestionsReason`` is the whole answer when no slot works -- "AttendeesUnavailable",
    "OrganizerUnavailable" and so on. Dropping it left the caller unable to distinguish "no
    common time" from "the call did not work", which is exactly the confusion the old
    always-empty result created.
    """
    if not isinstance(data, Mapping):
        return {"suggestions": []}
    suggestions = data.get("meetingTimeSuggestions")
    result: dict[str, Any] = {"suggestions": suggestions if isinstance(suggestions, list) else []}
    reason = data.get("emptySuggestionsReason")
    if reason:
        result["empty_suggestions_reason"] = reason
    return result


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


def _calendar_event_create_request(payload: Mapping[str, Any]) -> GraphRequest:
    calendar_id = _optional_calendar_id(payload)
    path = f"/me/calendars/{_segment(calendar_id)}/events" if calendar_id else "/me/events"
    return GraphRequest("POST", path, body=_event_payload(payload))


def _calendar_event_update_request(payload: Mapping[str, Any]) -> GraphRequest:
    calendar_id = _optional_calendar_id(payload)
    event_id = _required_segment(payload, "event_id", "calendar.update_event", _EVENT_HINT)
    path = f"/me/calendars/{_segment(calendar_id)}/events/{event_id}" if calendar_id else f"/me/events/{event_id}"
    return GraphRequest("PATCH", path, body=_event_payload(payload))


def _calendar_event_cancel_request(payload: Mapping[str, Any]) -> GraphRequest:
    calendar_id = _optional_calendar_id(payload)
    event_id = _required_segment(payload, "event_id", "calendar.cancel_event", _EVENT_HINT)
    path = (
        f"/me/calendars/{_segment(calendar_id)}/events/{event_id}/cancel"
        if calendar_id
        else f"/me/events/{event_id}/cancel"
    )
    return GraphRequest("POST", path, body={"comment": str(payload.get("comment", ""))})


def _drive_root(payload: Mapping[str, Any]) -> str:
    """Address the drive to work in: an explicit one, a site's default library, or the caller's own.

    Three builders grew their own version of this and two of them were wrong in different
    ways, so it is written once here. The site branch matters because ``sharepoint.read_file``
    advertises ``site_id`` and never read it: with only a site id the request fell through to
    ``/me/drive``, looking up a SharePoint item inside the caller's personal OneDrive. Item ids
    are drive-scoped, so that is a 404 that names nothing.
    """
    drive_id = payload.get("drive_id")
    if drive_id:
        return f"/drives/{_segment(drive_id)}"
    site_id = payload.get("site_id")
    if site_id:
        return f"/sites/{_segment(site_id)}/drive"
    return "/me/drive"


_SITE_HINT = "Call sharepoint.list_sites first and use the `id` of the site."
_SHAREPOINT_ITEM_HINT = "Call sharepoint.search_documents first and use the `id` of the file."
_SHAREPOINT_LIST_HINT = "The id of the SharePoint list to act on."
_MESSAGE_HINT = "Call outlook.search_emails first and use the `id` of the message."
_DRAFT_HINT = "The id returned when the draft was created."
_EVENT_HINT = "Call calendar.list_events first and use the `id` of the event."
_FILE_HINT = "Call onedrive.search_files or onedrive.list_folder to get the file id."
_WORKSHEET_HINT = "Call excel.read_workbook to list the worksheets."
_TABLE_HINT = "Call excel.read_workbook to list the tables."
_ADDRESS_HINT = 'A range address such as "A1:B10".'
_PLAN_HINT = "Call planner.list_plans first and use the `id` of the plan."
_PTASK_HINT = "Call planner.list_tasks first and use the `id` of the task."
_TEAM_HINT = "Call teams.list_teams first and use the `id` of the team."
_CHANNEL_HINT = "Call teams.list_channels first and use the `id` of the channel."
_CHAT_HINT = "Call teams.list_chats first and use the `id` of the chat."
_BUSINESS_HINT = "Call bookings.list_businesses first and use the `id` of the business."


def _required_segment(payload: Mapping[str, Any], field: str, operation: str, hint: str) -> str:
    """One URL segment from a required field, refusing the call when it is absent."""
    return _segment(require_field(payload, field, operation, hint=hint))


def _sharepoint_drive_root(payload: Mapping[str, Any], operation: str) -> str:
    """Address a SharePoint document library, refusing to fall back to personal OneDrive.

    ``_drive_root`` ends at ``/me/drive`` when nothing identifies a drive, which is right
    for OneDrive and wrong here: a SharePoint operation with no site has no sensible
    default. Sharing that fallback meant a SharePoint item id was looked up in the caller's
    own OneDrive, and because item ids are drive-scoped that is a 404 naming nothing --
    indistinguishable from a file that genuinely does not exist.
    """
    drive_id = payload.get("drive_id")
    if drive_id:
        return f"/drives/{_segment(drive_id)}"
    site_id = require_field(payload, "site_id", operation, hint=_SITE_HINT)
    return f"/sites/{_segment(site_id)}/drive"


def _sharepoint_file_request(payload: Mapping[str, Any]) -> GraphRequest:
    """Read a file's metadata from a SharePoint library rather than from OneDrive.

    This shared ``onedrive.read_file``'s builder, so it inherited that fallback and looked
    for SharePoint items in the caller's personal drive.
    """
    root = _sharepoint_drive_root(payload, "sharepoint.read_file")
    item_id = require_field(payload, "item_id", "sharepoint.read_file", hint=_SHAREPOINT_ITEM_HINT)
    return GraphRequest("GET", f"{root}/items/{_segment(item_id)}")


def _drive_files_list_request(payload: Mapping[str, Any]) -> GraphRequest:
    """List a folder's children, honouring folder_id whether or not a drive id came with it.

    The folder branch previously required ``drive_id`` as well -- ``if drive_id and
    folder_id`` -- so listing a folder in your own OneDrive silently listed the drive root
    instead. It returned 200 and a plausible list of the wrong folder, which is the same
    silent-wrong-answer shape as the calendar date range.
    """
    folder_id = payload.get("folder_id")
    root = _drive_root(payload)
    path = f"{root}/items/{_segment(folder_id)}/children" if folder_id else f"{root}/root/children"
    return GraphRequest("GET", path, _optional_params(payload, "top"))


def _drive_file_metadata_request(payload: Mapping[str, Any]) -> GraphRequest:
    # Either spelling is accepted, so the guard runs against whichever arrived rather than
    # against one fixed key.
    item_id = payload.get("item_id") or payload.get("file_id")
    require_field({"item_id": item_id}, "item_id", "onedrive.read_file", hint=_FILE_HINT)
    return GraphRequest("GET", f"{_drive_root(payload)}/items/{_segment(item_id)}")


def _drive_file_content_request(payload: Mapping[str, Any]) -> GraphRequest:
    item_id = payload.get("item_id") or payload.get("file_id")
    return GraphRequest("GET", f"{_drive_root(payload)}/items/{_segment(item_id)}/content")


def _drive_search_term(value: Any) -> str:
    """Encode a search term for an OData path segment.

    The term is interpolated into ``search(q='...')``, which is part of the *path*. It was
    encoded with ``quote_plus``, the form-encoding function, which renders a space as ``+``
    -- and ``+`` is only decoded back to a space in a query string, never in a path. A
    two-word search, which is what an agent sends by default, therefore reached Graph as the
    literal token ``quarterly+report`` and matched nothing. The SharePoint sibling builder
    already used percent-encoding for the same interpolation.
    """
    return quote(str(value or ""), safe="")


def _drive_search_request(payload: Mapping[str, Any]) -> GraphRequest:
    """Search a drive, scoping to a folder whenever one is given.

    The folder branch previously also required ``drive_id`` -- which this operation does not
    even advertise -- so a folder-scoped search was unreachable through the published
    contract and silently widened to the whole drive.
    """
    folder_id = payload.get("folder_id")
    query = _drive_search_term(payload.get("query"))
    root = _drive_root(payload)
    scope = f"items/{_segment(folder_id)}" if folder_id else "root"
    return GraphRequest("GET", f"{root}/{scope}/search(q='{query}')", _optional_params(payload, "top"))


def _drive_upload_session_request(payload: Mapping[str, Any]) -> GraphRequest:
    drive_id = payload.get("drive_id")
    folder_id = payload.get("folder_id")
    name = _segment(payload.get("name"))
    conflict_behavior = str(payload.get("conflict_behavior") or "rename")
    # Same omission as the folder builder had: with no drive_id this produced
    # "/drives//..." and Graph rejected it, so uploading to your own OneDrive was
    # impossible without first discovering your drive id.
    root = f"/drives/{_segment(drive_id)}" if drive_id else "/me/drive"
    if folder_id:
        path = f"{root}/items/{_segment(folder_id)}:/{name}:/createUploadSession"
    else:
        path = f"{root}/root:/{name}:/createUploadSession"
    return GraphRequest(
        "POST",
        path,
        body={"item": {"@microsoft.graph.conflictBehavior": conflict_behavior, "name": str(payload.get("name"))}},
    )


def _drive_create_folder_request(payload: Mapping[str, Any]) -> GraphRequest:
    drive_id = payload.get("drive_id")
    parent_id = payload.get("parent_folder_id") or "root"
    # Every other drive builder falls back to the caller's own drive when no drive_id is
    # given; this one did not, so it produced "/drives//items/root/children" and Graph
    # rejected it. Creating a folder in your own OneDrive is the common case and must not
    # require knowing your drive id first.
    path = (
        f"/drives/{_segment(drive_id)}/items/{_segment(parent_id)}/children"
        if drive_id
        else f"/me/drive/items/{_segment(parent_id)}/children"
    )
    return GraphRequest(
        "POST",
        path,
        body={
            "name": str(payload.get("name")),
            "folder": {},
            "@microsoft.graph.conflictBehavior": str(payload.get("conflict_behavior") or "rename"),
        },
    )


def _drive_delete_request(payload: Mapping[str, Any]) -> GraphRequest:
    # The last drive builder without a fallback: with no drive_id this produced
    # "/drives/None/items/{id}" and an opaque 400 -- on a destructive operation the user had
    # already approved through the confirmation handshake, which is the worst place to fail.
    item_id = require_field(payload, "item_id", "onedrive.remove_file", hint=_FILE_HINT) or require_field(
        payload, "file_id", "onedrive.remove_file", hint=_FILE_HINT
    )
    return GraphRequest("DELETE", f"{_drive_root(payload)}/items/{_segment(item_id)}", body={})


_POWERPOINT_EXTENSIONS = (".pptx", ".ppt")


def _presentation_item_path(payload: Mapping[str, Any]) -> str:
    drive_id = payload.get("drive_id")
    item_id = payload.get("item_id")
    if drive_id:
        return f"/drives/{_segment(drive_id)}/items/{_segment(item_id)}"
    return f"/me/drive/items/{_segment(item_id)}"


def _presentation_content_path(payload: Mapping[str, Any]) -> str:
    return f"{_presentation_item_path(payload)}/content"


def _positive_limit(value: Any) -> int:
    """A caller's row limit as a positive int, or 0 meaning "no limit"."""
    try:
        limit = int(value)
    except (TypeError, ValueError):
        return 0
    return max(0, limit)


def _presentation_search_request(payload: Mapping[str, Any]) -> GraphRequest:
    # Deliberately no $top: the .pptx filter runs on the response, so letting Graph truncate
    # first would discard presentations before they were ever considered. The caller's limit
    # is applied after filtering instead.
    query = _drive_search_term(payload.get("query"))
    folder_id = payload.get("folder_id")
    root = _drive_root(payload)
    scope = f"items/{_segment(folder_id)}" if folder_id else "root"
    return GraphRequest("GET", f"{root}/{scope}/search(q='{query}')")


def _presentation_upload_session_request(payload: Mapping[str, Any]) -> GraphRequest:
    drive_id = payload.get("drive_id")
    folder_id = payload.get("folder_id")
    file_name = _segment(payload.get("file_name") or payload.get("name"))
    conflict_behavior = str(payload.get("conflict_behavior") or "rename")
    # The no-folder case already fell back to the caller's own drive; the with-folder case
    # did not, so uploading into a known folder of your own OneDrive built "/drives//..."
    # and was rejected. A folder id without a drive id is the common shape: it is what
    # create_folder hands back.
    root = f"/drives/{_segment(drive_id)}" if drive_id else "/me/drive"
    if folder_id:
        path = f"{root}/items/{_segment(folder_id)}:/{file_name}:/createUploadSession"
    else:
        path = f"{root}/root:/{file_name}:/createUploadSession"
    return GraphRequest(
        "POST",
        path,
        body={
            "item": {
                "@microsoft.graph.conflictBehavior": conflict_behavior,
                "name": str(payload.get("file_name") or payload.get("name")),
            }
        },
    )


def _presentation_replace_upload_session_request(payload: Mapping[str, Any]) -> GraphRequest:
    return GraphRequest("POST", f"{_presentation_item_path(payload)}/createUploadSession", body={"item": {}})


def _presentation_metadata(data: Any) -> dict[str, Any]:
    item = data if isinstance(data, Mapping) else {}
    parent = item.get("parentReference") if isinstance(item.get("parentReference"), Mapping) else {}
    return {
        "drive_id": parent.get("driveId"),
        "item_id": item.get("id"),
        "name": item.get("name"),
        "web_url": item.get("webUrl"),
        "size": item.get("size"),
        "last_modified_at": item.get("lastModifiedDateTime"),
    }


def _is_powerpoint_item(item: Any, allowed_extensions: tuple[str, ...] = _POWERPOINT_EXTENSIONS) -> bool:
    if not isinstance(item, Mapping):
        return False
    name = str(item.get("name") or "").lower()
    return name.endswith(allowed_extensions)


def _powerpoint_file_name(payload: Mapping[str, Any], default: str) -> str:
    output = payload.get("output") if isinstance(payload.get("output"), Mapping) else {}
    return str(output.get("file_name") or payload.get("file_name") or payload.get("name") or default)


def _powerpoint_output_payload(payload: Mapping[str, Any], *, default_name: str) -> dict[str, Any]:
    output = payload.get("output") if isinstance(payload.get("output"), Mapping) else {}
    return {
        "drive_id": output.get("drive_id") or payload.get("drive_id"),
        "folder_id": output.get("folder_id") or payload.get("folder_id"),
        "file_name": _powerpoint_file_name(payload, default_name),
        "conflict_behavior": output.get("conflict_behavior") or payload.get("conflict_behavior") or "rename",
    }


def _engine_output_options(payload: Mapping[str, Any]) -> dict[str, Any]:
    output = payload.get("output") if isinstance(payload.get("output"), Mapping) else {}
    return {key: output[key] for key in ("mode", "file_name") if output.get(key) not in (None, "")}


def _safe_content_ref(value: Any) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        message = "PowerPoint content references must be drive item mappings."
        raise MicrosoftAdapterError(message, code=MicrosoftErrorCode.INVALID_INPUT, details={"operation": "powerpoint"})
    forbidden = {"url", "host", "path", "endpoint", "headers", "authorization"}
    if forbidden.intersection(str(key).lower() for key in value):
        message = "PowerPoint content references cannot contain arbitrary URL, path, endpoint, or header fields."
        raise MicrosoftAdapterError(message, code=MicrosoftErrorCode.INVALID_INPUT, details={"operation": "powerpoint"})
    return value


_ALLOWED_DRIVE_ITEM_REF_KEYS = {"drive_id", "item_id"}
_ALLOWED_IMAGE_CONTENT_TYPES = {"image/png", "image/jpeg", "image/gif"}


def _safe_drive_item_ref(value: Any, operation: str) -> Mapping[str, Any]:
    ref = _safe_content_ref(value)
    unexpected = set(ref) - _ALLOWED_DRIVE_ITEM_REF_KEYS
    if unexpected or ref.get("item_id") in (None, ""):
        message = "PowerPoint image references must contain only drive_id and item_id fields."
        raise MicrosoftAdapterError(message, code=MicrosoftErrorCode.INVALID_INPUT, details={"operation": operation})
    return ref


def _normalized_content_type(content_type: str | None) -> str:
    return str(content_type or "").split(";", 1)[0].strip().lower()


def _validated_image_content_type(content_type: str | None, operation: str) -> str:
    normalized = _normalized_content_type(content_type)
    if normalized == "image/svg+xml":
        message = "PowerPoint image references cannot use SVG content unless it is explicitly sanitized first."
        raise MicrosoftAdapterError(message, code=MicrosoftErrorCode.INVALID_INPUT, details={"operation": operation})
    if normalized not in _ALLOWED_IMAGE_CONTENT_TYPES:
        message = "PowerPoint image references must resolve to PNG, JPEG, or GIF content."
        raise MicrosoftAdapterError(
            message,
            code=MicrosoftErrorCode.INVALID_INPUT,
            details={"operation": operation, "content_type": normalized or None},
        )
    return normalized


def _drive_item_metadata(data: Any) -> dict[str, Any]:
    item = data if isinstance(data, Mapping) else {}
    parent = item.get("parentReference") if isinstance(item.get("parentReference"), Mapping) else {}
    return {
        "drive_id": parent.get("driveId"),
        "item_id": item.get("id"),
        "name": item.get("name"),
        "size": item.get("size"),
        "last_modified_at": item.get("lastModifiedDateTime"),
    }


# Graph's /sites is a search endpoint wearing a collection's clothes: with no `search` term
# it returns an empty list rather than every site. So "list the sites" answered "there are
# none" -- a silent wrong answer, not an error, and one an agent reports with confidence.
# `*` is the documented way to match them all.
_SHAREPOINT_ALL_SITES = "*"


def _sharepoint_sites_list_request(payload: Mapping[str, Any]) -> GraphRequest:
    """List sites, defaulting to all of them rather than none.

    The operation is named list_sites and advertises `query` as optional, so omitting it
    plainly means "all sites". Sending no search term satisfied Graph and returned nothing,
    which is the worst kind of failure: the caller cannot tell an empty tenant from an
    unasked question.
    """
    params = _optional_params(payload, "top")
    query = payload.get("query")
    term = str(query).strip() if query is not None else ""
    params["search"] = term or _SHAREPOINT_ALL_SITES
    return GraphRequest("GET", "/sites", params)


def _sharepoint_search_documents_request(payload: Mapping[str, Any]) -> GraphRequest:
    """Search one site's document library.

    Falling back to ``/me/drive`` here searched the caller's personal OneDrive and reported
    the result as a SharePoint search -- either nothing, or somebody else's files. A search
    with no site to search is not a search, so it is refused.
    """
    root = _sharepoint_drive_root(payload, "sharepoint.search_documents")
    query = _segment(payload.get("query", ""))
    return GraphRequest("GET", f"{root}/root/search(q='{query}')", _optional_params(payload, "top"))


def _sharepoint_list_items_request(payload: Mapping[str, Any]) -> GraphRequest:
    site_id = require_field(payload, "site_id", "sharepoint.list_items", hint=_SITE_HINT)
    list_id = require_field(payload, "list_id", "sharepoint.list_items", hint=_SHAREPOINT_LIST_HINT)
    return GraphRequest(
        "GET",
        f"/sites/{_segment(site_id)}/lists/{_segment(list_id)}/items",
        _optional_params(payload, "top", "filter", "select"),
    )


def _sharepoint_create_list_item_request(payload: Mapping[str, Any]) -> GraphRequest:
    site_id = require_field(payload, "site_id", "sharepoint.create_list_item", hint=_SITE_HINT)
    list_id = require_field(payload, "list_id", "sharepoint.create_list_item", hint=_SHAREPOINT_LIST_HINT)
    return GraphRequest(
        "POST",
        f"/sites/{_segment(site_id)}/lists/{_segment(list_id)}/items",
        body={"fields": dict(payload.get("fields") or {})},
    )


def _sharepoint_update_list_item_request(payload: Mapping[str, Any]) -> GraphRequest:
    site_id = require_field(payload, "site_id", "sharepoint.update_list_item", hint=_SITE_HINT)
    list_id = require_field(payload, "list_id", "sharepoint.update_list_item", hint=_SHAREPOINT_LIST_HINT)
    item_id = require_field(payload, "item_id", "sharepoint.update_list_item", hint=_SHAREPOINT_ITEM_HINT)
    return GraphRequest(
        "PATCH",
        f"/sites/{_segment(site_id)}/lists/{_segment(list_id)}/items/{_segment(item_id)}/fields",
        body=dict(payload.get("fields") or {}),
    )


def _sharepoint_delete_item_request(payload: Mapping[str, Any]) -> GraphRequest:
    item_id = require_field(payload, "item_id", "sharepoint.delete_item", hint=_SHAREPOINT_ITEM_HINT)
    if payload.get("list_id"):
        site_id = require_field(payload, "site_id", "sharepoint.delete_item", hint=_SITE_HINT)
        path = f"/sites/{_segment(site_id)}/lists/{_segment(payload['list_id'])}/items/{_segment(item_id)}"
    else:
        path = f"{_sharepoint_drive_root(payload, 'sharepoint.delete_item')}/items/{_segment(item_id)}"
    return GraphRequest("DELETE", path, body={})


def _chat_message_body(payload: Mapping[str, Any]) -> dict[str, Any]:
    message = payload.get("message")
    content = message.get("content") if isinstance(message, Mapping) else message
    return {"body": {"contentType": "html", "content": str(content or "")}}


def _teams_send_channel_message_request(payload: Mapping[str, Any]) -> GraphRequest:
    team_id = require_field(payload, "team_id", "teams.send_channel_message", hint=_TEAM_HINT)
    channel_id = require_field(payload, "channel_id", "teams.send_channel_message", hint=_CHANNEL_HINT)
    return GraphRequest(
        "POST",
        f"/teams/{_segment(team_id)}/channels/{_segment(channel_id)}/messages",
        body=_chat_message_body(payload),
    )


def _teams_send_chat_message_request(payload: Mapping[str, Any]) -> GraphRequest:
    return GraphRequest(
        "POST",
        f"/chats/{_required_segment(payload, 'chat_id', 'teams.send_chat_message', _CHAT_HINT)}/messages",
        body=_chat_message_body(payload),
    )


def _teams_notify_user_request(payload: Mapping[str, Any]) -> GraphRequest:
    return GraphRequest(
        "POST",
        f"/users/{_required_segment(payload, 'user_id', 'teams.notify_user', _TEAM_HINT)}/chats",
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


def _bookings_path(payload: Mapping[str, Any], operation: str, suffix: str) -> str:
    """Path under one Bookings business, which every Bookings operation is scoped to."""
    business_id = _required_segment(payload, "business_id", operation, _BUSINESS_HINT)
    return f"/solutions/bookingBusinesses/{business_id}/{suffix}"


def _bookings_create_appointment_request(payload: Mapping[str, Any]) -> GraphRequest:
    business_id = _required_segment(payload, "business_id", "bookings.create_appointment", _BUSINESS_HINT)
    return GraphRequest(
        "POST",
        f"/solutions/bookingBusinesses/{business_id}/appointments",
        body=_bookings_appointment_payload(payload),
    )


def _bookings_cancel_appointment_request(payload: Mapping[str, Any]) -> GraphRequest:
    business_id = _required_segment(payload, "business_id", "bookings.cancel_appointment", _BUSINESS_HINT)
    appointment_id = _required_segment(payload, "appointment_id", "bookings.cancel_appointment", _BUSINESS_HINT)
    return GraphRequest(
        "POST",
        f"/solutions/bookingBusinesses/{business_id}/appointments/{appointment_id}/cancel",
        body=_bookings_cancel_payload(payload),
    )


def _planner_tasks_list_request(payload: Mapping[str, Any]) -> GraphRequest:
    if payload.get("bucket_id"):
        path = f"/planner/buckets/{_segment(payload.get('bucket_id'))}/tasks"
    else:
        path = f"/planner/plans/{_required_segment(payload, 'plan_id', 'planner.list_tasks', _PLAN_HINT)}/tasks"
    return GraphRequest("GET", path, _optional_params(payload, "top"))


# plannerTask properties a caller may set, in both the snake_case this connector uses and the
# camelCase Graph documents. Only four were mapped, so `percentComplete` -- the only way to mark
# a Planner task done, and the most common update anyone makes -- was dropped on the floor and
# the PATCH reported success having changed nothing.
_PLANNER_TASK_FIELDS = {
    "plan_id": "planId",
    "planid": "planId",
    "bucket_id": "bucketId",
    "bucketid": "bucketId",
    "title": "title",
    "due_date": "dueDateTime",
    "duedate": "dueDateTime",
    "duedatetime": "dueDateTime",
    "start_date": "startDateTime",
    "startdatetime": "startDateTime",
    "percent_complete": "percentComplete",
    "percentcomplete": "percentComplete",
    "priority": "priority",
    "assignments": "assignments",
    "applied_categories": "appliedCategories",
    "appliedcategories": "appliedCategories",
    "order_hint": "orderHint",
    "orderhint": "orderHint",
}


def _planner_task_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Build a plannerTask PATCH body from the caller's changes.

    ``changes`` is advertised as a free-form object with no key list, so a caller reasonably
    sends Graph's own spelling. Accepting both spellings is what makes the field usable; the
    previous four-key snake_case-only mapping meant ``{"percentComplete": 100}`` produced an
    empty body and a no-op PATCH that reported success.
    """
    raw_changes = payload.get("changes")
    changes = raw_changes if isinstance(raw_changes, Mapping) else payload
    body: dict[str, Any] = {}
    for key, value in changes.items():
        target = _PLANNER_TASK_FIELDS.get(str(key).replace("-", "_").casefold())
        if target and value not in (None, ""):
            body[target] = value
    return body


def _planner_assign_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    user_id = str(payload.get("user_id"))
    return {"assignments": {user_id: {"@odata.type": "microsoft.graph.plannerAssignment", "orderHint": " !"}}}


def _workbook_item_path(payload: Mapping[str, Any], operation: str = "excel.read_workbook") -> str:
    """Address a workbook, defaulting to the caller's own drive.

    Every Excel operation routes through here, and the path was built unconditionally as
    ``/drives/{drive_id}/items/...``. A caller who has only an item id -- which is what
    ``onedrive.search_files`` hands back, and therefore all an agent normally holds --
    produced ``/drives//items/...`` and Graph rejected the lot with 400 invalidRequest. So
    all seven Excel operations failed for the ordinary case of "read my spreadsheet".

    The drive builders already fall back to ``/me/drive`` for exactly this reason; Excel
    simply never did.
    """
    drive_id = payload.get("drive_id")
    root = f"/drives/{_segment(drive_id)}" if drive_id else "/me/drive"
    return f"{root}/items/{_segment(require_field(payload, 'item_id', operation, hint=_FILE_HINT))}/workbook"


def _wants(value: Any) -> bool:
    """Whether a caller asked for an optional extra, tolerating the string forms a model sends."""
    if isinstance(value, bool):
        return value
    return str(value).strip().casefold() in {"true", "yes", "1"}


@dataclass(frozen=True)
class _AnalyzeWorkbookOperation:
    """Summarise a workbook, fetching tables when the caller asks for them.

    ``include_tables`` and ``include_ranges`` were advertised and read by nothing -- a
    repo-wide grep found them only in the registry line that declared them. An agent asked to
    "analyse this workbook including its tables" set the flag, received a worksheet list with
    no tables and no error, and concluded the workbook had none.

    Tables need a second Graph call, so they are fetched only when asked for. A failure there
    is reported in the payload rather than raised: the worksheet list is still a useful answer,
    and losing it because an optional extra failed would be a worse trade.
    """

    async def execute(self, context: GraphExecutionContext) -> dict[str, Any]:
        payload = context.payload
        base = _workbook_item_path(payload)
        response = await context.send(
            context.operation, GraphRequest("GET", f"{base}/worksheets"), context.access_token
        )
        analysis: dict[str, Any] = {"worksheets": _get_value_collection(_graph_response_body(response))}

        if _wants(payload.get("include_tables")):
            try:
                tables = await context.send(
                    context.operation, GraphRequest("GET", f"{base}/tables"), context.access_token
                )
            except Exception as exc:  # noqa: BLE001 - see docstring: the worksheets are still worth returning
                analysis["tables_error"] = str(exc)[:200]
            else:
                analysis["tables"] = _get_value_collection(_graph_response_body(tables))

        return {"analysis": analysis}


def _excel_worksheet_path(payload: Mapping[str, Any], operation: str = "excel.read_worksheet") -> str:
    worksheet_id = require_field(payload, "worksheet_id", operation, hint=_WORKSHEET_HINT)
    return f"{_workbook_item_path(payload, operation)}/worksheets/{_segment(worksheet_id)}"


def _excel_range_path(payload: Mapping[str, Any], operation: str = "excel.read_range") -> str:
    address = require_field(payload, "address", operation, hint=_ADDRESS_HINT)
    return f"{_excel_worksheet_path(payload, operation)}/range(address='{quote(str(address), safe='')}')"


def _excel_range_request(payload: Mapping[str, Any]) -> GraphRequest:
    return GraphRequest("GET", _excel_range_path(payload, "excel.read_range"))


def _excel_append_rows_request(payload: Mapping[str, Any]) -> GraphRequest:
    # table_id is genuinely optional: with one, rows are appended to a table; without, they
    # are written to an explicit range instead. Requiring it would remove that second form.
    body = {"values": payload.get("values", [])}
    table_id = payload.get("table_id")
    if table_id:
        path = f"{_workbook_item_path(payload, 'excel.append_rows')}/tables/{_segment(table_id)}/rows/add"
        return GraphRequest("POST", path, body=body)
    return GraphRequest("PATCH", _excel_range_path(payload, "excel.append_rows"), body=body)


def _excel_update_range_request(payload: Mapping[str, Any]) -> GraphRequest:
    body = {"values": payload.get("values", [])}
    return GraphRequest("PATCH", _excel_range_path(payload, "excel.update_range"), body=body)


# Words a caller uses to mean "the usual list" instead of naming one. Graph has no
# such route -- /me/todo/lists/default is a 400 -- and a real To Do list id is a long
# opaque string, never one of these. An agent reaches for them even after listing the
# lists, so they must be caught rather than concatenated into a path.
_TODO_PLACEHOLDER_LIST_IDS = frozenset(
    {"default", "defaultlist", "default list", "primary", "tasks", "my tasks", "todo", "to do", "to-do", "inbox"}
)


def _todo_list_segment(payload: Mapping[str, Any], operation: str) -> str:
    """Resolve the To Do list to act on, refusing clearly rather than building a broken path.

    Every To Do operation except listing the lists themselves is scoped to one list, and
    Graph offers no default-list endpoint -- there is no ``/me/todo/tasks``, and no
    ``/me/todo/lists/default``. Both an absent id and a placeholder one therefore produced
    a bare 400 invalidRequest naming nothing.

    Unlike a calendar, this cannot be resolved to a sensible default: the id has to come
    from ``todo.list_task_lists``. So the remedy is stated instead, and stated the same way
    for both mistakes, because from the caller's side they are the same mistake -- not
    having supplied a usable list id.
    """
    raw = payload.get("task_list_id") or payload.get("list_id")
    list_id = "" if raw is None else str(raw).strip()
    if not list_id or list_id.casefold() in _TODO_PLACEHOLDER_LIST_IDS:
        message = (
            f"task_list_id must be an id returned by todo.list_task_lists, not {list_id!r}. "
            "Call todo.list_task_lists first and use the `id` of the list you want."
            if list_id
            else "task_list_id is required. Call todo.list_task_lists first and use the id of the list you want."
        )
        raise MicrosoftAdapterError(message, code=MicrosoftErrorCode.INVALID_INPUT, details={"operation": operation})
    return _segment(list_id)


# Graph's todoTask.status is a closed enum. Anything else in a $filter is a 400.
_TODO_STATUS_VALUES = ("notStarted", "inProgress", "completed", "waitingOnOthers", "deferred")
_TODO_STATUS_BY_FOLD = {value.casefold(): value for value in _TODO_STATUS_VALUES}

# "everything still outstanding" is the obvious thing to ask a to-do list for, and the enum
# cannot say it with `eq` -- so an agent reaches for a value like "notCompleted" that reads
# right and does not exist. These spellings map to `ne 'completed'`, which is what was meant.
_TODO_OUTSTANDING_ALIASES = frozenset(
    {"notcompleted", "not_completed", "not completed", "incomplete", "uncompleted", "open", "active", "pending"}
)


def _todo_task_path(payload: Mapping[str, Any], operation: str) -> str:
    """Path to one task inside a To Do list, for the three task-level writes."""
    return f"/me/todo/lists/{_todo_list_segment(payload, operation)}/tasks/{_segment(payload.get('task_id'))}"


def _todo_status_filter(payload: Mapping[str, Any]) -> str | None:
    """Translate a requested status into a Graph $filter, or refuse with the valid values.

    The field was passed straight through and quoted, so `status: "notCompleted"` became
    `status eq 'notCompleted'` and Graph answered a bare 400 naming nothing. The operation
    advertises `status` without saying what it accepts, so there was no way to get it right
    except by knowing Graph's enum already.
    """
    raw = payload.get("status")
    if raw in (None, "") or not str(raw).strip():
        return None

    requested = str(raw).strip()
    folded = requested.casefold()
    if folded in _TODO_OUTSTANDING_ALIASES:
        return "status ne 'completed'"
    canonical = _TODO_STATUS_BY_FOLD.get(folded)
    if canonical is None:
        message = (
            f"status must be one of {', '.join(_TODO_STATUS_VALUES)} "
            f"(or 'notCompleted' for everything unfinished); got {requested!r}."
        )
        raise MicrosoftAdapterError(
            message, code=MicrosoftErrorCode.INVALID_INPUT, details={"operation": "todo.list_tasks"}
        )
    return f"status eq '{canonical}'"


def _todo_tasks_list_request(payload: Mapping[str, Any]) -> GraphRequest:
    params = _optional_params(payload, "top")
    status_filter = _todo_status_filter(payload)
    if status_filter:
        params["$filter"] = status_filter
    return GraphRequest("GET", f"/me/todo/lists/{_todo_list_segment(payload, 'todo.list_tasks')}/tasks", params)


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


_GRAPH_OPERATIONS: Mapping[str, SimpleGraphOperation] = {
    "outlook.search_emails": SimpleGraphOperation(_mail_messages_list_request, _collection_result("messages")),
    "outlook.read_email": SimpleGraphOperation(_mail_message_get_request, _object_result("message")),
    "outlook.read_email_thread": SimpleGraphOperation(_mail_thread_request, _collection_result("messages")),
    "outlook.create_draft": SimpleGraphOperation(
        _create_draft_request,
        lambda data: {
            "draft_id": data.get("id") if isinstance(data, Mapping) else None,
            "message": dict(data) if isinstance(data, Mapping) else data,
        },
    ),
    "outlook.update_draft": SimpleGraphOperation(
        _update_draft_request,
        lambda data: {
            "draft_id": data.get("id") if isinstance(data, Mapping) else None,
            "message": dict(data) if isinstance(data, Mapping) else data,
        },
    ),
    "outlook.send_draft": SimpleGraphOperation(_send_draft_request, lambda _data: {"message_id": None, "sent": True}),
    "outlook.reply_email": SimpleGraphOperation(_reply_email_request, lambda _data: {"message_id": None, "sent": True}),
    "outlook.archive_email": SimpleGraphOperation(
        _archive_email_request,
        lambda data: {"message_id": data.get("id") if isinstance(data, Mapping) else None, "archived": True},
    ),
    "outlook.delete_email": SimpleGraphOperation(_delete_email_request, lambda _data: {"deleted": True}),
    "calendar.list_events": SimpleGraphOperation(_calendar_events_list_request, _collection_result("events")),
    "calendar.get_event": SimpleGraphOperation(_calendar_event_get_request, _object_result("event")),
    "calendar.find_free_busy": SimpleGraphOperation(_calendar_get_schedule_request, _collection_result("availability")),
    # findMeetingTimes does not answer with an OData collection: it returns a
    # meetingTimeSuggestionsResult, {"meetingTimeSuggestions": [...], "emptySuggestionsReason":
    # "..."} with no "value" key. Reading it as a collection therefore yielded [] for every
    # response, so the operation always reported "no available times" no matter what Graph
    # found -- and mock mode fabricates a populated list, so nothing local ever showed it.
    "calendar.suggest_meeting_times": SimpleGraphOperation(
        _calendar_find_meeting_times_request, _meeting_time_suggestions_result
    ),
    "calendar.create_event": SimpleGraphOperation(_calendar_event_create_request, _object_result("event")),
    "calendar.update_event": SimpleGraphOperation(_calendar_event_update_request, _object_result("event")),
    "calendar.cancel_event": SimpleGraphOperation(_calendar_event_cancel_request, lambda _data: {"cancelled": True}),
    "onedrive.search_files": SimpleGraphOperation(_drive_search_request, _collection_result("files")),
    "onedrive.list_folder": SimpleGraphOperation(_drive_files_list_request, _collection_result("items")),
    "onedrive.read_file": SimpleGraphOperation(_drive_file_metadata_request, _object_result("file")),
    "onedrive.upload_file": _UploadSessionOperation(),
    "onedrive.create_folder": SimpleGraphOperation(_drive_create_folder_request, _object_result("folder")),
    "onedrive.remove_file": SimpleGraphOperation(_drive_delete_request, lambda _data: {"removed": True}),
    "teams.list_teams": _JoinedTeamsOperation(),
    "teams.list_channels": SimpleGraphOperation(
        lambda payload: GraphRequest(
            "GET",
            f"/teams/{_required_segment(payload, 'team_id', 'teams.list_channels', _TEAM_HINT)}/channels",
        ),
        _collection_result("channels"),
    ),
    "teams.list_chats": SimpleGraphOperation(
        lambda payload: GraphRequest("GET", "/me/chats", _optional_params(payload, "top", "filter")),
        _collection_result("chats"),
    ),
    "teams.send_channel_message": SimpleGraphOperation(
        _teams_send_channel_message_request,
        lambda data: {"message_id": data.get("id") if isinstance(data, Mapping) else None, "sent": True},
    ),
    "teams.send_chat_message": SimpleGraphOperation(
        _teams_send_chat_message_request,
        lambda data: {"message_id": data.get("id") if isinstance(data, Mapping) else None, "sent": True},
    ),
    "teams.notify_user": SimpleGraphOperation(
        _teams_notify_user_request,
        lambda data: {"message_id": data.get("id") if isinstance(data, Mapping) else None, "sent": True},
    ),
    "sharepoint.list_sites": SimpleGraphOperation(_sharepoint_sites_list_request, _collection_result("sites")),
    "sharepoint.list_drives": SimpleGraphOperation(
        lambda payload: GraphRequest(
            "GET",
            f"/sites/{_required_segment(payload, 'site_id', 'sharepoint.list_drives', _SITE_HINT)}/drives",
        ),
        _collection_result("drives"),
    ),
    "sharepoint.search_documents": SimpleGraphOperation(
        _sharepoint_search_documents_request,
        _collection_result("documents"),
    ),
    "sharepoint.read_file": SimpleGraphOperation(_sharepoint_file_request, _object_result("file")),
    "sharepoint.list_items": SimpleGraphOperation(_sharepoint_list_items_request, _collection_result("items")),
    "sharepoint.create_list_item": SimpleGraphOperation(_sharepoint_create_list_item_request, _object_result("item")),
    "sharepoint.update_list_item": SimpleGraphOperation(_sharepoint_update_list_item_request, _object_result("item")),
    "sharepoint.delete_item": SimpleGraphOperation(_sharepoint_delete_item_request, lambda _data: {"deleted": True}),
    "todo.list_task_lists": SimpleGraphOperation(
        lambda payload: GraphRequest("GET", "/me/todo/lists", _optional_params(payload, "top")),
        _collection_result("task_lists"),
    ),
    "todo.list_tasks": SimpleGraphOperation(
        _todo_tasks_list_request,
        _collection_result("tasks"),
    ),
    "todo.create_task": SimpleGraphOperation(
        lambda payload: GraphRequest(
            "POST",
            f"/me/todo/lists/{_todo_list_segment(payload, 'todo.create_task')}/tasks",
            body=_todo_task_payload(payload),
        ),
        _object_result("task"),
    ),
    "todo.update_task": SimpleGraphOperation(
        lambda payload: GraphRequest(
            "PATCH",
            _todo_task_path(payload, "todo.update_task"),
            body=_todo_task_payload(payload),
        ),
        _object_result("task"),
    ),
    "todo.complete_task": SimpleGraphOperation(
        lambda payload: GraphRequest(
            "PATCH",
            _todo_task_path(payload, "todo.complete_task"),
            body={"status": "completed"},
        ),
        _object_result("task"),
    ),
    "todo.remove_task": SimpleGraphOperation(
        lambda payload: GraphRequest(
            "DELETE",
            _todo_task_path(payload, "todo.remove_task"),
            body={},
        ),
        lambda _data: {"removed": True},
    ),
    "excel.read_workbook": SimpleGraphOperation(
        lambda payload: GraphRequest("GET", _workbook_item_path(payload)),
        _object_result("workbook"),
    ),
    "excel.read_worksheet": SimpleGraphOperation(
        lambda payload: GraphRequest("GET", _excel_worksheet_path(payload)),
        _object_result("worksheet"),
    ),
    "excel.read_table": SimpleGraphOperation(
        lambda payload: GraphRequest(
            "GET", f"{_workbook_item_path(payload)}/tables/{_segment(payload.get('table_id'))}"
        ),
        _object_result("table"),
    ),
    "excel.read_range": SimpleGraphOperation(_excel_range_request, _object_result("range")),
    "excel.append_rows": SimpleGraphOperation(
        _excel_append_rows_request,
        lambda data: {
            "updated_range": dict(data) if isinstance(data, Mapping) else data,
            "row_count": len(data.get("values", []))
            if isinstance(data, Mapping) and isinstance(data.get("values"), list)
            else None,
        },
    ),
    "excel.update_range": SimpleGraphOperation(_excel_update_range_request, _object_result("updated_range")),
    "excel.analyze_workbook": _AnalyzeWorkbookOperation(),
    # No operation anywhere in the registry returns a Microsoft 365 group id, so an agent
    # following the "an _id must come from an earlier call" rule had nowhere to get one and
    # the operation was unreachable; absent, it built /groups/None/planner/plans. Graph's
    # /me/planner/plans is what "list my plans" means, so that is the default now.
    "planner.list_plans": SimpleGraphOperation(
        lambda payload: GraphRequest(
            "GET",
            f"/groups/{_segment(payload.get('group_id'))}/planner/plans"
            if payload.get("group_id")
            else "/me/planner/plans",
            _optional_params(payload, "top"),
        ),
        _collection_result("plans"),
    ),
    "planner.list_buckets": SimpleGraphOperation(
        lambda payload: GraphRequest(
            "GET",
            f"/planner/plans/{_required_segment(payload, 'plan_id', 'planner.list_buckets', _PLAN_HINT)}/buckets",
        ),
        _collection_result("buckets"),
    ),
    "planner.list_tasks": SimpleGraphOperation(_planner_tasks_list_request, _collection_result("tasks")),
    "planner.create_task": SimpleGraphOperation(
        lambda payload: GraphRequest("POST", "/planner/tasks", body=_planner_task_payload(payload)),
        _object_result("task"),
    ),
    "planner.update_task": SimpleGraphOperation(
        lambda payload: GraphRequest(
            "PATCH",
            f"/planner/tasks/{_required_segment(payload, 'task_id', 'planner.update_task', _PTASK_HINT)}",
            body=_planner_task_payload(payload),
        ),
        _object_result("task"),
    ),
    "planner.assign_task": SimpleGraphOperation(
        lambda payload: GraphRequest(
            "PATCH",
            f"/planner/tasks/{_required_segment(payload, 'task_id', 'planner.assign_task', _PTASK_HINT)}",
            body=_planner_assign_payload(payload),
        ),
        _object_result("task"),
    ),
    "planner.remove_task": SimpleGraphOperation(
        lambda payload: GraphRequest(
            "DELETE",
            f"/planner/tasks/{_required_segment(payload, 'task_id', 'planner.remove_task', _PTASK_HINT)}",
            body={},
        ),
        lambda _data: {"removed": True},
    ),
    "bookings.list_businesses": SimpleGraphOperation(
        lambda payload: GraphRequest("GET", "/solutions/bookingBusinesses", _optional_params(payload, "top")),
        _collection_result("businesses"),
    ),
    "bookings.list_services": SimpleGraphOperation(
        lambda payload: GraphRequest("GET", _bookings_path(payload, "bookings.list_services", "services")),
        _collection_result("services"),
    ),
    "bookings.list_staff": SimpleGraphOperation(
        lambda payload: GraphRequest("GET", _bookings_path(payload, "bookings.list_staff", "staffMembers")),
        _collection_result("staff"),
    ),
    "bookings.create_appointment": SimpleGraphOperation(
        _bookings_create_appointment_request,
        _object_result("appointment"),
    ),
    "bookings.cancel_appointment": SimpleGraphOperation(
        _bookings_cancel_appointment_request,
        lambda _data: {"cancelled": True},
    ),
}

_POWERPOINT_OPERATIONS: tuple[str, ...] = (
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
)


class _PowerPointOperation:
    async def execute(self, context: GraphExecutionContext) -> dict[str, Any]:
        raise MicrosoftAdapterError.operation_not_implemented(context.operation)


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
        _reject_request_control_fields(invoke_request.payload, operation_spec.operation)
        # TODO: PowerPoint remains an adapter special-case until its complete app domain is
        # extracted into graph_operations/powerpoint.py without changing public operation contracts.
        if operation_spec.operation.startswith("powerpoint."):
            return await self._execute_powerpoint(operation_spec.operation, invoke_request.payload, access_token)
        if operation_spec.operation in {"onedrive.download_file", "onedrive.read_file", "sharepoint.read_file"}:
            return await self._download_drive_file(operation_spec.operation, invoke_request.payload, access_token)

        operation = get_graph_operation_handler(operation_spec.operation)
        if operation is None:
            raise MicrosoftAdapterError.operation_not_implemented(operation_spec.operation)
        if isinstance(operation, _UploadSessionOperation):
            return await self._upload_drive_file(invoke_request.payload, access_token)

        context = GraphExecutionContext(
            operation=operation_spec.operation,
            payload=invoke_request.payload,
            access_token=access_token,
            send=self._send,
        )
        return await operation.execute(context)

    async def _execute_powerpoint(
        self,
        operation: str,
        payload: Mapping[str, Any],
        access_token: str,
    ) -> dict[str, Any]:
        if operation == "powerpoint.search_presentations":
            # `top` used to go to Graph as $top while the .pptx filter ran here, so Graph
            # truncated the mixed-type result set *before* presentations were selected: a
            # search with top=5 on a drive whose five best matches are .docx returned an
            # empty list and no error. The limit belongs after the filter.
            response = await self._send(operation, _presentation_search_request(payload), access_token)
            extensions = tuple(str(item).lower() for item in payload.get("file_types") or _POWERPOINT_EXTENSIONS)
            presentations = [
                _presentation_metadata(item)
                for item in _get_value_collection(response.json())
                if _is_powerpoint_item(item, extensions)
            ]
            return {"presentations": presentations[: _positive_limit(payload.get("top")) or None]}
        if operation == "powerpoint.get_presentation_metadata":
            response = await self._send(operation, GraphRequest("GET", _presentation_item_path(payload)), access_token)
            return {"presentation": _presentation_metadata(response.json())}
        if operation == "powerpoint.download_presentation":
            return await self._download_powerpoint(payload, operation, access_token)
        if operation == "powerpoint.extract_text":
            download = await self._download_powerpoint(payload, operation, access_token, raw_content=True)
            file_name = download["presentation"].get("name") or "presentation.pptx"
            return powerpoint_engine.extract_text(download["raw_content"], str(file_name))
        if operation == "powerpoint.create_from_template":
            template_ref = _safe_content_ref(payload.get("template") or payload)
            download = await self._download_powerpoint(template_ref, operation, access_token, raw_content=True)
            content = powerpoint_engine.create_from_template(
                download["raw_content"],
                PowerPointTemplateRequest.model_validate(
                    {
                        "template": payload.get("template") or {},
                        "output": _engine_output_options(payload),
                        "slides": payload.get("slides") or [],
                    }
                ),
                file_name=str(download["presentation"].get("name") or "template.pptx"),
            )
            output = _powerpoint_output_payload(payload, default_name="presentation.pptx")
            presentation = await self._upload_powerpoint_content(operation, output, content, access_token)
            return {"presentation": presentation, "slides_modified": len(payload.get("slides") or []), "warnings": []}
        if operation == "powerpoint.add_slide":
            download = await self._download_powerpoint(payload, operation, access_token, raw_content=True)
            content = powerpoint_engine.add_slide(
                download["raw_content"],
                PowerPointAddSlideRequest.model_validate(
                    {"output": _engine_output_options(payload), "slide": payload.get("slide") or {}}
                ),
                file_name=str(download["presentation"].get("name") or "presentation.pptx"),
            )
            presentation = await self._store_powerpoint_update(operation, payload, content, access_token)
            return {"presentation": presentation, "slides_modified": 1, "warnings": []}
        if operation == "powerpoint.update_slide":
            payload = await self._resolve_powerpoint_images(payload, operation, access_token)
            download = await self._download_powerpoint(payload, operation, access_token, raw_content=True)
            content = powerpoint_engine.update_slide(
                download["raw_content"],
                PowerPointUpdateSlideRequest.model_validate(
                    {
                        "output": _engine_output_options(payload),
                        "slide_selector": payload.get("slide_selector") or {},
                        "updates": payload.get("updates") or {},
                        "image_bytes": payload.get("image_bytes") or {},
                    }
                ),
                file_name=str(download["presentation"].get("name") or "presentation.pptx"),
            )
            presentation = await self._store_powerpoint_update(operation, payload, content, access_token)
            return {"presentation": presentation, "slides_modified": 1, "warnings": []}
        if operation == "powerpoint.upload_presentation":
            content = await self._powerpoint_payload_content(payload, operation, access_token)
            output = {
                "drive_id": payload.get("drive_id"),
                "folder_id": payload.get("folder_id"),
                "file_name": payload.get("file_name"),
                "conflict_behavior": payload.get("conflict_behavior") or "rename",
            }
            return {"presentation": await self._upload_powerpoint_content(operation, output, content, access_token)}
        if operation == "powerpoint.replace_presentation":
            content = await self._powerpoint_payload_content(payload, operation, access_token)
            return {"presentation": await self._replace_powerpoint_content(operation, payload, content, access_token)}
        if operation == "powerpoint.delete_presentation":
            await self._send(operation, GraphRequest("DELETE", _presentation_item_path(payload), body={}), access_token)
            return {"deleted": True}
        raise MicrosoftAdapterError.operation_not_implemented(operation)

    async def _download_powerpoint(
        self,
        payload: Mapping[str, Any],
        operation: str,
        access_token: str,
        *,
        raw_content: bool = False,
    ) -> dict[str, Any]:
        metadata_response = await self._send(
            operation, GraphRequest("GET", _presentation_item_path(payload)), access_token
        )
        content_response = await self._send(
            operation, GraphRequest("GET", _presentation_content_path(payload)), access_token
        )
        presentation = _presentation_metadata(metadata_response.json())
        if raw_content:
            return {"presentation": presentation, "raw_content": content_response.content}
        content = base64.b64encode(content_response.content).decode("ascii")
        return {"presentation": presentation, "content": content}

    async def _store_powerpoint_update(
        self,
        operation: str,
        payload: Mapping[str, Any],
        content: bytes,
        access_token: str,
    ) -> dict[str, Any]:
        output = payload.get("output") if isinstance(payload.get("output"), Mapping) else {}
        if output.get("mode") == "replace":
            return await self._replace_powerpoint_content(operation, payload, content, access_token)
        upload_payload = _powerpoint_output_payload(
            payload, default_name=_powerpoint_file_name(payload, "updated.pptx")
        )
        return await self._upload_powerpoint_content(operation, upload_payload, content, access_token)

    async def _powerpoint_payload_content(
        self,
        payload: Mapping[str, Any],
        operation: str,
        access_token: str,
    ) -> bytes:
        if payload.get("content") not in (None, ""):
            content_size = _inline_content_length(payload.get("content"))
            if content_size > _POWERPOINT_INLINE_CONTENT_LIMIT_BYTES:
                message = (
                    "Inline PowerPoint content is too large. Use content_ref for upload/replace operations "
                    "instead of sending file bytes/base64 in the payload."
                )
                raise MicrosoftAdapterError(
                    message,
                    code=MicrosoftErrorCode.INVALID_INPUT,
                    details={
                        "operation": operation,
                        "content_size": content_size,
                        "limit": _POWERPOINT_INLINE_CONTENT_LIMIT_BYTES,
                    },
                )
            return _content_bytes(payload.get("content"))
        if payload.get("content_ref") not in (None, ""):
            content_ref = _safe_content_ref(payload.get("content_ref"))
            download = await self._download_powerpoint(content_ref, operation, access_token, raw_content=True)
            return download["raw_content"]
        message = "PowerPoint upload content is required."
        raise MicrosoftAdapterError(message, code=MicrosoftErrorCode.INVALID_INPUT, details={"operation": operation})

    async def _resolve_powerpoint_images(
        self,
        payload: Mapping[str, Any],
        operation: str,
        access_token: str,
    ) -> dict[str, Any]:
        updates = dict(payload.get("updates") or {}) if isinstance(payload.get("updates"), Mapping) else {}
        images = updates.get("images") if isinstance(updates.get("images"), Mapping) else {}
        image_bytes: dict[str, bytes] = {}
        for name, image_ref in images.items():
            if isinstance(image_ref, Mapping) and isinstance(image_ref.get("content"), bytes):
                image_bytes[str(name)] = image_ref["content"]
                continue
            download = await self._download_drive_item_bytes(image_ref, operation, access_token)
            image_bytes[str(name)] = download.content
        if not image_bytes:
            return dict(payload)
        resolved = dict(payload)
        resolved["image_bytes"] = image_bytes
        return resolved

    async def _download_drive_item_bytes(
        self,
        drive_item: Any,
        operation: str,
        access_token: str,
    ) -> _DownloadedDriveItem:
        """Download Graph DriveItem bytes through fixed drive item paths only."""
        ref = _safe_drive_item_ref(drive_item, operation)
        metadata_response = await self._send(operation, _drive_file_metadata_request(ref), access_token)
        content_response = await self._send(operation, _drive_file_content_request(ref), access_token)
        content_type = _validated_image_content_type(content_response.headers.get("content-type"), operation)
        metadata = metadata_response.json()
        safe_metadata = _drive_item_metadata(metadata)
        safe_metadata.update({"content_type": content_type, "content_length": len(content_response.content)})
        return _DownloadedDriveItem(
            content=content_response.content,
            metadata=safe_metadata,
            content_type=content_type,
        )

    async def _upload_powerpoint_content(
        self,
        operation: str,
        payload: Mapping[str, Any],
        content: bytes,
        access_token: str,
    ) -> dict[str, Any]:
        # PowerPoint uploads always start from fixed OneDrive createUploadSession paths chosen by this adapter.
        session_response = await self._send(operation, _presentation_upload_session_request(payload), access_token)
        return await upload_session.upload_bytes_to_graph_session(
            operation=operation,
            session=session_response.json(),
            content=content,
            normalize_metadata=_presentation_metadata,
        )

    async def _replace_powerpoint_content(
        self,
        operation: str,
        payload: Mapping[str, Any],
        content: bytes,
        access_token: str,
    ) -> dict[str, Any]:
        session_response = await self._send(
            operation, _presentation_replace_upload_session_request(payload), access_token
        )
        return await upload_session.upload_bytes_to_graph_session(
            operation=operation,
            session=session_response.json(),
            content=content,
            normalize_metadata=_presentation_metadata,
        )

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

    async def _send(self, operation: str, graph_request: GraphRequest, access_token: str) -> httpx.Response:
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
        if response.is_redirect:
            response = await self._follow_download_redirect(operation, response, settings)
        if not response.is_success:
            message = "Microsoft Graph request failed."
            raise MicrosoftAdapterError(
                message,
                code=MicrosoftErrorCode.MICROSOFT_API_ERROR,
                details=_response_error_details(operation, response),
            )
        return response

    async def _follow_download_redirect(
        self,
        operation: str,
        response: httpx.Response,
        settings: MicrosoftConnectorSettings,
    ) -> httpx.Response:
        """Fetch the pre-authenticated download URL Graph redirects file content to.

        ``/items/{id}/content`` never returns bytes directly: Graph answers 302 with a
        short-lived storage URL. httpx does not follow redirects by default, so every
        file read -- ``onedrive.read_file``, ``onedrive.download_file`` and
        ``sharepoint.read_file`` -- failed on any real file with a bare 302.

        The Authorization header is deliberately not carried over. The target is a
        different host and the URL already authenticates itself, so forwarding the Graph
        bearer token would hand a live credential to a service that has no need of it.
        The location is only trusted as far as requiring HTTPS; it is chosen by Microsoft
        in an authenticated response, never by the caller.
        """
        location = response.headers.get("location")
        if not location or not str(location).lower().startswith("https://"):
            message = "Microsoft Graph request failed."
            raise MicrosoftAdapterError(
                message,
                code=MicrosoftErrorCode.MICROSOFT_API_ERROR,
                details=_response_error_details(operation, response),
            )
        try:
            async with httpx.AsyncClient(timeout=settings.http_timeout_seconds, follow_redirects=True) as client:
                return await client.get(location)
        except httpx.HTTPError as exc:
            message = "Microsoft Graph request failed."
            raise MicrosoftAdapterError(
                message,
                code=MicrosoftErrorCode.MICROSOFT_API_ERROR,
                details=_http_error_details(operation, exc),
            ) from exc

    async def _upload_drive_file(self, payload: Mapping[str, Any], access_token: str) -> dict[str, Any]:
        """Upload OneDrive content via a fixed Graph upload-session route.

        The session URL is returned by Microsoft Graph after the adapter chooses the
        registered createUploadSession path; callers never provide arbitrary URLs.
        """
        session_response = await self._send(
            "onedrive.upload_file", _drive_upload_session_request(payload), access_token
        )
        content = _content_bytes(payload.get("content", b""))
        file_metadata = await upload_session.upload_bytes_to_graph_session(
            operation="onedrive.upload_file",
            session=session_response.json(),
            content=content,
        )
        return {"file": file_metadata}


def _http_error_details(operation: str, exc: httpx.HTTPError) -> dict[str, Any]:
    response = getattr(exc, "response", None)
    if isinstance(response, httpx.Response):
        return _response_error_details(operation, response)
    return {"operation": operation}


# Graph error codes are a fixed Microsoft vocabulary -- "BadRequest",
# "ErrorInvalidIdMalformed", "ErrorItemNotFound". Bounded anyway as a belt-and-braces
# measure against an unexpected server response.
_MAX_GRAPH_ERROR_CODE = 100


def _response_error_details(operation: str, response: httpx.Response) -> dict[str, Any]:
    details: dict[str, Any] = {"operation": operation, "status_code": response.status_code}
    for header in _REQUEST_ID_HEADERS:
        value = response.headers.get(header)
        if value:
            details[header.replace("-", "_")] = value
    _add_error_details_from_body(details, response)
    return details


def _add_error_details_from_body(details: dict[str, Any], response: httpx.Response) -> None:
    """Carry Graph's own diagnosis of the failure into the connector error.

    Without this a rejected request reports only "Microsoft Graph request failed" with a
    status code, which is not enough to tell a malformed search term from a missing
    permission from a bad item id -- neither for a developer reading logs nor for an agent
    deciding whether to retry differently.

    Only ``error.code`` is carried, never ``error.message``. The code is a fixed Microsoft
    vocabulary and describes the request; the message is free text that can quote request
    content back, and a Graph 429 has been observed returning a bearer token in it. There
    is no reliable way to redact an arbitrary secret from prose, so the prose is dropped --
    the code alone identifies the fault.
    """
    try:
        body = response.json()
    except ValueError:
        return
    if not isinstance(body, Mapping):
        return
    error = body.get("error")
    if not isinstance(error, Mapping):
        return

    code = error.get("code")
    if code:
        details["graph_error_code"] = str(code)[:_MAX_GRAPH_ERROR_CODE]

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


register_graph_operations(_GRAPH_OPERATIONS)
register_graph_operations({name: _PowerPointOperation() for name in _POWERPOINT_OPERATIONS})

__all__ = [
    "GraphExecutionContext",
    "GraphOperationHandler",
    "GraphRequest",
    "MicrosoftGraphAdapter",
    "SimpleGraphOperation",
    "get_graph_operation_handler",
    "list_graph_live_operation_names",
    "register_graph_operations",
]
