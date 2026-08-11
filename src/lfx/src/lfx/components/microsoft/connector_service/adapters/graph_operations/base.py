"""Base types for Microsoft Graph operation handlers."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

import httpx


@dataclass(frozen=True)
class GraphRequest:
    """A fixed Microsoft Graph request selected by an allow-listed operation handler."""

    method: str
    path: str
    params: Mapping[str, Any] | None = None
    body: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class GraphExecutionContext:
    """Execution context passed to Graph operation handlers."""

    operation: str
    payload: Mapping[str, Any]
    access_token: str
    send: Callable[[str, GraphRequest, str], Awaitable[httpx.Response]]


class GraphOperationHandler(Protocol):
    """Protocol for a live Microsoft Graph operation handler."""

    async def execute(self, context: GraphExecutionContext) -> dict[str, Any]:
        """Execute an operation using the provided fixed Graph request sender."""


GraphRequestBuilder = Callable[[Mapping[str, Any]], GraphRequest]
GraphResultBuilder = Callable[[Any], dict[str, Any]]


def _response_body(response: Any) -> Any:
    """Body of a Graph response, or ``{}`` when it has none.

    Graph answers actions that produce no resource -- ``/send``, ``/reply``,
    ``/forward`` -- with ``202 Accepted`` and an empty body. Parsing that
    unconditionally raised, and because the exception surfaced after the request had
    already been accepted, a *sent* email was reported to the caller as a failure. A
    caller or agent that retries on failure then sends the message twice, which is the
    one outcome an email integration must never produce.

    Result builders for these operations ignore the body, so an empty mapping is the
    correct substitute rather than a lossy one.
    """
    if not getattr(response, "content", b""):
        return {}
    try:
        return response.json()
    except ValueError:
        # A success status with an unparseable body is still a success; the operation's
        # result builder decides what, if anything, it needed from the payload.
        return {}


@dataclass(frozen=True)
class SimpleGraphOperation:
    """Handler for operations that map to exactly one Graph request and result shape."""

    build_request: GraphRequestBuilder
    build_result: GraphResultBuilder

    async def execute(self, context: GraphExecutionContext) -> dict[str, Any]:
        response = await context.send(context.operation, self.build_request(context.payload), context.access_token)
        return self.build_result(_response_body(response))
