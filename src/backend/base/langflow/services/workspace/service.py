"""Workspace run detail service."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from fastapi import HTTPException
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
    WorkspaceRunDetail,
    WorkspaceRunDisplayInfo,
    WorkspaceRunEventRead,
    WorkspaceRunMetricRead,
    WorkspaceRunStageRead,
    WorkspaceToolChoiceRead,
    WorkspaceTraceSummary,
)

if TYPE_CHECKING:
    from uuid import UUID

    from sqlmodel.ext.asyncio.session import AsyncSession

    from langflow.services.database.models.user.model import User

_RUN_NOT_FOUND = "Run not found"


def _run_not_found() -> HTTPException:
    return HTTPException(status_code=404, detail=_RUN_NOT_FOUND)


async def _get_user_flow_or_404(session: AsyncSession, current_user: User, flow_id: UUID) -> Flow:
    """Return a flow only when it belongs to the current user."""
    try:
        stmt = select(Flow).where(Flow.id == flow_id).where(Flow.user_id == current_user.id)
        flow = (await session.exec(stmt)).first()
    except Exception as exc:
        raise _run_not_found() from exc

    if flow is None:
        raise _run_not_found()

    return flow


class WorkspaceRunService:
    """Read service for Agent Workspace run data."""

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
        if run.trace_id:
            trace_summary = WorkspaceTraceSummary(trace_id=run.trace_id, has_trace=True)

        return WorkspaceRunDetail(
            id=run.id,
            flow_id=run.flow_id,
            session_id=run.session_id,
            trace_id=run.trace_id,
            title=run.title,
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
            display=WorkspaceRunService._build_display_info(run, stages, approval_requests, metrics),
            metadata_json=run.metadata_json,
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
    ) -> WorkspaceRunDisplayInfo:
        """Build frontend-oriented display metadata without exposing raw child payloads."""
        pending_approvals = sum(1 for request in approval_requests if request.status.upper() == "PENDING")
        metrics_text = {
            metric.name: f"{metric.value:g}{f' {metric.unit}' if metric.unit else ''}"
            for metric in metrics
            if metric.name
        }
        stage_summary = WorkspaceRunService._build_stage_summary(stages)
        active_count = stage_summary.get("ACTIVE", 0)
        completed_count = stage_summary.get("DONE", 0)

        return WorkspaceRunDisplayInfo(
            environment_chip_text=run.environment,
            scope_chip_text=run.scope,
            scope_locked=run.scope is not None,
            tenant_chip_text=run.tenant_id,
            top_bar_title=run.title,
            status_text=run.status,
            progress_letters=[stage.label[:1].upper() for stage in stages if stage.label],
            metrics_text=metrics_text,
            approvals_text=f"{pending_approvals} pending" if pending_approvals else None,
            unread_notifications_count=active_count,
            run_header_chip_values={
                "runId": WorkspaceRunService._format_run_display_id(run.id),
                "status": run.status.value,
                **(
                    {"startedAt": started_at}
                    if (started_at := WorkspaceRunService._format_started_at(run.started_at))
                    else {}
                ),
                "stagesComplete": str(completed_count),
            },
        )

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
