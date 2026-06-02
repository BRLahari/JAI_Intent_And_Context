from uuid import uuid4

import pytest
from langflow.services.workspace.schemas import (
    WorkspaceRunBranchCreate,
    WorkspaceRunDetail,
    WorkspaceRunDisplayInfo,
    WorkspaceRunMessageCreate,
    WorkspaceRunMessageCreateResponse,
    WorkspaceRunMessageRead,
    WorkspaceRunStatus,
    WorkspaceRunStreamEvent,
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
    assert payload["unreadNotificationsCount"] == 0
    assert payload["runHeaderChipValues"] == {"runId": "—", "path": "—"}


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
