"""Adapter factory for Microsoft connector operation execution modes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft.connector_service.adapters.dataverse import DataverseAdapter
from lfx.components.microsoft.connector_service.adapters.fabric import FabricAdapter
from lfx.components.microsoft.connector_service.adapters.graph import MicrosoftGraphAdapter
from lfx.components.microsoft.connector_service.adapters.mock import MockMicrosoftAdapter
from lfx.components.microsoft.connector_service.adapters.powerbi import PowerBIAdapter

if TYPE_CHECKING:
    from collections.abc import Mapping

    from lfx.components.microsoft.connector_service.adapters.base import BaseMicrosoftAdapter

_LIVE_ADAPTERS: dict[str, type[BaseMicrosoftAdapter]] = {
    "graph": MicrosoftGraphAdapter,
    "powerbi": PowerBIAdapter,
    "fabric": FabricAdapter,
    "dataverse": DataverseAdapter,
}


def get_adapter(
    service: str,
    mode: str,
    *,
    connection_metadata: Mapping[str, Any] | None = None,
) -> BaseMicrosoftAdapter:
    """Return the adapter for ``service`` and ``mode`` using stable connector errors."""
    normalized_mode = _normalize(mode)
    if normalized_mode == "mock":
        return MockMicrosoftAdapter()
    if normalized_mode != "live":
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.INVALID_INPUT,
            message="Microsoft connector mode is invalid.",
            details={"mode": normalized_mode},
        )

    normalized_service = _normalize(service)
    adapter_type = _LIVE_ADAPTERS.get(normalized_service)
    if adapter_type is None:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED,
            message=f"Microsoft service adapter is not implemented: {normalized_service}",
            details={"service": normalized_service},
        )
    return _build_live_adapter(adapter_type, connection_metadata=connection_metadata)


def _build_live_adapter(
    adapter_type: type[BaseMicrosoftAdapter],
    *,
    connection_metadata: Mapping[str, Any] | None,
) -> BaseMicrosoftAdapter:
    """Instantiate live adapters without letting connection metadata choose request paths."""
    if adapter_type is DataverseAdapter:
        return DataverseAdapter(connection_metadata=connection_metadata)
    return adapter_type()


def _normalize(value: Any) -> str:
    return str(getattr(value, "value", value)).strip().casefold()


__all__ = ["get_adapter"]
