"""Workspace API surface for Agent Workspace endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from sse_starlette.sse import EventSourceResponse

from langflow.api.utils import CurrentActiveUser, DbSession
from langflow.services.deps import get_settings_service
from langflow.services.workspace.schemas import (
    WorkspaceApprovalRequestListResponse,
    WorkspaceApprovalRequestRead,
    WorkspaceApprovalRequestResolve,
    WorkspaceEvidenceScopeListResponse,
    WorkspaceMemoryRollbackRequest,
    WorkspaceMemoryRollbackResponse,
    WorkspaceRunAttachmentRead,
    WorkspaceRunBranchCreate,
    WorkspaceRunCancelRequest,
    WorkspaceRunCancelResponse,
    WorkspaceRunCreate,
    WorkspaceRunDetail,
    WorkspaceRunEventListResponse,
    WorkspaceRunEvidenceResponse,
    WorkspaceRunGuardrailsResponse,
    WorkspaceRunListResponse,
    WorkspaceRunMemoryExportResponse,
    WorkspaceRunMemoryResponse,
    WorkspaceRunMessageCreate,
    WorkspaceRunMessageCreateResponse,
    WorkspaceRunMessageListResponse,
    WorkspaceRunOpsResponse,
    WorkspaceRunSummary,
    WorkspaceRunTopBarResponse,
    WorkspaceRunUpdate,
    WorkspaceSessionListItem,
    WorkspaceSessionListResponse,
    WorkspaceSessionRenameRequest,
    WorkspaceTraceResponse,
    WorkspaceTraceSummaryResponse,
    WorkspaceUserUsageWindowResponse,
)
from langflow.services.workspace.service import WorkspaceRunService

router = APIRouter(prefix="/workspace", tags=["Workspace"])


def _request_has_explicit_workspace_identity(request: Request) -> bool:
    """Return whether the caller presented credentials that are not AUTO_LOGIN fallback.

    Shared Agent Workspace persistence intentionally ignores the public
    ``client_id`` cookie used by unauthenticated public-flow builds. A browser
    visitor running with AUTO_LOGIN but without a bearer token, auth cookie, or
    API key must keep public Agent Workspace state local/ephemeral until a real
    authenticated identity exists.
    """
    authorization = request.headers.get("Authorization")
    has_bearer_token = bool(authorization and authorization.lower().startswith("bearer ") and authorization[7:].strip())
    return any(
        (
            has_bearer_token,
            request.cookies.get("access_token_lf"),
            request.headers.get("x-api-key"),
            request.query_params.get("x-api-key"),
        )
    )


def _require_shared_workspace_identity(request: Request) -> None:
    """Reject AUTO_LOGIN fallback identities for shared workspace persistence.

    Public Agent Workspace builds may use ``client_id`` for transient local UI
    continuity, but server-side shared workspace runs/sessions are stored only
    in a server-derived per-user namespace. Until the caller presents a real
    authenticated identity, public Agent Workspace persistence remains
    local/ephemeral and no server-side shared workspace state is written or
    listed.
    """
    if get_settings_service().auth_settings.AUTO_LOGIN and not _request_has_explicit_workspace_identity(request):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Authentication required")


@router.get("", include_in_schema=False)
def workspace_import_health(_current_user: CurrentActiveUser) -> dict[str, str]:
    """Authenticated registration check until business endpoints are added."""
    return {"status": "ok"}


@router.get("/flows/{flow_id}/runs", response_model=WorkspaceRunListResponse)  # noqa: FAST001
async def list_workspace_runs(
    session: DbSession,
    current_user: CurrentActiveUser,
    flow_id: UUID,
    q: str | None = None,
    status: Annotated[list[str] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> WorkspaceRunListResponse:
    """Return runs for a flow owned by the current user.

    The app middleware splits comma-separated query parameters into repeated values,
    so accept a list here and normalize it back to the service-level
    comma-separated status filter contract.
    """
    return await WorkspaceRunService.list_runs(
        session=session,
        current_user=current_user,
        flow_id=flow_id,
        q=q,
        status=",".join(status) if status else None,
        limit=limit,
        cursor=cursor,
    )


@router.get("/shared/flows/{source_flow_id}/sessions", response_model=WorkspaceSessionListResponse)  # noqa: FAST001
async def list_shared_workspace_sessions(
    request: Request,
    session: DbSession,
    current_user: CurrentActiveUser,
    source_flow_id: UUID,
    q: str | None = None,
    status: Annotated[list[str] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> WorkspaceSessionListResponse:
    """Return sessions for a public shared source flow scoped to the current real authenticated user."""
    _require_shared_workspace_identity(request)
    virtual_flow_id = await WorkspaceRunService.shared_workspace_flow_id_for_source(
        session, current_user, source_flow_id
    )
    return await WorkspaceRunService.list_shared_sessions(
        session=session,
        current_user=current_user,
        source_flow_id=source_flow_id,
        virtual_flow_id=virtual_flow_id,
        q=q,
        status=",".join(status) if status else None,
        limit=limit,
        cursor=cursor,
    )


@router.get("/flows/{flow_id}/sessions", response_model=WorkspaceSessionListResponse)  # noqa: FAST001
async def list_workspace_sessions(
    session: DbSession,
    current_user: CurrentActiveUser,
    flow_id: UUID,
    q: str | None = None,
    status: Annotated[list[str] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> WorkspaceSessionListResponse:
    """Return sessions for a flow owned by the current user."""
    return await WorkspaceRunService.list_sessions(
        session=session,
        current_user=current_user,
        flow_id=flow_id,
        q=q,
        status=",".join(status) if status else None,
        limit=limit,
        cursor=cursor,
    )


@router.get("/shared/flows/{source_flow_id}/usage/window", response_model=WorkspaceUserUsageWindowResponse)  # noqa: FAST001
async def get_shared_workspace_usage_window(
    request: Request,
    session: DbSession,
    current_user: CurrentActiveUser,
    source_flow_id: UUID,
    window_hours: Annotated[int, Query(ge=1, le=168)] = 24,
    window_minutes: Annotated[int | None, Query(ge=1, le=10080)] = None,
) -> WorkspaceUserUsageWindowResponse:
    """Return current-user shared Agent Workspace usage for a rolling UTC window."""
    _require_shared_workspace_identity(request)
    return await WorkspaceRunService.get_user_usage_window(
        session=session,
        current_user=current_user,
        source_flow_id=source_flow_id,
        window_hours=window_hours,
        window_minutes=window_minutes,
    )


@router.get("/usage/window", response_model=WorkspaceUserUsageWindowResponse)  # noqa: FAST001
async def get_workspace_usage_window(
    session: DbSession,
    current_user: CurrentActiveUser,
    flow_id: Annotated[UUID | None, Query()] = None,
    window_hours: Annotated[int, Query(ge=1, le=168)] = 24,
    window_minutes: Annotated[int | None, Query(ge=1, le=10080)] = None,
) -> WorkspaceUserUsageWindowResponse:
    """Return current-user Agent Workspace usage for a rolling UTC window."""
    return await WorkspaceRunService.get_user_usage_window(
        session=session,
        current_user=current_user,
        flow_id=flow_id,
        window_hours=window_hours,
        window_minutes=window_minutes,
    )


@router.get("/usage", response_model=WorkspaceUserUsageWindowResponse, include_in_schema=False)  # noqa: FAST001
async def get_workspace_usage_window_legacy(
    session: DbSession,
    current_user: CurrentActiveUser,
    window_hours: Annotated[int, Query(ge=1, le=168)] = 24,
) -> WorkspaceUserUsageWindowResponse:
    """Return current-user Agent Workspace usage for legacy clients."""
    return await WorkspaceRunService.get_user_usage_window(
        session=session,
        current_user=current_user,
        window_hours=window_hours,
    )


@router.get("/flows/{flow_id}/usage", response_model=WorkspaceUserUsageWindowResponse, include_in_schema=False)  # noqa: FAST001
async def get_workspace_flow_usage_window_legacy(
    session: DbSession,
    current_user: CurrentActiveUser,
    flow_id: UUID,
    window_hours: Annotated[int, Query(ge=1, le=168)] = 24,
) -> WorkspaceUserUsageWindowResponse:
    """Return current-user Agent Workspace usage for an owned flow for legacy clients."""
    return await WorkspaceRunService.get_user_usage_window(
        session=session,
        current_user=current_user,
        flow_id=flow_id,
        window_hours=window_hours,
    )


@router.get(
    "/shared/flows/{source_flow_id}/usage",
    response_model=WorkspaceUserUsageWindowResponse,  # noqa: FAST001
    include_in_schema=False,
)
async def get_shared_workspace_flow_usage_window_legacy(
    request: Request,
    session: DbSession,
    current_user: CurrentActiveUser,
    source_flow_id: UUID,
    window_hours: Annotated[int, Query(ge=1, le=168)] = 24,
) -> WorkspaceUserUsageWindowResponse:
    """Return current-user shared Agent Workspace usage for legacy clients."""
    _require_shared_workspace_identity(request)
    return await WorkspaceRunService.get_user_usage_window(
        session=session,
        current_user=current_user,
        source_flow_id=source_flow_id,
        window_hours=window_hours,
    )


@router.patch(
    "/shared/flows/{source_flow_id}/sessions/{session_id}",
    summary="Rename an Agent Workspace session for a shared flow",
)
async def rename_shared_workspace_session(
    request: Request,
    session: DbSession,
    current_user: CurrentActiveUser,
    source_flow_id: UUID,
    session_id: str,
    payload: WorkspaceSessionRenameRequest,
) -> WorkspaceSessionListItem:
    """Rename a real authenticated user's workspace session for a public shared source flow."""
    _require_shared_workspace_identity(request)
    virtual_flow_id = await WorkspaceRunService.shared_workspace_flow_id_for_source(
        session, current_user, source_flow_id
    )
    return await WorkspaceRunService.rename_shared_session(
        session=session,
        current_user=current_user,
        source_flow_id=source_flow_id,
        virtual_flow_id=virtual_flow_id,
        session_id=session_id,
        payload=payload,
    )


@router.patch(
    "/flows/{flow_id}/sessions/{session_id}",
    summary="Rename an Agent Workspace session",
)
async def rename_workspace_session(
    session: DbSession,
    current_user: CurrentActiveUser,
    flow_id: UUID,
    session_id: str,
    payload: WorkspaceSessionRenameRequest,
) -> WorkspaceSessionListItem:
    """Rename a workspace session display title.

    Agent Workspace session IDs are stable identifiers used by runs and
    messages; ``sessionId`` is not changed by this endpoint. Only the
    user-visible ``title`` is mutable. The default session cannot be renamed.
    """
    return await WorkspaceRunService.rename_session(session, current_user, flow_id, session_id, payload)


@router.delete("/shared/flows/{source_flow_id}/sessions/{session_id}", status_code=204)
async def delete_shared_workspace_session(
    request: Request,
    session: DbSession,
    current_user: CurrentActiveUser,
    source_flow_id: UUID,
    session_id: str,
) -> Response:
    """Delete real authenticated user workspace session state for a public shared source flow."""
    _require_shared_workspace_identity(request)
    virtual_flow_id = await WorkspaceRunService.shared_workspace_flow_id_for_source(
        session, current_user, source_flow_id
    )
    await WorkspaceRunService.delete_shared_session(
        session=session,
        current_user=current_user,
        source_flow_id=source_flow_id,
        virtual_flow_id=virtual_flow_id,
        session_id=session_id,
    )
    return Response(status_code=204)


@router.delete("/flows/{flow_id}/sessions/{session_id}", status_code=204)
async def delete_workspace_session(
    session: DbSession,
    current_user: CurrentActiveUser,
    flow_id: UUID,
    session_id: str,
) -> Response:
    """Delete or archive user-visible state for a workspace session.

    Agent Workspace keeps session IDs stable. Deleting a non-default run-backed
    session archives owned runs so future session lists omit the stable
    ``sessionId``; deleting a message-only session removes the current user's
    owned messages. Deleting the default session clears owned visible state
    where possible while preserving the default item for future lists.
    """
    await WorkspaceRunService.delete_session(session, current_user, flow_id, session_id)
    return Response(status_code=204)


@router.post("/shared/flows/{source_flow_id}/runs", response_model=WorkspaceRunSummary)  # noqa: FAST001
async def create_shared_workspace_run(
    request: Request,
    session: DbSession,
    current_user: CurrentActiveUser,
    source_flow_id: UUID,
    payload: WorkspaceRunCreate,
) -> WorkspaceRunSummary:
    """Create a workspace run for a public shared source flow scoped to a real authenticated user."""
    _require_shared_workspace_identity(request)
    return await WorkspaceRunService.create_shared_run(
        session=session,
        current_user=current_user,
        source_flow_id=source_flow_id,
        payload=payload,
    )


@router.post("/flows/{flow_id}/runs", response_model=WorkspaceRunSummary)  # noqa: FAST001
async def create_workspace_run(
    session: DbSession,
    current_user: CurrentActiveUser,
    flow_id: UUID,
    payload: WorkspaceRunCreate,
) -> WorkspaceRunSummary:
    """Create a run for a flow owned by the current user."""
    return await WorkspaceRunService.create_run(session, current_user, flow_id, payload)


@router.post("/runs/{run_id}/branch", response_model=WorkspaceRunSummary)  # noqa: FAST001
async def branch_workspace_run(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
    payload: WorkspaceRunBranchCreate,
) -> WorkspaceRunSummary:
    """Create a child workspace run from a run owned by the current user."""
    return await WorkspaceRunService.branch_run(session, current_user, run_id, payload)


@router.post("/runs/{run_id}/cancel", response_model=WorkspaceRunCancelResponse)  # noqa: FAST001
async def cancel_workspace_run(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
    payload: WorkspaceRunCancelRequest,
) -> WorkspaceRunCancelResponse:
    """Cancel an owner/private or current-user shared workspace run."""
    return await WorkspaceRunService.cancel_run(session, current_user, run_id, payload)


@router.patch("/runs/{run_id}", response_model=WorkspaceRunSummary)  # noqa: FAST001
async def update_workspace_run(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
    payload: WorkspaceRunUpdate,
) -> WorkspaceRunSummary:
    """Update a workspace run owned by the current user."""
    return await WorkspaceRunService.update_run(session, current_user, run_id, payload)


@router.get("/runs/{run_id}/topbar", response_model=WorkspaceRunTopBarResponse)  # noqa: FAST001
async def get_workspace_run_topbar(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
) -> WorkspaceRunTopBarResponse:
    """Return the payload-free TopBar summary for an accessible workspace run."""
    return await WorkspaceRunService.get_run_topbar(session, current_user, run_id)


@router.get("/runs/{run_id}", response_model=WorkspaceRunDetail)  # noqa: FAST001
async def get_workspace_run_detail(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
) -> WorkspaceRunDetail:
    """Return a workspace run detail payload for an accessible workspace run."""
    return await WorkspaceRunService.get_run_detail(session, current_user, run_id)


@router.get("/runs/{run_id}/export", response_model=None)
async def export_workspace_run(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
    export_format: Annotated[str, Query(alias="format")] = "json",
    include_trace: Annotated[bool, Query()] = False,  # noqa: FBT002
    include_evidence: Annotated[bool, Query()] = True,  # noqa: FBT002
    include_memory: Annotated[bool, Query()] = False,  # noqa: FBT002
    include_ops: Annotated[bool, Query()] = True,  # noqa: FBT002
) -> dict | Response:
    """Export a workspace run using the frontend-safe structured export contract."""
    export = await WorkspaceRunService.export_run(
        session=session,
        current_user=current_user,
        run_id=run_id,
        format=export_format,
        include_trace=include_trace,
        include_evidence=include_evidence,
        include_memory=include_memory,
        include_ops=include_ops,
    )
    if isinstance(export, str):
        return Response(
            content=export,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename=workspace-run-{run_id}.md"},
        )
    return export.model_dump(mode="json", by_alias=True, exclude_none=True)


@router.get("/runs/{run_id}/memory", response_model=WorkspaceRunMemoryResponse)  # noqa: FAST001
async def get_workspace_run_memory(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
) -> WorkspaceRunMemoryResponse:
    """Return memory entries for an accessible workspace run."""
    return await WorkspaceRunService.get_run_memory(session, current_user, run_id)


@router.get("/runs/{run_id}/memory/export", response_model=WorkspaceRunMemoryExportResponse)  # noqa: FAST001
async def export_workspace_run_memory(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
    format: Annotated[str, Query(alias="format")] = "json",  # noqa: A002
) -> WorkspaceRunMemoryExportResponse:
    """Export memory entries for an accessible workspace run."""
    return await WorkspaceRunService.export_run_memory(session, current_user, run_id, format)


@router.post(
    "/runs/{run_id}/memory/{memory_entry_id}/rollback",
    response_model=WorkspaceMemoryRollbackResponse,  # noqa: FAST001
)
async def rollback_workspace_run_memory_entry(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
    memory_entry_id: UUID,
    payload: WorkspaceMemoryRollbackRequest,
) -> WorkspaceMemoryRollbackResponse:
    """Rollback a memory entry for an accessible workspace run."""
    return await WorkspaceRunService.rollback_memory_entry(session, current_user, run_id, memory_entry_id, payload)


@router.get("/runs/{run_id}/ops", response_model=WorkspaceRunOpsResponse)  # noqa: FAST001
async def get_workspace_run_ops(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
) -> WorkspaceRunOpsResponse:
    """Return ops metrics for an accessible workspace run."""
    return await WorkspaceRunService.get_run_ops(session, current_user, run_id)


@router.get("/runs/{run_id}/messages", response_model=WorkspaceRunMessageListResponse)  # noqa: FAST001
async def list_workspace_run_messages(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
    order_by: str | None = "timestamp",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: str | None = None,
) -> WorkspaceRunMessageListResponse:
    """Return messages for an accessible workspace run."""
    return await WorkspaceRunService.list_run_messages(
        session=session,
        current_user=current_user,
        run_id=run_id,
        order_by=order_by,
        limit=limit,
        cursor=cursor,
    )


@router.post("/runs/{run_id}/messages", response_model=WorkspaceRunMessageCreateResponse)  # noqa: FAST001
async def send_workspace_run_message(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
    payload: WorkspaceRunMessageCreate,
) -> WorkspaceRunMessageCreateResponse:
    """Persist a user message for an accessible workspace run."""
    return await WorkspaceRunService.send_run_message(session, current_user, run_id, payload)


@router.post("/runs/{run_id}/messages/stream")
async def stream_workspace_run_message(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
    payload: WorkspaceRunMessageCreate,
) -> EventSourceResponse:
    """Execute a workspace run message and stream workspace SSE envelopes."""
    return await WorkspaceRunService.stream_run_message_response(session, current_user, run_id, payload)


async def _attach_workspace_run_upload(
    *,
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
    upload_file: UploadFile,
    purpose: str | None,
    evidence_scope_id: UUID | None,
) -> WorkspaceRunAttachmentRead:
    return await WorkspaceRunService.attach_run_file(
        session=session,
        current_user=current_user,
        run_id=run_id,
        upload_file=upload_file,
        purpose=purpose,
        evidence_scope_id=evidence_scope_id,
    )


@router.get("/runs/{run_id}/approvals", response_model=WorkspaceApprovalRequestListResponse)  # noqa: FAST001
async def list_workspace_run_approvals(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
) -> WorkspaceApprovalRequestListResponse:
    """Return approvals for an accessible workspace run."""
    return await WorkspaceRunService.list_run_approvals(session, current_user, run_id)


@router.post("/approvals/{approval_id}/resolve", response_model=WorkspaceApprovalRequestRead)  # noqa: FAST001
async def resolve_workspace_approval(
    session: DbSession,
    current_user: CurrentActiveUser,
    approval_id: UUID,
    payload: WorkspaceApprovalRequestResolve,
) -> WorkspaceApprovalRequestRead:
    """Resolve an approval for an accessible workspace run."""
    return await WorkspaceRunService.resolve_approval(session, current_user, approval_id, payload)


@router.get("/runs/{run_id}/events", response_model=WorkspaceRunEventListResponse)  # noqa: FAST001
async def list_workspace_run_events(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
    level: Annotated[list[str] | None, Query()] = None,
    event_type: Annotated[list[str] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    cursor: Annotated[str | None, Query()] = None,
) -> WorkspaceRunEventListResponse:
    """Return paginated workspace run events for an accessible workspace run."""
    return await WorkspaceRunService.list_run_events(
        session=session,
        current_user=current_user,
        run_id=run_id,
        level=",".join(level) if level else None,
        event_type=",".join(event_type) if event_type else None,
        limit=limit,
        cursor=cursor,
    )


@router.get("/runs/{run_id}/trace/summary", response_model=WorkspaceTraceSummaryResponse)  # noqa: FAST001
async def get_workspace_run_trace_summary(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
) -> WorkspaceTraceSummaryResponse:
    """Return trace summary metadata for an accessible workspace run."""
    return await WorkspaceRunService.get_run_trace_summary(session, current_user, run_id)


@router.get("/runs/{run_id}/trace", response_model=WorkspaceTraceResponse)  # noqa: FAST001
async def get_workspace_run_trace(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
) -> WorkspaceTraceResponse:
    """Return trace metadata for an accessible workspace run."""
    return await WorkspaceRunService.get_run_trace(session, current_user, run_id)


@router.get("/runs/{run_id}/guardrails", response_model=WorkspaceRunGuardrailsResponse)  # noqa: FAST001
async def get_workspace_run_guardrails(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
) -> WorkspaceRunGuardrailsResponse:
    """Return guardrail data for an accessible workspace run."""
    return await WorkspaceRunService.get_run_guardrails(session, current_user, run_id)


@router.get("/runs/{run_id}/evidence", response_model=WorkspaceRunEvidenceResponse)  # noqa: FAST001
async def get_workspace_run_evidence(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
) -> WorkspaceRunEvidenceResponse:
    """Return evidence data for an accessible workspace run."""
    return await WorkspaceRunService.get_run_evidence(session, current_user, run_id)


@router.get("/evidence-scopes", response_model=WorkspaceEvidenceScopeListResponse)  # noqa: FAST001
async def list_workspace_evidence_scopes(
    session: DbSession,
    current_user: CurrentActiveUser,
    flow_id: Annotated[UUID | None, Query()] = None,
    tenant_id: Annotated[str | None, Query(max_length=255)] = None,
) -> WorkspaceEvidenceScopeListResponse:
    """Return evidence scopes available to the current user.

    ``tenant_id`` is only a server-validated filter; it never expands access.
    """
    return await WorkspaceRunService.list_evidence_scopes(session, current_user, flow_id, tenant_id)


@router.post("/shared/flows/{source_flow_id}/attachments", response_model=WorkspaceRunAttachmentRead)  # noqa: FAST001
async def attach_shared_workspace_attachment(
    request: Request,
    session: DbSession,
    current_user: CurrentActiveUser,
    source_flow_id: UUID,
    upload_file: Annotated[UploadFile, File(alias="file")],
    purpose: Annotated[str | None, Form(max_length=255)] = None,
    evidence_scope_id: Annotated[UUID | None, Form()] = None,
) -> WorkspaceRunAttachmentRead:
    """Upload a file into the authenticated user's shared-workspace namespace before a run exists."""
    _require_shared_workspace_identity(request)
    return await WorkspaceRunService.attach_shared_flow_file(
        session=session,
        current_user=current_user,
        source_flow_id=source_flow_id,
        upload_file=upload_file,
        purpose=purpose,
        evidence_scope_id=evidence_scope_id,
    )


@router.post("/runs/{run_id}/attachments", response_model=WorkspaceRunAttachmentRead)  # noqa: FAST001
async def attach_workspace_run_attachment(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
    upload_file: Annotated[UploadFile, File(alias="file")],
    purpose: Annotated[str | None, Form(max_length=255)] = None,
    evidence_scope_id: Annotated[UUID | None, Form()] = None,
) -> WorkspaceRunAttachmentRead:
    """Attach an uploaded file to an accessible workspace run."""
    return await _attach_workspace_run_upload(
        session=session,
        current_user=current_user,
        run_id=run_id,
        upload_file=upload_file,
        purpose=purpose,
        evidence_scope_id=evidence_scope_id,
    )


@router.get("/runs/{run_id}/events/stream")
@router.get("/runs/{run_id}/stream")
async def stream_workspace_run_events(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
) -> EventSourceResponse:
    """Stream sanitized workspace run events for an accessible workspace run."""
    return await WorkspaceRunService.stream_run_events_response(session, current_user, run_id)
