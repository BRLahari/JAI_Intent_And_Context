"""Embedding access for the answer cache.

Deliberately a thin wrapper. ``KBIngestionHelper.build_embeddings`` already resolves the
provider class, parameter mapping, and credential for a given model, and it is what
knowledge-base retrieval uses — routing through it means the cache cannot drift into a
second, subtly different embedding path.

Embedding a question costs roughly a thousandth of what answering it costs, so this is
the one place the cache is allowed to spend tokens.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from lfx.log.logger import logger

if TYPE_CHECKING:
    from langflow.services.database.models.user.model import User


async def build_query_embedding(text: str, model: str, user: User | None) -> tuple[list[float] | None, str | None]:
    """Embed ``text``, returning ``(vector, model)`` or ``(None, None)`` on any failure.

    Never raises: a cache lookup that cannot embed simply degrades to the exact-match
    tier, which must not disturb the run it is sitting in front of.
    """
    if not text.strip() or user is None:
        return None, None

    # Imported lazily — the KB helpers pull in the component system, which cycles back
    # through service registration at import time.
    from langflow.api.utils.kb_helpers import KBIngestionHelper
    from langflow.services.memory_base.embedding_helpers import infer_embedding_provider

    try:
        provider = infer_embedding_provider(model)
        embeddings = await KBIngestionHelper.build_embeddings(provider, model, user)
        vector = await embeddings.aembed_query(text)
    except Exception as exc:  # noqa: BLE001
        await logger.adebug(f"Answer cache could not embed question: {exc!s}")
        return None, None

    if not vector:
        return None, None
    return list(vector), model
