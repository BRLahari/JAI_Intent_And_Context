"""Base contracts for Microsoft connector operation adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any

from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode

if TYPE_CHECKING:
    from collections.abc import Mapping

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


def require_field(payload: Mapping[str, Any], field: str, operation: str, *, hint: str = "") -> Any:
    """Return ``field`` from ``payload``, refusing the call when it is absent.

    Every adapter builds paths by interpolating caller-supplied ids, and Python renders a
    missing one as the literal string "None": ``/workspaces/None/items``,
    ``/reports/None``, ``/accounts(None)``. Microsoft answers those with a bare 400 or 404
    that names nothing, so a model that simply forgot an argument gets an error it cannot
    act on -- and neither can the person reading the transcript.

    The ``hint`` is the operation that produces the missing identifier, because "call
    fabric.list_workspaces first" is the actual remedy and the model has no other way to
    know which call yields it.
    """
    value = payload.get(field)
    if value in (None, ""):
        message = f"{field} is required for {operation}."
        if hint:
            message = f"{message} {hint}"
        raise MicrosoftAdapterError(
            message,
            code=MicrosoftErrorCode.INVALID_INPUT,
            details={"operation": operation, "missing_field": field},
        )
    return value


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
