"""Backend wiring for Microsoft connector refresh-token encryption."""

from __future__ import annotations

from lfx.components.microsoft.connector_service.token_crypto import configure_refresh_token_crypto

from langflow.services.auth import utils as auth_utils


def install_microsoft_refresh_token_crypto() -> None:
    """Register Langflow auth encryption helpers for Microsoft refresh tokens."""
    configure_refresh_token_crypto(
        encrypt=auth_utils.encrypt_api_key,
        decrypt=auth_utils.decrypt_api_key,
    )


__all__ = ["install_microsoft_refresh_token_crypto"]
