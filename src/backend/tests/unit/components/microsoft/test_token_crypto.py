"""Tests for Microsoft connector refresh-token crypto contracts."""

from __future__ import annotations

import pytest
from lfx.components.microsoft.connector_service.token_crypto import (
    configure_refresh_token_crypto,
    decrypt_refresh_token,
    encrypt_refresh_token,
    reset_refresh_token_crypto,
)


@pytest.fixture(autouse=True)
def reset_token_crypto_provider():
    reset_refresh_token_crypto()
    yield
    reset_refresh_token_crypto()


def test_refresh_token_encrypt_decrypt_round_trip() -> None:
    token = "refresh-token-value"  # noqa: S105

    configure_refresh_token_crypto(
        encrypt=lambda value: f"encrypted::{value[::-1]}",
        decrypt=lambda value: value.removeprefix("encrypted::")[::-1],
    )

    encrypted = encrypt_refresh_token(token)

    assert encrypted != token
    assert decrypt_refresh_token(encrypted) == token


def test_refresh_token_crypto_errors_do_not_echo_token_values() -> None:
    token = "refresh-token-that-must-not-leak"  # noqa: S105

    def failing_encrypt(_value: str) -> str:
        msg = "encryption backend unavailable"
        raise RuntimeError(msg)

    configure_refresh_token_crypto(encrypt=failing_encrypt, decrypt=lambda value: value)

    with pytest.raises(RuntimeError) as exc_info:
        encrypt_refresh_token(token)

    assert token not in str(exc_info.value)
