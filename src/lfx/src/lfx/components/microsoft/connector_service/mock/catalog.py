"""Catalog validation helpers for Microsoft connector mock responses."""

from __future__ import annotations

from lfx.components.microsoft.connector_service.registry.operations import OPERATION_SPECS

MOCKABLE_OPERATIONS = frozenset(spec.operation for spec in OPERATION_SPECS if spec.supports_mock)


def supports_mock_operation(operation: str) -> bool:
    """Return whether an operation is registered for mock execution."""
    return operation in MOCKABLE_OPERATIONS
