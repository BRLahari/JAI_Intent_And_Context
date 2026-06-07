"""Stable error contracts for Microsoft connector operations."""

from enum import Enum
from typing import Any


class MicrosoftErrorCode(str, Enum):
    """Stable Microsoft connector error codes."""

    CONNECTION_NOT_FOUND = "CONNECTION_NOT_FOUND"
    CONNECTION_INACTIVE = "CONNECTION_INACTIVE"
    TOKEN_REFRESH_FAILED = "TOKEN_REFRESH_FAILED"  # noqa: S105
    INVALID_OAUTH_STATE = "INVALID_OAUTH_STATE"
    EXPIRED_OAUTH_STATE = "EXPIRED_OAUTH_STATE"
    MISSING_PERMISSION = "MISSING_PERMISSION"
    TENANT_NOT_ALLOWED = "TENANT_NOT_ALLOWED"
    OPERATION_NOT_ALLOWED = "OPERATION_NOT_ALLOWED"
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    CONFIRMATION_EXPIRED = "CONFIRMATION_EXPIRED"
    PAYLOAD_HASH_MISMATCH = "PAYLOAD_HASH_MISMATCH"
    MICROSOFT_API_ERROR = "MICROSOFT_API_ERROR"
    RATE_LIMITED = "RATE_LIMITED"
    INVALID_INPUT = "INVALID_INPUT"
    OPERATION_NOT_IMPLEMENTED = "OPERATION_NOT_IMPLEMENTED"


CONNECTION_NOT_FOUND = MicrosoftErrorCode.CONNECTION_NOT_FOUND.value
CONNECTION_INACTIVE = MicrosoftErrorCode.CONNECTION_INACTIVE.value
TOKEN_REFRESH_FAILED = MicrosoftErrorCode.TOKEN_REFRESH_FAILED.value
INVALID_OAUTH_STATE = MicrosoftErrorCode.INVALID_OAUTH_STATE.value
EXPIRED_OAUTH_STATE = MicrosoftErrorCode.EXPIRED_OAUTH_STATE.value
MISSING_PERMISSION = MicrosoftErrorCode.MISSING_PERMISSION.value
TENANT_NOT_ALLOWED = MicrosoftErrorCode.TENANT_NOT_ALLOWED.value
OPERATION_NOT_ALLOWED = MicrosoftErrorCode.OPERATION_NOT_ALLOWED.value
CONFIRMATION_REQUIRED = MicrosoftErrorCode.CONFIRMATION_REQUIRED.value
CONFIRMATION_EXPIRED = MicrosoftErrorCode.CONFIRMATION_EXPIRED.value
PAYLOAD_HASH_MISMATCH = MicrosoftErrorCode.PAYLOAD_HASH_MISMATCH.value
MICROSOFT_API_ERROR = MicrosoftErrorCode.MICROSOFT_API_ERROR.value
RATE_LIMITED = MicrosoftErrorCode.RATE_LIMITED.value
INVALID_INPUT = MicrosoftErrorCode.INVALID_INPUT.value
OPERATION_NOT_IMPLEMENTED = MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED.value


class MicrosoftConnectorError(ValueError):
    """Controlled exception for Microsoft connector contract failures."""

    def __init__(self, *, code: MicrosoftErrorCode | str, message: str, details: dict[str, Any] | None = None) -> None:
        self.code = code.value if isinstance(code, MicrosoftErrorCode) else str(code)
        self.message = message
        self.details = details or {}
        super().__init__(f"{self.code}: {self.message}")

    def to_dict(self) -> dict[str, Any]:
        """Return a serializable error payload."""
        return {"code": self.code, "message": self.message, "details": self.details}
