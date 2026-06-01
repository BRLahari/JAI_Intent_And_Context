"""Workspace API surface for future Agent Workspace endpoints."""

from fastapi import APIRouter

from langflow.api.utils import CurrentActiveUser

router = APIRouter(prefix="/workspace", tags=["Workspace"])


@router.get("", include_in_schema=False)
def workspace_import_health(_current_user: CurrentActiveUser) -> dict[str, str]:
    """Authenticated registration check until business endpoints are added."""
    return {"status": "ok"}
