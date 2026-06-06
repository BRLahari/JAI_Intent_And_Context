from __future__ import annotations

import pytest
from langflow.services.auth import microsoft_token_crypto
from lfx.components.microsoft.connector_service import token_crypto


@pytest.fixture(autouse=True)
def reset_token_crypto_provider():
    token_crypto.reset_refresh_token_crypto()
    yield
    token_crypto.reset_refresh_token_crypto()


def test_install_microsoft_refresh_token_crypto_uses_auth_utils(monkeypatch: pytest.MonkeyPatch) -> None:
    token = "refresh-token-value"  # noqa: S105
    encrypted_token = "encrypted-refresh-token-value"  # noqa: S105

    def encrypt_api_key(value: str) -> str:
        assert value == token
        return encrypted_token

    def decrypt_api_key(value: str) -> str:
        assert value == encrypted_token
        return token

    monkeypatch.setattr(microsoft_token_crypto.auth_utils, "encrypt_api_key", encrypt_api_key)
    monkeypatch.setattr(microsoft_token_crypto.auth_utils, "decrypt_api_key", decrypt_api_key)

    microsoft_token_crypto.install_microsoft_refresh_token_crypto()

    encrypted = token_crypto.encrypt_refresh_token(token)
    assert encrypted == encrypted_token
    assert token_crypto.decrypt_refresh_token(encrypted) == token
