"""Base contracts for Microsoft connector operation adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any

from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode

if TYPE_CHECKING:
    from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
    from lfx.components.microsoft.connector_service.registry.operation_spec import OperationSpec


class MicrosoftAdapterError(MicrosoftConnectorError):
    """Controlled exception raised by Microsoft connector adapters.

    Adapter implementations should raise this exception, or one of its
    subclasses, when a Microsoft API call fails in a way that should be returned
    through the stable Microsoft connector error contract.
    """

    default_code = MicrosoftErrorCode.MICROSOFT_API_ERROR
    default_message = "Microsoft API operation failed."

    def __init__(
        self,
        message: str | None = None,
        *,
        code: MicrosoftErrorCode | str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            code=code or self.default_code,
            message=message or self.default_message,
            details=details,
        )

    @classmethod
    def operation_not_implemented(
        cls,
        operation: str,
        *,
        message: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> MicrosoftAdapterError:
        """Build an adapter error for an unsupported registered operation."""
        error_details = {"operation": operation}
        if details:
            error_details.update(details)
        return cls(
            message or f"Microsoft adapter operation is not implemented: {operation}",
            code=MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED,
            details=error_details,
        )


class RateLimitError(MicrosoftAdapterError):
    """Adapter exception indicating that Microsoft throttled the request."""

    default_code = MicrosoftErrorCode.RATE_LIMITED
    default_message = "Microsoft API rate limit was exceeded."


class PermissionAdapterError(MicrosoftAdapterError):
    """Adapter exception indicating that Microsoft denied a required permission."""

    default_code = MicrosoftErrorCode.MISSING_PERMISSION
    default_message = "Microsoft API permission is missing or insufficient."


class BaseMicrosoftAdapter(ABC):
    """Abstract base class for Microsoft connector operation adapters."""

    @abstractmethod
    async def execute(
        self,
        operation_spec: OperationSpec,
        invoke_request: MicrosoftInvokeRequest,
        access_token: str,
    ) -> dict[str, Any]:
        """Execute a Microsoft operation and return its normalized result mapping."""
        raise MicrosoftAdapterError.operation_not_implemented(operation_spec.operation)


__all__ = [
    "BaseMicrosoftAdapter",
    "MicrosoftAdapterError",
    "PermissionAdapterError",
    "RateLimitError",
]
