# ruff: noqa: S101
"""Step 2 session-only dependency tests for RBAC endpoints."""

from __future__ import annotations

import pytest
from fastapi import HTTPException, status
from starlette.requests import Request

from rbac.backend.api.deps import get_current_active_rbac_user


def _request(headers: list[tuple[bytes, bytes]] | None = None, query_string: bytes = b"") -> Request:
    return Request(
        {"type": "http", "method": "GET", "path": "/rbac", "headers": headers or [], "query_string": query_string}
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("rbac_request", "query_param", "header_param"),
    [
        (_request(headers=[(b"x-api-key", b"secret")]), None, None),
        (_request(query_string=b"x-api-key=secret"), None, None),
        (_request(query_string=b"api_key=secret"), None, None),
        (_request(), "secret", None),
        (_request(), None, "secret"),
    ],
)
async def test_rbac_dependency_rejects_api_key_authentication(
    rbac_request: Request, query_param: str | None, header_param: str | None
) -> None:
    with pytest.raises(HTTPException) as exc_info:
        await get_current_active_rbac_user(
            rbac_request, token=None, query_param=query_param, header_param=header_param, db=None
        )  # type: ignore[arg-type]

    assert exc_info.value.status_code == status.HTTP_403_FORBIDDEN
    assert exc_info.value.detail == "API key authentication is not allowed for RBAC endpoints."
