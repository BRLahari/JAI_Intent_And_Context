"""Workspace API surface for Agent Workspace endpoints."""

from uuid import UUID

from fastapi import APIRouter

from langflow.api.utils import CurrentActiveUser, DbSession
from langflow.services.workspace.schemas import WorkspaceRunDetail
from langflow.services.workspace.service import WorkspaceRunService

router = APIRouter(prefix="/workspace", tags=["Workspace"])


@router.get("", include_in_schema=False)
def workspace_import_health(_current_user: CurrentActiveUser) -> dict[str, str]:
    """Authenticated registration check until business endpoints are added."""
    return {"status": "ok"}


@router.get("/runs/{run_id}", response_model=WorkspaceRunDetail)  # noqa: FAST001
async def get_workspace_run_detail(
    session: DbSession,
    current_user: CurrentActiveUser,
    run_id: UUID,
) -> WorkspaceRunDetail:
    """Return a workspace run detail payload for a run owned by the current user."""
    return await WorkspaceRunService.get_run_detail(session, current_user, run_id)
