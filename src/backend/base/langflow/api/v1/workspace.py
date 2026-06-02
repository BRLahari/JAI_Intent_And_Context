"""Workspace API surface for Agent Workspace endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, UploadFile
from fastapi.responses import StreamingResponse

from langflow.api.utils import CurrentActiveUser, DbSession
from langflow.services.workspace.schemas import (
    WorkspaceRunAttachmentRead,
    WorkspaceRunCreate,
    WorkspaceRunDetail,
    WorkspaceRunListResponse,
    WorkspaceRunMessageCreate,
    WorkspaceRunMessageCreateResponse,
    WorkspaceRunMessageListResponse,
    WorkspaceRunSummary,
    WorkspaceRunUpdate,
)
from langflow.services.workspace.service import WorkspaceRunService

router = APIRouter(prefix="/workspace", tags=["Workspace"])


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


@router.post("/flows/{flow_id}/runs", response_model=WorkspaceRunSummary)  # noqa: FAST001
async def create_workspace_run(
    session: DbSession,
    current_user: CurrentActiveUser,
    flow_id: UUID,
    payload: WorkspaceRunCreate,
) -> WorkspaceRunSummary:
    """Create a run for a flow owned by the current user."""
    return await WorkspaceRunService.create_run(session, current_user, flow_id, payload)


@router.patch("/runs/{run_id}", response_model=WorkspaceRunSummary)  # noqa: FAST001
async def update_workspace_run(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
    payload: WorkspaceRunUpdate,
) -> WorkspaceRunSummary:
    """Update a workspace run owned by the current user."""
    return await WorkspaceRunService.update_run(session, current_user, run_id, payload)


@router.get("/runs/{run_id}", response_model=WorkspaceRunDetail)  # noqa: FAST001
async def get_workspace_run_detail(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
) -> WorkspaceRunDetail:
    """Return a workspace run detail payload for a run owned by the current user."""
    return await WorkspaceRunService.get_run_detail(session, current_user, run_id)


@router.get("/runs/{run_id}/messages", response_model=WorkspaceRunMessageListResponse)  # noqa: FAST001
async def list_workspace_run_messages(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
    order_by: str | None = "timestamp",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: str | None = None,
) -> WorkspaceRunMessageListResponse:
    """Return messages for a workspace run owned by the current user."""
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
    """Persist a user message for a workspace run owned by the current user."""
    return await WorkspaceRunService.send_run_message(session, current_user, run_id, payload)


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


@router.post("/runs/{run_id}/attachments", response_model=WorkspaceRunAttachmentRead)  # noqa: FAST001
async def attach_workspace_run_attachment(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
    upload_file: Annotated[UploadFile, File(alias="file")],
    purpose: Annotated[str | None, Form(max_length=255)] = None,
    evidence_scope_id: Annotated[UUID | None, Form()] = None,
) -> WorkspaceRunAttachmentRead:
    """Attach an uploaded file to a workspace run owned by the current user."""
    return await _attach_workspace_run_upload(
        session=session,
        current_user=current_user,
        run_id=run_id,
        upload_file=upload_file,
        purpose=purpose,
        evidence_scope_id=evidence_scope_id,
    )


@router.post("/runs/{run_id}/files", response_model=WorkspaceRunAttachmentRead)  # noqa: FAST001
async def attach_workspace_run_file(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
    upload_file: Annotated[UploadFile, File(alias="file")],
    purpose: Annotated[str | None, Form(max_length=255)] = None,
    evidence_scope_id: Annotated[UUID | None, Form()] = None,
) -> WorkspaceRunAttachmentRead:
    """Attach an uploaded file to a workspace run owned by the current user."""
    return await _attach_workspace_run_upload(
        session=session,
        current_user=current_user,
        run_id=run_id,
        upload_file=upload_file,
        purpose=purpose,
        evidence_scope_id=evidence_scope_id,
    )


@router.get("/runs/{run_id}/events/stream")
async def stream_workspace_run_events(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
) -> StreamingResponse:
    """Stream sanitized workspace run events for a run owned by the current user."""
    await WorkspaceRunService.verify_owned_run_access(session, current_user, run_id)
    return StreamingResponse(
        WorkspaceRunService.stream_run_events(session, current_user, run_id),
        media_type="text/event-stream",
    )
