from __future__ import annotations

from typing import Any

import pytest
from lfx.components.microsoft._shared.errors import CONFIRMATION_REQUIRED, INVALID_INPUT
from lfx.components.microsoft.connector_client import (
    ConnectorConfirmationRequired,
    ConnectorOperationError,
    MockMicrosoftConnectorClient,
)
from lfx.components.microsoft.connector_service.registry import list_operation_specs

API_KEY = "mock-secret-key"
CONNECTION_ID = "conn-1"


def _payload_for(operation: str, fields: tuple[str, ...] | list[str]) -> dict[str, Any]:
    payload: dict[str, Any] = {field: f"{field}-1" for field in fields}
    payload.update(
        {
            "id": f"{operation}-stable-id",
            "message_id": "message-1",
            "draft_id": "draft-1",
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
    return MockMicrosoftConnectorClient("mock://connector", API_KEY, CONNECTION_ID, "user-1")


@pytest.mark.asyncio
async def test_mock_client_supports_every_registry_operation() -> None:
    client = _client()
    listed_operations = await client.list_operations()

    assert [operation.operation for operation in listed_operations] == [
        spec.operation for spec in list_operation_specs()
    ]

    for spec in list_operation_specs():
        response = await client.raw_invoke(
            operation=spec.operation,
            body=_payload_for(spec.operation, spec.request_fields),
        )

        assert response.operation == spec.operation, spec.operation
        assert response.metadata == {"mock": True}, spec.operation
        if spec.requires_confirmation:
            assert response.ok is False, spec.operation
            assert response.error is not None, spec.operation
            assert response.error.code == CONFIRMATION_REQUIRED, spec.operation
            assert response.confirmation is not None, spec.operation
            assert response.confirmation.status == "pending", spec.operation
            with pytest.raises(ConnectorConfirmationRequired):
                await client.invoke(operation=spec.operation, body=_payload_for(spec.operation, spec.request_fields))
        else:
            assert response.ok is True, spec.operation
            assert response.audit_id is not None, spec.operation
            assert set(response.data) == set(spec.response_fields), spec.operation
            invoke_response = await client.invoke(
                operation=spec.operation,
                body=_payload_for(spec.operation, spec.request_fields),
            )
            assert invoke_response.ok is True, spec.operation


@pytest.mark.asyncio
async def test_mock_client_raw_invoke_and_invoke_success_for_read_operation() -> None:
    raw_response = await _client().raw_invoke(operation="outlook.search_emails", body={"query": "from:person"})
    invoke_response = await _client().invoke(operation="outlook.search_emails", body={"query": "from:person"})

    assert raw_response.ok is True
    assert raw_response.operation == "outlook.search_emails"
    assert raw_response.data.keys() == {"messages", "next_link"}
    assert invoke_response.ok is True
    assert invoke_response.operation == raw_response.operation
    assert invoke_response.data == raw_response.data


@pytest.mark.asyncio
async def test_mock_client_raw_invoke_confirmation_required_and_invoke_raises() -> None:
    raw_response = await _client().raw_invoke(operation="outlook.send_draft", body={"draft_id": "draft-1"})

    assert raw_response.ok is False
    assert raw_response.requires_confirmation is True
    assert raw_response.error is not None
    assert raw_response.error.code == CONFIRMATION_REQUIRED

    with pytest.raises(ConnectorConfirmationRequired) as exc_info:
        await _client().invoke(operation="outlook.send_draft", body={"draft_id": "draft-1"})

    assert exc_info.value.error_code == CONFIRMATION_REQUIRED
    assert exc_info.value.confirmation is not None
    assert API_KEY not in str(exc_info.value)
    assert API_KEY not in repr(exc_info.value)


@pytest.mark.asyncio
async def test_mock_client_raw_invoke_scope_mismatch_and_invoke_raises_operation_error() -> None:
    raw_response = await _client().raw_invoke(operation="outlook.search_emails", required_scopes=["User.Read"])

    assert raw_response.ok is False
    assert raw_response.error is not None
    assert raw_response.error.code == INVALID_INPUT
    assert raw_response.error.details["mismatches"]["required_scopes"] == {
        "provided": ["User.Read"],
        "expected": ["Mail.Read"],
    }

    with pytest.raises(ConnectorOperationError) as exc_info:
        await _client().invoke(operation="outlook.search_emails", required_scopes=["User.Read"])

    assert exc_info.value.error_code == INVALID_INPUT
    assert exc_info.value.details["mismatches"]["required_scopes"] == {
        "provided": ["User.Read"],
        "expected": ["Mail.Read"],
    }
    assert API_KEY not in str(exc_info.value)
    assert API_KEY not in repr(exc_info.value)


@pytest.mark.asyncio
async def test_confirmation_operations_support_create_approve_and_reinvoke_flow() -> None:
    for spec in list_operation_specs():
        if not spec.requires_confirmation:
            continue

        client = _client()
        payload = _payload_for(spec.operation, spec.request_fields)
        first_response = await client.raw_invoke(operation=spec.operation, body=payload)

        assert first_response.ok is False, spec.operation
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
        assert reinvoked.ok is True, spec.operation
        assert reinvoked.audit_id is not None, spec.operation
        assert set(reinvoked.data) == set(spec.response_fields), spec.operation
        assert [event.audit_id for event in audit] == [reinvoked.audit_id], spec.operation
        assert audit[0].status == "success", spec.operation


@pytest.mark.asyncio
async def test_same_input_returns_deterministic_result_and_audit_id_from_same_initial_state() -> None:
    comparable_spec = next(spec for spec in list_operation_specs() if not spec.requires_confirmation)
    payload = _payload_for(comparable_spec.operation, comparable_spec.request_fields)

    first = await _client().invoke(operation=comparable_spec.operation, body=payload)
    second = await _client().invoke(operation=comparable_spec.operation, body=payload)

    assert first.ok is True
    assert second.ok is True
    assert first.data == second.data
    assert first.audit_id == second.audit_id == "mock-audit-000001"
