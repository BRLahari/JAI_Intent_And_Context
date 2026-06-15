from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from lfx.components.microsoft._shared.confirmation import ConfirmationStatus
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft._shared.schemas import ConnectionStatus, MicrosoftInvokeRequest
from lfx.components.microsoft.connector_service.adapters import (
    MicrosoftAdapterRegistry,
    configure_adapter_registry,
    reset_adapter_registry,
)
from lfx.components.microsoft.connector_service.invoke import (
    configure_repository_factory,
    invoke_microsoft_operation,
    reset_repository_factory,
)
from lfx.components.microsoft.connector_service.payload_hash import compute_invoke_payload_hash
from lfx.components.microsoft.connector_service.registry import operations

pytestmark = pytest.mark.asyncio

CONNECTION_ID = "mconn_fake_00000000"
RAW_ACCESS_TOKEN = "raw-access-token-from-adapter"  # noqa: S105
RAW_REFRESH_TOKEN = "raw-refresh-token-from-adapter"  # noqa: S105
RAW_API_KEY = "fake-internal-api-key"


@dataclass
class FakeConnection:
    connection_id: str = CONNECTION_ID
    status: str = ConnectionStatus.ACTIVE.value
    user_id: str = "user-00000000"
    tenant_id: str = "tenant-00000000"
    granted_scopes: list[str] = field(default_factory=lambda: ["Mail.Read", "Mail.Send", "Calendars.ReadWrite"])


@dataclass
class FakeAudit:
    audit_id: str
    connection_id: str
    user_id: str
    tenant_id: str
    application: str
    operation: str
    service: str
    api_family: str
    risk_level: str
    status: str
    request_hash: str
    confirmation_id: str | None = None
    context: dict[str, Any] = field(default_factory=dict)
    error_code: str | None = None
    error_message: str | None = None


@dataclass
class FakeConfirmation:
    confirmation_id: str
    connection_id: str
    operation: str
    risk_level: str
    payload_hash: str
    preview: dict[str, Any]
    context: dict[str, Any]
    status: str = ConfirmationStatus.PENDING.value
    expires_at: datetime = field(default_factory=lambda: datetime.now(UTC) + timedelta(minutes=10))
    approved_at: datetime | None = None
    consumed_at: datetime | None = None


class FakeRepository:
    def __init__(self, connection: FakeConnection | None = None) -> None:
        self.connection = connection if connection is not None else FakeConnection()
        self.confirmations: dict[str, FakeConfirmation] = {}
        self.audits: dict[str, FakeAudit] = {}
        self.created_confirmations: list[FakeConfirmation] = []
        self.consumed_confirmation_ids: list[str] = []
        self.successful_audit_ids: list[str] = []
        self.failed_audit_ids: list[str] = []

    async def get_connection(self, connection_id: str) -> FakeConnection | None:
        if self.connection is None or self.connection.connection_id != connection_id:
            return None
        return self.connection

    async def create_confirmation(self, **kwargs: Any) -> FakeConfirmation:
        confirmation = FakeConfirmation(confirmation_id=f"mconf_{len(self.confirmations) + 1}", **kwargs)
        self.confirmations[confirmation.confirmation_id] = confirmation
        self.created_confirmations.append(confirmation)
        return confirmation

    async def get_confirmation(self, confirmation_id: str) -> FakeConfirmation | None:
        return self.confirmations.get(confirmation_id)

    async def consume_confirmation(self, confirmation_id: str) -> FakeConfirmation:
        confirmation = self.confirmations[confirmation_id]
        confirmation.status = ConfirmationStatus.CONSUMED.value
        confirmation.consumed_at = datetime.now(UTC)
        self.consumed_confirmation_ids.append(confirmation_id)
        return confirmation

    async def create_audit_log(self, **kwargs: Any) -> FakeAudit:
        audit = FakeAudit(audit_id=f"audit_{len(self.audits) + 1}", **kwargs)
        self.audits[audit.audit_id] = audit
        return audit

    async def mark_audit_success(self, audit_id: str) -> None:
        self.audits[audit_id].status = "success"
        self.successful_audit_ids.append(audit_id)

    async def mark_audit_failure(self, audit_id: str, *, error_code: str, error_message: str) -> None:
        audit = self.audits[audit_id]
        audit.status = "failure"
        audit.error_code = error_code
        audit.error_message = error_message
        self.failed_audit_ids.append(audit_id)


class MockAdapter:
    def __init__(self, result: dict[str, Any] | None = None, error: Exception | None = None) -> None:
        self.result = result if result is not None else {"ok": True}
        self.error = error
        self.calls: list[dict[str, Any]] = []

    async def execute(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.result


def _request(
    operation: str = "outlook.search_emails",
    *,
    connection_id: str = CONNECTION_ID,
    payload: dict[str, Any] | None = None,
    **kwargs: Any,
) -> MicrosoftInvokeRequest:
    try:
        spec = operations.get_operation_spec(operation)
        metadata = {
            "service": spec.service,
            "application": spec.application,
            "api_family": spec.api_family,
            "risk_level": spec.risk_level,
            "required_scopes": list(spec.required_scopes),
        }
    except MicrosoftConnectorError:
        metadata = {
            "service": "graph",
            "application": "legacy_graph",
            "api_family": "microsoft_graph",
            "risk_level": "read",
            "required_scopes": ["User.Read"],
        }
    metadata.update(kwargs)
    return MicrosoftInvokeRequest(
        operation=operation,
        connection_id=connection_id,
        body=payload or {},
        **metadata,
    )


def _payload_hash(payload: dict[str, Any]) -> str:
    return compute_invoke_payload_hash(body=payload)


def _install(repository: FakeRepository, adapter: MockAdapter | None = None, *operations: str) -> MockAdapter:
    configure_repository_factory(lambda: repository)
    registry = MicrosoftAdapterRegistry()
    adapter = adapter or MockAdapter()
    for operation in operations or ("outlook.search_emails",):
        registry.register(operation, adapter)
    configure_adapter_registry(registry)
    return adapter


@pytest.fixture(autouse=True)
def fixed_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_ENABLED", "true")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONNECTOR_MODE", "mock")
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONFIRMATION_TTL_SECONDS", "600")
    monkeypatch.delenv("LANGFLOW_MICROSOFT_ALLOWED_TENANTS", raising=False)
    monkeypatch.delenv("LANGFLOW_MICROSOFT_BLOCKED_TENANTS", raising=False)
    monkeypatch.delenv("LANGFLOW_MICROSOFT_DESTRUCTIVE_OPERATIONS_ENABLED", raising=False)
    yield
    reset_repository_factory()
    reset_adapter_registry()


async def test_unknown_operation_returns_not_implemented() -> None:
    response = await invoke_microsoft_operation(_request("graph.unknown.operation"))

    assert response.success is False
    assert response.error is not None
    assert response.error.code == MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED.value
    assert response.audit_id is None


@pytest.mark.parametrize(
    ("field_name", "provided"),
    [
        ("application", "calendar"),
        ("required_scopes", ["Mail.Send"]),
        ("service", "powerbi"),
        ("api_family", "powerbi_rest"),
        ("risk_level", "write_low"),
    ],
)
async def test_metadata_mismatch_returns_invalid_input(field_name: str, provided: str) -> None:
    request = _request(**{field_name: provided})

    response = await invoke_microsoft_operation(request)

    assert response.success is False
    assert response.error is not None
    assert response.error.code == MicrosoftErrorCode.INVALID_INPUT.value
    assert response.error.details["mismatches"][field_name]["provided"] == provided
    assert response.audit_id is None


async def test_inactive_connection_returns_connection_inactive() -> None:
    repository = FakeRepository(FakeConnection(status=ConnectionStatus.REVOKED.value))
    _install(repository)

    response = await invoke_microsoft_operation(_request())

    assert response.success is False
    assert response.error is not None
    assert response.error.code == MicrosoftErrorCode.CONNECTION_INACTIVE.value
    assert response.audit_id is None


async def test_missing_permission_returns_missing_permission() -> None:
    repository = FakeRepository(FakeConnection(granted_scopes=[]))
    _install(repository)

    response = await invoke_microsoft_operation(_request())

    assert response.success is False
    assert response.error is not None
    assert response.error.code == MicrosoftErrorCode.MISSING_PERMISSION.value
    assert response.audit_id is None


async def test_read_operation_calls_mock_adapter_and_marks_audit_success() -> None:
    repository = FakeRepository()
    adapter = _install(repository, MockAdapter({"displayName": "Ada", "access_token": RAW_ACCESS_TOKEN}))

    response = await invoke_microsoft_operation(_request())

    assert response.success is True
    assert response.audit_id == "audit_1"
    assert response.result == {"displayName": "Ada", "access_token": "[REDACTED]"}
    assert len(adapter.calls) == 1
    assert adapter.calls[0]["request"].operation == "outlook.search_emails"
    assert repository.successful_audit_ids == ["audit_1"]
    assert repository.audits["audit_1"].status == "success"


async def test_onedrive_index_folder_for_rag_write_low_invokes_with_full_scopes_and_audits_success() -> None:
    repository = FakeRepository(FakeConnection(granted_scopes=["Files.Read.All"]))
    adapter = _install(
        repository,
        MockAdapter(
            {
                "indexed_files": [{"item_id": "item-1", "name": "mock-file.txt"}],
                "index_id": "mock-index-folder-1",
            }
        ),
        "onedrive.index_folder_for_rag",
    )

    response = await invoke_microsoft_operation(
        _request("onedrive.index_folder_for_rag", payload={"drive_id": "drive-1", "folder_id": "folder-1"})
    )

    assert response.ok is True
    assert response.requires_confirmation is False
    assert response.risk_level == "write_low"
    assert response.application == "onedrive"
    assert response.data["indexed_files"] == [{"item_id": "item-1", "name": "mock-file.txt"}]
    assert response.data["index_id"] == "mock-index-folder-1"
    assert len(adapter.calls) == 1
    assert adapter.calls[0]["request"].operation == "onedrive.index_folder_for_rag"
    assert repository.created_confirmations == []
    assert repository.successful_audit_ids == ["audit_1"]
    assert repository.audits["audit_1"].status == "success"
    assert repository.audits["audit_1"].operation == "onedrive.index_folder_for_rag"
    assert repository.audits["audit_1"].risk_level == "write_low"


async def test_write_high_without_confirmation_requires_confirmation_and_creates_redacted_audit() -> None:
    repository = FakeRepository()
    adapter = _install(repository, MockAdapter(), "outlook.send_draft")
    payload = {
        "to": ["recipient@example.test"],
        "subject": "hello",
        "body": "Bearer secret-body-token",
        "refresh_token": RAW_REFRESH_TOKEN,
    }
    request = _request(
        "outlook.send_draft",
        payload=payload,
        context={
            "flow_id": "flow-1",
            "metadata": {
                "access_token": RAW_ACCESS_TOKEN,
                "refresh_token": RAW_REFRESH_TOKEN,
                "connector_api_key": RAW_API_KEY,
                "client_secret": "context-client-secret",
                "note": f"authorization=Bearer {RAW_ACCESS_TOKEN}",
            },
        },
    )

    response = await invoke_microsoft_operation(request)

    assert response.success is False
    assert response.audit_id == "audit_1"
    assert response.error is not None
    assert response.error.code == MicrosoftErrorCode.CONFIRMATION_REQUIRED.value
    assert response.requires_confirmation is True
    assert response.confirmation is not None
    assert response.confirmation.confirmation_id == "mconf_1"
    assert response.confirmation.payload_hash == _payload_hash(payload)
    assert response.confirmation.expires_at is not None
    assert adapter.calls == []
    confirmation = repository.created_confirmations[0]
    assert confirmation.preview == {
        "to": ["recipient@example.test"],
        "subject": "hello",
        "body": "Bearer [REDACTED]",
        "refresh_token": "[REDACTED]",
    }
    audit = repository.audits[response.audit_id]
    assert audit.operation == "outlook.send_draft"
    assert audit.status == "confirmation_required"
    assert audit.request_hash == _payload_hash(payload)
    assert audit.confirmation_id == confirmation.confirmation_id
    assert audit.context["confirmation_id"] == confirmation.confirmation_id
    assert audit.context["flow_id"] == "flow-1"
    assert audit.context["metadata"] == {"note": "authorization=[REDACTED] [REDACTED]"}
    serialized_context = json.dumps(audit.context, sort_keys=True)
    assert "access_token" not in serialized_context
    assert "refresh_token" not in serialized_context
    assert "connector_api_key" not in serialized_context
    assert "client_secret" not in serialized_context
    serialized_response = json.dumps(response.model_dump(mode="json"))
    assert RAW_ACCESS_TOKEN not in serialized_response
    assert RAW_REFRESH_TOKEN not in serialized_response
    assert RAW_API_KEY not in serialized_response
    assert "context-client-secret" not in serialized_response


async def test_write_high_with_valid_confirmation_executes_and_consumes_confirmation() -> None:
    repository = FakeRepository()
    adapter = _install(repository, MockAdapter({"message_id": "msg-1"}), "outlook.send_draft")
    payload = {"to": ["recipient@example.test"], "subject": "hello"}
    confirmation_challenge = await invoke_microsoft_operation(_request("outlook.send_draft", payload=payload))
    assert confirmation_challenge.audit_id == "audit_1"
    assert repository.audits["audit_1"].status == "confirmation_required"
    confirmation = await repository.create_confirmation(
        connection_id=CONNECTION_ID,
        operation="outlook.send_draft",
        risk_level="write_high",
        payload_hash=_payload_hash(payload),
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
        preview={"subject": "hello"},
        context={},
    )
    confirmation.status = ConfirmationStatus.APPROVED.value
    confirmation.approved_at = datetime.now(UTC)

    response = await invoke_microsoft_operation(
        _request(
            "outlook.send_draft",
            payload=payload,
            confirmation={"confirmation_id": confirmation.confirmation_id, "payload_hash": _payload_hash(payload)},
        )
    )

    assert response.success is True
    assert response.result == {"message_id": "msg-1"}
    assert len(adapter.calls) == 1
    assert repository.consumed_confirmation_ids == [confirmation.confirmation_id]
    assert response.audit_id == "audit_2"
    assert repository.audits["audit_2"].confirmation_id == confirmation.confirmation_id
    assert repository.audits["audit_2"].status == "success"
    assert repository.audits["audit_1"].status == "confirmation_required"
    assert repository.successful_audit_ids == ["audit_2"]


async def test_consumed_confirmation_cannot_be_reused() -> None:
    repository = FakeRepository()
    adapter = _install(repository, MockAdapter({"message_id": "msg-1"}), "outlook.send_draft")
    payload = {"draft_id": "draft-1"}
    confirmation = await repository.create_confirmation(
        connection_id=CONNECTION_ID,
        operation="outlook.send_draft",
        risk_level="write_high",
        payload_hash=_payload_hash(payload),
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
        preview=payload,
        context={},
    )
    confirmation.status = ConfirmationStatus.CONSUMED.value
    confirmation.consumed_at = datetime.now(UTC)

    response = await invoke_microsoft_operation(
        _request(
            "outlook.send_draft",
            payload=payload,
            confirmation={"confirmation_id": confirmation.confirmation_id, "payload_hash": _payload_hash(payload)},
        )
    )

    assert response.ok is False
    assert response.error is not None
    assert response.error.code == "CONFIRMATION_CONSUMED"
    assert adapter.calls == []
    assert repository.audits == {}


async def test_payload_hash_mismatch_returns_payload_hash_mismatch() -> None:
    repository = FakeRepository()
    adapter = _install(repository, MockAdapter({"message_id": "msg-1"}), "outlook.send_draft")
    payload = {"draft_id": "draft-1"}
    confirmation = await repository.create_confirmation(
        connection_id=CONNECTION_ID,
        operation="outlook.send_draft",
        risk_level="write_high",
        payload_hash=_payload_hash({"draft_id": "different"}),
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
        preview=payload,
        context={},
    )
    confirmation.status = ConfirmationStatus.APPROVED.value
    confirmation.approved_at = datetime.now(UTC)

    response = await invoke_microsoft_operation(
        _request(
            "outlook.send_draft",
            payload=payload,
            confirmation={"confirmation_id": confirmation.confirmation_id, "payload_hash": _payload_hash(payload)},
        )
    )

    assert response.ok is False
    assert response.error is not None
    assert response.error.code == MicrosoftErrorCode.PAYLOAD_HASH_MISMATCH.value
    assert adapter.calls == []
    assert repository.audits == {}


async def test_destructive_operation_is_blocked_by_default() -> None:
    repository = FakeRepository()
    adapter = _install(repository, MockAdapter(), "calendar.cancel_event")

    response = await invoke_microsoft_operation(_request("calendar.cancel_event", payload={"event_id": "evt-1"}))

    assert response.success is False
    assert response.error is not None
    assert response.error.code == MicrosoftErrorCode.OPERATION_NOT_ALLOWED.value
    assert response.audit_id is None
    assert adapter.calls == []
    assert repository.audits == {}


async def test_destructive_operation_executes_when_policy_and_confirmation_are_valid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_DESTRUCTIVE_OPERATIONS_ENABLED", "true")
    repository = FakeRepository()
    adapter = _install(repository, MockAdapter({"deleted": True}), "calendar.cancel_event")
    payload = {"event_id": "evt-1"}
    confirmation = await repository.create_confirmation(
        connection_id=CONNECTION_ID,
        operation="calendar.cancel_event",
        risk_level="destructive",
        payload_hash=_payload_hash(payload),
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
        preview=payload,
        context={},
    )
    confirmation.status = ConfirmationStatus.APPROVED.value
    confirmation.approved_at = datetime.now(UTC)

    response = await invoke_microsoft_operation(
        _request(
            "calendar.cancel_event",
            payload=payload,
            confirmation={"confirmation_id": confirmation.confirmation_id, "payload_hash": _payload_hash(payload)},
        )
    )

    assert response.success is True
    assert response.result == {"deleted": True}
    assert len(adapter.calls) == 1
    assert repository.consumed_confirmation_ids == [confirmation.confirmation_id]
    assert repository.successful_audit_ids == ["audit_1"]


async def test_adapter_failure_returns_microsoft_api_error_and_marks_audit_failure() -> None:
    repository = FakeRepository()
    _install(repository, MockAdapter(error=RuntimeError(f"boom api_key={RAW_API_KEY}")))

    response = await invoke_microsoft_operation(_request())

    assert response.success is False
    assert response.audit_id == "audit_1"
    assert response.error is not None
    assert response.error.code == MicrosoftErrorCode.MICROSOFT_API_ERROR.value
    assert response.error.details == {"exception_type": "RuntimeError"}
    assert repository.failed_audit_ids == ["audit_1"]
    assert repository.audits["audit_1"].error_code == MicrosoftErrorCode.MICROSOFT_API_ERROR.value


async def test_errors_after_audit_creation_include_same_audit_id() -> None:
    repository = FakeRepository()
    _install(
        repository,
        MockAdapter(
            error=MicrosoftConnectorError(
                code=MicrosoftErrorCode.INVALID_INPUT,
                message="adapter rejected access_token=secret-value",
                details={"authorization": "Bearer secret-value"},
            )
        ),
    )

    response = await invoke_microsoft_operation(_request())

    assert response.success is False
    assert response.audit_id == "audit_1"
    assert response.error is not None
    assert response.error.code == MicrosoftErrorCode.INVALID_INPUT.value
    assert repository.failed_audit_ids == [response.audit_id]
    assert repository.audits[response.audit_id].audit_id == response.audit_id
    serialized = json.dumps(response.model_dump(mode="json"))
    assert "secret-value" not in serialized


async def test_serialized_response_does_not_include_token_material() -> None:
    repository = FakeRepository()
    _install(
        repository,
        MockAdapter(
            {
                "access_token": RAW_ACCESS_TOKEN,
                "nested": {
                    "refresh_token": RAW_REFRESH_TOKEN,
                    "message": f"Bearer {RAW_ACCESS_TOKEN}",
                    "api_key": RAW_API_KEY,
                },
            }
        ),
    )

    response = await invoke_microsoft_operation(_request())
    serialized = json.dumps(response.model_dump(mode="json"))

    assert response.success is True
    assert RAW_ACCESS_TOKEN not in serialized
    assert RAW_REFRESH_TOKEN not in serialized
    assert RAW_API_KEY not in serialized
    assert "[REDACTED]" in serialized


async def test_powerpoint_add_slide_requires_confirmation_before_adapter_dispatch() -> None:
    repository = FakeRepository(FakeConnection(granted_scopes=["Files.ReadWrite.All"]))
    adapter = _install(repository, MockAdapter(), "powerpoint.add_slide")

    response = await invoke_microsoft_operation(
        _request(
            "powerpoint.add_slide",
            payload={"drive_id": "drive-1", "item_id": "item-1", "slide": {"title": "New"}},
        )
    )

    assert response.ok is False
    assert response.requires_confirmation is True
    assert response.error is not None
    assert response.error.code == MicrosoftErrorCode.CONFIRMATION_REQUIRED.value
    assert adapter.calls == []
    assert repository.audits[response.audit_id].operation == "powerpoint.add_slide"


async def test_powerpoint_delete_is_destructive_and_blocked_by_default() -> None:
    repository = FakeRepository(FakeConnection(granted_scopes=["Files.ReadWrite.All"]))
    adapter = _install(repository, MockAdapter(), "powerpoint.delete_presentation")

    response = await invoke_microsoft_operation(
        _request("powerpoint.delete_presentation", payload={"drive_id": "drive-1", "item_id": "item-1"})
    )

    assert response.ok is False
    assert response.error is not None
    assert response.error.code == MicrosoftErrorCode.OPERATION_NOT_ALLOWED.value
    assert response.audit_id is None
    assert adapter.calls == []
