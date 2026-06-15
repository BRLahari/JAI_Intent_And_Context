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


@dataclass(frozen=True)
class SimpleGraphOperation:
    """Handler for operations that map to exactly one Graph request and result shape."""

    build_request: GraphRequestBuilder
    build_result: GraphResultBuilder

    async def execute(self, context: GraphExecutionContext) -> dict[str, Any]:
        response = await context.send(context.operation, self.build_request(context.payload), context.access_token)
        return self.build_result(response.json())
