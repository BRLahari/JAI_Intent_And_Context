"""Answer reuse: decide whether a question has already been answered, and truthfully.

Two questions are asked, in order, and they are kept strictly apart:

1. *Is this the same question?* — normalisation, then embeddings, then deterministic
   guards. Cheap, and wrong answers here are caught by step 2.
2. *Is the old answer still true?* — re-probe every data source the original run read
   and compare version tokens. This is the step that makes reuse safe for live data.

In Phase 1 the outcome is recorded and then discarded: ``lookup`` never returns
something the caller is allowed to serve while shadow mode is on. That is enforced
here, in ``CacheDecision.is_servable``, rather than trusted to each call site.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from typing import TYPE_CHECKING, Any
from uuid import UUID

from lfx.log.logger import logger
from sqlmodel import col, select

from langflow.services.base import Service
from langflow.services.database.models.workspace.model import (
    WorkspaceAnswerCacheEntry,
    WorkspaceAnswerCacheProbe,
    WorkspaceEvidenceSource,
    WorkspaceToolChoice,
)
from langflow.services.deps import get_settings_service

from .embedding import build_query_embedding
from .freshness import SourceRef, is_answer_eligible, manifest_is_current, probe_all
from .guards import evaluate_guards
from .normalization import (
    QuestionClass,
    build_scope_key,
    classify_question,
    normalize_question,
    question_hash,
    ttl_for_class,
)
from .vector_index import AnswerCacheVectorIndex

if TYPE_CHECKING:
    from sqlmodel.ext.asyncio.session import AsyncSession

    from langflow.services.database.models.user.model import User
    from langflow.services.database.models.workspace.model import WorkspaceRun

# The Memory tab is a ledger of what was remembered, not a second copy of the
# transcript. The answer already exists on the run message; this is only enough to
# recognise which answer a row refers to.
_ANSWER_PREVIEW_LIMIT = 120

# Upper bound on the verbatim answer stored for serving. Real answers here run a few
# KB; the cap only exists so a pathological output cannot bloat the cache row.
_ANSWER_FULL_TEXT_LIMIT = 20_000

# Agent answers open with boilerplate ("Direct Answer:", "Supporting Data:") that is
# identical across every row and tells the reader nothing about which answer this is.
_ANSWER_BOILERPLATE_PREFIXES = (
    "direct answer:",
    "answer:",
    "summary:",
    "supporting data:",
)


async def _generation_token_cost(
    session: AsyncSession, *, session_id: str | None, since: datetime | None
) -> int | None:
    """Return the tokens the assistant spent answering this turn, if recorded.

    Linked by session and turn window rather than run id: assistant messages produced
    by the build carry the graph run id, not the workspace run id, so a run_id join
    silently matches nothing.
    """
    if not session_id:
        return None
    from langflow.services.database.models.message.model import MessageTable

    try:
        statement = (
            select(MessageTable).where(MessageTable.session_id == session_id).where(MessageTable.sender == "Machine")
        )
        if since is not None:
            statement = statement.where(MessageTable.timestamp >= since)
        rows = (await session.exec(statement.order_by(col(MessageTable.timestamp).desc()).limit(5))).all()
    except Exception as exc:  # noqa: BLE001
        await logger.adebug(f"Answer cache could not read token usage: {exc!s}")
        return None

    for row in rows:
        usage = (row.properties or {}).get("usage") if isinstance(row.properties, dict) else None
        total = (usage or {}).get("total_tokens") if isinstance(usage, dict) else None
        if isinstance(total, int) and total > 0:
            return total
    return None


def _entry_generation_usage(entry: WorkspaceAnswerCacheEntry) -> int | None:
    """Read an entry's recorded generation cost, tolerating older key names.

    A serving entry is never re-recorded -- that is the whole point -- so its metadata
    is frozen at whatever the code wrote when it was created. Any later rename must
    keep reading the old key, or every existing entry silently loses the field forever.
    """
    metadata = entry.metadata_json or {}
    value = metadata.get("generationUsage") or metadata.get("generationTokens")
    return value if isinstance(value, int) and value > 0 else None


def _entry_metadata(full_text: str | None, generation_tokens: int | None) -> dict[str, Any] | None:
    """Assemble the entry's stored metadata, omitting anything unknown."""
    payload: dict[str, Any] = {}
    if full_text:
        payload["answerText"] = full_text
    if generation_tokens:
        payload["generationUsage"] = generation_tokens
    return payload or None


def _summarize_answer(answer_text: str | None) -> str | None:
    """Reduce an answer to a short, recognisable label for the ledger."""
    text = " ".join((answer_text or "").split())
    if not text:
        return None
    lowered = text.casefold()
    for prefix in _ANSWER_BOILERPLATE_PREFIXES:
        if lowered.startswith(prefix):
            text = text[len(prefix) :].strip()
            break
    if len(text) <= _ANSWER_PREVIEW_LIMIT:
        return text
    return f"{text[:_ANSWER_PREVIEW_LIMIT].rstrip()}…"


# A run that changed something outside JAI must never back a reused answer, however
# similar the question. Matched against selected tool names; deliberately broad.
_SIDE_EFFECT_TOOL_MARKERS = (
    "create",
    "update",
    "delete",
    "remove",
    "send",
    "email",
    "post",
    "put",
    "patch",
    "write",
    "upload",
    "approve",
    "submit",
    "insert",
    "drop",
    "execute_action",
    "trigger",
)


class CacheVerdict(StrEnum):
    """What the cache concluded for one lookup."""

    DISABLED = "disabled"
    INELIGIBLE = "ineligible"
    MISS_NO_CANDIDATE = "miss_no_candidate"
    MISS_BELOW_THRESHOLD = "miss_below_threshold"
    REJECTED_GUARD = "rejected_guard"
    REJECTED_SCOPE = "rejected_scope"
    HIT_STALE = "hit_stale"
    HIT_FRESH = "hit_fresh"


@dataclass(frozen=True, slots=True)
class CacheDecision:
    """The result of a lookup, plus everything needed to explain it afterwards."""

    verdict: CacheVerdict
    entry_id: UUID | None = None
    similarity: float | None = None
    reason: str | None = None
    answer_preview: str | None = None
    answer_text: str | None = None
    sourceless: bool = False
    """True when the entry read no data at all and its class does not depend on data."""
    expires_at: datetime | None = None
    """When the reused answer stops being valid, for the ledger row the serve writes."""
    generation_tokens: int | None = None
    """Tokens the original answer cost; a reuse avoids exactly this many."""
    plan: dict[str, Any] | None = None
    freshness: list[dict[str, Any]] = field(default_factory=list)
    shadow_mode: bool = True
    lookup_ms: float | None = None

    @property
    def is_hit(self) -> bool:
        return self.verdict is CacheVerdict.HIT_FRESH

    @property
    def has_weak_or_unverified_sources(self) -> bool:
        """True unless every source was probed and returned a strong version token.

        A ``weak=rowcount_only`` token proves nothing about in-place updates, so it may
        justify reusing a plan but never an answer.
        """
        if self.sourceless:
            # A question answered without reading anything has no data that can drift.
            # Demanding a freshness token here would permanently refuse the safest
            # entries in the cache -- definitions and formulas.
            return False
        if not self.freshness:
            return True
        for result in self.freshness:
            token = str(result.get("version_token") or "")
            if not result.get("probed") or not token or ";weak=" in token:
                return True
        return False

    @property
    def is_servable(self) -> bool:
        """Whether the caller may actually use this instead of running the agent.

        All four conditions are enforced here, in one place, so no call site can serve
        by forgetting a check: the sources must be verified unchanged (a fresh hit),
        shadow mode must be off, the full answer text must have been recorded, and
        every source token must be strong -- a row-count-only token cannot prove the
        values behind the answer are unchanged.
        """
        return (
            self.is_hit and not self.shadow_mode and bool(self.answer_text) and not self.has_weak_or_unverified_sources
        )


class AnswerCacheService(Service):
    """Looks up and records reusable answers for Agent Workspace runs."""

    name = "answer_cache_service"

    def __init__(self) -> None:
        super().__init__()
        self._index: AnswerCacheVectorIndex | None = None

    # ---------------------------------------------------------------- settings

    def _setting(self, name: str, *, default: Any) -> Any:
        """Read one setting, falling back to a safe default if settings are unreadable.

        Nothing in this service may depend on settings being constructible. The failure
        path in particular must not read settings: an earlier version returned a
        fallback decision that touched ``self.shadow_mode``, so a settings error raised
        a second time from inside the exception handler and escaped into the run,
        replacing the run's real error with a validation traceback.
        """
        try:
            return getattr(get_settings_service().settings, name, default)
        except Exception:  # noqa: BLE001
            return default

    @property
    def enabled(self) -> bool:
        # Unreadable settings mean no cache, never an unconfigured cache.
        return bool(self._setting("answer_cache_enabled", default=False))

    @property
    def shadow_mode(self) -> bool:
        # Defaults to True so an unreadable setting can never cause serving.
        return bool(self._setting("answer_cache_shadow_mode", default=True))

    def _get_index(self) -> AnswerCacheVectorIndex:
        if self._index is None:
            self._index = AnswerCacheVectorIndex(
                url=self._setting("answer_cache_qdrant_url", default="http://localhost:6333"),
                api_key=self._setting("answer_cache_qdrant_api_key", default=None),
            )
        return self._index

    async def teardown(self) -> None:
        if self._index is not None:
            await self._index.close()
            self._index = None

    # ------------------------------------------------------------------ lookup

    async def lookup(
        self,
        session: AsyncSession,
        current_user: User,
        *,
        run_id: UUID,
        flow_id: UUID,
        question: str,
    ) -> CacheDecision:
        """Decide whether ``question`` has a reusable answer. Never raises."""
        started = time.perf_counter()
        try:
            decision = await self._lookup_inner(
                session,
                current_user,
                run_id=run_id,
                flow_id=flow_id,
                question=question,
            )
        except Exception as exc:  # noqa: BLE001
            # A cache failure must be invisible to the run sitting behind it.
            await logger.awarning(f"Answer cache lookup failed: {exc!s}")
            return CacheDecision(
                verdict=CacheVerdict.MISS_NO_CANDIDATE,
                reason="lookup_error",
                shadow_mode=self.shadow_mode,
            )

        elapsed_ms = (time.perf_counter() - started) * 1000
        decision = CacheDecision(
            verdict=decision.verdict,
            entry_id=decision.entry_id,
            similarity=decision.similarity,
            reason=decision.reason,
            answer_preview=decision.answer_preview,
            answer_text=decision.answer_text,
            sourceless=decision.sourceless,
            expires_at=decision.expires_at,
            generation_tokens=decision.generation_tokens,
            plan=decision.plan,
            freshness=decision.freshness,
            shadow_mode=self.shadow_mode,
            lookup_ms=elapsed_ms,
        )
        await self._write_probe_row(
            session,
            run_id=run_id,
            flow_id=flow_id,
            scope_key=build_scope_key(str(current_user.id)),
            question=question,
            decision=decision,
        )
        return decision

    async def _lookup_inner(
        self,
        session: AsyncSession,
        current_user: User,
        *,
        run_id: UUID,  # noqa: ARG002
        flow_id: UUID,
        question: str,
    ) -> CacheDecision:
        if not self.enabled:
            return CacheDecision(verdict=CacheVerdict.DISABLED, reason="answer_cache_disabled")

        question_class = classify_question(question)
        if question_class is QuestionClass.UNCACHEABLE:
            return CacheDecision(verdict=CacheVerdict.INELIGIBLE, reason="uncacheable_question_class")

        scope_key = build_scope_key(str(current_user.id))
        normalized = normalize_question(question)
        qhash = question_hash(normalized, scope_key, str(flow_id))
        now = datetime.now(timezone.utc)

        candidates: list[tuple[WorkspaceAnswerCacheEntry, float | None]] = []

        # Tier 0 — exact match on the normalised question. No embedding call at all.
        exact = (
            await session.exec(
                select(WorkspaceAnswerCacheEntry)
                .where(WorkspaceAnswerCacheEntry.scope_key == scope_key)
                .where(WorkspaceAnswerCacheEntry.question_hash == qhash)
            )
        ).first()
        if exact is not None and not self._is_expired(exact, now):
            candidates.append((exact, 1.0))

        # Tier 1 — semantic neighbours, scope-filtered inside Qdrant.
        if not candidates:
            candidates = await self._semantic_candidates(
                session,
                current_user,
                scope_key=scope_key,
                flow_id=flow_id,
                question=question,
                now=now,
            )

        if not candidates:
            return CacheDecision(verdict=CacheVerdict.MISS_NO_CANDIDATE, reason="no_candidate")

        threshold = float(self._setting("answer_cache_similarity_threshold", default=0.92))
        for entry, similarity in candidates:
            if similarity is not None and similarity < threshold:
                return CacheDecision(
                    verdict=CacheVerdict.MISS_BELOW_THRESHOLD,
                    entry_id=entry.id,
                    similarity=similarity,
                    reason=f"below_threshold:{threshold}",
                )

            guard = evaluate_guards(
                question,
                entry.question_text,
                incoming_scope_key=scope_key,
                candidate_scope_key=entry.scope_key,
            )
            if not guard.passed:
                verdict = (
                    CacheVerdict.REJECTED_SCOPE if guard.reason == "scope_mismatch" else CacheVerdict.REJECTED_GUARD
                )
                return CacheDecision(
                    verdict=verdict,
                    entry_id=entry.id,
                    similarity=similarity,
                    reason=guard.reason,
                )

            # Step 2: is the old answer still true?
            recorded = list(entry.source_manifest_json or [])
            refs = [SourceRef.from_dict(item) for item in recorded]
            observed = await probe_all(refs, user=current_user)
            freshness = [result.to_dict() for result in observed]

            # An entry that read nothing, for a class that does not depend on live
            # data, has nothing to re-verify -- a definition does not go stale because
            # a warehouse changed. Probing is skipped rather than failed.
            sourceless = not recorded and entry.question_class != str(QuestionClass.OPERATIONAL)
            if sourceless and entry.answer_eligible:
                return CacheDecision(
                    verdict=CacheVerdict.HIT_FRESH,
                    entry_id=entry.id,
                    similarity=similarity,
                    reason="no_data_dependency",
                    answer_preview=entry.answer_preview,
                    answer_text=(entry.metadata_json or {}).get("answerText") or None,
                    plan=entry.plan_json,
                    freshness=freshness,
                    sourceless=True,
                    expires_at=entry.expires_at,
                    generation_tokens=_entry_generation_usage(entry),
                )

            if not entry.answer_eligible or not is_answer_eligible(observed):
                return CacheDecision(
                    verdict=CacheVerdict.HIT_STALE,
                    entry_id=entry.id,
                    similarity=similarity,
                    reason="sources_unverifiable",
                    plan=entry.plan_json,
                    freshness=freshness,
                )

            if not manifest_is_current(recorded, observed):
                return CacheDecision(
                    verdict=CacheVerdict.HIT_STALE,
                    entry_id=entry.id,
                    similarity=similarity,
                    reason="source_data_changed",
                    plan=entry.plan_json,
                    freshness=freshness,
                )

            return CacheDecision(
                verdict=CacheVerdict.HIT_FRESH,
                entry_id=entry.id,
                similarity=similarity,
                reason="sources_unchanged",
                answer_preview=entry.answer_preview,
                # Serving needs the verbatim answer, not the ledger's display hint.
                # Entries recorded before full text was stored return None here and
                # is_servable stays False, so they fall through to a normal run and
                # heal themselves on that run's record().
                answer_text=(entry.metadata_json or {}).get("answerText") or None,
                plan=entry.plan_json,
                freshness=freshness,
                expires_at=entry.expires_at,
                generation_tokens=_entry_generation_usage(entry),
            )

        return CacheDecision(verdict=CacheVerdict.MISS_NO_CANDIDATE, reason="no_candidate")

    async def _semantic_candidates(
        self,
        session: AsyncSession,
        current_user: User,
        *,
        scope_key: str,
        flow_id: UUID,
        question: str,
        now: datetime,
    ) -> list[tuple[WorkspaceAnswerCacheEntry, float | None]]:
        model = self._setting("answer_cache_embedding_model", default="text-embedding-3-small")
        vector, used_model = await build_query_embedding(question, model, current_user)
        if vector is None:
            return []

        matches = await self._get_index().search(
            vector=vector,
            scope_key=scope_key,
            limit=int(self._setting("answer_cache_max_candidates", default=5)),
        )
        if not matches:
            return []

        by_id = {}
        for match in matches:
            try:
                by_id[UUID(match.entry_id)] = match.score
            except (TypeError, ValueError):
                continue
        if not by_id:
            return []

        rows = (
            await session.exec(
                select(WorkspaceAnswerCacheEntry)
                .where(WorkspaceAnswerCacheEntry.scope_key == scope_key)
                # An answer belongs to the flow that produced it; a neighbour from a
                # different pipeline is not a valid stand-in even at cosine 0.99.
                .where(WorkspaceAnswerCacheEntry.flow_id == flow_id)
                .where(col(WorkspaceAnswerCacheEntry.id).in_(list(by_id)))
            )
        ).all()

        candidates = [
            (row, by_id.get(row.id))
            for row in rows
            # A vector produced by a different embedding model is not comparable.
            if not self._is_expired(row, now) and (row.embedding_model or used_model) == used_model
        ]
        candidates.sort(key=lambda item: item[1] or 0.0, reverse=True)
        return candidates

    @staticmethod
    def _is_expired(entry: WorkspaceAnswerCacheEntry, now: datetime) -> bool:
        if entry.expires_at is None:
            return False
        expires_at = entry.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        return expires_at <= now

    # ------------------------------------------------------------------ record

    async def record(
        self,
        session: AsyncSession,
        current_user: User,
        *,
        run: WorkspaceRun,
        question: str,
        answer_text: str | None,
        message_id: UUID | None = None,
        plan: dict[str, Any] | None = None,
        since: datetime | None = None,
    ) -> WorkspaceAnswerCacheEntry | None:
        """Store this run's answer so a later repeat can reuse it. Never raises.

        ``since`` marks the start of this exchange. A workspace run spans many
        messages, so evidence must be scoped to the one being recorded -- otherwise an
        answer inherits sources that an earlier question in the same run happened to
        read, and claims provenance it does not have.
        """
        try:
            return await self._record_inner(
                session,
                current_user,
                run=run,
                question=question,
                answer_text=answer_text,
                message_id=message_id,
                plan=plan,
                since=since,
            )
        except Exception as exc:  # noqa: BLE001
            await logger.awarning(f"Answer cache record failed: {exc!s}")
            return None

    async def _record_inner(
        self,
        session: AsyncSession,
        current_user: User,
        *,
        run: WorkspaceRun,
        question: str,
        answer_text: str | None,
        message_id: UUID | None,
        plan: dict[str, Any] | None,
        since: datetime | None = None,
    ) -> WorkspaceAnswerCacheEntry | None:
        if not self.enabled or not question.strip():
            return None

        question_class = classify_question(question)
        if question_class is QuestionClass.UNCACHEABLE:
            return None

        if await self._run_had_side_effects(session, run.id):
            await logger.adebug(f"Answer cache skipping run {run.id}: side-effecting tools were used")
            return None

        manifest, sources_verified = await self._build_manifest(session, current_user, run=run, since=since)
        # Nothing read and nothing that can drift: the answer stands on its own.
        # Operational questions are excluded -- one that read nothing is an agent
        # explaining it could not get data, and is skipped entirely just below.
        sourceless = not manifest and question_class is not QuestionClass.OPERATIONAL
        answer_eligible = sources_verified or sourceless

        # An operational question answered without reading anything is not an answer --
        # it is the agent explaining that it could not get the data. Caching it would
        # put an apology in the ledger and, worse, offer it as a plan worth replaying.
        if not manifest and question_class is QuestionClass.OPERATIONAL:
            await logger.adebug(f"Answer cache skipping run {run.id}: operational question produced no evidence")
            return None

        scope_key = build_scope_key(str(current_user.id))
        normalized = normalize_question(question)
        qhash = question_hash(normalized, scope_key, str(run.flow_id))
        ttl = ttl_for_class(question_class)
        now = datetime.now(timezone.utc)

        entry = (
            await session.exec(
                select(WorkspaceAnswerCacheEntry)
                .where(WorkspaceAnswerCacheEntry.scope_key == scope_key)
                .where(WorkspaceAnswerCacheEntry.question_hash == qhash)
            )
        ).first()

        preview = _summarize_answer(answer_text)
        # The verbatim answer, capped defensively: serving replays it word for word,
        # and a truncated replay would silently hand back a cut-off answer.
        full_text = (answer_text or "").strip()[:_ANSWER_FULL_TEXT_LIMIT] or None
        # What this answer cost to produce. Every later reuse avoids exactly this,
        # which is what makes the saving reportable rather than estimated.
        generation_tokens = await _generation_token_cost(session, session_id=run.session_id, since=since)
        expires_at = now + ttl if isinstance(ttl, timedelta) else None
        model = self._setting("answer_cache_embedding_model", default="text-embedding-3-small")

        if entry is None:
            entry = WorkspaceAnswerCacheEntry(
                scope_key=scope_key,
                question_hash=qhash,
                question_text=question.strip(),
                normalized_question=normalized,
                user_id=current_user.id,
                flow_id=run.flow_id,
                source_run_id=run.id,
                source_message_id=message_id,
                answer_preview=preview,
                plan_json=plan,
                source_manifest_json=manifest,
                question_class=str(question_class),
                answer_eligible=answer_eligible,
                embedding_model=model,
                expires_at=expires_at,
                last_validated_at=now,
                metadata_json=_entry_metadata(full_text, generation_tokens),
            )
            session.add(entry)
        else:
            entry.question_text = question.strip()
            entry.normalized_question = normalized
            entry.source_run_id = run.id
            entry.source_message_id = message_id
            entry.answer_preview = preview
            entry.plan_json = plan
            entry.source_manifest_json = manifest
            entry.question_class = str(question_class)
            entry.answer_eligible = answer_eligible
            entry.embedding_model = model
            entry.expires_at = expires_at
            entry.last_validated_at = now
            entry.updated_at = now
            entry.metadata_json = _entry_metadata(full_text, generation_tokens)
            session.add(entry)

        await session.commit()
        await session.refresh(entry)

        await self._index_entry(entry, current_user, model)
        await self._emit_memory_entry(
            session,
            current_user,
            entry,
            question_class=question_class,
            answer_eligible=answer_eligible,
        )
        return entry

    async def _build_manifest(
        self,
        session: AsyncSession,
        current_user: User,
        *,
        run: WorkspaceRun,
        since: datetime | None = None,
    ) -> tuple[list[dict[str, Any]], bool]:
        """Turn this exchange's evidence into a manifest with a version token per source."""
        statement = select(WorkspaceEvidenceSource).where(WorkspaceEvidenceSource.run_id == run.id)
        if since is not None:
            # Scope to this message. Without it a long-lived run hands every later
            # answer the sources read by its earlier questions.
            statement = statement.where(WorkspaceEvidenceSource.created_at >= since)
        rows = (await session.exec(statement)).all()

        refs: list[SourceRef] = []
        seen: set[tuple[str, str]] = set()
        for row in rows:
            metadata = dict(row.metadata_json or {})
            # The probe resolves component config (database_url and friends) out of the
            # flow graph, so it needs the *source* flow. run.flow_id is the derived
            # per-user virtual id, which has no row in the flow table at all -- looking
            # it up finds nothing and every probe silently reports "unknown". The
            # observation recorder already stamps the real one onto evidence.
            metadata["flowId"] = str(metadata.get("source_flow_id") or run.flow_id)
            resource_id = str(metadata.get("table") or row.name or "").strip()
            key = (row.source_type, resource_id)
            if key in seen:
                continue
            seen.add(key)
            refs.append(SourceRef(source_type=row.source_type, resource_id=resource_id, metadata=metadata))

        results = await probe_all(refs, user=current_user)
        manifest = [
            {**ref.to_dict(), "version_token": result.version_token} for ref, result in zip(refs, results, strict=True)
        ]
        return manifest, is_answer_eligible(results)

    @staticmethod
    async def _run_had_side_effects(session: AsyncSession, run_id: UUID) -> bool:
        """True when the run selected any tool that could change something."""
        rows = (
            await session.exec(
                select(WorkspaceToolChoice)
                .where(WorkspaceToolChoice.run_id == run_id)
                .where(col(WorkspaceToolChoice.selected).is_(True))
            )
        ).all()
        return any(marker in (row.name or "").casefold() for row in rows for marker in _SIDE_EFFECT_TOOL_MARKERS)

    async def _index_entry(self, entry: WorkspaceAnswerCacheEntry, current_user: User, model: str) -> None:
        vector, _ = await build_query_embedding(entry.question_text, model, current_user)
        if vector is None:
            return
        await self._get_index().upsert(
            entry_id=str(entry.id),
            vector=vector,
            scope_key=entry.scope_key,
            payload={"question_hash": entry.question_hash, "flow_id": str(entry.flow_id)},
        )

    @staticmethod
    async def _emit_memory_entry(
        session: AsyncSession,
        current_user: User,
        entry: WorkspaceAnswerCacheEntry,
        *,
        question_class: QuestionClass,
        answer_eligible: bool,
    ) -> None:
        """Surface this cache write in the Memory tab.

        Writes through ``WorkspaceRunService.record_memory_entry`` rather than the
        ``emit_memory_entry`` observability bridge. That bridge is context-local and
        only fires while a run's observation context is installed; recording happens
        after the run stream has finished, so the context is already torn down and the
        emit would silently no-op. This service is backend code holding a session and a
        user, so it can write the ledger row directly.
        """
        # Imported lazily: the workspace service reaches this service through deps, so
        # a module-level import would close the cycle.
        from langflow.services.workspace.service import WorkspaceRunService

        if answer_eligible and not (entry.source_manifest_json or []):
            reason = f"Answer cached for reuse ({question_class}) - no live data dependency"
        elif answer_eligible:
            reason = f"Answer cached for reuse ({question_class})"
        else:
            reason = f"Plan cached; answer not reusable ({question_class}) - sources could not be verified"
        await WorkspaceRunService.record_memory_entry(
            session,
            current_user,
            entry.source_run_id,
            key=entry.question_text,
            value=entry.answer_preview or "",
            scope="user",
            operation="write",
            source="answer_cache",
            reason=reason,
            rollback_allowed=True,
            expires_at=entry.expires_at,
            metadata={
                "questionClass": str(question_class),
                "answerEligible": answer_eligible,
                "sourceCount": len(entry.source_manifest_json or []),
                "generationUsage": _entry_generation_usage(entry),
            },
        )

    # ------------------------------------------------------------------- serve

    async def mark_served(self, session: AsyncSession, *, entry_id: UUID | None) -> None:
        """Record that an entry's answer was actually served. Never raises."""
        if entry_id is None:
            return
        try:
            entry = (
                await session.exec(select(WorkspaceAnswerCacheEntry).where(WorkspaceAnswerCacheEntry.id == entry_id))
            ).first()
            if entry is None:
                return
            entry.hit_count = (entry.hit_count or 0) + 1
            session.add(entry)
            await session.commit()
        except Exception as exc:  # noqa: BLE001
            await logger.awarning(f"Answer cache could not record a served hit: {exc!s}")

    # -------------------------------------------------------------- invalidate

    async def invalidate(self, session: AsyncSession, *, entry_ids: list[UUID]) -> int:
        """Drop entries from both stores. Used by the Memory tab's rollback action."""
        if not entry_ids:
            return 0
        rows = (
            await session.exec(
                select(WorkspaceAnswerCacheEntry).where(col(WorkspaceAnswerCacheEntry.id).in_(entry_ids))
            )
        ).all()
        for row in rows:
            await session.delete(row)
        await session.commit()
        await self._get_index().delete([str(entry_id) for entry_id in entry_ids])
        return len(rows)

    # -------------------------------------------------------------- shadow log

    async def _write_probe_row(
        self,
        session: AsyncSession,
        *,
        run_id: UUID,
        flow_id: UUID,
        scope_key: str,
        question: str,
        decision: CacheDecision,
    ) -> None:
        """Record what the cache would have done. This is the Phase 1 deliverable."""
        if decision.verdict is CacheVerdict.DISABLED:
            return
        try:
            session.add(
                WorkspaceAnswerCacheProbe(
                    run_id=run_id,
                    scope_key=scope_key,
                    question_hash=question_hash(normalize_question(question), scope_key, str(flow_id)),
                    verdict=str(decision.verdict),
                    matched_entry_id=decision.entry_id,
                    similarity=decision.similarity,
                    reject_reason=decision.reason,
                    freshness_json=decision.freshness or None,
                    lookup_ms=decision.lookup_ms,
                    served=decision.is_servable,
                )
            )
            await session.commit()
        except Exception as exc:  # noqa: BLE001
            await logger.awarning(f"Answer cache could not write probe row: {exc!s}")
            # The run continues on this same session, so leave it usable rather than
            # in a failed-transaction state that would break the actual work.
            try:
                await session.rollback()
            except Exception as rollback_exc:  # noqa: BLE001
                await logger.adebug(f"Answer cache probe rollback failed: {rollback_exc!s}")
