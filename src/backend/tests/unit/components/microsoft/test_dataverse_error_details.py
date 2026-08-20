"""A rejected Dataverse call must say why, and a missing table must not lose the whole row.

Two failures found in use on a live tenant, both of which cost hours because the error
carried nothing but a number.

A 403 was read as "the signed-in user has no security role in this environment" and sent
someone to the Power Platform admin centre. It was actually a wrong environment URL --
tokens were being minted for an org that did not exist in the tenant. Dataverse said so in
the response body; the adapter recorded only ``status_code: 403``.

Then ``dynamics.get_account_summary`` returned a bare 400 on that same tenant. It expands
opportunities and cases by default, and neither table exists without Sales or Customer
Service installed, so Dataverse rejected the entire request -- including the account, which
it could read perfectly well.
"""

from __future__ import annotations

from typing import Any, Self

import httpx
import pytest
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
from lfx.components.microsoft.connector_service.adapters.base import MicrosoftAdapterError
from lfx.components.microsoft.connector_service.adapters.dataverse import (
    DataverseAdapter,
    _DataverseRequest,
    _note_omitted_expansions,
    _response_error_details,
    _split_expand,
    _without_rejected_expansions,
)
from lfx.components.microsoft.connector_service.registry.operations import get_operation_spec

_ENVIRONMENT_URL = "https://orgf9ddf6bc.crm.dynamics.com"
_ACCOUNT_ID = "6a7a0843-e998-f111-b8da-000d3a5cf7db"
_ACCESS_TOKEN = "secret-access-token"  # noqa: S105

_UNKNOWN_PROPERTY = "Could not find a property named 'opportunity_customer_accounts' on type 'account'."


def _response(payload: dict[str, Any] | str, status_code: int = 400) -> httpx.Response:
    request = httpx.Request("GET", f"{_ENVIRONMENT_URL}/api/data/v9.2/accounts")
    if isinstance(payload, str):
        return httpx.Response(status_code, text=payload, request=request)
    return httpx.Response(status_code, json=payload, request=request)


def _error(payload: dict[str, Any] | str, status_code: int = 400) -> MicrosoftAdapterError:
    return MicrosoftAdapterError("failed", details=_response_error_details("op", _response(payload, status_code)))


# --- what Dataverse said ----------------------------------------------------------------


def test_the_error_code_is_surfaced():
    details = _response_error_details(
        "dataverse.query_table",
        _response({"error": {"code": "0x80060888", "message": _UNKNOWN_PROPERTY}}),
    )

    assert details["dataverse_error_code"] == "0x80060888"
    assert details["status_code"] == 400
    assert details["operation"] == "dataverse.query_table"


def test_the_message_is_never_surfaced():
    """Mirrors the Graph adapter's rule, for the same reason.

    Dataverse quotes the offending fragment of the request back in its message, and there
    is no reliable way to redact an arbitrary secret from prose.
    """
    secret = "Bearer secret-access-token"  # noqa: S105
    details = _response_error_details("dataverse.query_table", _response({"error": {"code": "0x1", "message": secret}}))

    assert "dataverse_error_message" not in details
    assert secret not in str(details)


@pytest.mark.parametrize(
    ("message", "kind"),
    [
        (_UNKNOWN_PROPERTY, "unknown_property"),
        ("The property 'foo' does not exist on type 'account'.", "unknown_property"),
        ("Resource not found for the segment 'account'.", "unknown_entity_set"),
        ("The user is not a member of the organization.", "not_a_member"),
        ("principal is missing prvReadAccount privilege", "no_privilege"),
        ("Syntax error at position 12 in 'name eq'.", "invalid_query"),
    ],
)
def test_the_failure_is_classified(message: str, kind: str):
    details = _response_error_details("dataverse.query_table", _response({"error": {"code": "", "message": message}}))

    assert details["dataverse_error_kind"] == kind


def test_an_empty_code_still_yields_a_kind():
    # This is the case that motivated classifying the prose: Dataverse routinely returns an
    # empty code and puts the entire explanation in the message, so a code-only record is
    # blank exactly when it is most needed.
    details = _response_error_details(
        "dataverse.query_table", _response({"error": {"code": "", "message": _UNKNOWN_PROPERTY}})
    )

    assert "dataverse_error_code" not in details
    assert details["dataverse_error_kind"] == "unknown_property"


def test_an_unrecognised_message_is_not_guessed_at():
    details = _response_error_details(
        "dataverse.query_table", _response({"error": {"code": "0x1", "message": "Boom."}})
    )

    assert "dataverse_error_kind" not in details


def test_a_non_json_body_leaves_only_the_status():
    details = _response_error_details("dataverse.query_table", _response("<html>502 from a gateway</html>", 502))

    assert details == {"operation": "dataverse.query_table", "status_code": 502}


def test_a_long_code_is_truncated():
    details = _response_error_details("dataverse.query_table", _response({"error": {"code": "x" * 5000}}))

    assert len(details["dataverse_error_code"]) == 100


def test_request_ids_are_still_recorded():
    response = _response({"error": {"code": "0x1"}})
    response.headers["x-ms-request-id"] = "req-42"

    assert _response_error_details("dataverse.query_table", response)["x_ms_request_id"] == "req-42"


# --- dropping only the expansions -------------------------------------------------------


def test_an_expand_is_split_on_its_own_commas():
    # Each expansion carries a nested $select whose columns are comma-separated too, so a
    # naive split comes apart in the middle of the first relationship.
    expand = "opportunity_customer_accounts($select=opportunityid,name),incident_customer_accounts($select=title)"

    assert _split_expand(expand) == ["opportunity_customer_accounts", "incident_customer_accounts"]


def _request_with_expand() -> _DataverseRequest:
    return _DataverseRequest(
        "GET",
        f"/accounts({_ACCOUNT_ID})",
        params={"$select": "accountid,name", "$expand": "opportunity_customer_accounts($select=name)"},
    )


def test_an_unknown_property_drops_the_expand_and_keeps_the_select():
    reduced = _without_rejected_expansions(
        _request_with_expand(), _error({"error": {"code": "", "message": _UNKNOWN_PROPERTY}})
    )

    assert reduced is not None
    assert "$expand" not in reduced.params
    assert reduced.params["$select"] == "accountid,name"
    assert reduced.path == f"/accounts({_ACCOUNT_ID})"


def test_a_request_without_an_expand_is_never_retried():
    plain = _DataverseRequest("GET", "/accounts", params={"$top": "3"})

    assert _without_rejected_expansions(plain, _error({"error": {"code": "", "message": _UNKNOWN_PROPERTY}})) is None


@pytest.mark.parametrize("status_code", [401, 403, 404, 500])
def test_only_a_400_is_retried(status_code: int):
    error = _error({"error": {"code": "", "message": _UNKNOWN_PROPERTY}}, status_code)

    assert _without_rejected_expansions(_request_with_expand(), error) is None


@pytest.mark.parametrize(
    "message",
    [
        "principal is missing prvReadOpportunity privilege",
        "The user is not a member of the organization.",
        "Syntax error at position 12.",
    ],
)
def test_a_400_that_is_not_about_a_property_is_not_retried(message: str):
    """Retrying these would turn a real failure into a misleading partial success.

    A missing privilege on opportunities is something the caller needs to hear about, not
    something to paper over by silently returning less than was asked for.
    """
    assert (
        _without_rejected_expansions(_request_with_expand(), _error({"error": {"code": "", "message": message}}))
        is None
    )


def test_the_dropped_relationships_are_named():
    noted = _note_omitted_expansions({"account_summary": {"name": "Fourth Coffee"}}, _request_with_expand())

    assert noted["omitted_expansions"] == ["opportunity_customer_accounts"]
    assert noted["account_summary"] == {"name": "Fourth Coffee"}


# --- end to end through the adapter -----------------------------------------------------


class _QueuedClient:
    """Returns queued responses in order, so the same URL can answer twice differently."""

    responses: list[httpx.Response] = []
    calls: list[dict[str, Any]] = []

    def __init__(self, *, base_url: str, timeout: float) -> None:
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
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        self.calls.append(
            {"method": method, "path": path, "params": dict(params or {}), "json": json, "headers": dict(headers or {})}
        )
        response = self.responses.pop(0)
        response.request = httpx.Request(method, f"{self.base_url}{path}")
        return response


def _queue(monkeypatch: pytest.MonkeyPatch, *responses: httpx.Response) -> None:
    _QueuedClient.responses = list(responses)
    _QueuedClient.calls = []
    monkeypatch.setattr(
        "lfx.components.microsoft.connector_service.adapters.dataverse.httpx.AsyncClient", _QueuedClient
    )


def _account_summary_request() -> MicrosoftInvokeRequest:
    spec = get_operation_spec("dynamics.get_account_summary")
    return MicrosoftInvokeRequest(
        operation=spec.operation,
        connection_id="conn-1",
        service=spec.service,
        application=spec.application,
        api_family=spec.api_family,
        risk_level=spec.risk_level,
        required_scopes=list(spec.required_scopes),
        body={"account_id": _ACCOUNT_ID},
    )


async def _run() -> dict[str, Any]:
    adapter = DataverseAdapter(environment_url=_ENVIRONMENT_URL)
    spec = get_operation_spec("dynamics.get_account_summary")
    return await adapter.execute(spec, _account_summary_request(), _ACCESS_TOKEN)


@pytest.mark.asyncio
async def test_an_account_still_comes_back_when_its_related_tables_are_absent(monkeypatch: pytest.MonkeyPatch):
    _queue(
        monkeypatch,
        _response({"error": {"code": "", "message": _UNKNOWN_PROPERTY}}),
        _response({"accountid": _ACCOUNT_ID, "name": "Fourth Coffee (sample)"}, 200),
    )

    result = await _run()

    assert result["account_summary"]["name"] == "Fourth Coffee (sample)"
    assert result["omitted_expansions"] == ["opportunity_customer_accounts", "incident_customer_accounts"]
    assert "$expand" in _QueuedClient.calls[0]["params"]
    assert "$expand" not in _QueuedClient.calls[1]["params"]
    # The account's own columns must survive the retry, or the caller trades one empty
    # answer for another.
    assert _QueuedClient.calls[1]["params"]["$select"] == _QueuedClient.calls[0]["params"]["$select"]


@pytest.mark.asyncio
async def test_a_successful_call_is_not_retried_and_says_nothing_about_omissions(monkeypatch: pytest.MonkeyPatch):
    _queue(monkeypatch, _response({"accountid": _ACCOUNT_ID, "name": "Fourth Coffee (sample)"}, 200))

    result = await _run()

    assert "omitted_expansions" not in result
    assert len(_QueuedClient.calls) == 1


@pytest.mark.asyncio
async def test_a_privilege_failure_is_raised_rather_than_retried(monkeypatch: pytest.MonkeyPatch):
    _queue(
        monkeypatch, _response({"error": {"code": "0x80072560", "message": "missing prvReadAccount privilege"}}, 403)
    )

    with pytest.raises(MicrosoftAdapterError) as caught:
        await _run()

    assert caught.value.details["dataverse_error_kind"] == "no_privilege"
    assert caught.value.details["status_code"] == 403
    assert len(_QueuedClient.calls) == 1
