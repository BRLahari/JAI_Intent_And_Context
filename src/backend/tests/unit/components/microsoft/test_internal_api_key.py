"""Tests for Microsoft connector internal API key route protection."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from lfx.components.microsoft.connector_service.security import (
    INTERNAL_API_KEY_HEADER,
    extract_connector_headers,
    verify_internal_api_key,
)
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings

if TYPE_CHECKING:
    from collections.abc import Callable


def _build_protected_client(settings_factory: Callable[[], MicrosoftConnectorSettings]) -> TestClient:
    app = FastAPI()

    @app.get("/protected")
    async def protected_endpoint(request: Request) -> dict[str, bool]:
        verify_internal_api_key(request, settings_factory())
        return {"ok": True}

    return TestClient(app, raise_server_exceptions=False)


def test_protected_endpoint_rejects_when_internal_api_key_is_not_configured() -> None:
    client = _build_protected_client(
        lambda: MicrosoftConnectorSettings(connector_mode="mock", connector_internal_api_key=None)
    )

    response = client.get("/protected", headers={INTERNAL_API_KEY_HEADER: "submitted-key"})

    assert response.status_code == 403
    assert response.json() == {"detail": "Microsoft connector internal authentication is not configured."}


def test_protected_endpoint_rejects_when_internal_api_key_header_is_missing() -> None:
    client = _build_protected_client(
        lambda: MicrosoftConnectorSettings(connector_mode="mock", connector_internal_api_key="expected-key")
    )

    response = client.get("/protected")

    assert response.status_code == 401
    assert response.json() == {"detail": "Microsoft connector internal authentication is required."}


def test_protected_endpoint_rejects_when_internal_api_key_is_incorrect() -> None:
    client = _build_protected_client(
        lambda: MicrosoftConnectorSettings(connector_mode="mock", connector_internal_api_key="expected-key")
    )

    response = client.get("/protected", headers={INTERNAL_API_KEY_HEADER: "wrong-key"})

    assert response.status_code == 403
    assert response.json() == {"detail": "Microsoft connector internal authentication failed."}


def test_protected_endpoint_accepts_correct_internal_api_key() -> None:
    client = _build_protected_client(
        lambda: MicrosoftConnectorSettings(connector_mode="mock", connector_internal_api_key="expected-key")
    )

    response = client.get("/protected", headers={INTERNAL_API_KEY_HEADER: "expected-key"})

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_extracted_connector_headers_exclude_secret_and_token_values() -> None:
    client_secret = "client-secret-that-must-not-leak"  # noqa: S105
    refresh_token = "refresh-token-that-must-not-leak"  # noqa: S105
    internal_api_key = "internal-key-that-must-not-leak"

    app = FastAPI()

    @app.get("/metadata")
    async def metadata_endpoint(request: Request) -> dict[str, str]:
        return extract_connector_headers(request)

    client = TestClient(app)
    response = client.get(
        "/metadata",
        headers={
            "X-Langflow-Microsoft-Tenant-Id": " tenant-a ",
            "X-Langflow-Microsoft-User-Id": " user-a ",
            INTERNAL_API_KEY_HEADER: internal_api_key,
            "Authorization": f"Bearer {refresh_token}",
            "X-Client-Secret": client_secret,
        },
    )

    assert response.status_code == 200
    assert response.json() == {"tenant_id": "tenant-a", "user_id": "user-a"}
    assert client_secret not in response.text
    assert refresh_token not in response.text
    assert internal_api_key not in response.text
