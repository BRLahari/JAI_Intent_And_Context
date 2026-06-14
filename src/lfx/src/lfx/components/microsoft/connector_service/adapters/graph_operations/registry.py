"""Registry helpers for live Microsoft Graph adapter operations."""

from __future__ import annotations

from collections.abc import Mapping

from lfx.components.microsoft.connector_service.adapters.graph_operations.base import GraphOperationHandler

_GRAPH_OPERATION_HANDLERS: dict[str, GraphOperationHandler] = {}


def register_graph_operations(operations: Mapping[str, GraphOperationHandler]) -> None:
    """Register live Graph handlers, rejecting duplicate operation names."""
    duplicates = set(operations).intersection(_GRAPH_OPERATION_HANDLERS)
    if duplicates:
        duplicate_list = ", ".join(sorted(duplicates))
        msg = f"Duplicate Microsoft Graph operation handler registration: {duplicate_list}"
        raise ValueError(msg)
    _GRAPH_OPERATION_HANDLERS.update(operations)


def get_graph_operation_handler(operation_name: str) -> GraphOperationHandler | None:
    """Return a registered Graph operation handler by public operation name."""
    return _GRAPH_OPERATION_HANDLERS.get(operation_name)


def list_graph_live_operation_names() -> frozenset[str]:
    """Return operation names implemented by the live Microsoft Graph adapter."""
    return frozenset(_GRAPH_OPERATION_HANDLERS)


__all__ = ["get_graph_operation_handler", "list_graph_live_operation_names", "register_graph_operations"]
