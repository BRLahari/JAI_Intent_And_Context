from __future__ import annotations

from typing import Any

import pytest
from lfx.components.microsoft._shared.errors import CONFIRMATION_REQUIRED
from lfx.components.microsoft.connector_client import MockMicrosoftConnectorClient
from lfx.components.microsoft.connector_service.registry import list_operation_specs

API_KEY = "mock-secret-key"
CONNECTION_ID = "conn-1"


def _payload_for(operation: str, fields: tuple[str, ...] | list[str]) -> dict[str, Any]:
    payload: dict[str, Any] = {field: f"{field}-1" for field in fields}
    payload.update(
        {
            "id": f"{operation}-stable-id",
            "message_id": "message-1",
            "event_id": "event-1",
            "file_id": "file-1",
            "drive_id": "drive-1",
            "workspace_id": "workspace-1",
            "dataset_id": "dataset-1",
            "report_id": "report-1",
            "item_id": "item-1",
            "row_id": "row-1",
            "team_id": "team-1",
            "channel_id": "channel-1",
            "table": "accounts",
        }
    )
    return payload


def _client() -> MockMicrosoftConnectorClient:
    return MockMicrosoftConnectorClient("mock://connector", API_KEY, CONNECTION_ID, user_id="user-1")


@pytest.mark.asyncio
async def test_mock_client_supports_every_registry_operation() -> None:
    client = _client()
    listed_operations = await client.list_operations()

    assert [operation.operation for operation in listed_operations] == [
        spec.operation for spec in list_operation_specs()
    ]

    for spec in list_operation_specs():
        response = await client.invoke(operation=spec.operation, body=_payload_for(spec.operation, spec.request_fields))

        assert response.operation == spec.operation, spec.operation
        assert response.metadata == {"mock": True}, spec.operation
        if spec.requires_confirmation:
            assert response.success is False, spec.operation
            assert response.error is not None, spec.operation
            assert response.error.code == CONFIRMATION_REQUIRED, spec.operation
            assert response.confirmation is not None, spec.operation
            assert response.confirmation.status == "pending", spec.operation
        else:
            assert response.success is True, spec.operation
            assert response.audit_id is not None, spec.operation
            assert set(response.result) == set(spec.response_fields), spec.operation


@pytest.mark.asyncio
async def test_mock_client_validates_required_scope_guardrail() -> None:
    response = await _client().invoke(operation="graph.me.get", required_scopes=["Mail.Read"])

    assert response.success is False
    assert response.error is not None
    assert response.error.code == "INVALID_INPUT"
    assert response.error.details["mismatches"]["required_scopes"] == {
        "provided": ["Mail.Read"],
        "expected": ["User.Read"],
    }


@pytest.mark.asyncio
async def test_confirmation_operations_support_create_approve_and_reinvoke_flow() -> None:
    for spec in list_operation_specs():
        if not spec.requires_confirmation:
            continue

        client = _client()
        payload = _payload_for(spec.operation, spec.request_fields)
        first_response = await client.invoke(operation=spec.operation, body=payload)

        assert first_response.success is False, spec.operation
        assert first_response.confirmation is not None, spec.operation
        confirmation = await client.create_confirmation(
            spec.operation,
            spec.risk_level,
            first_response.confirmation.payload_hash,
            preview=payload,
        )
        approved = await client.approve_confirmation(confirmation.confirmation_id)
        reinvoked = await client.invoke(
            operation=spec.operation,
            body=payload,
            confirmation_id=approved.confirmation_id,
            payload_hash=approved.payload_hash,
        )
        audit = await client.list_audit(operation=spec.operation)

        assert approved.status == "approved", spec.operation
        assert reinvoked.success is True, spec.operation
        assert reinvoked.audit_id is not None, spec.operation
        assert set(reinvoked.result) == set(spec.response_fields), spec.operation
        assert [event.audit_id for event in audit] == [reinvoked.audit_id], spec.operation
        assert audit[0].status == "success", spec.operation


@pytest.mark.asyncio
async def test_same_input_returns_deterministic_result_and_audit_id_from_same_initial_state() -> None:
    comparable_spec = next(spec for spec in list_operation_specs() if not spec.requires_confirmation)
    payload = _payload_for(comparable_spec.operation, comparable_spec.request_fields)

    first = await _client().invoke(operation=comparable_spec.operation, body=payload)
    second = await _client().invoke(operation=comparable_spec.operation, body=payload)

    assert first.success is True
    assert second.success is True
    assert first.result == second.result
    assert first.audit_id == second.audit_id == "mock-audit-000001"
