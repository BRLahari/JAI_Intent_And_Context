"""Workspace API surface for Agent Workspace endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from langflow.api.utils import CurrentActiveUser, DbSession
from langflow.services.workspace.schemas import (
    WorkspaceRunCreate,
    WorkspaceRunDetail,
    WorkspaceRunListResponse,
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
