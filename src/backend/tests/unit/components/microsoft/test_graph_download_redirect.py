"""File content downloads must follow Graph's redirect, and must not leak the token doing it.

``/items/{id}/content`` never returns bytes directly -- Graph answers 302 with a
short-lived storage URL. httpx does not follow redirects by default, so before this was
handled every real file read failed on the bare 302: ``onedrive.read_file``,
``onedrive.download_file`` and ``sharepoint.read_file`` were all unusable.

The redirect target is a different host that authenticates itself through the URL, so the
Graph bearer token must not be forwarded to it.
"""

from __future__ import annotations

import base64

import httpx
import pytest
import respx
from lfx.components.microsoft._shared.errors import MicrosoftErrorCode
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
from lfx.components.microsoft.connector_service.adapters.base import MicrosoftAdapterError
from lfx.components.microsoft.connector_service.adapters.graph import MicrosoftGraphAdapter
from lfx.components.microsoft.connector_service.registry.operations import get_operation_spec

_ACCESS_TOKEN = "secret-access-token"  # noqa: S105
_DRIVE = "drive-1"
_ITEM = "item-1"
_METADATA_URL = f"https://graph.microsoft.com/v1.0/drives/{_DRIVE}/items/{_ITEM}"
_CONTENT_URL = f"{_METADATA_URL}/content"
_DOWNLOAD_URL = "https://dgmtx-my.sharepoint.com/personal/_layouts/download.aspx?token=preauth"
_FILE_BYTES = b"hello from the storage host"


async def _execute(operation: str, payload: dict | None = None) -> dict:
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
            payload=payload or {"drive_id": _DRIVE, "item_id": _ITEM},
        ),
        _ACCESS_TOKEN,
    )


@pytest.mark.asyncio
@respx.mock
async def test_read_file_follows_content_redirect_and_returns_bytes() -> None:
    respx.get(_METADATA_URL).mock(return_value=httpx.Response(200, json={"id": _ITEM, "name": "doc.docx"}))
    respx.get(_CONTENT_URL).mock(return_value=httpx.Response(302, headers={"location": _DOWNLOAD_URL}))
    download = respx.get(_DOWNLOAD_URL).mock(return_value=httpx.Response(200, content=_FILE_BYTES))

    result = await _execute("onedrive.read_file")

    assert download.called
    assert base64.b64decode(result["content"]) == _FILE_BYTES
    assert result["file"]["name"] == "doc.docx"


@pytest.mark.asyncio
@respx.mock
async def test_download_redirect_does_not_forward_the_access_token() -> None:
    respx.get(_METADATA_URL).mock(return_value=httpx.Response(200, json={"id": _ITEM, "name": "doc.docx"}))
    respx.get(_CONTENT_URL).mock(return_value=httpx.Response(302, headers={"location": _DOWNLOAD_URL}))
    download = respx.get(_DOWNLOAD_URL).mock(return_value=httpx.Response(200, content=_FILE_BYTES))

    await _execute("onedrive.download_file")

    sent = download.calls.last.request
    assert "authorization" not in {key.lower() for key in sent.headers}
    assert _ACCESS_TOKEN not in str(sent.headers)


@pytest.mark.asyncio
@respx.mock
async def test_non_https_redirect_target_is_refused() -> None:
    # The location comes from Microsoft, but downgrading to plaintext would put file
    # bytes on the wire unprotected, so it is refused rather than followed.
    respx.get(_METADATA_URL).mock(return_value=httpx.Response(200, json={"id": _ITEM}))
    respx.get(_CONTENT_URL).mock(return_value=httpx.Response(302, headers={"location": "http://insecure.example/x"}))

    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await _execute("onedrive.read_file")

    assert exc_info.value.code == MicrosoftErrorCode.MICROSOFT_API_ERROR.value


@pytest.mark.asyncio
@respx.mock
async def test_redirect_without_location_is_refused() -> None:
    respx.get(_METADATA_URL).mock(return_value=httpx.Response(200, json={"id": _ITEM}))
    respx.get(_CONTENT_URL).mock(return_value=httpx.Response(302))

    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await _execute("onedrive.read_file")

    assert exc_info.value.code == MicrosoftErrorCode.MICROSOFT_API_ERROR.value


@pytest.mark.asyncio
@respx.mock
async def test_sharepoint_read_file_also_follows_the_redirect() -> None:
    site_metadata = f"https://graph.microsoft.com/v1.0/drives/{_DRIVE}/items/{_ITEM}"
    respx.get(site_metadata).mock(return_value=httpx.Response(200, json={"id": _ITEM, "name": "spec.docx"}))
    respx.get(_CONTENT_URL).mock(return_value=httpx.Response(302, headers={"location": _DOWNLOAD_URL}))
    download = respx.get(_DOWNLOAD_URL).mock(return_value=httpx.Response(200, content=_FILE_BYTES))

    result = await _execute("sharepoint.read_file", {"site_id": "site-1", "drive_id": _DRIVE, "item_id": _ITEM})

    assert download.called
    assert base64.b64decode(result["content"]) == _FILE_BYTES
