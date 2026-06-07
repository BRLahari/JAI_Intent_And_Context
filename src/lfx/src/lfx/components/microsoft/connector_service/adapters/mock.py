"""Deterministic mock adapter for registered Microsoft connector operations."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from lfx.components.microsoft.connector_service.adapters.base import BaseMicrosoftAdapter
from lfx.components.microsoft.connector_service.mock.catalog import supports_mock_operation
from lfx.components.microsoft.connector_service.mock.responses import build_mock_response
from lfx.components.microsoft.connector_service.registry.operations import OPERATION_SPECS, get_operation_spec

if TYPE_CHECKING:
    from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
    from lfx.components.microsoft.connector_service.registry.operation_spec import OperationSpec


def get_mock_operation_spec(operation: str) -> OperationSpec:
    """Resolve a mockable operation from the authoritative registry."""
    spec = get_operation_spec(operation)
    if not spec.supports_mock or not supports_mock_operation(operation):
        msg = f"Microsoft operation does not support mock execution: {operation}"
        raise ValueError(msg)
    return spec


class MockMicrosoftAdapter(BaseMicrosoftAdapter):
    """Generate deterministic semantic mock results for registered Microsoft operations.

    Top-level response keys are intentionally limited to ``operation_spec.response_fields`` so mock
    responses cannot introduce result fields outside the Phase 1/2/3 response contract. Nested values
    use application-level schema names such as ``message_id``, ``event_id``, ``task_id``, and
    ``record_id`` rather than raw Microsoft API field names.
    """

    async def execute(
        self,
        operation_spec: OperationSpec,
        invoke_request: MicrosoftInvokeRequest,
        access_token: str,
    ) -> dict[str, Any]:
        """Return a deterministic mock response for ``operation_spec`` and ignore ``access_token``."""
        del access_token
        if not operation_spec.supports_mock:
            msg = f"Microsoft operation does not support mock execution: {operation_spec.operation}"
            raise ValueError(msg)
        return build_mock_response(operation_spec, invoke_request)


def build_mock_adapter_registry() -> dict[str, MockMicrosoftAdapter]:
    """Return one mock adapter instance per registered mockable operation name."""
    return {
        operation_spec.operation: MockMicrosoftAdapter()
        for operation_spec in OPERATION_SPECS
        if operation_spec.supports_mock
    }
