"""Workspace API surface for future Agent Workspace endpoints."""

from fastapi import APIRouter

router = APIRouter(prefix="/workspace", tags=["Workspace"])


@router.get("", include_in_schema=False)
def workspace_import_health() -> dict[str, str]:
    """Lightweight registration check until business endpoints are added."""
    return {"status": "ok"}
