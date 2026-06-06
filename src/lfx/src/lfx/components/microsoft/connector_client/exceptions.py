"""Safe exceptions raised by the Microsoft connector HTTP client."""

from __future__ import annotations

from typing import Any

from lfx.components.microsoft._shared.schemas import MicrosoftConfirmationInfo

_SENSITIVE_KEYS = {
    "access_token",
    "api_key",
    "authorization",
    "connector_api_key",
    "encrypted_refresh_token",
    "refresh_token",
    "token",
}


def _safe_value(value: Any, secret_values: tuple[str, ...] = ()) -> Any:
    if isinstance(value, dict):
        return {
            key: _safe_value(item, secret_values) for key, item in value.items() if key.lower() not in _SENSITIVE_KEYS
        }
    if isinstance(value, list):
        return [_safe_value(item, secret_values) for item in value]
    if isinstance(value, str):
        sanitized = value
        for secret in secret_values:
            if secret:
                sanitized = sanitized.replace(secret, "[REDACTED]")
        return sanitized
    return value


class ConnectorClientError(RuntimeError):
    """Base class for sanitized connector client failures."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: str | None = None,
        details: dict[str, Any] | None = None,
        confirmation: MicrosoftConfirmationInfo | dict[str, Any] | None = None,
        audit_id: str | None = None,
        secret_values: tuple[str, ...] = (),
    ) -> None:
        self.message = _safe_value(str(message), secret_values)
        self.status_code = status_code
        self.error_code = _safe_value(str(error_code), secret_values) if error_code is not None else None
        self.details = _safe_value(details or {}, secret_values)
        self.confirmation = self._confirmation_value(confirmation, secret_values)
        self.audit_id = _safe_value(audit_id, secret_values)
        super().__init__(self.message)

    def to_dict(self) -> dict[str, Any]:
        """Return a serializable, secret-free representation of the failure."""
        return {
            "status_code": self.status_code,
            "error_code": self.error_code,
            "message": self.message,
            "details": self.details,
            "confirmation": (
                self.confirmation.model_dump(mode="json")
                if isinstance(self.confirmation, MicrosoftConfirmationInfo)
                else self.confirmation
            ),
            "audit_id": self.audit_id,
        }

    @staticmethod
    def _confirmation_value(
        confirmation: MicrosoftConfirmationInfo | dict[str, Any] | None, secret_values: tuple[str, ...]
    ) -> MicrosoftConfirmationInfo | dict[str, Any] | None:
        if confirmation is None:
            return None
        safe_confirmation = _safe_value(
            confirmation.model_dump(mode="json")
            if isinstance(confirmation, MicrosoftConfirmationInfo)
            else confirmation,
            secret_values,
        )
        try:
            return MicrosoftConfirmationInfo.model_validate(safe_confirmation)
        except ValueError:
            return safe_confirmation


class ConnectorAuthError(ConnectorClientError):
    """Connector authentication or authorization failed."""


class ConnectorOperationError(ConnectorClientError):
    """A connector operation failed at HTTP or envelope level."""


class ConnectorConfirmationRequired(ConnectorOperationError):  # noqa: N818
    """A connector operation requires explicit user confirmation."""


__all__ = [
    "ConnectorAuthError",
    "ConnectorClientError",
    "ConnectorConfirmationRequired",
    "ConnectorOperationError",
]
