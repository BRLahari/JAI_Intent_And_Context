"""Live Microsoft Dataverse Web API adapter for registered connector operations."""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, urlsplit, urlunsplit

import httpx

from lfx.components.microsoft._shared.errors import MicrosoftErrorCode
from lfx.components.microsoft.connector_service.adapters.base import (
    BaseMicrosoftAdapter,
    MicrosoftAdapterError,
    RateLimitError,
    require_field,
)
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings

if TYPE_CHECKING:
    from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
    from lfx.components.microsoft.connector_service.registry.operation_spec import OperationSpec


_DATAVERSE_API_PATH = "/api/data/v9.2"
_HTTP_TOO_MANY_REQUESTS = 429
_HTTP_BAD_REQUEST = 400

# Dataverse error codes are hexadecimal Microsoft constants (0x80060888). Bounded as a
# belt-and-braces measure against an unexpected server response, as Graph's are.
_MAX_DATAVERSE_ERROR_CODE = 100

# Our own fixed vocabulary for the failures worth reacting to. Dataverse's prose is
# matched against these markers but never carried out of this module -- see
# ``_add_error_details_from_body`` for why the message itself is dropped.
_DATAVERSE_ERROR_KINDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("unknown_property", ("could not find a property named", "does not exist on type")),
    ("unknown_entity_set", ("resource not found for the segment",)),
    ("not_a_member", ("is not a member of the organization",)),
    ("no_privilege", ("privilege", "insufficient permission")),
    ("invalid_query", ("syntax error at position", "invalid filter")),
)

# Dataverse requires explicit OData version negotiation on every request; omitting these
# makes it fall back to behaviour that differs per endpoint.
_ODATA_HEADERS: dict[str, str] = {
    "OData-MaxVersion": "4.0",
    "OData-Version": "4.0",
    "Accept": "application/json",
}

# A create or update answers 204 No Content unless the caller asks for the row back, so
# every write reported success with an empty record.
_RETURN_REPRESENTATION = {"Prefer": "return=representation"}

# A PATCH to an id that does not exist is an *upsert* in Dataverse: it silently creates
# the row. "Update opportunity" with a mistyped id therefore invented an opportunity
# instead of failing. If-Match: * requires the row to already exist.
_REQUIRE_EXISTING = {"If-Match": "*"}
_REQUEST_ID_HEADERS = ("request-id", "client-request-id", "x-ms-request-id", "x-ms-correlation-id")
_UNSAFE_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".home", ".lan", ".corp", ".arpa")
_MICROSOFT_DATAVERSE_HOST_PATTERNS = (
    re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.crm\d*\.dynamics\.com$"),
    re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.crm\.dynamics\.cn$"),
    re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.crm\.microsoftdynamics\.(?:de|us)$"),
    re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.crm\.appsplatform\.us$"),
)


@dataclass(frozen=True)
class _DataverseRequest:
    method: str
    path: str
    params: Mapping[str, Any] | None = None
    json: Mapping[str, Any] | None = None
    # Dataverse is far more header-driven than Graph: OData version negotiation is
    # mandatory, writes return no body unless asked to, and a bare PATCH is an upsert.
    # Without per-request headers none of those can be expressed.
    headers: Mapping[str, str] | None = None


_DataverseRequestBuilder = Callable[[Mapping[str, Any]], _DataverseRequest]
_DataverseResultBuilder = Callable[[httpx.Response], dict[str, Any]]


@dataclass(frozen=True)
class _DataverseOperation:
    build_request: _DataverseRequestBuilder
    build_result: _DataverseResultBuilder


def normalize_environment_url(value: str) -> str:
    """Normalize a trusted Dataverse environment origin and reject unsafe URL forms."""
    if not isinstance(value, str) or not value.strip():
        msg = "Dataverse environment URL is required."
        raise ValueError(msg)

    parsed = urlsplit(value.strip())
    if parsed.scheme.casefold() != "https":
        msg = "Dataverse environment URL must use HTTPS."
        raise ValueError(msg)
    if parsed.username is not None or parsed.password is not None:
        msg = "Dataverse environment URL must not contain user information."
        raise ValueError(msg)
    if parsed.query or parsed.fragment:
        msg = "Dataverse environment URL must not contain a query or fragment."
        raise ValueError(msg)
    if parsed.path not in ("", "/"):
        msg = "Dataverse environment URL must not contain a path."
        raise ValueError(msg)

    host = parsed.hostname
    if host is None:
        msg = "Dataverse environment URL must contain a host."
        raise ValueError(msg)
    normalized_host = host.rstrip(".").casefold()
    _validate_safe_hostname(normalized_host)

    try:
        port = parsed.port
    except ValueError as exc:
        msg = "Dataverse environment URL contains an invalid port."
        raise ValueError(msg) from exc
    if port not in (None, 443):
        msg = "Dataverse environment URL must use the default HTTPS port."
        raise ValueError(msg)

    return urlunsplit(("https", normalized_host, "", "", ""))


def _validate_safe_hostname(host: str) -> None:
    if host == "localhost" or host.endswith(_UNSAFE_HOST_SUFFIXES) or "." not in host:
        msg = "Dataverse environment URL host must not be local or internal."
        raise ValueError(msg)
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return
    msg = "Dataverse environment URL host must not be an IP address."
    raise ValueError(msg)


def _is_microsoft_dataverse_host(host: str) -> bool:
    return any(pattern.fullmatch(host) for pattern in _MICROSOFT_DATAVERSE_HOST_PATTERNS)


def _segment(value: Any) -> str:
    """Return one URL path segment without allowing caller-controlled path traversal."""
    return quote(str(value), safe="")


def _optional_params(payload: Mapping[str, Any]) -> dict[str, Any]:
    names = {"select": "$select", "filter": "$filter", "top": "$top"}
    return {query_name: payload[field] for field, query_name in names.items() if payload.get(field) not in (None, "")}


def _values(payload: Mapping[str, Any]) -> dict[str, Any]:
    values = payload.get("values")
    return dict(values) if isinstance(values, Mapping) else {}


def _present(values: Mapping[str, Any]) -> dict[str, Any]:
    """Drop keys the caller did not supply.

    The Dynamics builders assembled a fixed dict of every field they know, so a lead
    created with only a company name also sent ``"firstname": null``. Dataverse treats an
    explicit null as "clear this attribute", which on an update erases data the caller
    never mentioned.
    """
    return {key: value for key, value in values.items() if value not in (None, "")}


def _flag(value: Any, *, default: bool) -> bool:
    """Interpret a request flag that may arrive as a string.

    A model fills booleans in as ``"false"`` about as often as ``False``, and every
    non-empty string is truthy -- so ``include_cases="false"`` expanded cases anyway.
    """
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().casefold() not in {"false", "0", "no", "off", ""}


def _json_or_empty(response: httpx.Response) -> Any:
    if not response.content:
        return {}
    try:
        return response.json()
    except ValueError:
        return {}


def _collection_result(field: str) -> _DataverseResultBuilder:
    def build(response: httpx.Response) -> dict[str, Any]:
        body = _json_or_empty(response)
        value = body.get("value", []) if isinstance(body, Mapping) else []
        return {field: value if isinstance(value, list) else []}

    return build


def _record_result(response: httpx.Response) -> dict[str, Any]:
    body = _json_or_empty(response)
    return {"record": dict(body) if isinstance(body, Mapping) else {}}


def _action_result(response: httpx.Response) -> dict[str, Any]:
    body = _json_or_empty(response)
    return {"result": dict(body) if isinstance(body, Mapping) else body}


def _removed_result(_response: httpx.Response) -> dict[str, Any]:
    return {"removed": True}


TABLE_HINT = 'Use the plural entity set name, for example "accounts" or "contacts".'
RECORD_HINT = "Call dataverse.query_table to get one."


def _table_path(payload: Mapping[str, Any], operation: str = "dataverse.query_table") -> str:
    return f"/{_segment(require_field(payload, 'table', operation, hint=TABLE_HINT))}"


def _row_path(payload: Mapping[str, Any], operation: str = "dataverse.get_record") -> str:
    return (
        f"{_table_path(payload, operation)}"
        f"({_segment(require_field(payload, 'record_id', operation, hint=RECORD_HINT))})"
    )


def _action_path(payload: Mapping[str, Any]) -> str:
    action_name = _segment(require_field(payload, "action_name", "dataverse.execute_action"))
    bound_table = payload.get("bound_table")
    bound_record_id = payload.get("bound_record_id")
    if bound_table and bound_record_id:
        return f"/{_segment(bound_table)}({_segment(bound_record_id)})/Microsoft.Dynamics.CRM.{action_name}"
    return f"/{action_name}"


def _parameters(payload: Mapping[str, Any]) -> dict[str, Any]:
    parameters = payload.get("parameters")
    return dict(parameters) if isinstance(parameters, Mapping) else {}


def _account_summary_request(payload: Mapping[str, Any]) -> _DataverseRequest:
    params: dict[str, Any] = {"$select": "accountid,name,accountnumber,revenue,emailaddress1,telephone1"}
    expands: list[str] = []
    if _flag(payload.get("include_opportunities"), default=True):
        expands.append("opportunity_customer_accounts($select=opportunityid,name,estimatedvalue,statecode)")
    if _flag(payload.get("include_cases"), default=True):
        expands.append("incident_customer_accounts($select=incidentid,title,prioritycode,statecode)")
    if expands:
        params["$expand"] = ",".join(expands)
    account_id = require_field(
        payload,
        "account_id",
        "dynamics.get_account_summary",
        hint='Call dataverse.query_table on "accounts" to get one.',
    )
    return _DataverseRequest("GET", f"/accounts({_segment(account_id)})", params=params)


def _lead_values(payload: Mapping[str, Any]) -> dict[str, Any]:
    return _present(
        {
            "subject": payload.get("subject"),
            "firstname": payload.get("first_name"),
            "lastname": payload.get("last_name"),
            "companyname": payload.get("company"),
            "emailaddress1": payload.get("email"),
        }
    )


def _opportunity_values(payload: Mapping[str, Any]) -> dict[str, Any]:
    changes = payload.get("changes")
    return dict(changes) if isinstance(changes, Mapping) else {}


def _case_values(payload: Mapping[str, Any]) -> dict[str, Any]:
    values = _present(
        {
            "title": payload.get("title"),
            "description": payload.get("description"),
            "prioritycode": payload.get("priority"),
        }
    )
    customer_id = payload.get("customer_id")
    if customer_id:
        values["customerid_account@odata.bind"] = f"/accounts({_segment(customer_id)})"
    return values


def _activity_collection(payload: Mapping[str, Any]) -> str:
    activity_type = str(payload.get("activity_type") or "task").strip().casefold()
    return {"task": "tasks", "phonecall": "phonecalls", "appointment": "appointments"}.get(activity_type, "tasks")


def _activity_values(payload: Mapping[str, Any]) -> dict[str, Any]:
    values = _present(
        {
            "subject": payload.get("subject"),
            "description": payload.get("description"),
        }
    )
    regarding_id = payload.get("regarding_id")
    if regarding_id:
        values["regardingobjectid_account@odata.bind"] = f"/accounts({_segment(regarding_id)})"
    return values


def _dynamics_object_result(field: str) -> _DataverseResultBuilder:
    def build(response: httpx.Response) -> dict[str, Any]:
        body = _json_or_empty(response)
        return {field: dict(body) if isinstance(body, Mapping) else {}}

    return build


_DATAVERSE_OPERATIONS: Mapping[str, _DataverseOperation] = {
    "dataverse.query_table": _DataverseOperation(
        lambda payload: _DataverseRequest("GET", _table_path(payload), params=_optional_params(payload)),
        _collection_result("records"),
    ),
    "dataverse.get_record": _DataverseOperation(
        lambda payload: _DataverseRequest("GET", _row_path(payload), params=_optional_params(payload)),
        _record_result,
    ),
    "dataverse.create_record": _DataverseOperation(
        lambda payload: _DataverseRequest(
            "POST",
            _table_path(payload, "dataverse.create_record"),
            json=_values(payload),
            headers=_RETURN_REPRESENTATION,
        ),
        _record_result,
    ),
    "dataverse.update_record": _DataverseOperation(
        lambda payload: _DataverseRequest(
            "PATCH",
            _row_path(payload, "dataverse.update_record"),
            json=_values(payload),
            headers={**_RETURN_REPRESENTATION, **_REQUIRE_EXISTING},
        ),
        _record_result,
    ),
    "dataverse.remove_record": _DataverseOperation(
        lambda payload: _DataverseRequest("DELETE", _row_path(payload, "dataverse.remove_record")),
        _removed_result,
    ),
    "dataverse.execute_action": _DataverseOperation(
        lambda payload: _DataverseRequest("POST", _action_path(payload), json=_parameters(payload)),
        _action_result,
    ),
    # Dynamics operations are business-semantic wrappers over fixed Dataverse entity-set mappings.
    # Callers choose a business operation, never a Dataverse host, URL path, or request header.
    "dynamics.get_account_summary": _DataverseOperation(
        _account_summary_request,
        _dynamics_object_result("account_summary"),
    ),
    "dynamics.create_lead": _DataverseOperation(
        lambda payload: _DataverseRequest("POST", "/leads", json=_lead_values(payload), headers=_RETURN_REPRESENTATION),
        _dynamics_object_result("lead"),
    ),
    "dynamics.update_opportunity": _DataverseOperation(
        lambda payload: _DataverseRequest(
            "PATCH",
            f"/opportunities({_segment(require_field(payload, 'opportunity_id', 'dynamics.update_opportunity'))})",
            json=_opportunity_values(payload),
            headers={**_RETURN_REPRESENTATION, **_REQUIRE_EXISTING},
        ),
        _dynamics_object_result("opportunity"),
    ),
    "dynamics.create_case": _DataverseOperation(
        lambda payload: _DataverseRequest(
            "POST", "/incidents", json=_case_values(payload), headers=_RETURN_REPRESENTATION
        ),
        _dynamics_object_result("case"),
    ),
    "dynamics.add_activity": _DataverseOperation(
        lambda payload: _DataverseRequest(
            "POST",
            f"/{_activity_collection(payload)}",
            json=_activity_values(payload),
            headers=_RETURN_REPRESENTATION,
        ),
        _dynamics_object_result("activity"),
    ),
}


def _split_expand(expand: str) -> list[str]:
    """Split an OData ``$expand`` into relationship names.

    A naive ``split(",")`` is wrong here: each expansion carries its own nested
    ``$select`` whose column list is comma-separated too, so
    ``a($select=x,y),b($select=z)`` would come apart in the middle of ``a``.
    """
    segments: list[str] = []
    current: list[str] = []
    depth = 0
    for char in expand:
        if char == "," and depth == 0:
            segments.append("".join(current))
            current = []
            continue
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        current.append(char)
    segments.append("".join(current))
    return [segment.split("(", 1)[0].strip() for segment in segments if segment.strip()]


def _without_rejected_expansions(
    dataverse_request: _DataverseRequest, error: MicrosoftAdapterError
) -> _DataverseRequest | None:
    """The same request minus ``$expand``, when that is what Dataverse rejected.

    ``dynamics.get_account_summary`` expands opportunities and cases by default, but those
    tables exist only where Sales and Customer Service are installed. On an environment
    without them Dataverse rejects the *whole* request, so the operation returned nothing
    at all -- not even the account, which it could read perfectly well. Found in use: a
    tenant with sample accounts and no Sales app answered every call with a bare HTTP 400.

    Returning the account without the expansions is the useful answer, and the caller is
    told which ones were dropped rather than being left to wonder why they are missing.

    ``None`` means this was not an expansion problem and the original error stands: a
    missing privilege or a wrong entity set must not be retried into a misleading success.
    """
    params = dataverse_request.params
    if not params or "$expand" not in params:
        return None
    details = error.details or {}
    if details.get("status_code") != _HTTP_BAD_REQUEST:
        return None
    if details.get("dataverse_error_kind") != "unknown_property":
        return None
    return replace(dataverse_request, params={key: value for key, value in params.items() if key != "$expand"})


def _note_omitted_expansions(result: dict[str, Any], dataverse_request: _DataverseRequest) -> dict[str, Any]:
    """Record which expansions were dropped so a short answer is never mistaken for the whole one.

    Without this an account with no ``opportunities`` key is indistinguishable from an
    account with no opportunities.
    """
    omitted = _split_expand(str((dataverse_request.params or {}).get("$expand") or ""))
    return {**result, "omitted_expansions": omitted} if omitted else result


class DataverseAdapter(BaseMicrosoftAdapter):
    """Execute Dataverse operations against a trusted, policy-approved environment."""

    def __init__(
        self,
        environment_url: str | None = None,
        *,
        connection_metadata: Mapping[str, Any] | None = None,
        allow_non_microsoft_hosts: bool = False,
        allowed_environment_hosts: Sequence[str] = (),
    ) -> None:
        trusted_environment_url = environment_url
        if trusted_environment_url is None and connection_metadata is not None:
            metadata_value = connection_metadata.get("environment_url")
            trusted_environment_url = metadata_value if isinstance(metadata_value, str) else None
            policy_hosts = connection_metadata.get("allowed_environment_hosts")
            if isinstance(policy_hosts, Sequence) and not isinstance(policy_hosts, str):
                allowed_environment_hosts = tuple(str(host) for host in policy_hosts)
            allow_non_microsoft_hosts = bool(connection_metadata.get("allow_non_microsoft_hosts"))
        if trusted_environment_url is None:
            self._environment_url = None
            return

        # Only connection metadata, already written by the connector authorization flow, may select
        # the Dataverse environment. Component/user payloads are limited to fixed entity mappings.
        try:
            normalized_url = normalize_environment_url(trusted_environment_url)
        except ValueError as exc:
            raise MicrosoftAdapterError(str(exc), code=MicrosoftErrorCode.OPERATION_NOT_ALLOWED) from exc

        host = urlsplit(normalized_url).hostname or ""
        normalized_allowlist = {item.rstrip(".").casefold() for item in allowed_environment_hosts}
        if not _is_microsoft_dataverse_host(host) and not (allow_non_microsoft_hosts and host in normalized_allowlist):
            msg = "Dataverse environment URL host is not allowed by tenant policy."
            raise MicrosoftAdapterError(msg, code=MicrosoftErrorCode.TENANT_NOT_ALLOWED, details={"host": host})
        self._environment_url = normalized_url

    async def execute(
        self,
        operation_spec: OperationSpec,
        invoke_request: MicrosoftInvokeRequest,
        access_token: str,
    ) -> dict[str, Any]:
        """Execute an internally mapped Dataverse Web API operation."""
        operation = _DATAVERSE_OPERATIONS.get(operation_spec.operation)
        if operation is None:
            raise MicrosoftAdapterError.operation_not_implemented(operation_spec.operation)
        if self._environment_url is None:
            msg = "Dataverse environment URL is missing from trusted connection metadata."
            raise MicrosoftAdapterError(msg, code=MicrosoftErrorCode.INVALID_INPUT)

        dataverse_request = operation.build_request(invoke_request.payload)
        try:
            response = await self._send(operation_spec.operation, dataverse_request, access_token)
        except MicrosoftAdapterError as exc:
            reduced_request = _without_rejected_expansions(dataverse_request, exc)
            if reduced_request is None:
                raise
            response = await self._send(operation_spec.operation, reduced_request, access_token)
            return _note_omitted_expansions(operation.build_result(response), dataverse_request)
        return operation.build_result(response)

    async def _send(self, operation: str, dataverse_request: _DataverseRequest, access_token: str) -> httpx.Response:
        settings = MicrosoftConnectorSettings()
        # Operation headers are applied over the OData baseline, never the Authorization
        # header: a builder must not be able to substitute its own credentials.
        headers = {
            **_ODATA_HEADERS,
            **dict(dataverse_request.headers or {}),
            "Authorization": f"Bearer {access_token}",
        }
        try:
            async with httpx.AsyncClient(
                base_url=f"{self._environment_url}{_DATAVERSE_API_PATH}", timeout=settings.http_timeout_seconds
            ) as client:
                response = await client.request(
                    dataverse_request.method,
                    dataverse_request.path,
                    params=dict(dataverse_request.params or {}),
                    # Only send a body when there is one. An empty ``{}`` on a GET or
                    # DELETE still sets Content-Type: application/json, which Dataverse
                    # rejects on some endpoints.
                    json=dict(dataverse_request.json) if dataverse_request.json else None,
                    headers=headers,
                )
        except httpx.HTTPError as exc:
            message = "Dataverse Web API request failed."
            raise MicrosoftAdapterError(
                message,
                code=MicrosoftErrorCode.MICROSOFT_API_ERROR,
                details=_http_error_details(operation, exc),
            ) from exc

        if response.status_code == _HTTP_TOO_MANY_REQUESTS:
            raise RateLimitError(details=_response_error_details(operation, response))
        if not response.is_success:
            message = "Dataverse Web API request failed."
            raise MicrosoftAdapterError(
                message,
                code=MicrosoftErrorCode.MICROSOFT_API_ERROR,
                details=_response_error_details(operation, response),
            )
        return response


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
    _add_error_details_from_body(details, response)
    return details


def _add_error_details_from_body(details: dict[str, Any], response: httpx.Response) -> None:
    """Carry Dataverse's own diagnosis of the failure into the connector error.

    A status code alone cannot separate the failures that need completely different
    responses: a 403 is "this user is not in the environment" or "this user lacks a
    privilege", and a 400 is a wrong entity set, an unknown column, or a malformed filter.
    Recording only the number made each of those the same opaque line, so diagnosing one
    meant editing this file in a running container to print the body.

    Only ``error.code`` and a kind matched from our own fixed vocabulary are carried, never
    ``error.message``. This mirrors the Graph adapter, where the message is dropped because
    it is free text that can quote request content back and prose cannot be reliably
    redacted. Dataverse messages quote the offending fragment of the query, so the same rule
    applies -- the code and the kind identify the fault without echoing anything the caller
    sent.
    """
    try:
        body = response.json()
    except ValueError:
        return
    if not isinstance(body, Mapping):
        return
    error = body.get("error")
    if not isinstance(error, Mapping):
        return

    code = error.get("code")
    if code:
        details["dataverse_error_code"] = str(code)[:_MAX_DATAVERSE_ERROR_CODE]

    message = error.get("message")
    kind = _dataverse_error_kind(message) if isinstance(message, str) else None
    if kind is not None:
        details["dataverse_error_kind"] = kind


def _dataverse_error_kind(message: str) -> str | None:
    """Classify a Dataverse failure message into our own bounded vocabulary.

    Dataverse frequently answers with an empty ``error.code`` and puts the whole
    explanation in the message, so a code-only record is often empty exactly when it is
    most needed. Matching the prose here and emitting a fixed token keeps the diagnosis
    while keeping the server's text -- and anything of the caller's it quotes -- inside
    this module.
    """
    lowered = message.casefold()
    for kind, markers in _DATAVERSE_ERROR_KINDS:
        if any(marker in lowered for marker in markers):
            return kind
    return None


__all__ = ["DataverseAdapter", "normalize_environment_url"]
