"""Workspace run attachment storage helpers."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from uuid import UUID


class WorkspaceAttachmentStorageService(Protocol):
    """Storage service subset needed for workspace attachments."""

    async def save_file(self, flow_id: str, file_name: str, data: bytes, *, append: bool = False) -> None:
        """Persist file bytes under a flow-scoped name."""
        ...


@dataclass(frozen=True)
class WorkspaceAttachmentStorageResult:
    """Result returned after storing a workspace run attachment."""

    uri: str
    metadata: dict[str, str] = field(default_factory=dict)


_UNSAFE_FILENAME_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def sanitize_workspace_attachment_filename(filename: str | None, content: bytes) -> str:
    """Return a display/storage-safe basename for workspace attachment uploads."""
    fallback = hashlib.sha256(content).hexdigest()
    candidate = (filename or fallback).replace("\\", "/").split("/")[-1]
    safe_filename = _UNSAFE_FILENAME_CHARS.sub("", candidate).strip().strip(".")
    return safe_filename or fallback


class WorkspaceAttachmentStorageAdapter:
    """Minimal adapter around Langflow storage for workspace run attachments."""

    def __init__(self, storage_service: WorkspaceAttachmentStorageService) -> None:
        self._storage_service = storage_service

    async def save_attachment(
        self,
        *,
        flow_id: UUID,
        run_id: UUID | None = None,
        filename: str | None,
        content: bytes,
    ) -> WorkspaceAttachmentStorageResult:
        """Store attachment bytes and return a stable storage URI plus metadata."""
        safe_filename = sanitize_workspace_attachment_filename(filename, content)
        timestamp = datetime.now(tz=timezone.utc).astimezone().strftime("%Y-%m-%d_%H-%M-%S")
        prefix = f"workspace-run-{run_id}" if run_id is not None else "workspace-shared-upload"
        stored_name = f"{prefix}-{timestamp}_{safe_filename}"
        flow_id_str = str(flow_id)
        await self._storage_service.save_file(flow_id=flow_id_str, file_name=stored_name, data=content)
        return WorkspaceAttachmentStorageResult(
            uri=f"{flow_id_str}/{stored_name}",
            metadata={
                "flow_id": flow_id_str,
                "stored_name": stored_name,
                "original_filename": safe_filename,
                "storage_service": type(self._storage_service).__name__,
            },
        )
