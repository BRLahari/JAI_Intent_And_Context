"""Freshness probe for knowledge bases read by a flow.

A knowledge base is a Chroma collection on disk. Its change signal is the number of
chunks it holds plus the newest ingest timestamp its metadata records — both cheap to
read and both guaranteed to move when documents are added, re-ingested, or purged.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from lfx.log.logger import logger

if TYPE_CHECKING:
    from langflow.services.database.models.user.model import User

    from .base import SourceRef

_PROBE_TIMEOUT_SECONDS = 5.0


def _read_kb_signal_sync(kb_username: str, kb_name: str) -> str | None:
    """Read chunk count and last-ingest marker from the KB directory.

    KB helpers are imported lazily: importing them at module scope pulls the whole
    component system in through ``lfx.base.data``, which cycles back into this package
    during service registration.
    """
    from langflow.api.utils.kb_helpers import KBAnalysisHelper, KBStorageHelper
    from langflow.services.memory_base.kb_path_helpers import validate_kb_path

    kb_root = KBStorageHelper.get_root_path()
    if not kb_root:
        return None

    kb_path = kb_root / kb_username / kb_name
    # The KB name is derived from user-supplied evidence, so the traversal guard is
    # not optional here.
    validate_kb_path(kb_root, kb_path)
    if not kb_path.exists():
        return None

    metadata = KBAnalysisHelper.get_metadata(kb_path, fast=True) or {}
    chunks = metadata.get("chunk_count") or metadata.get("chunks") or 0
    updated = metadata.get("updated_at") or metadata.get("last_ingested_at") or ""
    words = metadata.get("word_count") or 0
    return f"chunks={chunks};words={words};updated={updated}"


class KnowledgeBaseFreshnessProbe:
    """Reports whether a knowledge base has been re-ingested or changed size."""

    source_types = ("knowledge_base",)

    async def current_version(self, ref: SourceRef, *, user: User | None = None) -> str | None:
        from langflow.services.memory_base.kb_path_helpers import (
            resolve_kb_username_by_user_id,
            sanitize_kb_name,
        )

        raw_name = str(ref.metadata.get("knowledgeBase") or ref.resource_id or "").strip()
        if not raw_name or user is None:
            return None

        kb_name = sanitize_kb_name(raw_name)
        try:
            kb_username = await resolve_kb_username_by_user_id(user.id)
            return await asyncio.wait_for(
                asyncio.to_thread(_read_kb_signal_sync, kb_username, kb_name),
                timeout=_PROBE_TIMEOUT_SECONDS,
            )
        except TimeoutError:
            await logger.adebug(f"Answer cache KB freshness probe timed out for {kb_name}")
            return None
        except (OSError, ValueError) as exc:
            await logger.adebug(f"Answer cache KB freshness probe failed for {kb_name}: {exc!s}")
            return None
