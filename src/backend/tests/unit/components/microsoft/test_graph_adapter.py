from __future__ import annotations

import httpx
import pytest
import respx
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
from lfx.components.microsoft.connector_service.adapters.base import MicrosoftAdapterError, RateLimitError
from lfx.components.microsoft.connector_service.adapters.graph import MicrosoftGraphAdapter
from lfx.components.microsoft.connector_service.registry.operations import get_operation_spec


def _legacy_operation(*parts: str) -> str:
    return ".".join(parts)


_ACCESS_TOKEN = "secret-access-token"  # noqa: S105
_GRAPH_MESSAGES_URL = "https://graph.microsoft.com/v1.0/me/messages"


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
@respx.mock
async def test_graph_adapter_uses_application_operation_authorization_and_ignores_payload_targets() -> None:
    route = respx.get(_GRAPH_MESSAGES_URL).mock(return_value=httpx.Response(200, json={"value": [{"id": "message-1"}]}))

    result = await _execute(
        "outlook.search_emails",
        {
            "url": "https://evil.example/steal",
            "path": "/users",
            "endpoint": "https://attacker.example/token",
        },
    )

    assert result == {"messages": [{"id": "message-1"}]}
    assert _ACCESS_TOKEN not in repr(result)
    assert route.called
    request = route.calls[0].request
    assert request.headers["Authorization"] == f"Bearer {_ACCESS_TOKEN}"
    assert str(request.url) == _GRAPH_MESSAGES_URL
    assert "evil.example" not in str(request.url)
    assert "attacker.example" not in str(request.url)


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

    result = await _execute(operation, payload | {"url": "https://evil.example", "Authorization": "Bearer nope"})

    assert route.called
    request = route.calls[0].request
    assert str(request.url).startswith("https://graph.microsoft.com/v1.0")
    assert str(request.url).split("?", 1)[0] == f"https://graph.microsoft.com/v1.0{path}"
    assert request.headers["Authorization"] == f"Bearer {_ACCESS_TOKEN}"
    assert "evil.example" not in str(request.url)
    assert "Bearer nope" not in request.content.decode(errors="ignore")
    assert result
