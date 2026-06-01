from uuid import uuid4

from langflow.services.workspace.schemas import WorkspaceRunDetail, WorkspaceRunDisplayInfo, WorkspaceRunStatus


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
