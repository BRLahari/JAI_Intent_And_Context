"""Injectable adapter execution registry for Microsoft connector operations."""

from __future__ import annotations

from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft.connector_service.adapters.base import (
    BaseMicrosoftAdapter,
    MicrosoftAdapterError,
    PermissionAdapterError,
    RateLimitError,
)
from lfx.components.microsoft.connector_service.adapters.dataverse import DataverseAdapter
from lfx.components.microsoft.connector_service.adapters.fabric import FabricAdapter
from lfx.components.microsoft.connector_service.adapters.factory import get_adapter
from lfx.components.microsoft.connector_service.adapters.graph import MicrosoftGraphAdapter
from lfx.components.microsoft.connector_service.adapters.mock import MockMicrosoftAdapter
from lfx.components.microsoft.connector_service.adapters.powerbi import PowerBIAdapter

if TYPE_CHECKING:
    from collections.abc import Mapping

    from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
    from lfx.components.microsoft.connector_service.registry.operation_spec import OperationSpec


@runtime_checkable
class MicrosoftAdapterExecutor(Protocol):
    """Protocol implemented by adapters that execute registered operations."""

    async def execute(
        self,
        *,
        operation: OperationSpec,
        request: MicrosoftInvokeRequest,
        connection: Any,
    ) -> Mapping[str, Any]:
        """Execute an operation and return its normalized result mapping."""
        ...


class MicrosoftRateLimitError(RateLimitError):
    """Backward-compatible alias for Microsoft adapter rate-limit errors."""


class MicrosoftAdapterRegistry:
    """Map operation names to injected async adapter executors."""

    def __init__(self) -> None:
        self._executors: dict[str, MicrosoftAdapterExecutor] = {}

    def register(self, operation: str, executor: MicrosoftAdapterExecutor) -> None:
        """Register or replace the executor for an operation."""
        self._executors[operation] = executor

    def is_registered(self, operation: str) -> bool:
        """Return whether an injected executor exists for an operation."""
        return operation in self._executors

    def unregister(self, operation: str) -> None:
        """Remove an operation executor if it is registered."""
        self._executors.pop(operation, None)

    def get(self, operation: str) -> MicrosoftAdapterExecutor:
        """Return an operation executor or raise a controlled error."""
        executor = self._executors.get(operation)
        if executor is None:
            raise MicrosoftConnectorError(
                code=MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED,
                message=f"Microsoft adapter operation is not implemented: {operation}",
                details={"operation": operation},
            )
        return executor

    async def execute(
        self,
        *,
        operation: OperationSpec,
        request: MicrosoftInvokeRequest,
        connection: Any,
    ) -> Mapping[str, Any]:
        """Execute an operation through its registered adapter."""
        return await self.get(operation.operation).execute(operation=operation, request=request, connection=connection)


_default_adapter_registry = MicrosoftAdapterRegistry()
_adapter_registry: ContextVar[MicrosoftAdapterRegistry] = ContextVar(
    "microsoft_connector_adapter_registry", default=_default_adapter_registry
)


def configure_adapter_registry(registry: MicrosoftAdapterRegistry | None) -> None:
    """Configure the context-local adapter registry used by invoke workflows."""
    _adapter_registry.set(registry or _default_adapter_registry)


def get_configured_adapter_registry() -> MicrosoftAdapterRegistry:
    """Return the context-local adapter registry."""
    return _adapter_registry.get()


def reset_adapter_registry() -> None:
    """Reset the adapter registry, primarily for tests and request teardown."""
    configure_adapter_registry(None)


__all__ = [
    "BaseMicrosoftAdapter",
    "DataverseAdapter",
    "FabricAdapter",
    "MicrosoftAdapterError",
    "MicrosoftAdapterExecutor",
    "MicrosoftAdapterRegistry",
    "MicrosoftGraphAdapter",
    "MicrosoftRateLimitError",
    "MockMicrosoftAdapter",
    "PermissionAdapterError",
    "PowerBIAdapter",
    "RateLimitError",
    "configure_adapter_registry",
    "get_adapter",
    "get_configured_adapter_registry",
    "reset_adapter_registry",
]
