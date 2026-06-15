"""Tests for the live Microsoft Graph adapter."""

from __future__ import annotations

import base64
from typing import Any, Self

import httpx
import pytest
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
from lfx.components.microsoft.connector_service.adapters.base import MicrosoftAdapterError, RateLimitError
from lfx.components.microsoft.connector_service.adapters.factory import get_adapter
from lfx.components.microsoft.connector_service.adapters.graph import MicrosoftGraphAdapter
from lfx.components.microsoft.connector_service.adapters.graph_operations import (
    SimpleGraphOperation,
    get_graph_operation_handler,
    list_graph_live_operation_names,
    register_graph_operations,
    upload_session,
)
from lfx.components.microsoft.connector_service.registry.operations import get_operation_spec


def _legacy_operation(*parts: str) -> str:
    return ".".join(parts)


_ACCESS_TOKEN = "secret-access-token"  # noqa: S105


class _FakeAsyncClient:
    routes: dict[tuple[str, str], httpx.Response] = {}
    upload_responses: list[httpx.Response] = []
    calls: list[dict[str, Any]] = []

    def __init__(self, *, base_url: str = "", timeout: float) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any],
        headers: dict[str, str],
        json: dict[str, Any] | None = None,
    ) -> httpx.Response:
        self.calls.append(
            {
                "method": method,
                "url": f"{self.base_url}{path}",
                "params": params,
                "headers": dict(headers),
                "json": json,
            }
        )
        response = self.routes[(method, path)]
        response.request = httpx.Request(method, f"{self.base_url}{path}")
        return response

    async def put(self, url: str, *, content: bytes, headers: dict[str, str]) -> httpx.Response:
        self.calls.append({"method": "PUT", "url": url, "content": content, "headers": dict(headers)})
        response = self.upload_responses.pop(0)
        response.request = httpx.Request("PUT", url)
        return response


@pytest.fixture(autouse=True)
def fake_graph_client(monkeypatch: pytest.MonkeyPatch) -> type[_FakeAsyncClient]:
    _FakeAsyncClient.routes = {}
    _FakeAsyncClient.upload_responses = []
    _FakeAsyncClient.calls = []
    monkeypatch.setattr("lfx.components.microsoft.connector_service.adapters.graph.httpx.AsyncClient", _FakeAsyncClient)
    monkeypatch.setattr(
        "lfx.components.microsoft.connector_service.adapters.graph_operations.upload_session.httpx.AsyncClient",
        _FakeAsyncClient,
    )
    return _FakeAsyncClient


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
            body=payload or {},
        ),
        access_token=_ACCESS_TOKEN,
    )


@pytest.mark.asyncio
async def test_graph_adapter_uses_fixed_operation_mapping_and_authorization_header(
    fake_graph_client: type[_FakeAsyncClient],
) -> None:
    fake_graph_client.routes[("GET", "/me/messages")] = httpx.Response(200, json={"value": [{"id": "message-1"}]})

    result = await _execute("outlook.search_emails", {"top": 1})

    assert result == {"messages": [{"id": "message-1"}]}
    assert fake_graph_client.calls == [
        {
            "method": "GET",
            "url": "https://graph.microsoft.com/v1.0/me/messages",
            "params": {"$top": 1},
            "headers": {"Authorization": f"Bearer {_ACCESS_TOKEN}"},
            "json": None,
        }
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["url", "host", "path", "endpoint", "headers", "authorization"])
async def test_graph_adapter_rejects_arbitrary_request_control_fields(field: str) -> None:
    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await _execute("outlook.search_emails", {field: "https://evil.example/messages", "top": 1})

    assert exc_info.value.code == MicrosoftErrorCode.INVALID_INPUT.value
    assert exc_info.value.details == {"operation": "outlook.search_emails", "fields": [field]}


@pytest.mark.asyncio
async def test_graph_adapter_encodes_payload_identifiers_as_path_segments(
    fake_graph_client: type[_FakeAsyncClient],
) -> None:
    fake_graph_client.routes[("GET", "/me/mailFolders/folder%2Fone/messages")] = httpx.Response(200, json={"value": []})

    result = await _execute("outlook.search_emails", {"folder_id": "folder/one"})

    assert result == {"messages": []}
    assert fake_graph_client.calls[0]["url"] == "https://graph.microsoft.com/v1.0/me/mailFolders/folder%2Fone/messages"


@pytest.mark.asyncio
async def test_old_graph_public_operation_names_are_not_registered() -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        get_operation_spec(_legacy_operation("graph", "mail", "messages", "list"))

    assert exc_info.value.code == MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED.value
    assert exc_info.value.details == {"operation": _legacy_operation("graph", "mail", "messages", "list")}


@pytest.mark.asyncio
async def test_graph_adapter_unmapped_operation_is_not_implemented() -> None:
    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await _execute("onedrive.index_folder_for_rag", {"drive_id": "drive-1", "folder_id": "folder-1"})

    assert exc_info.value.code == MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED.value
    assert exc_info.value.details == {"operation": "onedrive.index_folder_for_rag"}


@pytest.mark.asyncio
async def test_graph_adapter_maps_429_to_rate_limit_error_without_token_leak(
    fake_graph_client: type[_FakeAsyncClient],
) -> None:
    fake_graph_client.routes[("GET", "/me/messages")] = httpx.Response(
        429, json={"error": {"message": _ACCESS_TOKEN}}, headers={"request-id": "req-1"}
    )

    with pytest.raises(RateLimitError) as exc_info:
        await _execute("outlook.search_emails")

    assert exc_info.value.code == MicrosoftErrorCode.RATE_LIMITED.value
    assert exc_info.value.details == {"operation": "outlook.search_emails", "status_code": 429, "request_id": "req-1"}
    assert _ACCESS_TOKEN not in str(exc_info.value.to_dict())


@pytest.mark.asyncio
async def test_graph_adapter_maps_microsoft_error_without_sensitive_response_body(
    fake_graph_client: type[_FakeAsyncClient],
) -> None:
    fake_graph_client.routes[("GET", "/me/messages/message-1")] = httpx.Response(
        500,
        json={"error": {"message": _ACCESS_TOKEN, "innerError": {"client-request-id": "client-1"}}},
    )

    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await _execute("outlook.read_email", {"message_id": "message-1"})

    assert exc_info.value.code == MicrosoftErrorCode.MICROSOFT_API_ERROR.value
    assert exc_info.value.details == {
        "operation": "outlook.read_email",
        "status_code": 500,
        "client_request_id": "client-1",
    }
    assert _ACCESS_TOKEN not in str(exc_info.value.to_dict())


@pytest.mark.asyncio
async def test_graph_adapter_download_returns_base64_content_and_safe_metadata(
    fake_graph_client: type[_FakeAsyncClient],
) -> None:
    fake_graph_client.routes[("GET", "/drives/drive-1/items/file-1")] = httpx.Response(
        200, json={"id": "file-1", "name": "report.txt"}
    )
    fake_graph_client.routes[("GET", "/drives/drive-1/items/file-1/content")] = httpx.Response(
        200, content=b"hello", headers={"content-type": "text/plain"}
    )

    result = await _execute("onedrive.download_file", {"drive_id": "drive-1", "item_id": "file-1"})

    assert result == {
        "content": base64.b64encode(b"hello").decode("ascii"),
        "metadata": {
            "id": "file-1",
            "name": "report.txt",
            "content_encoding": "base64",
            "content_type": "text/plain",
            "content_length": 5,
        },
    }


@pytest.mark.asyncio
async def test_graph_adapter_maps_bookings_operations(fake_graph_client: type[_FakeAsyncClient]) -> None:
    fake_graph_client.routes[("GET", "/solutions/bookingBusinesses")] = httpx.Response(
        200, json={"value": [{"id": "business-1"}]}
    )
    fake_graph_client.routes[("GET", "/solutions/bookingBusinesses/business-1/services")] = httpx.Response(
        200, json={"value": [{"id": "service-1"}]}
    )
    fake_graph_client.routes[("GET", "/solutions/bookingBusinesses/business-1/staffMembers")] = httpx.Response(
        200, json={"value": [{"id": "staff-1"}]}
    )
    fake_graph_client.routes[("POST", "/solutions/bookingBusinesses/business-1/appointments")] = httpx.Response(
        201, json={"id": "appointment-1"}
    )
    fake_graph_client.routes[
        (
            "POST",
            "/solutions/bookingBusinesses/business-1/appointments/appointment-1/cancel",
        )
    ] = httpx.Response(200, json={})

    assert await _execute("bookings.list_businesses") == {"businesses": [{"id": "business-1"}]}
    assert await _execute("bookings.list_services", {"business_id": "business-1"}) == {
        "services": [{"id": "service-1"}]
    }
    assert await _execute("bookings.list_staff", {"business_id": "business-1"}) == {"staff": [{"id": "staff-1"}]}
    assert await _execute(
        "bookings.create_appointment",
        {
            "business_id": "business-1",
            "service_id": "service-1",
            "staff_member_ids": ["staff-1"],
            "customer": {"emailAddress": "customer@example.invalid"},
            "start": "2025-01-15T12:00:00Z",
            "end": "2025-01-15T13:00:00Z",
        },
    ) == {"appointment": {"id": "appointment-1"}}
    assert await _execute(
        "bookings.cancel_appointment",
        {"business_id": "business-1", "appointment_id": "appointment-1", "reason": "Customer request"},
    ) == {"cancelled": True}
    assert fake_graph_client.calls[-1]["json"] == {"cancellationMessage": "Customer request"}


@pytest.mark.asyncio
async def test_onedrive_upload_uses_shared_session_helper_with_one_chunk_headers(
    fake_graph_client: type[_FakeAsyncClient],
) -> None:
    fake_graph_client.routes[("POST", "/drives/drive-1/root:/report.txt:/createUploadSession")] = httpx.Response(
        200, json={"uploadUrl": "https://upload.example/session?secret=sas-token"}
    )
    fake_graph_client.upload_responses = [httpx.Response(201, json={"id": "file-1", "name": "report.txt"})]

    result = await _execute(
        "onedrive.upload_file",
        {
            "drive_id": "drive-1",
            "name": "report.txt",
            "content": b"hello",
            "uploadUrl": "https://evil.example/session",
        },
    )

    assert result == {"file": {"id": "file-1", "name": "report.txt"}}
    assert fake_graph_client.calls[0]["url"] == (
        "https://graph.microsoft.com/v1.0/drives/drive-1/root:/report.txt:/createUploadSession"
    )
    assert fake_graph_client.calls[1] == {
        "method": "PUT",
        "url": "https://upload.example/session?secret=sas-token",
        "content": b"hello",
        "headers": {"Content-Length": "5", "Content-Range": "bytes 0-4/5"},
    }
    assert all("evil.example" not in call["url"] for call in fake_graph_client.calls)


@pytest.mark.asyncio
async def test_onedrive_upload_splits_large_content_and_honors_202_next_expected_ranges(
    fake_graph_client: type[_FakeAsyncClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "lfx.components.microsoft.connector_service.adapters.graph_operations.upload_session._UPLOAD_SESSION_CHUNK_SIZE",
        3,
    )
    fake_graph_client.routes[("POST", "/drives/drive-1/root:/large.bin:/createUploadSession")] = httpx.Response(
        200, json={"uploadUrl": "https://upload.example/large-session"}
    )
    fake_graph_client.upload_responses = [
        httpx.Response(202, json={"nextExpectedRanges": ["3-"]}),
        httpx.Response(202, json={"nextExpectedRanges": ["6-"]}),
        httpx.Response(200, json={"id": "file-1", "size": 8}),
    ]

    result = await _execute(
        "onedrive.upload_file", {"drive_id": "drive-1", "name": "large.bin", "content": b"abcdefgh"}
    )

    assert result == {"file": {"id": "file-1", "size": 8}}
    put_calls = [call for call in fake_graph_client.calls if call["method"] == "PUT"]
    assert [call["content"] for call in put_calls] == [b"abc", b"def", b"gh"]
    assert [call["headers"] for call in put_calls] == [
        {"Content-Length": "3", "Content-Range": "bytes 0-2/8"},
        {"Content-Length": "3", "Content-Range": "bytes 3-5/8"},
        {"Content-Length": "2", "Content-Range": "bytes 6-7/8"},
    ]


@pytest.mark.asyncio
async def test_powerpoint_upload_uses_shared_helper_and_normalizes_final_metadata(
    fake_graph_client: type[_FakeAsyncClient],
) -> None:
    fake_graph_client.routes[("POST", "/me/drive/root:/deck.pptx:/createUploadSession")] = httpx.Response(
        200, json={"uploadUrl": "https://upload.example/ppt-session"}
    )
    fake_graph_client.upload_responses = [
        httpx.Response(
            201,
            json={
                "id": "deck-1",
                "name": "deck.pptx",
                "webUrl": "https://example.invalid/deck",
                "size": 5,
                "lastModifiedDateTime": "2026-01-01T00:00:00Z",
                "parentReference": {"driveId": "drive-1"},
            },
        )
    ]

    result = await _execute("powerpoint.upload_presentation", {"file_name": "deck.pptx", "content": b"hello"})

    assert result == {
        "presentation": {
            "drive_id": "drive-1",
            "item_id": "deck-1",
            "name": "deck.pptx",
            "web_url": "https://example.invalid/deck",
            "size": 5,
            "last_modified_at": "2026-01-01T00:00:00Z",
        }
    }


@pytest.mark.asyncio
async def test_powerpoint_upload_rejects_large_inline_content_with_invalid_input() -> None:
    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await _execute(
            "powerpoint.upload_presentation",
            {"file_name": "large.pptx", "content": b"x" * (64 * 1024 + 1)},
        )

    assert exc_info.value.code == MicrosoftErrorCode.INVALID_INPUT.value
    assert "content_ref" in exc_info.value.message
    assert exc_info.value.details == {
        "operation": "powerpoint.upload_presentation",
        "content_size": 64 * 1024 + 1,
        "limit": 64 * 1024,
    }


@pytest.mark.asyncio
async def test_powerpoint_upload_accepts_content_ref_mapping(
    fake_graph_client: type[_FakeAsyncClient],
) -> None:
    fake_graph_client.routes[("GET", "/drives/source-drive/items/source-deck")] = httpx.Response(
        200, json={"id": "source-deck", "name": "source.pptx", "parentReference": {"driveId": "source-drive"}}
    )
    fake_graph_client.routes[("GET", "/drives/source-drive/items/source-deck/content")] = httpx.Response(
        200, content=b"pptx-bytes"
    )
    fake_graph_client.routes[("POST", "/me/drive/root:/deck-copy.pptx:/createUploadSession")] = httpx.Response(
        200, json={"uploadUrl": "https://upload.example/ppt-session"}
    )
    fake_graph_client.upload_responses = [
        httpx.Response(201, json={"id": "copy", "name": "deck-copy.pptx", "parentReference": {"driveId": "dest-drive"}})
    ]

    result = await _execute(
        "powerpoint.upload_presentation",
        {
            "file_name": "deck-copy.pptx",
            "content_ref": {"drive_id": "source-drive", "item_id": "source-deck"},
        },
    )

    assert result["presentation"]["item_id"] == "copy"
    assert fake_graph_client.calls[0]["url"] == "https://graph.microsoft.com/v1.0/drives/source-drive/items/source-deck"
    assert (
        fake_graph_client.calls[1]["url"]
        == "https://graph.microsoft.com/v1.0/drives/source-drive/items/source-deck/content"
    )
    assert fake_graph_client.calls[-1]["content"] == b"pptx-bytes"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("content", "expected_range"),
    [
        (b"x", "bytes 0-0/1"),
        (
            b"x" * upload_session._UPLOAD_SESSION_CHUNK_SIZE,
            f"bytes 0-{upload_session._UPLOAD_SESSION_CHUNK_SIZE - 1}/{upload_session._UPLOAD_SESSION_CHUNK_SIZE}",
        ),
    ],
)
async def test_upload_session_single_put_content_range_boundaries(
    fake_graph_client: type[_FakeAsyncClient], content: bytes, expected_range: str
) -> None:
    fake_graph_client.upload_responses = [httpx.Response(201, json={"id": "file-1"})]

    result = await upload_session.upload_bytes_to_graph_session(
        operation="onedrive.upload_file",
        session={"uploadUrl": "https://upload.example/boundary-session?token=graph-secret"},
        content=content,
    )

    assert result == {"id": "file-1"}
    put_calls = [call for call in fake_graph_client.calls if call["method"] == "PUT"]
    assert len(put_calls) == 1
    assert put_calls[0]["url"] == "https://upload.example/boundary-session?token=graph-secret"
    assert put_calls[0]["content"] == content
    assert put_calls[0]["headers"] == {"Content-Length": str(len(content)), "Content-Range": expected_range}


@pytest.mark.asyncio
async def test_upload_session_chunk_size_plus_one_sends_two_puts(
    fake_graph_client: type[_FakeAsyncClient],
) -> None:
    content = b"x" * (upload_session._UPLOAD_SESSION_CHUNK_SIZE + 1)
    fake_graph_client.upload_responses = [
        httpx.Response(202, json={"nextExpectedRanges": [f"{upload_session._UPLOAD_SESSION_CHUNK_SIZE}-"]}),
        httpx.Response(201, json={"id": "file-1"}),
    ]

    result = await upload_session.upload_bytes_to_graph_session(
        operation="onedrive.upload_file",
        session={"uploadUrl": "https://upload.example/two-chunk-session"},
        content=content,
    )

    assert result == {"id": "file-1"}
    put_calls = [call for call in fake_graph_client.calls if call["method"] == "PUT"]
    assert [call["headers"]["Content-Range"] for call in put_calls] == [
        "bytes 0-4194303/4194305",
        "bytes 4194304-4194304/4194305",
    ]
    assert [call["headers"]["Content-Length"] for call in put_calls] == ["4194304", "1"]
    assert [len(call["content"]) for call in put_calls] == [upload_session._UPLOAD_SESSION_CHUNK_SIZE, 1]


@pytest.mark.asyncio
async def test_upload_session_multiple_202_ranges_then_201_returns_normalized_metadata(
    fake_graph_client: type[_FakeAsyncClient],
) -> None:
    content = b"a" * upload_session._UPLOAD_SESSION_CHUNK_SIZE
    content += b"b" * upload_session._UPLOAD_SESSION_CHUNK_SIZE
    content += b"c"
    fake_graph_client.upload_responses = [
        httpx.Response(202, json={"nextExpectedRanges": [f"{upload_session._UPLOAD_SESSION_CHUNK_SIZE}-"]}),
        httpx.Response(202, json={"nextExpectedRanges": [f"{upload_session._UPLOAD_SESSION_CHUNK_SIZE * 2}-"]}),
        httpx.Response(201, json={"id": "deck-1", "name": "deck.pptx", "parentReference": {"driveId": "drive-1"}}),
    ]

    result = await upload_session.upload_bytes_to_graph_session(
        operation="powerpoint.upload_presentation",
        session={"uploadUrl": "https://upload.example/multi-202-session"},
        content=content,
        normalize_metadata=lambda data: {
            "drive_id": data["parentReference"]["driveId"],
            "item_id": data["id"],
            "name": data["name"],
        },
    )

    assert result == {"drive_id": "drive-1", "item_id": "deck-1", "name": "deck.pptx"}
    put_calls = [call for call in fake_graph_client.calls if call["method"] == "PUT"]
    assert [call["headers"]["Content-Range"] for call in put_calls] == [
        "bytes 0-4194303/8388609",
        "bytes 4194304-8388607/8388609",
        "bytes 8388608-8388608/8388609",
    ]
    assert [len(call["content"]) for call in put_calls] == [
        upload_session._UPLOAD_SESSION_CHUNK_SIZE,
        upload_session._UPLOAD_SESSION_CHUNK_SIZE,
        1,
    ]


@pytest.mark.asyncio
async def test_upload_session_rejects_empty_content_before_put_and_without_secret_leak(
    fake_graph_client: type[_FakeAsyncClient],
) -> None:
    upload_url = f"https://upload.example/session?token={_ACCESS_TOKEN}"

    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await upload_session.upload_bytes_to_graph_session(
            operation="onedrive.upload_file",
            session={"uploadUrl": upload_url},
            content=b"",
        )

    assert exc_info.value.code == MicrosoftErrorCode.INVALID_INPUT.value
    assert exc_info.value.message == "Upload content must not be empty."
    assert exc_info.value.details == {"operation": "onedrive.upload_file"}
    assert [call for call in fake_graph_client.calls if call["method"] == "PUT"] == []

    serialized_error = str(exc_info.value.to_dict())
    assert upload_url not in serialized_error
    assert _ACCESS_TOKEN not in serialized_error
    assert "uploadUrl" not in serialized_error
    assert "token" not in serialized_error
    assert "Authorization" not in serialized_error
    assert "Bearer" not in serialized_error


@pytest.mark.asyncio
async def test_upload_session_errors_do_not_leak_upload_url_or_token_material(
    fake_graph_client: type[_FakeAsyncClient],
) -> None:
    upload_url = f"https://upload.example/session?token={_ACCESS_TOKEN}"
    fake_graph_client.routes[("POST", "/drives/drive-1/root:/report.txt:/createUploadSession")] = httpx.Response(
        200, json={"uploadUrl": upload_url}
    )
    fake_graph_client.upload_responses = [
        httpx.Response(500, json={"error": {"message": f"failed {upload_url} {_ACCESS_TOKEN}"}})
    ]

    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await _execute("onedrive.upload_file", {"drive_id": "drive-1", "name": "report.txt", "content": b"hello"})

    error_payload = exc_info.value.to_dict()
    error = str(error_payload)
    assert error_payload["details"] == {"operation": "onedrive.upload_file", "status_code": 500}
    assert upload_url not in error
    assert _ACCESS_TOKEN not in error
    assert "uploadUrl" not in error
    assert "token" not in error
    assert "Authorization" not in error
    assert "Bearer" not in error


@pytest.mark.asyncio
async def test_powerpoint_drive_item_image_ref_downloads_bytes_through_fixed_path(
    fake_graph_client: type[_FakeAsyncClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, Any] = {}

    def fake_update_slide(presentation_bytes: bytes, request_model: Any, **_: Any) -> bytes:
        captured["presentation_bytes"] = presentation_bytes
        captured["request"] = request_model
        return b"updated-pptx"

    monkeypatch.setattr(
        "lfx.components.microsoft.connector_service.adapters.graph.powerpoint_engine.update_slide", fake_update_slide
    )
    fake_graph_client.routes[("GET", "/drives/deck-drive/items/deck-item")] = httpx.Response(
        200, json={"id": "deck-item", "name": "deck.pptx", "parentReference": {"driveId": "deck-drive"}}
    )
    fake_graph_client.routes[("GET", "/drives/deck-drive/items/deck-item/content")] = httpx.Response(
        200, content=b"pptx-bytes"
    )
    fake_graph_client.routes[("GET", "/drives/image-drive/items/image-item")] = httpx.Response(
        200, json={"id": "image-item", "name": "hero.png", "parentReference": {"driveId": "image-drive"}}
    )
    fake_graph_client.routes[("GET", "/drives/image-drive/items/image-item/content")] = httpx.Response(
        200, content=b"png-bytes", headers={"content-type": "image/png; charset=binary"}
    )
    fake_graph_client.routes[("POST", "/drives/deck-drive/root:/deck.pptx:/createUploadSession")] = httpx.Response(
        200, json={"uploadUrl": "https://upload.example/ppt-session"}
    )
    fake_graph_client.upload_responses = [
        httpx.Response(201, json={"id": "updated", "name": "deck.pptx", "parentReference": {"driveId": "deck-drive"}})
    ]

    result = await _execute(
        "powerpoint.update_slide",
        {
            "drive_id": "deck-drive",
            "item_id": "deck-item",
            "updates": {"images": {"hero_image": {"drive_id": "image-drive", "item_id": "image-item"}}},
        },
    )

    assert result["slides_modified"] == 1
    assert captured["presentation_bytes"] == b"pptx-bytes"
    assert captured["request"].image_bytes == {"hero_image": b"png-bytes"}
    assert [call["url"] for call in fake_graph_client.calls[:4]] == [
        "https://graph.microsoft.com/v1.0/drives/image-drive/items/image-item",
        "https://graph.microsoft.com/v1.0/drives/image-drive/items/image-item/content",
        "https://graph.microsoft.com/v1.0/drives/deck-drive/items/deck-item",
        "https://graph.microsoft.com/v1.0/drives/deck-drive/items/deck-item/content",
    ]


@pytest.mark.asyncio
async def test_powerpoint_arbitrary_url_image_refs_are_rejected() -> None:
    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await _execute(
            "powerpoint.update_slide",
            {
                "drive_id": "deck-drive",
                "item_id": "deck-item",
                "updates": {"images": {"hero_image": {"url": "https://evil.example/image.png"}}},
            },
        )

    assert exc_info.value.code == MicrosoftErrorCode.INVALID_INPUT.value


@pytest.mark.asyncio
async def test_powerpoint_non_image_drive_item_content_type_rejected(
    fake_graph_client: type[_FakeAsyncClient],
) -> None:
    fake_graph_client.routes[("GET", "/drives/image-drive/items/image-item")] = httpx.Response(
        200, json={"id": "image-item", "name": "not-image.txt"}
    )
    fake_graph_client.routes[("GET", "/drives/image-drive/items/image-item/content")] = httpx.Response(
        200, content=b"hello", headers={"content-type": "text/plain"}
    )

    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await _execute(
            "powerpoint.update_slide",
            {
                "drive_id": "deck-drive",
                "item_id": "deck-item",
                "updates": {"images": {"hero_image": {"drive_id": "image-drive", "item_id": "image-item"}}},
            },
        )

    assert exc_info.value.code == MicrosoftErrorCode.INVALID_INPUT.value
    assert exc_info.value.details["content_type"] == "text/plain"


def test_every_live_registered_graph_operation_has_a_handler() -> None:
    missing = [name for name in list_graph_live_operation_names() if get_graph_operation_handler(name) is None]

    assert missing == []


def test_duplicate_graph_handler_registration_is_rejected() -> None:
    operation_name = next(iter(list_graph_live_operation_names()))
    handler = get_graph_operation_handler(operation_name)

    with pytest.raises(ValueError, match=operation_name):
        register_graph_operations({operation_name: handler})  # type: ignore[arg-type]


def test_backward_compatible_graph_import_exports_adapter() -> None:
    from lfx.components.microsoft.connector_service.adapters.graph import MicrosoftGraphAdapter as ImportedAdapter

    assert ImportedAdapter is MicrosoftGraphAdapter


def test_factory_still_returns_microsoft_graph_adapter() -> None:
    assert isinstance(get_adapter("graph", "live"), MicrosoftGraphAdapter)


def test_access_token_is_not_exposed_by_registered_handler() -> None:
    handler = get_graph_operation_handler("outlook.search_emails")

    assert isinstance(handler, SimpleGraphOperation)
    assert _ACCESS_TOKEN not in repr(handler)
