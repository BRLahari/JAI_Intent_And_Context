"""HTTP client constants for fixed Microsoft Graph requests."""

from __future__ import annotations

GRAPH_BASE_URL = "https://graph.microsoft.com/v1.0"
HTTP_TOO_MANY_REQUESTS = 429
REQUEST_ID_HEADERS = ("request-id", "client-request-id")

__all__ = ["GRAPH_BASE_URL", "HTTP_TOO_MANY_REQUESTS", "REQUEST_ID_HEADERS"]
