from __future__ import annotations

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
from lfx.components.microsoft.connector_service.payload_hash import compute_invoke_payload_hash
from lfx.components.microsoft.connector_service.registry import get_operation_spec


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


class DirectAdapter:
    def __init__(self) -> None:
        self.access_token: str | None = None

    async def execute(self, _operation: Any, _request: Any, access_token: str) -> dict[str, Any]:
        self.access_token = access_token
        return {"messages": [{"id": "message-1"}], "metadata": {"access_token": access_token}}


@pytest.fixture(autouse=True)
def reset_injections(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("LANGFLOW_MICROSOFT_DESTRUCTIVE_OPERATIONS_ENABLED", raising=False)
    reset_repository_factory()
    reset_adapter_registry()
    yield
    reset_repository_factory()
    reset_adapter_registry()


def _invoke_request(
    operation: str,
    *,
    connection_id: str = "conn-1",
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
    confirmation: dict[str, str] | None = None,
) -> MicrosoftInvokeRequest:
    spec = get_operation_spec(operation)
    return MicrosoftInvokeRequest(
        connection_id=connection_id,
        service=spec.service,
        application=spec.application,
        operation=operation,
        api_family=spec.api_family,
        risk_level=spec.risk_level,
        required_scopes=list(spec.required_scopes),
        params=params or {},
        body=body or {},
        confirmation=confirmation,
    )


def payload_hash(*, params: dict[str, Any] | None = None, body: dict[str, Any] | None = None) -> str:
    return compute_invoke_payload_hash(params=params, body=body)


async def test_invoke_executes_registered_adapter_and_updates_started_audit() -> None:
    repository = FakeRepository(scopes=["Mail.Read"])
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
    registry = MicrosoftAdapterRegistry()
    registry.register("outlook.search_emails", ResultAdapter())
    configure_adapter_registry(registry)

    response = await invoke_microsoft_operation(_invoke_request("outlook.search_emails", params={"top": 10}))

    assert response.ok is True
    assert response.audit_id == "audit-1"
    assert response.data == {"messages": [{"id": "message-1"}], "access_token": "[REDACTED]"}
    assert repository.audits["audit-1"].status == "success"


async def test_invoke_creates_sanitized_pending_confirmation_for_write_high() -> None:
    repository = FakeRepository(scopes=["Mail.Send"])
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
    payload = {"subject": "hello", "access_token": "must-not-leak", "nested": {"refresh-token": "secret"}}

    response = await invoke_microsoft_operation(_invoke_request("outlook.send_draft", body=payload))

    assert response.ok is False
    assert response.error is not None
    assert response.error.code == MicrosoftErrorCode.CONFIRMATION_REQUIRED.value
    assert response.confirmation is not None
    confirmation = repository.confirmations[response.confirmation.confirmation_id]
    assert confirmation.preview["access_token"] == "[REDACTED]"  # noqa: S105
    assert confirmation.preview["nested"]["refresh-token"] == "[REDACTED]"
    assert confirmation.payload_hash == payload_hash(body=payload)
    assert repository.audits == {}


async def test_invoke_consumes_valid_approved_confirmation_before_execution() -> None:
    repository = FakeRepository(scopes=["Mail.Send"])
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
    registry = MicrosoftAdapterRegistry()
    registry.register("outlook.send_draft", ResultAdapter())
    configure_adapter_registry(registry)
    payload = {"subject": "hello"}
    expected_hash = payload_hash(body=payload)
    repository.confirmations["conf-approved"] = SimpleNamespace(
        confirmation_id="conf-approved",
        connection_id="conn-1",
        operation="outlook.send_draft",
        payload_hash=expected_hash,
        status=ConfirmationStatus.APPROVED.value,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )

    response = await invoke_microsoft_operation(
        _invoke_request(
            "outlook.send_draft",
            body=payload,
            confirmation={"confirmation_id": "conf-approved", "payload_hash": expected_hash},
        )
    )

    assert response.ok is True
    assert repository.confirmations["conf-approved"].status == ConfirmationStatus.CONSUMED.value
    assert repository.audits["audit-1"].confirmation_id == "conf-approved"


async def test_invoke_blocks_destructive_operation_even_with_confirmation_when_policy_is_disabled() -> None:
    repository = FakeRepository(scopes=["Calendars.ReadWrite"])
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
    payload = {"event_id": "event-1"}

    response = await invoke_microsoft_operation(_invoke_request("calendar.cancel_event", body=payload))

    assert response.ok is False
    assert response.error is not None
    assert response.error.code == MicrosoftErrorCode.OPERATION_NOT_ALLOWED.value
    assert repository.confirmations == {}


async def test_invoke_uses_mock_factory_fallback_without_access_token(monkeypatch: pytest.MonkeyPatch) -> None:
    repository = FakeRepository(scopes=["Mail.Read"])
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
    adapter = DirectAdapter()

    async def unexpected_refresh(_connection_id: str) -> str:
        pytest.fail("mock mode must not refresh an access token")

    monkeypatch.setattr("lfx.components.microsoft.connector_service.invoke.refresh_access_token", unexpected_refresh)
    monkeypatch.setattr(
        "lfx.components.microsoft.connector_service.invoke.get_adapter", lambda *_args, **_kwargs: adapter
    )

    response = await invoke_microsoft_operation(_invoke_request("outlook.search_emails"))

    assert response.ok is True
    assert adapter.access_token == ""
    assert repository.audits["audit-1"].status == "success"


async def test_invoke_live_factory_refreshes_token_after_audit_and_redacts_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = FakeRepository(scopes=["Mail.Read"])
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
    adapter = DirectAdapter()
    access_token = "secret-live-access-token"  # noqa: S105

    async def refresh_access_token(_connection_id: str) -> str:
        assert repository.audits["audit-1"].status == "started"
        return access_token

    monkeypatch.setattr(
        "lfx.components.microsoft.connector_service.invoke.MicrosoftConnectorSettings",
        lambda: SimpleNamespace(
            connector_mode="live",
            destructive_operations_enabled=False,
            allowed_tenants=(),
            blocked_tenants=(),
        ),
    )
    monkeypatch.setattr("lfx.components.microsoft.connector_service.invoke.refresh_access_token", refresh_access_token)
    monkeypatch.setattr(
        "lfx.components.microsoft.connector_service.invoke.get_adapter", lambda *_args, **_kwargs: adapter
    )

    response = await invoke_microsoft_operation(_invoke_request("outlook.search_emails"))

    assert adapter.access_token == access_token
    assert access_token not in response.model_dump_json()
    assert response.data == {"messages": [{"id": "message-1"}], "metadata": {"access_token": "[REDACTED]"}}
    assert access_token not in json.dumps(vars(repository.audits["audit-1"]))


async def test_invoke_maps_injected_rate_limit_error_and_marks_audit_failed() -> None:
    repository = FakeRepository(scopes=["Mail.Read"])
    configure_repository_factory(lambda: repository)  # type: ignore[arg-type]
    registry = MicrosoftAdapterRegistry()
    registry.register("outlook.search_emails", RateLimitedAdapter())
    configure_adapter_registry(registry)

    limited_response = await invoke_microsoft_operation(_invoke_request("outlook.search_emails"))

    assert limited_response.error is not None
    assert limited_response.error.code == MicrosoftErrorCode.RATE_LIMITED.value
    assert "must-not-leak" not in limited_response.model_dump_json()
    assert repository.audits["audit-1"].status == "failed"
