from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from lfx.components.microsoft.connector_service.security import (
    CORRELATION_ID_HEADER,
    INTERNAL_API_KEY_HEADER,
    JAI_COMPONENT_HEADER,
    JAI_FLOW_ID_HEADER,
    JAI_SESSION_ID_HEADER,
    JAI_TOOL_HEADER,
    REQUEST_ID_HEADER,
    TENANT_ID_HEADER,
    USER_ID_HEADER,
    extract_connector_headers,
    require_connector_enabled,
    verify_internal_api_key,
)
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings
from starlette.datastructures import Headers


@pytest.fixture
def settings() -> MicrosoftConnectorSettings:
    return MicrosoftConnectorSettings(
        connector_enabled=True,
        connector_internal_api_key="expected-internal-key",
    )


def _request(headers: dict[str, str]) -> SimpleNamespace:
    return SimpleNamespace(headers=Headers(headers))


def test_verify_internal_api_key_accepts_matching_header(settings: MicrosoftConnectorSettings) -> None:
    request = _request({INTERNAL_API_KEY_HEADER: "expected-internal-key"})

    assert verify_internal_api_key(request, settings) is None


@pytest.mark.parametrize("headers", [{}, {INTERNAL_API_KEY_HEADER: ""}])
def test_verify_internal_api_key_rejects_missing_key(
    headers: dict[str, str], settings: MicrosoftConnectorSettings
) -> None:
    with pytest.raises(HTTPException) as exc_info:
        verify_internal_api_key(_request(headers), settings)

    assert exc_info.value.status_code == 401
    assert "expected-internal-key" not in str(exc_info.value.detail)


def test_verify_internal_api_key_rejects_wrong_key_without_echoing_secret(
    settings: MicrosoftConnectorSettings,
) -> None:
    submitted_key = "submitted-secret-value"

    with pytest.raises(HTTPException) as exc_info:
        verify_internal_api_key(_request({INTERNAL_API_KEY_HEADER: submitted_key}), settings)

    assert exc_info.value.status_code == 403
    assert submitted_key not in str(exc_info.value.detail)
    assert "expected-internal-key" not in str(exc_info.value.detail)


def test_verify_internal_api_key_rejects_unconfigured_expected_key() -> None:
    settings = MicrosoftConnectorSettings(connector_enabled=True)

    with pytest.raises(HTTPException) as exc_info:
        verify_internal_api_key(_request({INTERNAL_API_KEY_HEADER: "submitted-secret-value"}), settings)

    assert exc_info.value.status_code == 403
    assert "submitted-secret-value" not in str(exc_info.value.detail)


def test_extract_connector_headers_returns_only_sanitized_metadata() -> None:
    request = _request(
        {
            INTERNAL_API_KEY_HEADER: "submitted-secret-value",
            TENANT_ID_HEADER: " tenant-1\n",
            USER_ID_HEADER: "user-1\r\nsecond-line",
            CORRELATION_ID_HEADER: " correlation-1 ",
            REQUEST_ID_HEADER: "request-1",
            JAI_FLOW_ID_HEADER: "flow-1",
            JAI_SESSION_ID_HEADER: "session-1",
            JAI_COMPONENT_HEADER: "component-1",
            JAI_TOOL_HEADER: "tool-1",
            "Authorization": "Bearer token-secret",
            "X-Refresh-Token": "refresh-secret",
        }
    )

    assert extract_connector_headers(request) == {
        "tenant_id": "tenant-1",
        "user_id": "user-1 second-line",
        "correlation_id": "correlation-1",
        "request_id": "request-1",
        "flow_id": "flow-1",
        "session_id": "session-1",
        "component_id": "component-1",
        "tool": "tool-1",
    }


def test_extract_connector_headers_omits_blank_metadata() -> None:
    request = _request({TENANT_ID_HEADER: " \n\t ", USER_ID_HEADER: "user-1"})

    assert extract_connector_headers(request) == {"user_id": "user-1"}


def test_require_connector_enabled_accepts_enabled_settings(settings: MicrosoftConnectorSettings) -> None:
    assert require_connector_enabled(settings) is None


def test_require_connector_enabled_rejects_disabled_settings() -> None:
    settings = MicrosoftConnectorSettings(connector_enabled=False)

    with pytest.raises(HTTPException) as exc_info:
        require_connector_enabled(settings)

    assert exc_info.value.status_code == 403
