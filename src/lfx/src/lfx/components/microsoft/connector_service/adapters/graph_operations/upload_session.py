"""Shared Microsoft Graph upload-session helpers."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

import httpx

from lfx.components.microsoft._shared.errors import MicrosoftErrorCode
from lfx.components.microsoft.connector_service.adapters.base import MicrosoftAdapterError, RateLimitError
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings

_HTTP_OK = 200
_HTTP_CREATED = 201
_HTTP_ACCEPTED = 202
_HTTP_TOO_MANY_REQUESTS = 429
_REQUEST_ID_HEADERS = ("request-id", "client-request-id")
_UPLOAD_SESSION_CHUNK_SIZE = 4 * 1024 * 1024

MetadataNormalizer = Callable[[Any], dict[str, Any]]


def identity_metadata(data: Any) -> dict[str, Any]:
    """Return Graph drive-item metadata as a plain mapping."""
    return dict(data) if isinstance(data, Mapping) else {"value": data}


async def upload_bytes_to_graph_session(
    *,
    operation: str,
    session: Mapping[str, Any],
    content: bytes,
    normalize_metadata: MetadataNormalizer = identity_metadata,
) -> dict[str, Any]:
    """Upload bytes to the opaque uploadUrl returned by Graph createUploadSession.

    The upload URL must come from the Graph createUploadSession response that the
    adapter requested through a fixed Graph route. Callers should pass only that
    response body, not user-supplied URL fields.
    """
    if not content:
        raise MicrosoftAdapterError(
            "Upload content must not be empty.",
            code=MicrosoftErrorCode.INVALID_INPUT,
            details={"operation": operation},
        )

    upload_url = session.get("uploadUrl")
    if not isinstance(upload_url, str) or not upload_url.startswith("https://"):
        message = "Microsoft Graph upload session did not return a usable upload URL."
        raise MicrosoftAdapterError(
            message, code=MicrosoftErrorCode.MICROSOFT_API_ERROR, details={"operation": operation}
        )

    total = len(content)
    next_start = 0
    try:
        async with httpx.AsyncClient(timeout=MicrosoftConnectorSettings().http_timeout_seconds) as client:
            while True:
                end = min(next_start + _UPLOAD_SESSION_CHUNK_SIZE, total) - 1
                chunk = content[next_start : end + 1]
                headers = {
                    "Content-Length": str(len(chunk)),
                    "Content-Range": f"bytes {next_start}-{end}/{total}",
                }
                response = await client.put(upload_url, content=chunk, headers=headers)
                if response.status_code == _HTTP_ACCEPTED:
                    next_start = _next_expected_start(response, end + 1)
                    if next_start >= total:
                        message = "Microsoft Graph upload session returned an invalid next range."
                        raise MicrosoftAdapterError(
                            message,
                            code=MicrosoftErrorCode.MICROSOFT_API_ERROR,
                            details=_response_error_details(operation, response),
                        )
                    continue
                if response.status_code in {_HTTP_OK, _HTTP_CREATED}:
                    return normalize_metadata(response.json())
                if response.status_code == _HTTP_TOO_MANY_REQUESTS:
                    raise RateLimitError(details=_response_error_details(operation, response))
                message = "Microsoft Graph upload session request failed."
                raise MicrosoftAdapterError(
                    message,
                    code=MicrosoftErrorCode.MICROSOFT_API_ERROR,
                    details=_response_error_details(operation, response),
                )
    except httpx.HTTPError as exc:
        message = "Microsoft Graph upload session request failed."
        raise MicrosoftAdapterError(
            message,
            code=MicrosoftErrorCode.MICROSOFT_API_ERROR,
            details=_http_error_details(operation, exc),
        ) from exc


def _next_expected_start(response: httpx.Response, fallback: int) -> int:
    try:
        data = response.json()
    except ValueError:
        return fallback
    ranges = data.get("nextExpectedRanges") if isinstance(data, Mapping) else None
    if not isinstance(ranges, list) or not ranges:
        return fallback
    first = ranges[0]
    if not isinstance(first, str):
        return fallback
    start = first.split("-", 1)[0]
    return int(start) if start.isdigit() else fallback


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
    return details


__all__ = ["_UPLOAD_SESSION_CHUNK_SIZE", "identity_metadata", "upload_bytes_to_graph_session"]
