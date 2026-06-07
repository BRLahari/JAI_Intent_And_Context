"""Refresh-token encryption contract for the Microsoft connector service.

The Microsoft connector lives in ``lfx``, which must remain import-safe without
``langflow`` installed.  The concrete encryption implementation is therefore
injected by the backend layer, where ``langflow.services.auth.utils`` can be
imported without violating the package boundary.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

TokenCryptoCallable = Callable[[str], str]


@dataclass(frozen=True, slots=True)
class RefreshTokenCryptoProvider:
    """Callable pair used to encrypt and decrypt Microsoft refresh tokens."""

    encrypt: TokenCryptoCallable
    decrypt: TokenCryptoCallable


_crypto_provider: RefreshTokenCryptoProvider | None = None


def configure_refresh_token_crypto(*, encrypt: TokenCryptoCallable, decrypt: TokenCryptoCallable) -> None:
    """Configure refresh-token crypto callables for the current process.

    The backend integration should call this with wrappers around the existing
    Langflow auth encryption helpers.  ``lfx`` deliberately accepts callables
    instead of importing ``langflow.*`` directly.
    """
    if not callable(encrypt) or not callable(decrypt):
        msg = "Refresh-token crypto requires callable encrypt and decrypt functions."
        raise TypeError(msg)

    global _crypto_provider  # noqa: PLW0603
    _crypto_provider = RefreshTokenCryptoProvider(encrypt=encrypt, decrypt=decrypt)


def reset_refresh_token_crypto() -> None:
    """Clear the configured provider.

    This is primarily useful for tests and isolated runtimes that need to swap
    token crypto providers without leaking process-global state.
    """
    global _crypto_provider  # noqa: PLW0603
    _crypto_provider = None


def encrypt_refresh_token(token: str) -> str:
    """Encrypt a Microsoft OAuth refresh token for storage.

    Raises:
        TypeError: If ``token`` is not a string.
        ValueError: If ``token`` is an empty string.
        RuntimeError: If no backend crypto provider has been configured.
    """
    _validate_token_material(token, field_name="token")
    return _get_crypto_provider().encrypt(token)


def decrypt_refresh_token(encrypted: str) -> str:
    """Decrypt a stored Microsoft OAuth refresh token.

    Raises:
        TypeError: If ``encrypted`` is not a string.
        ValueError: If ``encrypted`` is an empty string.
        RuntimeError: If no backend crypto provider has been configured.
    """
    _validate_token_material(encrypted, field_name="encrypted")
    return _get_crypto_provider().decrypt(encrypted)


def _validate_token_material(value: str, *, field_name: str) -> None:
    if not isinstance(value, str):
        msg = f"Microsoft refresh-token {field_name} must be a string."
        raise TypeError(msg)
    if value == "":
        msg = f"Microsoft refresh-token {field_name} must not be empty."
        raise ValueError(msg)


def _get_crypto_provider() -> RefreshTokenCryptoProvider:
    if _crypto_provider is None:
        msg = "Microsoft refresh-token crypto provider is not configured."
        raise RuntimeError(msg)
    return _crypto_provider


__all__ = [
    "RefreshTokenCryptoProvider",
    "configure_refresh_token_crypto",
    "decrypt_refresh_token",
    "encrypt_refresh_token",
    "reset_refresh_token_crypto",
]
