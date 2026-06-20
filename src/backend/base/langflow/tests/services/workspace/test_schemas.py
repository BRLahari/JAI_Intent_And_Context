from uuid import uuid4

import pytest
from langflow.services.workspace.schemas import (
    WorkspaceRunBranchCreate,
    WorkspaceRunCreate,
    WorkspaceRunDetail,
    WorkspaceRunDisplayInfo,
    WorkspaceRunMessageCreate,
    WorkspaceRunMessageCreateResponse,
    WorkspaceRunMessageRead,
    WorkspaceRunStatus,
    WorkspaceRunStreamEvent,
    WorkspaceRunUpdate,
)
from pydantic import ValidationError


def test_workspace_run_detail_serializes_frontend_fields_with_camel_case():
    flow_id = uuid4()
    run_id = uuid4()
    payload = WorkspaceRunDetail(
        id=run_id,
        flow_id=flow_id,
        status=WorkspaceRunStatus.PENDING,
        created_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:00:00Z",
        run_display_id="RUN-1234",
        agent_name="finance_sql_agent",
        agent_path="finance_sql_agent → chart_agent",
        initiated_by="user-1",
    ).model_dump(by_alias=True)

    assert payload["flowId"] == flow_id
    assert payload["runDisplayId"] == "RUN-1234"
    assert payload["agentName"] == "finance_sql_agent"
    assert payload["agentPath"] == "finance_sql_agent → chart_agent"
    assert payload["initiatedBy"] == "user-1"
    assert payload["currentStep"] == 0
    assert payload["totalSteps"] == 0
    assert payload["plan"] == []
    assert payload["approval"] == {}
    assert payload["uncertainty"] == {}
    assert payload["evidence"] == {}
    assert payload["guardrails"] == {}
    assert payload["trace"] == {}
    assert payload["events"] == []
    assert payload["guardrailChecks"] == []
    assert payload["guardrailEvents"] == []
    assert payload["evidenceSources"] == []
    assert payload["traceEvents"] == []
    assert payload["memoryLedger"] == []
    assert payload["opsEvalMetrics"] == []
    assert payload["latencySamples"] == []


def test_workspace_run_display_info_has_required_safe_defaults():
    payload = WorkspaceRunDisplayInfo().model_dump(by_alias=True)

    assert payload["environmentChipText"] == "—"
    assert payload["scopeChipText"] == "—"
    assert payload["scopeLocked"] is False
    assert payload["tenantChipText"] == "—"
    assert payload["topBarTitle"] == "Untitled run"
    assert payload["statusText"] == WorkspaceRunStatus.PENDING
    assert payload["metricsText"] == {
        "step": "—",
        "elapsed": "—",
        "events": "—",
        "p95": "—",
        "tokens": "—",
        "cost": "—",
    }
    assert payload["approvalsText"] == "—"
    assert payload["notificationAttentionCount"] == 0
    assert payload["unreadNotificationsCount"] == 0
    assert payload["runHeaderChipValues"] == {"runId": "—", "path": "—"}


def test_workspace_run_display_info_serializes_explicit_scope_lock_with_camel_case_alias():
    payload = WorkspaceRunDisplayInfo(scope_locked=True).model_dump(by_alias=True)

    assert payload["scopeLocked"] is True


def test_workspace_run_display_info_syncs_legacy_notification_attention_alias():
    payload = WorkspaceRunDisplayInfo(unreadNotificationsCount=5).model_dump(by_alias=True)

    assert payload["notificationAttentionCount"] == 5
    assert payload["unreadNotificationsCount"] == 5


def test_workspace_run_update_forbids_protected_fields():
    assert WorkspaceRunUpdate.model_config["extra"] == "forbid"

    for field_name in (
        "status",
        "flow_id",
        "created_by",
        "tenant_id",
        "source_flow_id",
        "virtual_flow_id",
        "flowId",
        "createdBy",
        "tenantId",
        "sourceFlowId",
        "virtualFlowId",
    ):
        with pytest.raises(ValidationError):
            WorkspaceRunUpdate.model_validate({field_name: "protected"})


def test_workspace_run_update_accepts_only_safe_metadata_fields():
    payload = WorkspaceRunUpdate.model_validate(
        {"title": "Safe title", "scopeLocked": True, "pinned": False, "metadata": {"scopeLocked": False}}
    )

    assert payload.title == "Safe title"
    assert payload.scope_locked is True
    assert payload.pinned is False
    assert payload.metadata is not None
    assert payload.metadata.scope_locked is False

    for field_name in ("status", "flowId", "createdBy", "tenantId", "sourceFlowId", "virtualFlowId"):
        with pytest.raises(ValidationError):
            WorkspaceRunUpdate.model_validate({"metadata": {field_name: "protected"}})


def test_workspace_run_message_read_serializes_message_fields_with_aliases():
    message_id = uuid4()
    payload = WorkspaceRunMessageRead(
        id=message_id,
        session_id="workspace-run-1",
        timestamp="2026-01-01T00:00:00Z",
        sender="User",
        sender_name="Ada",
        text="Run this workspace task",
        files=["workspace-file.txt"],
        error=True,
        edit=False,
        content_blocks=[{"title": "Agent Steps", "contents": []}],
    ).model_dump(by_alias=True)

    assert payload["id"] == message_id
    assert payload["actor"] == "user"
    assert payload["sender"] == "User"
    assert payload["senderName"] == "Ada"
    assert payload["text"] == "Run this workspace task"
    assert payload["files"] == ["workspace-file.txt"]
    assert payload["error"] is True
    assert payload["edit"] is False
    assert payload["contentBlocks"] == [{"title": "Agent Steps", "contents": []}]


def test_workspace_run_message_read_accepts_camel_case_aliases():
    payload = WorkspaceRunMessageRead.model_validate(
        {
            "id": uuid4(),
            "sessionId": "workspace-run-1",
            "timestamp": "2026-01-01T00:00:00Z",
            "actor": "assistant",
            "sender": "Assistant",
            "senderName": "Workspace Agent",
            "text": "Done",
            "contentBlocks": [{"title": "Summary", "contents": []}],
        }
    )

    assert payload.sender_name == "Workspace Agent"
    assert payload.content_blocks == [{"title": "Summary", "contents": []}]


def test_workspace_run_message_create_rejects_unknown_fields_and_validates_text():
    with pytest.raises(ValidationError):
        WorkspaceRunMessageCreate.model_validate({"text": "hello", "unknownField": "nope"})

    with pytest.raises(ValidationError):
        WorkspaceRunMessageCreate.model_validate({"text": "   "})

    with pytest.raises(ValidationError):
        WorkspaceRunMessageCreate.model_validate({"text": "x" * 10_001})


def test_workspace_run_message_create_accepts_optional_metadata_aliases_and_defaults_files():
    evidence_scope_id = uuid4()
    payload = WorkspaceRunMessageCreate.model_validate(
        {
            "text": "Investigate this",
            "evidenceScopeId": str(evidence_scope_id),
            "agentName": "finance_sql_agent",
        }
    )

    assert payload.text == "Investigate this"
    assert payload.files == []
    assert payload.evidence_scope_id == evidence_scope_id
    assert payload.agent_name == "finance_sql_agent"


def test_workspace_run_message_create_accepts_session_display_title_generation_alias():
    payload = WorkspaceRunMessageCreate.model_validate(
        {
            "text": "Investigate this",
            "sessionDisplayTitleGeneration": {
                "enabled": True,
                "provider": "openai",
                "name": "gpt-4.1-mini",
            },
        }
    )

    assert payload.session_display_title_generation is not None
    assert payload.session_display_title_generation.enabled is True
    assert payload.session_display_title_generation.provider == "openai"
    assert payload.session_display_title_generation.name == "gpt-4.1-mini"


def test_workspace_run_message_create_allows_missing_title_generation_provider_and_name():
    payload = WorkspaceRunMessageCreate.model_validate(
        {
            "text": "Investigate this",
            "sessionDisplayTitleGeneration": {
                "enabled": True,
            },
        }
    )

    assert payload.session_display_title_generation is not None
    assert payload.session_display_title_generation.enabled is True
    assert payload.session_display_title_generation.provider is None
    assert payload.session_display_title_generation.name is None


def test_workspace_run_message_create_validates_title_generation_model_fields():
    payload = WorkspaceRunMessageCreate.model_validate(
        {
            "text": "Investigate this",
            "sessionDisplayTitleGeneration": {
                "enabled": True,
                "provider": "  ",
                "name": "  gpt-4.1-mini  ",
            },
        }
    )

    assert payload.session_display_title_generation is not None
    assert payload.session_display_title_generation.provider == ""
    assert payload.session_display_title_generation.name == "gpt-4.1-mini"

    with pytest.raises(ValidationError):
        WorkspaceRunMessageCreate.model_validate(
            {
                "text": "Investigate this",
                "sessionDisplayTitleGeneration": {
                    "enabled": True,
                    "provider": "p" * 256,
                },
            }
        )

    with pytest.raises(ValidationError):
        WorkspaceRunMessageCreate.model_validate(
            {
                "text": "Investigate this",
                "sessionDisplayTitleGeneration": {
                    "enabled": True,
                    "name": "n" * 256,
                },
            }
        )


def test_workspace_run_message_create_response_matches_read_payload_shape():
    response = WorkspaceRunMessageCreateResponse(
        id=uuid4(),
        session_id="workspace-run-1",
        timestamp="2026-01-01T00:00:00Z",
        sender="Assistant",
        sender_name="Workspace Agent",
        text="Created",
    )

    assert response.actor == "assistant"
    assert response.files == []
    assert response.error is False
    assert response.edit is False


def test_workspace_run_stream_event_serializes_event_data_with_aliases():
    payload = WorkspaceRunStreamEvent(
        event="workspace.run.event",
        data={"runId": str(uuid4()), "summary": "Stage completed"},
    ).model_dump(by_alias=True)

    assert payload["event"] == "workspace.run.event"
    assert "runId" in payload["data"]
    assert payload["data"]["summary"] == "Stage completed"


def test_workspace_run_create_accepts_session_id_alias_and_preserves_existing_fields():
    payload = WorkspaceRunCreate.model_validate(
        {
            "title": "Run with session",
            "initialMessage": "Start here",
            "sessionId": "  session_123-abc.def:456  ",
            "tenantId": "tenant-1",
            "environment": "dev",
            "scope": "global",
            "files": ["file-1"],
            "evidenceScopeId": "123e4567-e89b-12d3-a456-426614174000",
            "agentName": "finance_sql_agent",
        }
    )

    assert payload.title == "Run with session"
    assert payload.initial_message == "Start here"
    assert payload.session_id == "session_123-abc.def:456"
    assert payload.tenant_id == "tenant-1"
    assert payload.environment == "dev"
    assert payload.scope == "global"
    assert payload.files == ["file-1"]
    assert str(payload.evidence_scope_id) == "123e4567-e89b-12d3-a456-426614174000"
    assert payload.agent_name == "finance_sql_agent"

    serialized = payload.model_dump(by_alias=True)
    assert serialized["initialMessage"] == "Start here"
    assert serialized["sessionId"] == "session_123-abc.def:456"
    assert serialized["tenantId"] == "tenant-1"
    assert serialized["evidenceScopeId"] == payload.evidence_scope_id
    assert serialized["agentName"] == "finance_sql_agent"


def test_workspace_run_create_rejects_invalid_session_id_values():
    for session_id in ("   ", "x" * 256, "session/id", "session id", "session@id"):
        with pytest.raises(ValidationError):
            WorkspaceRunCreate.model_validate({"sessionId": session_id})

    with pytest.raises(ValidationError):
        WorkspaceRunCreate.model_validate({"title": "Run", "unknownField": "nope"})


def test_workspace_run_branch_create_accepts_camel_case_and_rejects_unknown_fields():
    message_id = uuid4()
    payload = WorkspaceRunBranchCreate.model_validate(
        {
            "title": "Branched run",
            "fromMessageId": str(message_id),
            "copyEvidenceScope": True,
            "copyMemoryScope": True,
            "copyToolChoices": True,
            "initialMessage": "Continue safely",
        }
    )

    assert payload.from_message_id == message_id
    assert payload.copy_evidence_scope is True
    assert payload.copy_memory_scope is True
    assert payload.copy_tool_choices is True
    assert payload.initial_message == "Continue safely"

    with pytest.raises(ValidationError):
        WorkspaceRunBranchCreate.model_validate({"tenantId": "client-controlled"})

    with pytest.raises(ValidationError):
        WorkspaceRunBranchCreate.model_validate({"initialMessage": "x" * 10_001})


def test_workspace_memory_phase_6_schemas_use_frontend_aliases_and_validate_rollback_reason():
    from langflow.services.workspace.schemas import (
        WorkspaceMemoryExportMetadata,
        WorkspaceMemoryExportResponse,
        WorkspaceMemoryLedgerEntryRead,
        WorkspaceMemoryLedgerResponse,
        WorkspaceMemoryRollbackRequest,
    )

    entry_id = uuid4()
    trace_event_id = uuid4()
    entry = WorkspaceMemoryLedgerEntryRead(
        id=entry_id,
        scope="session",
        operation="rollback",
        key="preferred_currency",
        value=None,
        redacted_value="[REDACTED]",
        reason="User requested rollback",
        expires_at="2026-01-02T00:00:00Z",
        rollback_allowed=False,
        created_at="2026-01-01T00:00:00Z",
        trace_event_id=trace_event_id,
    )

    payload = WorkspaceMemoryLedgerResponse(items=[entry]).model_dump(by_alias=True)

    assert payload["items"][0]["id"] == entry_id
    assert payload["items"][0]["redactedValue"] == "[REDACTED]"
    assert payload["items"][0]["expiry"].isoformat().startswith("2026-01-02T00:00:00")
    assert "expiresAt" not in payload["items"][0]
    assert payload["items"][0]["rollbackAllowed"] is False
    assert payload["items"][0]["traceEventId"] == trace_event_id

    export_payload = WorkspaceMemoryExportResponse(
        metadata=WorkspaceMemoryExportMetadata(
            generated_at="2026-01-01T00:00:00Z",
            entry_count=1,
            included_fields=["id", "scope", "key", "redactedValue"],
        ),
        items=[entry],
    ).model_dump(by_alias=True)
    assert export_payload["metadata"]["sanitized"] is True
    assert export_payload["metadata"]["entryCount"] == 1
    assert export_payload["items"][0]["value"] is None

    assert WorkspaceMemoryRollbackRequest.model_validate({"reason": "  undo accidental write  "}).reason == (
        "undo accidental write"
    )
    with pytest.raises(ValidationError):
        WorkspaceMemoryRollbackRequest.model_validate({"reason": "   "})
    with pytest.raises(ValidationError):
        WorkspaceMemoryRollbackRequest.model_validate({"reason": "x" * 10_001})


def test_workspace_ops_phase_6_schemas_return_metric_status_directly():
    from langflow.services.workspace.schemas import (
        WorkspaceLatencySample,
        WorkspaceOpsEvalMetric,
        WorkspaceOpsResponse,
        WorkspaceOpsSignal,
        WorkspaceRegressionWatch,
    )

    payload = WorkspaceOpsResponse(
        eval_metrics=[WorkspaceOpsEvalMetric(id="ops-1", name="tone.formal", score=0.91, threshold=0.8, status="pass")],
        signals=[WorkspaceOpsSignal(id="sig-1", label="Loop detector", value="quiet", tone="success")],
        latency_samples=[WorkspaceLatencySample(timestamp="14:22:08", p50_ms=210, p95_ms=370)],
        regression_watch=WorkspaceRegressionWatch(open_count=3, trend_points=[34, 30, 28, 24, 19, 12, 8]),
    ).model_dump(by_alias=True)

    assert payload["evalMetrics"][0] == {
        "id": "ops-1",
        "name": "tone.formal",
        "score": 0.91,
        "threshold": 0.8,
        "status": "pass",
    }
    assert payload["signals"][0]["tone"] == "success"
    assert payload["latencySamples"][0] == {"timestamp": "14:22:08", "p50Ms": 210.0, "p95Ms": 370.0}
    assert payload["regressionWatch"]["openCount"] == 3
