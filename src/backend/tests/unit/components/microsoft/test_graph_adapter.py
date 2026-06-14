from __future__ import annotations

import httpx
import pytest
import respx
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
from lfx.components.microsoft.connector_service.adapters.base import MicrosoftAdapterError, RateLimitError
from lfx.components.microsoft.connector_service.adapters.graph import (
    GraphExecutionContext,
    GraphRequest,
    MicrosoftGraphAdapter,
    get_graph_operation_handler,
    list_graph_live_operation_names,
    register_graph_operations,
)
from lfx.components.microsoft.connector_service.registry.operations import get_operation_spec


def _legacy_operation(*parts: str) -> str:
    return ".".join(parts)


_ACCESS_TOKEN = "secret-access-token"  # noqa: S105
_GRAPH_MESSAGES_URL = "https://graph.microsoft.com/v1.0/me/messages"


def test_list_graph_live_operation_names_includes_powerpoint_operations() -> None:
    operations = list_graph_live_operation_names()

    assert "powerpoint.search_presentations" in operations
    assert "powerpoint.create_from_template" in operations
    assert "powerpoint.update_slide" in operations


def test_graph_operation_registry_rejects_duplicate_handler_registration() -> None:
    existing_handler = get_graph_operation_handler("powerpoint.search_presentations")
    assert existing_handler is not None

    with pytest.raises(ValueError, match="Duplicate Microsoft Graph operation handler registration"):
        register_graph_operations({"powerpoint.search_presentations": existing_handler})


@pytest.mark.asyncio
async def test_graph_adapter_unknown_operation_returns_operation_not_implemented() -> None:
    spec = get_operation_spec("outlook.search_emails").model_copy(update={"operation": "graph.unknown_operation"})

    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await MicrosoftGraphAdapter().execute(
            spec,
            MicrosoftInvokeRequest(
                operation="graph.unknown_operation",
                connection_id="conn-1",
                service=spec.service,
                application=spec.application,
                api_family=spec.api_family,
                risk_level=spec.risk_level,
                required_scopes=list(spec.required_scopes),
                payload={},
            ),
            _ACCESS_TOKEN,
        )

    assert exc_info.value.code == MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED.value
    assert exc_info.value.details == {"operation": "graph.unknown_operation"}


async def _execute(operation: str, payload: dict[str, object] | None = None) -> dict[str, object]:
    spec = get_operation_spec(operation)
    return await MicrosoftGraphAdapter().execute(
        spec,
        MicrosoftInvokeRequest(
            operation=operation,
            connection_id="conn-1",
            service=spec.service,
            application=spec.application,
            api_family=spec.api_family,
            risk_level=spec.risk_level,
            required_scopes=list(spec.required_scopes),
            payload=payload or {},
        ),
        _ACCESS_TOKEN,
    )


@pytest.mark.asyncio
async def test_internal_graph_get_me_handler_builds_profile_request() -> None:
    handler = get_graph_operation_handler("graph.me.get")
    assert handler is not None
    sent_requests: list[tuple[str, GraphRequest, str]] = []

    async def send(operation: str, request: GraphRequest, access_token: str) -> httpx.Response:
        sent_requests.append((operation, request, access_token))
        return httpx.Response(
            200,
            json={
                "id": "user-1",
                "displayName": "Ada Lovelace",
                "mail": "ada@example.com",
                "userPrincipalName": "ada@contoso.example",
                "jobTitle": "Principal Engineer",
            },
        )

    result = await handler.execute(
        GraphExecutionContext(
            operation="graph.me.get",
            payload={},
            access_token=_ACCESS_TOKEN,
            send=send,
        )
    )

    assert result == {
        "id": "user-1",
        "displayName": "Ada Lovelace",
        "mail": "ada@example.com",
        "userPrincipalName": "ada@contoso.example",
    }
    assert len(sent_requests) == 1
    operation, request, access_token = sent_requests[0]
    assert operation == "graph.me.get"
    assert access_token == _ACCESS_TOKEN
    assert request.method == "GET"
    assert request.path == "/me"


@pytest.mark.asyncio
@respx.mock
async def test_graph_adapter_uses_application_operation_authorization() -> None:
    route = respx.get(_GRAPH_MESSAGES_URL).mock(return_value=httpx.Response(200, json={"value": [{"id": "message-1"}]}))

    result = await _execute("outlook.search_emails")

    assert result == {"messages": [{"id": "message-1"}]}
    assert _ACCESS_TOKEN not in repr(result)
    assert route.called
    request = route.calls[0].request
    assert request.headers["Authorization"] == f"Bearer {_ACCESS_TOKEN}"
    assert str(request.url) == _GRAPH_MESSAGES_URL


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("url", "https://evil.example/steal"),
        ("host", "evil.example"),
        ("path", "/users"),
        ("endpoint", "https://attacker.example/token"),
        ("headers", {"x-evil": "true"}),
        ("Authorization", "Bearer nope"),
    ],
)
async def test_graph_adapter_rejects_payload_request_control_fields(field: str, value: object) -> None:
    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await _execute("outlook.search_emails", {field: value})

    assert exc_info.value.code == MicrosoftErrorCode.INVALID_INPUT.value
    assert exc_info.value.details == {"operation": "outlook.search_emails", "fields": [field.lower()]}


@pytest.mark.asyncio
@respx.mock
async def test_old_graph_public_operation_names_are_not_accepted() -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        get_operation_spec(_legacy_operation("graph", "mail", "messages", "list"))

    assert exc_info.value.code == MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED.value
    assert exc_info.value.details == {"operation": _legacy_operation("graph", "mail", "messages", "list")}
    assert not respx.calls


@pytest.mark.asyncio
@respx.mock
async def test_graph_adapter_maps_429_to_rate_limited_without_token_leak() -> None:
    respx.get(_GRAPH_MESSAGES_URL).mock(
        return_value=httpx.Response(429, json={"error": {"message": _ACCESS_TOKEN}}, headers={"request-id": "req-1"})
    )

    with pytest.raises(RateLimitError) as exc_info:
        await _execute("outlook.search_emails")

    assert exc_info.value.code == MicrosoftErrorCode.RATE_LIMITED.value
    assert exc_info.value.details == {
        "operation": "outlook.search_emails",
        "status_code": 429,
        "request_id": "req-1",
    }
    assert _ACCESS_TOKEN not in repr(exc_info.value.details)
    assert _ACCESS_TOKEN not in str(exc_info.value.to_dict())


@pytest.mark.asyncio
@respx.mock
async def test_graph_adapter_maps_httpx_error_to_microsoft_api_error_without_token_leak() -> None:
    request = httpx.Request("GET", _GRAPH_MESSAGES_URL, headers={"Authorization": f"Bearer {_ACCESS_TOKEN}"})
    respx.get(_GRAPH_MESSAGES_URL).mock(side_effect=httpx.ConnectError("connection failed", request=request))

    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await _execute("outlook.search_emails")

    assert exc_info.value.code == MicrosoftErrorCode.MICROSOFT_API_ERROR.value
    assert exc_info.value.details == {"operation": "outlook.search_emails"}
    assert _ACCESS_TOKEN not in repr(exc_info.value.details)
    assert _ACCESS_TOKEN not in str(exc_info.value.to_dict())


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(
    ("operation", "payload", "method", "path"),
    [
        ("outlook.create_draft", {"subject": "Hi"}, "POST", "/me/messages"),
        ("outlook.update_draft", {"draft_id": "draft/1", "subject": "Hi"}, "PATCH", "/me/messages/draft%2F1"),
        ("outlook.send_draft", {"draft_id": "draft/1"}, "POST", "/me/messages/draft%2F1/send"),
        ("outlook.reply_email", {"message_id": "msg/1", "body": "Hi"}, "POST", "/me/messages/msg%2F1/reply"),
        ("outlook.archive_email", {"message_id": "msg/1"}, "POST", "/me/messages/msg%2F1/move"),
        ("outlook.delete_email", {"message_id": "msg/1"}, "DELETE", "/me/messages/msg%2F1"),
        (
            "calendar.find_free_busy",
            {"attendees": ["a@example.com"], "start": "2025-01-15T12:00:00", "end": "2025-01-15T13:00:00"},
            "POST",
            "/me/calendar/getSchedule",
        ),
        (
            "calendar.suggest_meeting_times",
            {"attendees": ["a@example.com"], "start": "2025-01-15T12:00:00", "end": "2025-01-15T13:00:00"},
            "POST",
            "/me/findMeetingTimes",
        ),
        ("calendar.create_event", {"calendar_id": "cal/1", "subject": "Hi"}, "POST", "/me/calendars/cal%2F1/events"),
        (
            "calendar.update_event",
            {"calendar_id": "cal/1", "event_id": "evt/1", "changes": {"subject": "Hi"}},
            "PATCH",
            "/me/calendars/cal%2F1/events/evt%2F1",
        ),
        (
            "calendar.cancel_event",
            {"calendar_id": "cal/1", "event_id": "evt/1"},
            "POST",
            "/me/calendars/cal%2F1/events/evt%2F1/cancel",
        ),
    ],
)
async def test_graph_adapter_maps_outlook_calendar_write_operations(operation, payload, method, path) -> None:
    url = f"https://graph.microsoft.com/v1.0{path}"
    route = respx.request(method, url).mock(return_value=httpx.Response(200, json={"id": "graph-id", "value": []}))

    result = await _execute(operation, payload)

    assert route.called
    request = route.calls[0].request
    assert str(request.url).startswith("https://graph.microsoft.com/v1.0")
    assert str(request.url).split("?", 1)[0] == f"https://graph.microsoft.com/v1.0{path}"
    assert request.headers["Authorization"] == f"Bearer {_ACCESS_TOKEN}"
    assert result


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(
    ("operation", "payload", "method", "path"),
    [
        (
            "sharepoint.search_documents",
            {"site_id": "site/1", "query": "budget"},
            "GET",
            "/sites/site%2F1/drive/root/search(q='budget')",
        ),
        (
            "sharepoint.list_items",
            {"site_id": "site/1", "list_id": "list/1"},
            "GET",
            "/sites/site%2F1/lists/list%2F1/items",
        ),
        (
            "sharepoint.create_list_item",
            {"site_id": "site/1", "list_id": "list/1", "fields": {"Title": "A"}},
            "POST",
            "/sites/site%2F1/lists/list%2F1/items",
        ),
        (
            "sharepoint.update_list_item",
            {"site_id": "site/1", "list_id": "list/1", "item_id": "item/1", "fields": {"Title": "B"}},
            "PATCH",
            "/sites/site%2F1/lists/list%2F1/items/item%2F1/fields",
        ),
        (
            "sharepoint.delete_item",
            {"site_id": "site/1", "list_id": "list/1", "item_id": "item/1"},
            "DELETE",
            "/sites/site%2F1/lists/list%2F1/items/item%2F1",
        ),
        ("teams.list_chats", {}, "GET", "/me/chats"),
        (
            "teams.send_channel_message",
            {"team_id": "team/1", "channel_id": "chan/1", "message": "Hi"},
            "POST",
            "/teams/team%2F1/channels/chan%2F1/messages",
        ),
        ("teams.send_chat_message", {"chat_id": "chat/1", "message": "Hi"}, "POST", "/chats/chat%2F1/messages"),
        ("teams.notify_user", {"user_id": "user/1", "message": "Hi"}, "POST", "/users/user%2F1/chats"),
    ],
)
async def test_graph_adapter_maps_sharepoint_and_teams_operations(operation, payload, method, path) -> None:
    url = f"https://graph.microsoft.com/v1.0{path}"
    route = respx.request(method, url).mock(
        return_value=httpx.Response(200, json={"id": "graph-id", "value": [{"id": "value-id"}]})
    )

    result = await _execute(operation, payload)

    assert route.called
    request = route.calls[0].request
    assert str(request.url).split("?", 1)[0] == url
    assert request.headers["Authorization"] == f"Bearer {_ACCESS_TOKEN}"
    assert result


@pytest.mark.asyncio
@respx.mock
async def test_graph_adapter_sharepoint_read_file_preserves_metadata_and_content() -> None:
    metadata_url = "https://graph.microsoft.com/v1.0/drives/drive%2F1/items/item%2F1"
    content_url = "https://graph.microsoft.com/v1.0/drives/drive%2F1/items/item%2F1/content"
    respx.get(metadata_url).mock(
        return_value=httpx.Response(
            200, json={"id": "item/1", "webUrl": "https://contoso", "lastModifiedDateTime": "2025-01-15T12:00:00Z"}
        )
    )
    respx.get(content_url).mock(
        return_value=httpx.Response(200, content=b"file", headers={"content-type": "text/plain"})
    )

    result = await _execute("sharepoint.read_file", {"drive_id": "drive/1", "item_id": "item/1"})

    assert result["file"]["id"] == "item/1"
    assert result["file"]["webUrl"] == "https://contoso"
    assert result["file"]["lastModifiedDateTime"] == "2025-01-15T12:00:00Z"
    assert result["file"]["content_type"] == "text/plain"
    assert result["content"] == "ZmlsZQ=="


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(
    ("operation", "payload", "method", "path"),
    [
        (
            "onedrive.search_files",
            {"drive_id": "drive/1", "query": "budget"},
            "GET",
            "/drives/drive%2F1/root/search(q='budget')",
        ),
        (
            "onedrive.create_folder",
            {"drive_id": "drive/1", "parent_folder_id": "folder/1", "name": "New"},
            "POST",
            "/drives/drive%2F1/items/folder%2F1/children",
        ),
        (
            "onedrive.remove_file",
            {"drive_id": "drive/1", "item_id": "item/1"},
            "DELETE",
            "/drives/drive%2F1/items/item%2F1",
        ),
        (
            "planner.create_task",
            {"plan_id": "plan/1", "bucket_id": "bucket/1", "title": "Task"},
            "POST",
            "/planner/tasks",
        ),
        (
            "planner.update_task",
            {"task_id": "task/1", "changes": {"title": "Task"}},
            "PATCH",
            "/planner/tasks/task%2F1",
        ),
        ("planner.assign_task", {"task_id": "task/1", "user_id": "user-1"}, "PATCH", "/planner/tasks/task%2F1"),
        ("planner.remove_task", {"task_id": "task/1"}, "DELETE", "/planner/tasks/task%2F1"),
    ],
)
async def test_graph_adapter_maps_onedrive_and_planner_operations(operation, payload, method, path) -> None:
    url = f"https://graph.microsoft.com/v1.0{path}"
    route = respx.request(method, url).mock(
        return_value=httpx.Response(200, json={"id": "graph-id", "value": [{"id": "value-id"}]})
    )

    result = await _execute(operation, payload)

    assert route.called
    request = route.calls[0].request
    assert str(request.url).split("?", 1)[0] == url
    assert request.headers["Authorization"] == f"Bearer {_ACCESS_TOKEN}"
    assert result


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(
    ("operation", "payload", "method", "path"),
    [
        (
            "excel.read_workbook",
            {"drive_id": "drive/1", "item_id": "item/1"},
            "GET",
            "/drives/drive%2F1/items/item%2F1/workbook",
        ),
        (
            "excel.read_worksheet",
            {"drive_id": "drive/1", "item_id": "item/1", "worksheet_id": "sheet/1"},
            "GET",
            "/drives/drive%2F1/items/item%2F1/workbook/worksheets/sheet%2F1",
        ),
        (
            "excel.read_table",
            {"drive_id": "drive/1", "item_id": "item/1", "table_id": "table/1"},
            "GET",
            "/drives/drive%2F1/items/item%2F1/workbook/tables/table%2F1",
        ),
        (
            "excel.read_range",
            {"drive_id": "drive/1", "item_id": "item/1", "worksheet_id": "sheet/1", "address": "A1:B2"},
            "GET",
            "/drives/drive%2F1/items/item%2F1/workbook/worksheets/sheet%2F1/range(address='A1%3AB2')",
        ),
        (
            "excel.append_rows",
            {"drive_id": "drive/1", "item_id": "item/1", "table_id": "table/1", "values": [["A"]]},
            "POST",
            "/drives/drive%2F1/items/item%2F1/workbook/tables/table%2F1/rows/add",
        ),
        (
            "excel.update_range",
            {
                "drive_id": "drive/1",
                "item_id": "item/1",
                "worksheet_id": "sheet/1",
                "address": "A1:B2",
                "values": [["A"]],
            },
            "PATCH",
            "/drives/drive%2F1/items/item%2F1/workbook/worksheets/sheet%2F1/range(address='A1%3AB2')",
        ),
        ("todo.list_task_lists", {}, "GET", "/me/todo/lists"),
        ("todo.list_tasks", {"task_list_id": "list/1"}, "GET", "/me/todo/lists/list%2F1/tasks"),
        ("todo.create_task", {"task_list_id": "list/1", "title": "Task"}, "POST", "/me/todo/lists/list%2F1/tasks"),
        (
            "todo.update_task",
            {"task_list_id": "list/1", "task_id": "task/1", "changes": {"title": "Task"}},
            "PATCH",
            "/me/todo/lists/list%2F1/tasks/task%2F1",
        ),
        (
            "todo.complete_task",
            {"task_list_id": "list/1", "task_id": "task/1"},
            "PATCH",
            "/me/todo/lists/list%2F1/tasks/task%2F1",
        ),
        (
            "todo.remove_task",
            {"task_list_id": "list/1", "task_id": "task/1"},
            "DELETE",
            "/me/todo/lists/list%2F1/tasks/task%2F1",
        ),
    ],
)
async def test_graph_adapter_maps_excel_and_todo_operations(operation, payload, method, path) -> None:
    url = f"https://graph.microsoft.com/v1.0{path}"
    route = respx.request(method, url).mock(
        return_value=httpx.Response(200, json={"id": "graph-id", "value": [{"id": "value-id"}]})
    )

    result = await _execute(operation, payload)

    assert route.called
    request = route.calls[0].request
    assert str(request.url).split("?", 1)[0] == url
    assert request.headers["Authorization"] == f"Bearer {_ACCESS_TOKEN}"
    assert result


@pytest.mark.asyncio
@respx.mock
async def test_graph_adapter_upload_uses_graph_created_upload_session() -> None:
    session_route = respx.post(
        "https://graph.microsoft.com/v1.0/drives/drive%2F1/items/folder%2F1:/report.txt:/createUploadSession"
    ).mock(return_value=httpx.Response(200, json={"uploadUrl": "https://upload.example/session"}))
    upload_route = respx.put("https://upload.example/session").mock(
        return_value=httpx.Response(201, json={"id": "item-1", "name": "report.txt"})
    )

    result = await _execute(
        "onedrive.upload_file",
        {"drive_id": "drive/1", "folder_id": "folder/1", "name": "report.txt", "content": "hello"},
    )

    assert result == {"file": {"id": "item-1", "name": "report.txt"}}
    assert session_route.called
    assert upload_route.called
    assert upload_route.calls[0].request.headers["Content-Range"] == "bytes 0-4/5"


_POWERPOINT_METADATA = {
    "id": "item/1",
    "name": "deck.pptx",
    "webUrl": "https://contoso.invalid/deck.pptx",
    "size": 128,
    "lastModifiedDateTime": "2026-01-01T00:00:00Z",
    "parentReference": {"driveId": "drive/1"},
}


def _ppt_url(path: str) -> str:
    return f"https://graph.microsoft.com/v1.0{path}"


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(
    ("operation", "payload", "method", "path"),
    [
        (
            "powerpoint.search_presentations",
            {"drive_id": "drive/1", "folder_id": "folder/1", "query": "q"},
            "GET",
            "/drives/drive%2F1/items/folder%2F1/search(q='q')",
        ),
        (
            "powerpoint.get_presentation_metadata",
            {"drive_id": "drive/1", "item_id": "item/1"},
            "GET",
            "/drives/drive%2F1/items/item%2F1",
        ),
        (
            "powerpoint.delete_presentation",
            {"drive_id": "drive/1", "item_id": "item/1"},
            "DELETE",
            "/drives/drive%2F1/items/item%2F1",
        ),
    ],
)
async def test_graph_adapter_maps_powerpoint_fixed_paths(operation, payload, method, path) -> None:
    route = respx.request(method, _ppt_url(path)).mock(
        return_value=httpx.Response(200, json={"value": [_POWERPOINT_METADATA], **_POWERPOINT_METADATA})
    )

    result = await _execute(operation, payload)

    assert route.called
    request = route.calls[0].request
    assert str(request.url).split("?", 1)[0] == _ppt_url(path)
    assert request.headers["Authorization"] == f"Bearer {_ACCESS_TOKEN}"
    assert result


@pytest.mark.asyncio
@respx.mock
async def test_graph_adapter_powerpoint_search_filters_extensions_and_encodes_segments() -> None:
    route = respx.get(_ppt_url("/drives/drive%2F1/root/search(q='quarterly+plan')")).mock(
        return_value=httpx.Response(
            200,
            json={
                "value": [
                    _POWERPOINT_METADATA | {"name": "deck.pptx"},
                    _POWERPOINT_METADATA | {"id": "item/2", "name": "legacy.ppt"},
                    _POWERPOINT_METADATA | {"id": "item/3", "name": "notes.docx"},
                ]
            },
        )
    )

    result = await _execute("powerpoint.search_presentations", {"drive_id": "drive/1", "query": "quarterly plan"})

    assert route.called
    assert [item["name"] for item in result["presentations"]] == ["deck.pptx", "legacy.ppt"]


@pytest.mark.asyncio
@respx.mock
async def test_graph_adapter_powerpoint_download_returns_sanitized_shape() -> None:
    respx.get(_ppt_url("/drives/drive%2F1/items/item%2F1")).mock(
        return_value=httpx.Response(200, json=_POWERPOINT_METADATA)
    )
    respx.get(_ppt_url("/drives/drive%2F1/items/item%2F1/content")).mock(
        return_value=httpx.Response(200, content=b"pptx")
    )

    result = await _execute("powerpoint.download_presentation", {"drive_id": "drive/1", "item_id": "item/1"})

    assert result == {
        "presentation": {
            "drive_id": "drive/1",
            "item_id": "item/1",
            "name": "deck.pptx",
            "web_url": "https://contoso.invalid/deck.pptx",
            "size": 128,
            "last_modified_at": "2026-01-01T00:00:00Z",
        },
        "content": "cHB0eA==",
    }
    assert "downloadUrl" not in repr(result)
    assert _ACCESS_TOKEN not in repr(result)


@pytest.mark.asyncio
@respx.mock
async def test_graph_adapter_powerpoint_extract_text_calls_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    from lfx.components.microsoft.connector_service.adapters import graph as graph_adapter

    calls = []

    def fake_extract(content: bytes, file_name: str):
        calls.append((content, file_name))
        return {"text": "hello", "slides": [{"slide_index": 0, "text": "hello"}]}

    monkeypatch.setattr(graph_adapter.powerpoint_engine, "extract_text", fake_extract)
    respx.get(_ppt_url("/drives/drive%2F1/items/item%2F1")).mock(
        return_value=httpx.Response(200, json=_POWERPOINT_METADATA)
    )
    respx.get(_ppt_url("/drives/drive%2F1/items/item%2F1/content")).mock(
        return_value=httpx.Response(200, content=b"pptx")
    )

    result = await _execute("powerpoint.extract_text", {"drive_id": "drive/1", "item_id": "item/1"})

    assert result == {"text": "hello", "slides": [{"slide_index": 0, "text": "hello"}]}
    assert calls == [(b"pptx", "deck.pptx")]


@pytest.mark.asyncio
@respx.mock
async def test_graph_adapter_powerpoint_create_from_template_downloads_processes_and_uploads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from lfx.components.microsoft.connector_service.adapters import graph as graph_adapter

    calls = []

    def fake_create(content, request, *, file_name):
        calls.append((content, request.output.mode, file_name))
        return b"new-pptx"

    monkeypatch.setattr(graph_adapter.powerpoint_engine, "create_from_template", fake_create)
    respx.get(_ppt_url("/drives/drive%2F1/items/template%2F1")).mock(
        return_value=httpx.Response(200, json=_POWERPOINT_METADATA | {"id": "template/1", "name": "template.pptx"})
    )
    respx.get(_ppt_url("/drives/drive%2F1/items/template%2F1/content")).mock(
        return_value=httpx.Response(200, content=b"template")
    )
    session = respx.post(_ppt_url("/drives/drive%2F1/items/folder%2F1:/created.pptx:/createUploadSession")).mock(
        return_value=httpx.Response(200, json={"uploadUrl": "https://upload.example/ppt"})
    )
    upload = respx.put("https://upload.example/ppt").mock(
        return_value=httpx.Response(201, json=_POWERPOINT_METADATA | {"id": "created/1", "name": "created.pptx"})
    )

    result = await _execute(
        "powerpoint.create_from_template",
        {
            "template": {"drive_id": "drive/1", "item_id": "template/1"},
            "output": {"drive_id": "drive/1", "folder_id": "folder/1", "file_name": "created.pptx"},
            "slides": [{"text": {"title": "Created"}}],
        },
    )

    assert calls == [(b"template", "create_new", "template.pptx")]
    assert session.called
    assert upload.called
    assert upload.calls[0].request.headers["Content-Range"] == "bytes 0-7/8"
    assert result["presentation"]["item_id"] == "created/1"
    assert result["slides_modified"] == 1
    assert result["warnings"] == []


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("content_type", ["image/png", "image/jpeg", "image/gif"])
async def test_graph_adapter_powerpoint_update_slide_resolves_drive_item_image_and_uploads_new_file(
    monkeypatch: pytest.MonkeyPatch, content_type: str
) -> None:
    from lfx.components.microsoft.connector_service.adapters import graph as graph_adapter

    calls = []

    def fake_update(content, request, *, file_name):
        calls.append((content, sorted(request.image_bytes), file_name))
        return b"updated-pptx"

    monkeypatch.setattr(graph_adapter.powerpoint_engine, "update_slide", fake_update)
    respx.get(_ppt_url("/drives/drive%2F1/items/deck%2F1")).mock(
        return_value=httpx.Response(200, json=_POWERPOINT_METADATA)
    )
    respx.get(_ppt_url("/drives/drive%2F1/items/deck%2F1/content")).mock(
        return_value=httpx.Response(200, content=b"deck")
    )
    respx.get(_ppt_url("/drives/drive%2F1/items/image%2F1")).mock(
        return_value=httpx.Response(200, json=_POWERPOINT_METADATA | {"id": "image/1", "name": "image.png"})
    )
    respx.get(_ppt_url("/drives/drive%2F1/items/image%2F1/content")).mock(
        return_value=httpx.Response(200, content=b"image-bytes", headers={"content-type": content_type})
    )
    respx.post(_ppt_url("/drives/drive%2F1/root:/updated.pptx:/createUploadSession")).mock(
        return_value=httpx.Response(200, json={"uploadUrl": "https://upload.example/update"})
    )
    respx.put("https://upload.example/update").mock(return_value=httpx.Response(201, json=_POWERPOINT_METADATA))

    result = await _execute(
        "powerpoint.update_slide",
        {
            "drive_id": "drive/1",
            "item_id": "deck/1",
            "output": {"drive_id": "drive/1", "file_name": "updated.pptx"},
            "slide_selector": {"slide_index": 0},
            "updates": {"images": {"hero_image": {"drive_id": "drive/1", "item_id": "image/1"}}},
        },
    )

    assert calls == [(b"deck", ["hero_image"], "deck.pptx")]
    assert result["slides_modified"] == 1


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(
    ("content_headers", "expected_content_type"),
    [
        ({}, None),
        ({"content-type": "text/plain"}, "text/plain"),
    ],
)
async def test_graph_adapter_powerpoint_rejects_drive_item_image_invalid_content_type(
    content_headers: dict[str, str], expected_content_type: str | None
) -> None:
    respx.get(_ppt_url("/drives/drive%2F1/items/image%2F1")).mock(
        return_value=httpx.Response(200, json=_POWERPOINT_METADATA | {"id": "image/1", "name": "not-image.txt"})
    )
    respx.get(_ppt_url("/drives/drive%2F1/items/image%2F1/content")).mock(
        return_value=httpx.Response(200, content=b"not-image", headers=content_headers)
    )

    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await _execute(
            "powerpoint.update_slide",
            {
                "drive_id": "drive/1",
                "item_id": "deck/1",
                "slide_selector": {"slide_index": 0},
                "updates": {"images": {"hero_image": {"drive_id": "drive/1", "item_id": "image/1"}}},
            },
        )

    assert exc_info.value.code == MicrosoftErrorCode.INVALID_INPUT.value
    if expected_content_type is not None:
        assert exc_info.value.details["content_type"] == expected_content_type


@pytest.mark.asyncio
@respx.mock
async def test_graph_adapter_powerpoint_update_slide_rejects_arbitrary_url_image_ref() -> None:
    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await _execute(
            "powerpoint.update_slide",
            {
                "drive_id": "drive/1",
                "item_id": "deck/1",
                "slide_selector": {"slide_index": 0},
                "updates": {"images": {"hero_image": {"url": "https://evil.example/image.png"}}},
            },
        )

    assert exc_info.value.code == MicrosoftErrorCode.INVALID_INPUT.value
    assert _ACCESS_TOKEN not in str(exc_info.value.to_dict())


@pytest.mark.asyncio
@respx.mock
async def test_graph_adapter_powerpoint_rejects_url_content_refs_without_secret_leak() -> None:
    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await _execute(
            "powerpoint.upload_presentation",
            {
                "drive_id": "drive/1",
                "folder_id": "folder/1",
                "file_name": "bad.pptx",
                "content_ref": {"url": "https://evil.example/file"},
            },
        )

    assert exc_info.value.code == MicrosoftErrorCode.INVALID_INPUT.value
    assert _ACCESS_TOKEN not in str(exc_info.value.to_dict())


@pytest.mark.asyncio
@respx.mock
async def test_graph_adapter_powerpoint_upload_uses_upload_session() -> None:
    session = respx.post(_ppt_url("/drives/drive%2F1/items/folder%2F1:/upload.pptx:/createUploadSession")).mock(
        return_value=httpx.Response(200, json={"uploadUrl": "https://upload.example/upload"})
    )
    upload = respx.put("https://upload.example/upload").mock(
        return_value=httpx.Response(201, json=_POWERPOINT_METADATA | {"id": "upload/1", "name": "upload.pptx"})
    )

    result = await _execute(
        "powerpoint.upload_presentation",
        {"drive_id": "drive/1", "folder_id": "folder/1", "file_name": "upload.pptx", "content": "pptx-content"},
    )

    assert session.called
    assert upload.called
    assert upload.calls[0].request.headers["Content-Range"] == "bytes 0-11/12"
    assert result["presentation"]["item_id"] == "upload/1"
