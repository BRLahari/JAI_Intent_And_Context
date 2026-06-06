"""Microsoft connector operation registry exports."""

from lfx.components.microsoft.connector_service.registry.operation_spec import OperationSpec
from lfx.components.microsoft.connector_service.registry.operations import (
    OPERATION_SPECS,
    get_operation_spec,
    list_operation_specs,
    operation_requires_confirmation,
    resolve_operation_spec,
    validate_required_scopes,
)

__all__ = [
    "OPERATION_SPECS",
    "OperationSpec",
    "get_operation_spec",
    "list_operation_specs",
    "operation_requires_confirmation",
    "resolve_operation_spec",
    "validate_required_scopes",
]
