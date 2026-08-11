"""Qdrant-backed index of previously-asked questions.

Holds one point per cache entry: the question's embedding, plus a payload carrying the
entry id and its reuse scope. Every search is filtered on ``scope_key`` server-side, so
a question belonging to another scope is not merely ranked lower — it is never a
candidate at all.

Nothing here is allowed to break a run. Qdrant being down, slow, or absent degrades the
cache to its exact-match tier and is logged, never raised.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from lfx.log.logger import logger

if TYPE_CHECKING:
    from collections.abc import Sequence

COLLECTION_NAME = "workspace_answer_cache"
_DISTANCE = "Cosine"


@dataclass(frozen=True, slots=True)
class VectorMatch:
    """One nearest-neighbour candidate returned by the index."""

    entry_id: str
    score: float
    scope_key: str
    payload: dict[str, Any]


def _point_id(entry_id: str) -> str:
    """Qdrant point ids must be a UUID or unsigned int; entry ids already are UUIDs."""
    try:
        return str(uuid.UUID(str(entry_id)))
    except (TypeError, ValueError):
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"answer-cache/{entry_id}"))


class AnswerCacheVectorIndex:
    """Thin async wrapper over the Qdrant collection backing question lookup."""

    def __init__(self, url: str, api_key: str | None = None) -> None:
        self._url = url
        self._api_key = api_key
        self._client: Any = None
        self._ensured_dimension: int | None = None
        self._unavailable = False

    async def _get_client(self) -> Any:
        """Return a connected client, or ``None`` if Qdrant cannot be used."""
        if self._unavailable:
            return None
        if self._client is not None:
            return self._client
        try:
            from qdrant_client import AsyncQdrantClient
        except ImportError:
            await logger.awarning("Answer cache: qdrant-client is not installed; semantic tier disabled")
            self._unavailable = True
            return None
        try:
            self._client = AsyncQdrantClient(url=self._url, api_key=self._api_key)
        except Exception as exc:  # noqa: BLE001
            await logger.awarning(f"Answer cache: could not connect to Qdrant at {self._url}: {exc!s}")
            self._unavailable = True
            return None
        return self._client

    async def ensure_collection(self, dimension: int) -> bool:
        """Create the collection on first use. Returns False when Qdrant is unusable."""
        if self._ensured_dimension == dimension:
            return True
        client = await self._get_client()
        if client is None:
            return False

        from qdrant_client.http import models as qmodels

        try:
            exists = await client.collection_exists(COLLECTION_NAME)
            if exists:
                # A collection sized for a different embedding model makes every
                # search and upsert fail with a 400 forever, which looks like Qdrant
                # being broken rather than a dimension mismatch. Vectors from another
                # model are uncomparable anyway, so rebuild rather than limp on.
                info = await client.get_collection(COLLECTION_NAME)
                existing_size = info.config.params.vectors.size
                if existing_size != dimension:
                    await logger.awarning(
                        f"Answer cache: Qdrant collection '{COLLECTION_NAME}' has vector size "
                        f"{existing_size} but the embedding model produces {dimension}; "
                        "recreating it. Cached questions will be re-indexed on their next write."
                    )
                    await client.delete_collection(COLLECTION_NAME)
                    exists = False

            if not exists:
                await client.create_collection(
                    collection_name=COLLECTION_NAME,
                    vectors_config=qmodels.VectorParams(
                        size=dimension,
                        distance=qmodels.Distance.COSINE,
                    ),
                )
                # Scope is the security boundary, so it is indexed for exact filtering
                # rather than left to a post-filter over results.
                await client.create_payload_index(
                    collection_name=COLLECTION_NAME,
                    field_name="scope_key",
                    field_schema=qmodels.PayloadSchemaType.KEYWORD,
                )
        except Exception as exc:  # noqa: BLE001
            await logger.awarning(f"Answer cache: could not ensure Qdrant collection: {exc!s}")
            return False

        self._ensured_dimension = dimension
        return True

    async def upsert(
        self,
        *,
        entry_id: str,
        vector: Sequence[float],
        scope_key: str,
        payload: dict[str, Any] | None = None,
    ) -> bool:
        """Store or replace the point for ``entry_id``."""
        if not await self.ensure_collection(len(vector)):
            return False
        client = await self._get_client()
        if client is None:
            return False

        from qdrant_client.http import models as qmodels

        try:
            await client.upsert(
                collection_name=COLLECTION_NAME,
                points=[
                    qmodels.PointStruct(
                        id=_point_id(entry_id),
                        vector=list(vector),
                        payload={"entry_id": str(entry_id), "scope_key": scope_key, **(payload or {})},
                    )
                ],
            )
        except Exception as exc:  # noqa: BLE001
            await logger.awarning(f"Answer cache: Qdrant upsert failed: {exc!s}")
            return False
        return True

    async def search(
        self,
        *,
        vector: Sequence[float],
        scope_key: str,
        limit: int,
        score_threshold: float | None = None,
    ) -> list[VectorMatch]:
        """Return nearest questions **within ``scope_key`` only**.

        The scope filter is applied by Qdrant, not by this process. A caller cannot
        widen it by passing a different limit or threshold.
        """
        if not await self.ensure_collection(len(vector)):
            return []
        client = await self._get_client()
        if client is None:
            return []

        from qdrant_client.http import models as qmodels

        scope_filter = qmodels.Filter(
            must=[qmodels.FieldCondition(key="scope_key", match=qmodels.MatchValue(value=scope_key))]
        )
        try:
            response = await client.query_points(
                collection_name=COLLECTION_NAME,
                query=list(vector),
                query_filter=scope_filter,
                limit=max(1, limit),
                score_threshold=score_threshold,
                with_payload=True,
            )
            points = getattr(response, "points", response)
        except Exception as exc:  # noqa: BLE001
            await logger.awarning(f"Answer cache: Qdrant search failed: {exc!s}")
            return []

        matches: list[VectorMatch] = []
        for point in points or []:
            payload = dict(getattr(point, "payload", None) or {})
            entry_id = payload.get("entry_id")
            point_scope = payload.get("scope_key")
            # Belt and braces: never surface a point whose payload scope disagrees with
            # the requested one, even though the filter should have excluded it.
            if not entry_id or point_scope != scope_key:
                continue
            matches.append(
                VectorMatch(
                    entry_id=str(entry_id),
                    score=float(getattr(point, "score", 0.0) or 0.0),
                    scope_key=str(point_scope),
                    payload=payload,
                )
            )
        return matches

    async def delete(self, entry_ids: Sequence[str]) -> bool:
        """Remove points for entries that have been invalidated or purged."""
        if not entry_ids:
            return True
        client = await self._get_client()
        if client is None:
            return False

        from qdrant_client.http import models as qmodels

        try:
            await client.delete(
                collection_name=COLLECTION_NAME,
                points_selector=qmodels.PointIdsList(points=[_point_id(e) for e in entry_ids]),
            )
        except Exception as exc:  # noqa: BLE001
            await logger.awarning(f"Answer cache: Qdrant delete failed: {exc!s}")
            return False
        return True

    async def close(self) -> None:
        client, self._client = self._client, None
        if client is None:
            return
        try:
            await client.close()
        except Exception as exc:  # noqa: BLE001
            await logger.adebug(f"Answer cache: Qdrant client close failed: {exc!s}")
