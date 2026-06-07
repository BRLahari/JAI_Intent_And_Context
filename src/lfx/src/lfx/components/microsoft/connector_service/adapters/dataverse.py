"""Live Microsoft Dataverse Web API adapter for registered connector operations."""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, urlsplit, urlunsplit

import httpx

from lfx.components.microsoft._shared.errors import MicrosoftErrorCode
from lfx.components.microsoft.connector_service.adapters.base import (
    BaseMicrosoftAdapter,
    MicrosoftAdapterError,
    RateLimitError,
)
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings

if TYPE_CHECKING:
    from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
    from lfx.components.microsoft.connector_service.registry.operation_spec import OperationSpec


_DATAVERSE_API_PATH = "/api/data/v9.2"
_HTTP_TOO_MANY_REQUESTS = 429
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


def _table_path(payload: Mapping[str, Any]) -> str:
    return f"/{_segment(payload.get('table'))}"


def _row_path(payload: Mapping[str, Any]) -> str:
    return f"{_table_path(payload)}({_segment(payload.get('record_id'))})"


def _action_path(payload: Mapping[str, Any]) -> str:
    action_name = _segment(payload.get("action_name"))
    bound_table = payload.get("bound_table")
    bound_record_id = payload.get("bound_record_id")
    if bound_table and bound_record_id:
        return f"/{_segment(bound_table)}({_segment(bound_record_id)})/Microsoft.Dynamics.CRM.{action_name}"
    return f"/{action_name}"


def _parameters(payload: Mapping[str, Any]) -> dict[str, Any]:
    parameters = payload.get("parameters")
    return dict(parameters) if isinstance(parameters, Mapping) else {}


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
        lambda payload: _DataverseRequest("POST", _table_path(payload), json=_values(payload)),
        _record_result,
    ),
    "dataverse.update_record": _DataverseOperation(
        lambda payload: _DataverseRequest("PATCH", _row_path(payload), json=_values(payload)),
        _record_result,
    ),
    "dataverse.remove_record": _DataverseOperation(
        lambda payload: _DataverseRequest("DELETE", _row_path(payload)),
        _removed_result,
    ),
    "dataverse.execute_action": _DataverseOperation(
        lambda payload: _DataverseRequest("POST", _action_path(payload), json=_parameters(payload)),
        _action_result,
    ),
}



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
        response = await self._send(operation_spec.operation, dataverse_request, access_token)
        return operation.build_result(response)

    async def _send(self, operation: str, dataverse_request: _DataverseRequest, access_token: str) -> httpx.Response:
        settings = MicrosoftConnectorSettings()
        headers = {"Authorization": f"Bearer {access_token}"}
        try:
            async with httpx.AsyncClient(
                base_url=f"{self._environment_url}{_DATAVERSE_API_PATH}", timeout=settings.http_timeout_seconds
            ) as client:
                response = await client.request(
                    dataverse_request.method,
                    dataverse_request.path,
                    params=dict(dataverse_request.params or {}),
                    json=dict(dataverse_request.json or {}),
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
    return details


__all__ = ["DataverseAdapter", "normalize_environment_url"]
