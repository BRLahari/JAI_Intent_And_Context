from __future__ import annotations

from typing import Any

import pytest
from lfx.components.microsoft._shared.risk import RiskLevel
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
from lfx.components.microsoft.connector_service.adapters.mock import MockMicrosoftAdapter
from lfx.components.microsoft.connector_service.registry.operations import OPERATION_SPECS

_ACCESS_TOKEN = "must-not-affect-mock-results"  # noqa: S105
_STABLE_PAYLOAD: dict[str, Any] = {
    "id": "stable-id",
    "message_id": "message-1",
    "event_id": "event-1",
    "file_id": "file-1",
    "workspace_id": "workspace-1",
    "item_id": "item-1",
    "row_id": "row-1",
    "table": "accounts",
}


@pytest.mark.asyncio
async def test_mock_adapter_returns_registered_response_fields_for_every_operation() -> None:
    adapter = MockMicrosoftAdapter()

    for operation_spec in OPERATION_SPECS:
        result = await adapter.execute(
            operation_spec,
            MicrosoftInvokeRequest(
                operation=operation_spec.operation,
                connection_id="conn-1",
                payload=_STABLE_PAYLOAD,
            ),
            _ACCESS_TOKEN,
        )

        assert set(operation_spec.response_fields).issubset(result), operation_spec.operation
        assert _ACCESS_TOKEN not in repr(result), operation_spec.operation


@pytest.mark.asyncio
async def test_mock_adapter_directly_returns_success_for_high_risk_operations() -> None:
    adapter = MockMicrosoftAdapter()
    confirmed_risks = {RiskLevel.WRITE_HIGH.value, RiskLevel.DESTRUCTIVE.value}

    for operation_spec in OPERATION_SPECS:
        if operation_spec.risk_level not in confirmed_risks:
            continue

        result = await adapter.execute(
            operation_spec,
            MicrosoftInvokeRequest(
                operation=operation_spec.operation,
                connection_id="conn-1",
                payload=_STABLE_PAYLOAD,
            ),
            _ACCESS_TOKEN,
        )

        assert set(operation_spec.response_fields).issubset(result), operation_spec.operation
        assert result, operation_spec.operation
