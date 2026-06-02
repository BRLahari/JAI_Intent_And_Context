"""Workspace run detail service."""

from __future__ import annotations

import base64
import json
from collections import Counter
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import or_
from sqlmodel import col, select

from langflow.services.database.models.flow.model import Flow
from langflow.services.database.models.message.model import MessageTable
from langflow.services.database.models.workspace import (
    WorkspaceApprovalRequest,
    WorkspaceEvidenceSource,
    WorkspaceGuardrailCheck,
    WorkspaceGuardrailEvent,
    WorkspaceMemoryEntry,
    WorkspaceOpsMetric,
    WorkspaceRun,
    WorkspaceRunEvent,
    WorkspaceRunStage,
    WorkspaceToolChoice,
)
from langflow.services.workspace.schemas import (
    WorkspaceApprovalRequestRead,
    WorkspaceEvidenceSourceRead,
    WorkspaceGuardrailCheckRead,
    WorkspaceGuardrailEventRead,
    WorkspaceMemoryEntryRead,
    WorkspaceMessageSummary,
    WorkspaceRunCreate,
    WorkspaceRunDetail,
    WorkspaceRunDisplayInfo,
    WorkspaceRunEventRead,
    WorkspaceRunListItem,
    WorkspaceRunListResponse,
    WorkspaceRunMetricRead,
    WorkspaceRunPlanStep,
    WorkspaceRunStageRead,
    WorkspaceRunStatus,
    WorkspaceRunSummary,
    WorkspaceRunUpdate,
    WorkspaceToolChoiceRead,
    WorkspaceTraceSummary,
)

if TYPE_CHECKING:
    from sqlmodel.ext.asyncio.session import AsyncSession

    from langflow.services.database.models.user.model import User

_RUN_NOT_FOUND = "Run not found"
_INVALID_CURSOR = "Invalid cursor"
_SECONDS_PER_MINUTE = 60
_MINUTES_PER_HOUR = 60
_HOURS_PER_DAY = 24


def _run_not_found() -> HTTPException:
    return HTTPException(status_code=404, detail=_RUN_NOT_FOUND)


def _invalid_cursor() -> HTTPException:
    return HTTPException(status_code=400, detail=_INVALID_CURSOR)


def _encode_run_cursor(run: WorkspaceRun) -> str:
    payload = {"created_at": run.created_at.isoformat(), "id": str(run.id)}
    return base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode()


def _decode_run_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())
        created_at = datetime.fromisoformat(payload["created_at"])
        run_id = UUID(payload["id"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise _invalid_cursor() from exc
    return created_at, run_id


async def _get_user_flow_or_404(session: AsyncSession, current_user: User, flow_id: UUID) -> Flow:
    """Return a flow only when it belongs to the current user."""
    stmt = select(Flow).where(Flow.id == flow_id).where(Flow.user_id == current_user.id)
    flow = (await session.exec(stmt)).first()

    if flow is None:
        raise _run_not_found()

    return flow


class WorkspaceRunService:
    """Read service for Agent Workspace run data."""

    @staticmethod
    def _run_time_label(run: WorkspaceRun) -> str:
        reference_time = run.updated_at or run.created_at
        elapsed = datetime.now(timezone.utc) - reference_time
        total_seconds = max(0, int(elapsed.total_seconds()))
        if total_seconds < _SECONDS_PER_MINUTE:
            return "now"
        minutes = total_seconds // _SECONDS_PER_MINUTE
        if minutes < _MINUTES_PER_HOUR:
            return f"{minutes}m"
        hours = minutes // _MINUTES_PER_HOUR
        if hours < _HOURS_PER_DAY:
            return f"{hours}h"
        days = hours // _HOURS_PER_DAY
        if days == 1:
            return "yest"
        return f"{days}d"

    @staticmethod
    def _build_run_list_item(run: WorkspaceRun) -> WorkspaceRunListItem:
        return WorkspaceRunListItem(
            id=run.id,
            title=run.title or "Untitled run",
            agent_name=WorkspaceRunService._metadata_text(run.metadata_json, "agent_name", "agentName"),
            status=run.status,
            time_label=WorkspaceRunService._run_time_label(run),
        )

    @staticmethod
    def _build_run_summary(run: WorkspaceRun) -> WorkspaceRunSummary:
        return WorkspaceRunSummary(
            id=run.id,
            flow_id=run.flow_id,
            session_id=run.session_id,
            trace_id=run.trace_id,
            title=run.title or "Untitled run",
            status=run.status,
            tenant_id=run.tenant_id,
            environment=run.environment,
            scope=run.scope,
            created_by=run.created_by,
            parent_run_id=run.parent_run_id,
            created_at=run.created_at,
            updated_at=run.updated_at,
            started_at=run.started_at,
            completed_at=run.completed_at,
            failed_at=run.failed_at,
        )

    @staticmethod
    async def list_runs(
        session: AsyncSession,
        current_user: User,
        flow_id: UUID,
        q: str | None = None,
        status: str | None = None,
        limit: int = 20,
        cursor: str | None = None,
    ) -> WorkspaceRunListResponse:
        """Return a cursor-paginated list of runs for a flow owned by the current user."""
        await _get_user_flow_or_404(session, current_user, flow_id)

        stmt = select(WorkspaceRun).where(WorkspaceRun.flow_id == flow_id)
        if q:
            stmt = stmt.where(col(WorkspaceRun.title).ilike(f"%{q}%"))
        if status:
            stmt = stmt.where(WorkspaceRun.status == WorkspaceRunStatus(status.upper()))
        if cursor:
            cursor_created_at, cursor_id = _decode_run_cursor(cursor)
            stmt = stmt.where(
                or_(
                    WorkspaceRun.created_at < cursor_created_at,
                    (WorkspaceRun.created_at == cursor_created_at) & (col(WorkspaceRun.id) < cursor_id),
                )
            )

        runs = (
            await session.exec(
                stmt.order_by(col(WorkspaceRun.created_at).desc(), col(WorkspaceRun.id).desc()).limit(limit + 1)
            )
        ).all()
        page = list(runs[:limit])
        next_cursor = _encode_run_cursor(page[-1]) if len(runs) > limit and page else None
        return WorkspaceRunListResponse(
            items=[WorkspaceRunService._build_run_list_item(run) for run in page],
            next_cursor=next_cursor,
        )

    @staticmethod
    async def create_run(
        session: AsyncSession,
        current_user: User,
        flow_id: UUID,
        payload: WorkspaceRunCreate,
    ) -> WorkspaceRunSummary:
        """Create a workspace run for a flow owned by the current user."""
        await _get_user_flow_or_404(session, current_user, flow_id)
        now = datetime.now(timezone.utc)
        run = WorkspaceRun(
            flow_id=flow_id,
            title=payload.title,
            status=WorkspaceRunStatus.PENDING,
            tenant_id=payload.tenant_id,
            environment=payload.environment,
            scope=payload.scope,
            created_by=current_user.id,
            created_at=now,
            updated_at=now,
            metadata_json={"initialMessage": payload.initial_message} if payload.initial_message else None,
        )
        session.add(run)
        await session.commit()
        await session.refresh(run)
        return WorkspaceRunService._build_run_summary(run)

    @staticmethod
    async def update_run(
        session: AsyncSession,
        current_user: User,
        run_id: UUID,
        payload: WorkspaceRunUpdate,
    ) -> WorkspaceRunSummary:
        """Update a workspace run after verifying flow ownership."""
        run = (await session.exec(select(WorkspaceRun).where(WorkspaceRun.id == run_id))).first()
        if run is None:
            raise _run_not_found()

        await _get_user_flow_or_404(session, current_user, run.flow_id)
        update_data = payload.model_dump(exclude_unset=True)
        metadata_updates = update_data.pop("metadata", None)
        if metadata_updates is not None:
            run.metadata_json = metadata_updates
        metadata_flags = {key: update_data.pop(key) for key in ("scope_locked", "pinned") if key in update_data}
        if metadata_flags:
            run.metadata_json = {**(run.metadata_json or {}), **metadata_flags}
        for field, value in update_data.items():
            setattr(run, field, value)
        run.updated_at = datetime.now(timezone.utc)
        session.add(run)
        await session.commit()
        await session.refresh(run)
        return WorkspaceRunService._build_run_summary(run)

    @staticmethod
    async def get_run_detail(session: AsyncSession, current_user: User, run_id: UUID) -> WorkspaceRunDetail:
        """Return a run detail payload after verifying flow ownership."""
        run = (await session.exec(select(WorkspaceRun).where(WorkspaceRun.id == run_id))).first()
        if run is None:
            raise _run_not_found()

        await _get_user_flow_or_404(session, current_user, run.flow_id)

        stages = (
            await session.exec(
                select(WorkspaceRunStage)
                .where(WorkspaceRunStage.run_id == run_id)
                .order_by(WorkspaceRunStage.position, WorkspaceRunStage.started_at)
            )
        ).all()
        tool_choices = (
            await session.exec(
                select(WorkspaceToolChoice)
                .where(WorkspaceToolChoice.run_id == run_id)
                .order_by(col(WorkspaceToolChoice.created_at).desc())
            )
        ).all()
        events = (
            await session.exec(
                select(WorkspaceRunEvent)
                .where(WorkspaceRunEvent.run_id == run_id)
                .order_by(WorkspaceRunEvent.sequence, WorkspaceRunEvent.created_at)
            )
        ).all()
        guardrail_checks = (
            await session.exec(
                select(WorkspaceGuardrailCheck)
                .where(WorkspaceGuardrailCheck.run_id == run_id)
                .order_by(WorkspaceGuardrailCheck.created_at)
            )
        ).all()
        guardrail_events = (
            await session.exec(
                select(WorkspaceGuardrailEvent)
                .where(WorkspaceGuardrailEvent.run_id == run_id)
                .order_by(WorkspaceGuardrailEvent.created_at)
            )
        ).all()
        evidence_sources = (
            await session.exec(
                select(WorkspaceEvidenceSource)
                .where(WorkspaceEvidenceSource.run_id == run_id)
                .order_by(WorkspaceEvidenceSource.created_at)
            )
        ).all()
        approval_requests = (
            await session.exec(
                select(WorkspaceApprovalRequest)
                .where(WorkspaceApprovalRequest.run_id == run_id)
                .order_by(col(WorkspaceApprovalRequest.created_at).desc())
            )
        ).all()
        memory_entries = (
            await session.exec(
                select(WorkspaceMemoryEntry)
                .where(WorkspaceMemoryEntry.run_id == run_id)
                .order_by(col(WorkspaceMemoryEntry.created_at).desc())
            )
        ).all()
        metrics = (
            await session.exec(
                select(WorkspaceOpsMetric)
                .where(WorkspaceOpsMetric.run_id == run_id)
                .order_by(col(WorkspaceOpsMetric.recorded_at).desc())
            )
        ).all()

        message_summary = None
        if run.session_id:
            message_summary = await WorkspaceRunService._get_message_summary(
                session=session,
                flow_id=run.flow_id,
                session_id=run.session_id,
            )

        trace_summary = None
        trace = {}
        if run.trace_id:
            trace_summary = WorkspaceTraceSummary(trace_id=run.trace_id, has_trace=True)
            trace = trace_summary.model_dump(mode="json", by_alias=True)

        return WorkspaceRunDetail(
            id=run.id,
            flow_id=run.flow_id,
            session_id=run.session_id,
            trace_id=run.trace_id,
            title=run.title or "Untitled run",
            status=run.status,
            tenant_id=run.tenant_id,
            environment=run.environment,
            scope=run.scope,
            created_by=run.created_by,
            parent_run_id=run.parent_run_id,
            created_at=run.created_at,
            updated_at=run.updated_at,
            started_at=run.started_at,
            completed_at=run.completed_at,
            failed_at=run.failed_at,
            display=WorkspaceRunService._build_display_info(run, stages, approval_requests, metrics, events),
            run_display_id=WorkspaceRunService._format_run_display_id(run.id),
            agent_name=WorkspaceRunService._metadata_text(run.metadata_json, "agent_name", "agentName"),
            agent_path=WorkspaceRunService._metadata_text(run.metadata_json, "agent_path", "agentPath"),
            tenant=run.tenant_id or "—",
            initiated_by=str(run.created_by) if run.created_by else "—",
            current_step=WorkspaceRunService._current_step(stages),
            total_steps=len(stages),
            plan=[
                WorkspaceRunPlanStep(id=stage.id, index=stage.position, label=stage.label, status=stage.status)
                for stage in stages
            ],
            approval=WorkspaceRunService._build_approval(approval_requests),
            uncertainty=WorkspaceRunService._metadata_dict(run.metadata_json, "uncertainty"),
            evidence=WorkspaceRunService._metadata_dict(run.metadata_json, "evidence"),
            guardrails=WorkspaceRunService._build_guardrails(guardrail_checks),
            trace=trace,
            metadata_json={},
            stages=[WorkspaceRunStageRead.model_validate(stage, from_attributes=True) for stage in stages],
            tool_choices=[
                WorkspaceToolChoiceRead.model_validate(choice, from_attributes=True) for choice in tool_choices
            ],
            metrics=[WorkspaceRunMetricRead.model_validate(metric, from_attributes=True) for metric in metrics],
            events=[WorkspaceRunEventRead.model_validate(event, from_attributes=True) for event in events],
            guardrail_checks=[
                WorkspaceGuardrailCheckRead.model_validate(check, from_attributes=True) for check in guardrail_checks
            ],
            guardrail_events=[
                WorkspaceGuardrailEventRead.model_validate(event, from_attributes=True) for event in guardrail_events
            ],
            evidence_sources=[
                WorkspaceEvidenceSourceRead.model_validate(source, from_attributes=True) for source in evidence_sources
            ],
            approval_requests=[
                WorkspaceApprovalRequestRead.model_validate(request, from_attributes=True)
                for request in approval_requests
            ],
            memory_entries=[
                WorkspaceMemoryEntryRead.model_validate(entry, from_attributes=True) for entry in memory_entries
            ],
            trace_events=WorkspaceRunService._metadata_list(run.metadata_json, "trace_events", "traceEvents"),
            memory_ledger=WorkspaceRunService._metadata_list(run.metadata_json, "memory_ledger", "memoryLedger"),
            ops_eval_metrics=WorkspaceRunService._metadata_list(
                run.metadata_json, "ops_eval_metrics", "opsEvalMetrics"
            ),
            latency_samples=WorkspaceRunService._metadata_list(run.metadata_json, "latency_samples", "latencySamples"),
            stage_summary=WorkspaceRunService._build_stage_summary(stages),
            message_summary=message_summary,
            trace_summary=trace_summary,
        )

    @staticmethod
    def _format_run_display_id(run_id: UUID) -> str:
        """Return a compact, stable display ID for a workspace run."""
        return f"RUN-{str(run_id).split('-', maxsplit=1)[0].upper()}"

    @staticmethod
    def _format_started_at(started_at: datetime | None) -> str | None:
        """Return an ISO-8601 UTC start timestamp for display metadata."""
        if started_at is None:
            return None
        if started_at.tzinfo is None:
            started_at = started_at.replace(tzinfo=timezone.utc)
        return started_at.astimezone(timezone.utc).isoformat()

    @staticmethod
    def _build_display_info(
        run: WorkspaceRun,
        stages: list[WorkspaceRunStage],
        approval_requests: list[WorkspaceApprovalRequest],
        metrics: list[WorkspaceOpsMetric],
        events: list[WorkspaceRunEvent],
    ) -> WorkspaceRunDisplayInfo:
        """Build frontend-oriented display metadata without exposing raw child payloads."""
        pending_approvals = sum(1 for request in approval_requests if request.status.upper() == "PENDING")
        stage_summary = WorkspaceRunService._build_stage_summary(stages)
        active_count = stage_summary.get("ACTIVE", 0)
        completed_count = stage_summary.get("DONE", 0)
        total_count = len(stages)
        agent_path = WorkspaceRunService._metadata_text(run.metadata_json, "agent_path", "agentPath")

        return WorkspaceRunDisplayInfo(
            environment_chip_text=run.environment or "—",
            scope_chip_text=run.scope or "—",
            scope_locked=run.scope is not None,
            tenant_chip_text=run.tenant_id or "—",
            top_bar_title=run.title or "Untitled run",
            status_text=run.status,
            progress_letters=[stage.label[:1].upper() for stage in stages if stage.label],
            metrics_text=WorkspaceRunService._build_metrics_text(
                metrics=metrics,
                event_count=len(events),
                completed_count=completed_count,
                total_count=total_count,
                started_at=run.started_at,
                completed_at=run.completed_at,
            ),
            approvals_text=f"{pending_approvals} pending" if pending_approvals else "—",
            unread_notifications_count=active_count,
            run_header_chip_values={
                "runId": WorkspaceRunService._format_run_display_id(run.id),
                "path": agent_path,
            },
        )

    @staticmethod
    def _metadata_text(metadata: dict[str, Any] | None, *keys: str) -> str:
        """Return an allowlisted frontend display value from run metadata."""
        if not metadata:
            return "—"
        for key in keys:
            value = metadata.get(key)
            if isinstance(value, str) and value:
                return value
        return "—"

    @staticmethod
    def _metadata_dict(metadata: dict[str, Any] | None, *keys: str) -> dict[str, Any]:
        """Return an allowlisted, sanitized frontend object from run metadata."""
        if not metadata:
            return {}
        for key in keys:
            value = metadata.get(key)
            if isinstance(value, dict):
                sanitized = WorkspaceRunService._sanitize_public_metadata(value)
                return sanitized if isinstance(sanitized, dict) else {}
        return {}

    @staticmethod
    def _metadata_list(metadata: dict[str, Any] | None, *keys: str) -> list[Any]:
        """Return an allowlisted, sanitized frontend array from run metadata."""
        if not metadata:
            return []
        for key in keys:
            value = metadata.get(key)
            if isinstance(value, list):
                sanitized = WorkspaceRunService._sanitize_public_metadata(value)
                return sanitized if isinstance(sanitized, list) else []
        return []

    @staticmethod
    def _sanitize_public_metadata(value: Any) -> Any:
        """Drop raw payload and secret-like metadata before serializing a run detail response."""
        blocked_keys = {
            "apikey",
            "authorization",
            "credential",
            "credentials",
            "developermessage",
            "hiddenreasoning",
            "input",
            "inputs",
            "output",
            "outputs",
            "password",
            "payload",
            "prompt",
            "prompts",
            "raw",
            "rawpayload",
            "reasoning",
            "secret",
            "secrets",
            "systemprompt",
            "thoughts",
            "token",
            "tokens",
            "toolpayload",
        }
        if isinstance(value, dict):
            return {
                key: WorkspaceRunService._sanitize_public_metadata(child)
                for key, child in value.items()
                if key.lower().replace("_", "").replace("-", "") not in blocked_keys
            }
        if isinstance(value, list):
            return [WorkspaceRunService._sanitize_public_metadata(item) for item in value]
        if isinstance(value, str | int | float | bool) or value is None:
            return value
        return str(value)

    @staticmethod
    def _metric_value(metrics: list[WorkspaceOpsMetric], *names: str) -> str:
        wanted = {name.lower() for name in names}
        for metric in metrics:
            if metric.name.lower() in wanted:
                return f"{metric.value:g}{f' {metric.unit}' if metric.unit else ''}"
        return "—"

    @staticmethod
    def _format_elapsed(started_at: datetime | None, completed_at: datetime | None) -> str:
        if started_at is None:
            return "—"
        end = completed_at or datetime.now(timezone.utc)
        if started_at.tzinfo is None:
            started_at = started_at.replace(tzinfo=timezone.utc)
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
        elapsed_seconds = max(0, int((end - started_at).total_seconds()))
        minutes, seconds = divmod(elapsed_seconds, 60)
        return f"{minutes}m {seconds}s" if minutes else f"{seconds}s"

    @staticmethod
    def _build_metrics_text(
        *,
        metrics: list[WorkspaceOpsMetric],
        event_count: int,
        completed_count: int,
        total_count: int,
        started_at: datetime | None,
        completed_at: datetime | None,
    ) -> dict[str, str]:
        step_text = f"{completed_count}/{total_count}" if total_count else "—"
        return {
            "step": step_text,
            "elapsed": WorkspaceRunService._format_elapsed(started_at, completed_at),
            "events": str(event_count),
            "p95": WorkspaceRunService._metric_value(metrics, "p95", "p95_ms", "latency_p95", "latency_p95_ms"),
            "tokens": WorkspaceRunService._metric_value(metrics, "tokens", "token_count", "total_tokens"),
            "cost": WorkspaceRunService._metric_value(metrics, "cost", "cost_usd", "total_cost"),
        }

    @staticmethod
    def _current_step(stages: list[WorkspaceRunStage]) -> int:
        for index, stage in enumerate(stages, start=1):
            if stage.status.value in {"ACTIVE", "BLOCKED"}:
                return index
        completed_count = sum(1 for stage in stages if stage.status.value == "DONE")
        return min(completed_count + 1, len(stages)) if stages else 0

    @staticmethod
    def _build_approval(approval_requests: list[WorkspaceApprovalRequest]) -> dict[str, Any]:
        pending_requests = [request for request in approval_requests if request.status.upper() == "PENDING"]
        if not pending_requests:
            return {}
        request = pending_requests[0]
        return {
            "id": str(request.id),
            "pendingCount": len(pending_requests),
            "title": request.title,
            "description": request.description or "—",
            "recommendedAction": request.recommended_action or "review",
        }

    @staticmethod
    def _build_guardrails(guardrail_checks: list[WorkspaceGuardrailCheck]) -> dict[str, Any]:
        if not guardrail_checks:
            return {}
        failed_count = sum(1 for check in guardrail_checks if check.status.lower() == "failed")
        warning_count = sum(1 for check in guardrail_checks if check.status.lower() in {"warn", "warning"})
        if failed_count:
            status = "failed"
        elif warning_count:
            status = "warning"
        else:
            status = "pass"
        return {
            "passed": len(guardrail_checks) - failed_count - warning_count,
            "total": len(guardrail_checks),
            "status": status,
        }

    @staticmethod
    def _build_stage_summary(stages: list[WorkspaceRunStage]) -> dict[str, int]:
        """Return counts of stages by frontend lifecycle status."""
        return dict(Counter(stage.status.value for stage in stages))

    @staticmethod
    async def _get_message_summary(session: AsyncSession, flow_id: UUID, session_id: str) -> WorkspaceMessageSummary:
        """Read message metadata for a flow/session pair without returning message payloads."""
        stmt = (
            select(MessageTable.timestamp)
            .where(MessageTable.flow_id == flow_id)
            .where(MessageTable.session_id == session_id)
            .order_by(MessageTable.timestamp)
        )
        message_timestamps = (await session.exec(stmt)).all()
        message_count = len(message_timestamps)

        return WorkspaceMessageSummary(
            flow_id=flow_id,
            session_id=session_id,
            message_count=message_count,
            first_message_at=message_timestamps[0] if message_count else None,
            last_message_at=message_timestamps[-1] if message_count else None,
        )
