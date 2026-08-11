"""A rejected Graph call must say why it was rejected.

Previously a 400 surfaced as "Microsoft Graph request failed" plus a status code, which
cannot distinguish a malformed search term from a missing permission from a bad item id.
That is expensive for a developer and worse for an agent: with no reason to react to, the
model can only guess at a different query, which is exactly the loop this avoids.
"""

from __future__ import annotations

import httpx
from lfx.components.microsoft.connector_service.adapters.graph_operations.adapter import _response_error_details


def _response(payload: dict | str, status_code: int = 400) -> httpx.Response:
    request = httpx.Request("GET", "https://graph.microsoft.com/v1.0/me/messages")
    if isinstance(payload, str):
        return httpx.Response(status_code, text=payload, request=request)
    return httpx.Response(status_code, json=payload, request=request)


def test_graph_error_code_is_surfaced():
    response = _response(
        {
            "error": {
                "code": "BadRequest",
                "message": "Invalid $search clause.",
                "innerError": {"request-id": "abc-123", "client-request-id": "def-456"},
            }
        }
    )

    details = _response_error_details("outlook.search_emails", response)

    assert details["graph_error_code"] == "BadRequest"
    assert details["status_code"] == 400
    assert details["request_id"] == "abc-123"
    assert details["client_request_id"] == "def-456"
    assert details["operation"] == "outlook.search_emails"


def test_graph_error_message_is_never_surfaced():
    # Graph's message is free text that can quote request content back -- a 429 has been
    # seen returning a bearer token in it -- and prose cannot be reliably redacted.
    secret = "secret-access-token"  # noqa: S105
    response = _response({"error": {"code": "TooManyRequests", "message": secret}}, 429)

    details = _response_error_details("outlook.search_emails", response)

    assert details["graph_error_code"] == "TooManyRequests"
    assert "graph_error_message" not in details
    assert secret not in str(details)


def test_long_graph_code_is_truncated():
    details = _response_error_details("outlook.search_emails", _response({"error": {"code": "x" * 5000}}))

    assert len(details["graph_error_code"]) == 100


def test_non_json_error_body_does_not_raise():
    details = _response_error_details("outlook.search_emails", _response("<html>gateway error</html>", 502))

    assert details["status_code"] == 502
    assert "graph_error_code" not in details


def test_json_without_error_object_does_not_raise():
    details = _response_error_details("outlook.search_emails", _response({"value": []}, 500))

    assert details["status_code"] == 500
    assert "graph_error_code" not in details
