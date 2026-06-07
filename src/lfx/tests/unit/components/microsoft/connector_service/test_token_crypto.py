from __future__ import annotations

import pytest
from lfx.components.microsoft.connector_service import token_crypto


@pytest.fixture(autouse=True)
def reset_token_crypto_provider():
    token_crypto.reset_refresh_token_crypto()
    yield
    token_crypto.reset_refresh_token_crypto()


def test_encrypt_and_decrypt_refresh_token_round_trip_with_injected_provider() -> None:
    token_crypto.configure_refresh_token_crypto(
        encrypt=lambda token: f"encrypted::{token}",
        decrypt=lambda encrypted: encrypted.removeprefix("encrypted::"),
    )
    token = "refresh-token-value"  # noqa: S105

    encrypted = token_crypto.encrypt_refresh_token(token)

    assert encrypted != token
    assert token_crypto.decrypt_refresh_token(encrypted) == token


@pytest.mark.parametrize("invalid_token", ["", None, 123, object()])
def test_encrypt_refresh_token_rejects_empty_or_non_string_input(invalid_token: object) -> None:
    token_crypto.configure_refresh_token_crypto(encrypt=lambda token: token, decrypt=lambda encrypted: encrypted)

    expected_error = ValueError if invalid_token == "" else TypeError
    with pytest.raises(expected_error):
        token_crypto.encrypt_refresh_token(invalid_token)  # type: ignore[arg-type]


@pytest.mark.parametrize("invalid_encrypted", ["", None, 123, object()])
def test_decrypt_refresh_token_rejects_empty_or_non_string_input(invalid_encrypted: object) -> None:
    token_crypto.configure_refresh_token_crypto(encrypt=lambda token: token, decrypt=lambda encrypted: encrypted)

    expected_error = ValueError if invalid_encrypted == "" else TypeError
    with pytest.raises(expected_error):
        token_crypto.decrypt_refresh_token(invalid_encrypted)  # type: ignore[arg-type]


def test_refresh_token_crypto_requires_configured_provider() -> None:
    with pytest.raises(RuntimeError, match="not configured"):
        token_crypto.encrypt_refresh_token("refresh-token-value")
