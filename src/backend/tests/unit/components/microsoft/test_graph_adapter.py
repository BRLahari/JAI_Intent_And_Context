from __future__ import annotations

import httpx
import pytest
import respx
from lfx.components.microsoft._shared.errors import MicrosoftErrorCode
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
from lfx.components.microsoft.connector_service.adapters.base import MicrosoftAdapterError, RateLimitError
from lfx.components.microsoft.connector_service.adapters.graph import MicrosoftGraphAdapter
from lfx.components.microsoft.connector_service.registry.operations import get_operation_spec

_ACCESS_TOKEN = "secret-access-token"  # noqa: S105
_GRAPH_MESSAGES_URL = "https://graph.microsoft.com/v1.0/me/messages"


async def _execute(operation: str, payload: dict[str, object] | None = None) -> dict[str, object]:
    return await MicrosoftGraphAdapter().execute(
        get_operation_spec(operation),
        MicrosoftInvokeRequest(operation=operation, connection_id="conn-1", payload=payload or {}),
        _ACCESS_TOKEN,
    )


@pytest.mark.asyncio
@respx.mock
async def test_graph_adapter_uses_authorization_header_and_ignores_payload_targets() -> None:
    route = respx.get(_GRAPH_MESSAGES_URL).mock(return_value=httpx.Response(200, json={"value": [{"id": "message-1"}]}))

    result = await _execute(
        "graph.mail.messages.list",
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
async def test_graph_adapter_unmapped_live_operation_returns_not_implemented() -> None:
    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await _execute("graph.mail.send", {"subject": "hello"})

    assert exc_info.value.code == MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED.value
    assert exc_info.value.details == {"operation": "graph.mail.send"}
    assert not respx.calls


@pytest.mark.asyncio
@respx.mock
async def test_graph_adapter_maps_429_to_rate_limited_without_token_leak() -> None:
    respx.get(_GRAPH_MESSAGES_URL).mock(
        return_value=httpx.Response(429, json={"error": {"message": _ACCESS_TOKEN}}, headers={"request-id": "req-1"})
    )

    with pytest.raises(RateLimitError) as exc_info:
        await _execute("graph.mail.messages.list")

    assert exc_info.value.code == MicrosoftErrorCode.RATE_LIMITED.value
    assert exc_info.value.details == {
        "operation": "graph.mail.messages.list",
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
        await _execute("graph.mail.messages.list")

    assert exc_info.value.code == MicrosoftErrorCode.MICROSOFT_API_ERROR.value
    assert exc_info.value.details == {"operation": "graph.mail.messages.list"}
    assert _ACCESS_TOKEN not in repr(exc_info.value.details)
    assert _ACCESS_TOKEN not in str(exc_info.value.to_dict())
