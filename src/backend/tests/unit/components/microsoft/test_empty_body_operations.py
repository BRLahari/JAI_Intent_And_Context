"""Graph actions that return no body must be reported as the successes they are.

``/send`` and ``/reply`` answer 202 Accepted with an empty body. Parsing that
unconditionally raised *after* Microsoft had already accepted the message, so a sent
email was reported to the caller as a failure. The danger is not the wrong label: a
caller or agent that retries on failure sends the message a second time.
"""

from __future__ import annotations

import httpx
import pytest
import respx
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
from lfx.components.microsoft.connector_service.adapters.graph import MicrosoftGraphAdapter
from lfx.components.microsoft.connector_service.registry.operations import get_operation_spec

_ACCESS_TOKEN = "secret-access-token"  # noqa: S105
_DRAFT = "draft-1"


async def _execute(operation: str, payload: dict) -> dict:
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
            payload=payload,
        ),
        _ACCESS_TOKEN,
    )


@pytest.mark.asyncio
@respx.mock
async def test_send_draft_succeeds_on_empty_202() -> None:
    route = respx.post(f"https://graph.microsoft.com/v1.0/me/messages/{_DRAFT}/send").mock(
        return_value=httpx.Response(202)
    )

    result = await _execute("outlook.send_draft", {"draft_id": _DRAFT})

    assert route.called
    assert result["sent"] is True


@pytest.mark.asyncio
@respx.mock
async def test_reply_email_succeeds_on_empty_202() -> None:
    route = respx.post(f"https://graph.microsoft.com/v1.0/me/messages/{_DRAFT}/reply").mock(
        return_value=httpx.Response(202)
    )

    result = await _execute("outlook.reply_email", {"message_id": _DRAFT, "body": "hi"})

    assert route.called
    assert result["sent"] is True


@pytest.mark.asyncio
@respx.mock
async def test_success_with_unparseable_body_is_still_a_success() -> None:
    # A 200 whose body is not JSON must not be turned into a failure either: the request
    # was accepted, and these operations take nothing from the payload.
    respx.post(f"https://graph.microsoft.com/v1.0/me/messages/{_DRAFT}/send").mock(
        return_value=httpx.Response(200, text="OK")
    )

    result = await _execute("outlook.send_draft", {"draft_id": _DRAFT})

    assert result["sent"] is True


@pytest.mark.asyncio
@respx.mock
async def test_operations_with_a_body_still_read_it() -> None:
    # The empty-body tolerance must not mask real payloads.
    respx.post(f"https://graph.microsoft.com/v1.0/me/messages/{_DRAFT}/move").mock(
        return_value=httpx.Response(200, json={"id": "moved-1"})
    )

    result = await _execute("outlook.archive_email", {"message_id": _DRAFT})

    assert result == {"message_id": "moved-1", "archived": True}


@pytest.mark.asyncio
@respx.mock
async def test_create_folder_defaults_to_the_callers_own_drive() -> None:
    # Without a drive_id this previously built "/drives//items/root/children".
    route = respx.post("https://graph.microsoft.com/v1.0/me/drive/items/root/children").mock(
        return_value=httpx.Response(201, json={"id": "folder-1", "name": "scratch"})
    )

    result = await _execute("onedrive.create_folder", {"name": "scratch"})

    assert route.called
    assert result["folder"]["id"] == "folder-1"


@pytest.mark.asyncio
@respx.mock
async def test_create_folder_uses_explicit_drive_when_given() -> None:
    route = respx.post("https://graph.microsoft.com/v1.0/drives/drive-9/items/root/children").mock(
        return_value=httpx.Response(201, json={"id": "folder-2"})
    )

    await _execute("onedrive.create_folder", {"name": "scratch", "drive_id": "drive-9"})

    assert route.called


@pytest.mark.asyncio
@respx.mock
async def test_upload_into_own_drive_folder_without_a_drive_id() -> None:
    # create_folder returns a folder id and no drive id, so uploading into it is the
    # common shape; this previously built "/drives//items/...".
    session = respx.post(
        "https://graph.microsoft.com/v1.0/me/drive/items/folder-1:/notes.txt:/createUploadSession"
    ).mock(return_value=httpx.Response(200, json={"uploadUrl": "https://upload.example/session"}))
    respx.put("https://upload.example/session").mock(
        return_value=httpx.Response(201, json={"id": "file-1", "name": "notes.txt"})
    )

    await _execute(
        "onedrive.upload_file",
        {"folder_id": "folder-1", "name": "notes.txt", "content": "aGVsbG8="},
    )

    assert session.called
