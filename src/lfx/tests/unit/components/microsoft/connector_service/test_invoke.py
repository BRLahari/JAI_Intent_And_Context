from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from lfx.components.microsoft._shared.confirmation import ConfirmationStatus
from lfx.components.microsoft._shared.errors import MicrosoftErrorCode
from lfx.components.microsoft._shared.schemas import ConnectionStatus, MicrosoftInvokeRequest
from lfx.components.microsoft.connector_service.adapters import (
    MicrosoftAdapterRegistry,
    MicrosoftRateLimitError,
    configure_adapter_registry,
    reset_adapter_registry,
)
from lfx.components.microsoft.connector_service.invoke import invoke_microsoft_operation
from lfx.components.microsoft.connector_service.oauth import configure_repository_factory, reset_repository_factory


class FakeRepository:
    def __init__(self, *, scopes: list[str]) -> None:
        self.connection = SimpleNamespace(
            connection_id="conn-1",
            user_id="user-1",
            tenant_id="tenant-1",
            status=ConnectionStatus.ACTIVE.value,
            granted_scopes=scopes,
        )
        self.confirmations: dict[str, SimpleNamespace] = {}
        self.audits: dict[str, SimpleNamespace] = {}

    async def get_connection(self, connection_id: str) -> SimpleNamespace | None:
        return self.connection if connection_id == self.connection.connection_id else None

    async def create_confirmation(self, **values: Any) -> SimpleNamespace:
        confirmation = SimpleNamespace(
            confirmation_id=f"conf-{len(self.confirmations) + 1}",
            status=ConfirmationStatus.PENDING.value,
            approved_at=None,
            consumed_at=None,
            **values,
        )
        self.confirmations[confirmation.confirmation_id] = confirmation
        return confirmation

    async def get_confirmation(self, confirmation_id: str) -> SimpleNamespace | None:
        return self.confirmations.get(confirmation_id)

    async def consume_confirmation(self, confirmation_id: str) -> SimpleNamespace:
        confirmation = self.confirmations[confirmation_id]
        confirmation.status = ConfirmationStatus.CONSUMED.value
        confirmation.consumed_at = datetime.now(UTC)
        return confirmation

    async def create_audit_log(self, **values: Any) -> SimpleNamespace:
        audit = SimpleNamespace(audit_id=f"audit-{len(self.audits) + 1}", **values)
        self.audits[audit.audit_id] = audit
        return audit

    async def mark_audit_success(self, audit_id: str, **_values: Any) -> SimpleNamespace:
        audit = self.audits[audit_id]
        audit.status = "success"
        return audit

    async def mark_audit_failure(self, audit_id: str, **values: Any) -> SimpleNamespace:
        audit = self.audits[audit_id]
        audit.status = "failed"
        audit.error_code = values.get("error_code")
        audit.error_message = values.get("error_message")
        return audit


class ResultAdapter:
    async def execute(self, **_values: Any) -> dict[str, Any]:
        return {"messages": [{"id": "message-1"}], "access_token": "must-not-leak"}


class RateLimitedAdapter:
    async def execute(self, **_values: Any) -> dict[str, Any]:
        message = "access_token=must-not-leak"
        raise MicrosoftRateLimitError(message)


@pytest.fixture(autouse=True)
def reset_injections(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("LANGFLOW_MICROSOFT_DESTRUCTIVE_OPERATIONS_ENABLED", raising=False)
    reset_repository_factory()
    reset_adapter_registry()
    yield
    reset_repository_factory()
    reset_adapter_registry()


def payload_hash(payload: dict[str, Any]) -> str:
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(serialized.encode()).hexdigest()


async def test_invoke_executes_registered_adapter_and_updates_started_audit() -> None:
    repository = FakeRepository(scopes=["Mail.Read"])
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
    registry = MicrosoftAdapterRegistry()
    registry.register("graph.mail.messages.list", ResultAdapter())
    configure_adapter_registry(registry)

    response = await invoke_microsoft_operation(
        MicrosoftInvokeRequest(operation="graph.mail.messages.list", connection_id="conn-1", payload={"top": 10})
    )

    assert response.success is True
    assert response.audit_id == "audit-1"
    assert response.result == {"messages": [{"id": "message-1"}], "access_token": "[REDACTED]"}
    assert repository.audits["audit-1"].status == "success"


async def test_invoke_creates_sanitized_pending_confirmation_for_write_high() -> None:
    repository = FakeRepository(scopes=["Mail.Send"])
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
    payload = {"subject": "hello", "access_token": "must-not-leak", "nested": {"refresh-token": "secret"}}

    response = await invoke_microsoft_operation(
        MicrosoftInvokeRequest(operation="graph.mail.send", connection_id="conn-1", payload=payload)
    )

    assert response.success is False
    assert response.error is not None
    assert response.error.code == MicrosoftErrorCode.CONFIRMATION_REQUIRED.value
    assert response.confirmation is not None
    confirmation = repository.confirmations[response.confirmation.confirmation_id]
    assert confirmation.preview["access_token"] == "[REDACTED]"  # noqa: S105
    assert confirmation.preview["nested"]["refresh-token"] == "[REDACTED]"
    assert confirmation.payload_hash == payload_hash(payload)
    assert repository.audits == {}


async def test_invoke_consumes_valid_approved_confirmation_before_execution() -> None:
    repository = FakeRepository(scopes=["Mail.Send"])
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
    registry = MicrosoftAdapterRegistry()
    registry.register("graph.mail.send", ResultAdapter())
    configure_adapter_registry(registry)
    payload = {"subject": "hello"}
    expected_hash = payload_hash(payload)
    repository.confirmations["conf-approved"] = SimpleNamespace(
        confirmation_id="conf-approved",
        connection_id="conn-1",
        operation="graph.mail.send",
        payload_hash=expected_hash,
        status=ConfirmationStatus.APPROVED.value,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )

    response = await invoke_microsoft_operation(
        MicrosoftInvokeRequest(
            operation="graph.mail.send",
            connection_id="conn-1",
            payload=payload,
            confirmation={"confirmation_id": "conf-approved", "payload_hash": expected_hash},
        )
    )

    assert response.success is True
    assert repository.confirmations["conf-approved"].status == ConfirmationStatus.CONSUMED.value
    assert repository.audits["audit-1"].confirmation_id == "conf-approved"


async def test_invoke_blocks_destructive_operation_even_with_confirmation_when_policy_is_disabled() -> None:
    repository = FakeRepository(scopes=["Calendars.ReadWrite"])
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
    payload = {"event_id": "event-1"}

    response = await invoke_microsoft_operation(
        MicrosoftInvokeRequest(operation="graph.calendar.events.delete", connection_id="conn-1", payload=payload)
    )

    assert response.success is False
    assert response.error is not None
    assert response.error.code == MicrosoftErrorCode.OPERATION_NOT_ALLOWED.value
    assert repository.confirmations == {}


async def test_invoke_maps_unknown_adapter_and_rate_limit_errors_and_marks_audit_failed() -> None:
    repository = FakeRepository(scopes=["Mail.Read"])
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]

    unknown_response = await invoke_microsoft_operation(
        MicrosoftInvokeRequest(operation="graph.mail.messages.list", connection_id="conn-1")
    )
    assert unknown_response.error is not None
    assert unknown_response.error.code == MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED.value
    assert repository.audits["audit-1"].status == "failed"

    registry = MicrosoftAdapterRegistry()
    registry.register("graph.mail.messages.list", RateLimitedAdapter())
    configure_adapter_registry(registry)
    limited_response = await invoke_microsoft_operation(
        MicrosoftInvokeRequest(operation="graph.mail.messages.list", connection_id="conn-1")
    )
    assert limited_response.error is not None
    assert limited_response.error.code == MicrosoftErrorCode.RATE_LIMITED.value
    assert "must-not-leak" not in limited_response.model_dump_json()
    assert repository.audits["audit-2"].status == "failed"
