"""Read-only implementation status helpers for Microsoft connector operations."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

    from lfx.components.microsoft._shared.schemas import MicrosoftOperationMetadata
from lfx.components.microsoft.connector_service.adapters.dataverse import _DATAVERSE_OPERATIONS
from lfx.components.microsoft.connector_service.adapters.fabric import _FABRIC_OPERATIONS
from lfx.components.microsoft.connector_service.adapters.graph_operations.registry import (
    list_graph_live_operation_names,
)
from lfx.components.microsoft.connector_service.adapters.powerbi import _POWERBI_OPERATIONS
from lfx.components.microsoft.connector_service.mock.catalog import supports_mock_operation
from lfx.components.microsoft.connector_service.registry.operations import get_operation_spec, list_operation_specs


def list_registered_operation_names(application: str | None = None) -> list[str]:
    """Return registered operation names, optionally filtered by application."""
    return [spec.operation for spec in list_operation_specs() if application is None or spec.application == application]


def list_operation_names_by_application() -> dict[str, list[str]]:
    """Return registered operation names grouped by application in registry order."""
    operation_names_by_application: dict[str, list[str]] = defaultdict(list)
    for spec in list_operation_specs():
        operation_names_by_application[spec.application].append(spec.operation)
    return dict(operation_names_by_application)


def get_registered_operation_metadata(operation: str) -> MicrosoftOperationMetadata:
    """Return public registry metadata for one registered operation."""
    return get_operation_spec(operation).to_metadata()


def list_mock_supported_operation_names(application: str | None = None) -> list[str]:
    """Return registered operations that currently have deterministic mock support."""
    return [
        operation for operation in list_registered_operation_names(application) if supports_mock_operation(operation)
    ]


def list_live_adapter_supported_operation_names(application: str | None = None) -> list[str]:
    """Return registered operations currently mapped by a live adapter implementation."""
    live_supported_operations = _live_adapter_operation_names()
    return [
        operation
        for operation in list_registered_operation_names(application)
        if operation in live_supported_operations
    ]


def _live_adapter_operation_names() -> frozenset[str]:
    return frozenset(
        set(list_graph_live_operation_names())
        | _operation_names_from_mapping(_POWERBI_OPERATIONS)
        | _operation_names_from_mapping(_FABRIC_OPERATIONS)
        | _operation_names_from_mapping(_DATAVERSE_OPERATIONS)
        | {"onedrive.download_file", "onedrive.read_file"}
    )


def _operation_names_from_mapping(mapping: Iterable[str]) -> set[str]:
    return {str(operation) for operation in mapping}


__all__ = [
    "get_registered_operation_metadata",
    "list_live_adapter_supported_operation_names",
    "list_mock_supported_operation_names",
    "list_operation_names_by_application",
    "list_registered_operation_names",
]
