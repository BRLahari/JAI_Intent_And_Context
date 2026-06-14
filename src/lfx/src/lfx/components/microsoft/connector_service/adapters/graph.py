"""Backward-compatible exports for the Microsoft Graph adapter."""

from __future__ import annotations

from lfx.components.microsoft.connector_service.adapters.graph_operations import (
    GraphExecutionContext,
    GraphOperationHandler,
    GraphRequest,
    MicrosoftGraphAdapter,
    SimpleGraphOperation,
    get_graph_operation_handler,
    list_graph_live_operation_names,
    register_graph_operations,
)

__all__ = [
    "GraphExecutionContext",
    "GraphOperationHandler",
    "GraphRequest",
    "MicrosoftGraphAdapter",
    "SimpleGraphOperation",
    "get_graph_operation_handler",
    "list_graph_live_operation_names",
    "register_graph_operations",
]

# Compatibility attributes for tests/importers that patched internals on the old module.
from lfx.components.microsoft.connector_service.adapters.graph_operations import adapter as _adapter_module

httpx = _adapter_module.httpx
powerpoint_engine = _adapter_module.powerpoint_engine
