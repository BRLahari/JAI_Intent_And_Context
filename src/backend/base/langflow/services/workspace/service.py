"""Workspace run detail service."""

from __future__ import annotations

import ast
import asyncio
import base64
import copy
import json
import math
import os
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import partial
from typing import TYPE_CHECKING, Any, Literal, Protocol
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import BackgroundTasks, HTTPException, UploadFile, status
from lfx.extension.migration.rewrite import migrate_flow_payload
from lfx.log.logger import logger
from lfx.observability.workspace import (
    EvidenceSourceObservation,
    GuardrailDecisionObservation,
    MemoryEntryObservation,
    WorkspaceObservationContext,
    set_workspace_observation_recorder,
    workspace_observation_context,
)
from lfx.schema.schema import InputValueRequest
from sqlalchemy import delete, func, or_
from sqlmodel import col, select
from sse_starlette.sse import EventSourceResponse

from langflow.api.utils.flow_utils import compute_virtual_flow_id
from langflow.api.v1.schemas import FlowDataRequest
from langflow.memory import aadd_messagetables
from langflow.services.database.models.flow.model import AccessTypeEnum, Flow
from langflow.services.database.models.jobs.model import Job, JobStatus
from langflow.services.database.models.message.model import MessageTable
from langflow.services.database.models.traces.model import SpanTable, TraceTable
from langflow.services.database.models.workspace import (
    WorkspaceApprovalRequest,
    WorkspaceEvidenceScope,
    WorkspaceEvidenceSource,
    WorkspaceGuardrailCheck,
    WorkspaceGuardrailEvent,
    WorkspaceMemoryEntry,
    WorkspaceOpsMetric,
    WorkspaceRun,
    WorkspaceRunAttachment,
    WorkspaceRunEvent,
    WorkspaceRunStage,
    WorkspaceToolChoice,
)
from langflow.services.deps import get_answer_cache_service, get_queue_service, session_scope
from langflow.services.tracing.formatting import safe_int_tokens
from langflow.services.workspace.attachments import WorkspaceAttachmentStorageAdapter
from langflow.services.workspace.response_usage import record_response_elapsed
from langflow.services.workspace.schemas import (
    WorkspaceApprovalRequestListResponse,
    WorkspaceApprovalRequestRead,
    WorkspaceApprovalRequestResolve,
    WorkspaceEvidenceScopeListResponse,
    WorkspaceEvidenceScopeRead,
    WorkspaceEvidenceSourceItem,
    WorkspaceEvidenceSourceRead,
    WorkspaceGuardrailCheckRead,
    WorkspaceGuardrailEventRead,
    WorkspaceLatencySample,
    WorkspaceMemoryEntryRead,
    WorkspaceMemoryLedgerEntryRead,
    WorkspaceMemoryRollbackRequest,
    WorkspaceMemoryRollbackResponse,
    WorkspaceMessageSummary,
    WorkspaceOpsEvalMetric,
    WorkspaceOpsMetricRead,
    WorkspaceOpsSignal,
    WorkspaceRegressionWatch,
    WorkspaceRunAttachmentRead,
    WorkspaceRunBranchCreate,
    WorkspaceRunCancelRequest,
    WorkspaceRunCancelResponse,
    WorkspaceRunCreate,
    WorkspaceRunDetail,
    WorkspaceRunDisplayInfo,
    WorkspaceRunEventItem,
    WorkspaceRunEventListResponse,
    WorkspaceRunEventRead,
    WorkspaceRunEvidenceResponse,
    WorkspaceRunExport,
    WorkspaceRunExportAuditMetadata,
    WorkspaceRunExportEvidence,
    WorkspaceRunExportMemoryEntry,
    WorkspaceRunExportMessage,
    WorkspaceRunExportOpsMetric,
    WorkspaceRunExportTrace,
    WorkspaceRunGuardrailsResponse,
    WorkspaceRunListItem,
    WorkspaceRunListResponse,
    WorkspaceRunMemoryExportResponse,
    WorkspaceRunMemoryResponse,
    WorkspaceRunMessageCreate,
    WorkspaceRunMessageCreateResponse,
    WorkspaceRunMessageListResponse,
    WorkspaceRunMessageRead,
    WorkspaceRunMetricRead,
    WorkspaceRunOpsResponse,
    WorkspaceRunPlanStep,
    WorkspaceRunStageRead,
    WorkspaceRunStatus,
    WorkspaceRunSummary,
    WorkspaceRunTopBarApprovalSummary,
    WorkspaceRunTopBarMetricsText,
    WorkspaceRunTopBarNotificationSummary,
    WorkspaceRunTopBarResponse,
    WorkspaceRunTopBarStage,
    WorkspaceRunUpdate,
    WorkspaceSessionDisplayTitleGenerationRequest,
    WorkspaceSessionListItem,
    WorkspaceSessionListResponse,
    WorkspaceSessionRenameRequest,
    WorkspaceToolChoiceRead,
    WorkspaceTraceResponse,
    WorkspaceTraceSummary,
    WorkspaceTraceSummaryResponse,
    WorkspaceUserUsageWindowResponse,
)
from langflow.services.workspace.session_title_generation import WorkspaceSessionTitleGenerationService
from langflow.services.workspace.stage_progress import finish_task_stages, initialize_task_stages, update_task_stages

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from sqlmodel.ext.asyncio.session import AsyncSession

    from langflow.services.database.models.user.model import User

_RUN_NOT_FOUND = "Run not found"
_INVALID_CURSOR = "Invalid cursor"
_SECONDS_PER_MINUTE = 60
_MINUTES_PER_HOUR = 60
_HOURS_PER_DAY = 24
_DEFAULT_MESSAGE_LIST_LIMIT = 50
_DEFAULT_EVENT_LIST_LIMIT = 100
_WORKSPACE_PROMPT_ECHO_DEDUP_SECONDS = 5
_WORKSPACE_PROMPT_ECHO_MIN_SUBSTRING_LENGTH = 40
_WORKSPACE_PROMPT_ECHO_TOKEN_OVERLAP_THRESHOLD = 0.8
_SESSION_TITLE_STREAM_WAIT_SECONDS = 2


def _workspace_build_timeout_from_env(env_name: str, default: float, *, allow_disabled: bool = False) -> float | None:
    raw_value = os.getenv(env_name)
    if raw_value is None or raw_value.strip() == "":
        return None if allow_disabled and default <= 0 else default
    try:
        parsed_value = float(raw_value)
    except ValueError:
        logger.warning(f"Invalid {env_name}={raw_value!r}; using default {default:.1f}")
        return None if allow_disabled and default <= 0 else default
    if parsed_value <= 0:
        if allow_disabled:
            return None
        logger.warning(f"Invalid {env_name}={raw_value!r}; using default {default:.1f}")
        return default
    return parsed_value


WORKSPACE_BUILD_FIRST_EVENT_TIMEOUT_S = _workspace_build_timeout_from_env("WORKSPACE_BUILD_FIRST_EVENT_TIMEOUT_S", 30)
WORKSPACE_BUILD_IDLE_TIMEOUT_S = _workspace_build_timeout_from_env("WORKSPACE_BUILD_IDLE_TIMEOUT_S", 120)
WORKSPACE_BUILD_MAX_DURATION_S = _workspace_build_timeout_from_env(
    "WORKSPACE_BUILD_MAX_DURATION_S", 0, allow_disabled=True
)
# Backward-compatible aliases for existing tests/imports.
_WORKSPACE_BUILD_FIRST_EVENT_TIMEOUT_SECONDS = WORKSPACE_BUILD_FIRST_EVENT_TIMEOUT_S
_WORKSPACE_BUILD_IDLE_TIMEOUT_SECONDS = WORKSPACE_BUILD_IDLE_TIMEOUT_S
_MAX_WORKSPACE_LIST_LIMIT = 100
_DEFAULT_WORKSPACE_SESSION_ID = "default-session"
_DEFAULT_WORKSPACE_SESSION_TITLE = "Default Session"
_SESSION_CURSOR_AFTER_DEFAULT_ID = "\U0010ffff"
_MIN_HANDOFF_ACTORS = 2
_MAX_WORKSPACE_EVENT_SUMMARY_LENGTH = 160
_WORKSPACE_EVENT_SUMMARY_ELLIPSIS_LENGTH = 157
_TERMINAL_RUN_STATUSES = {WorkspaceRunStatus.COMPLETED, WorkspaceRunStatus.FAILED}
_ACTIVE_RUN_STATUSES = {WorkspaceRunStatus.RUNNING}
_P95_METRIC_NAMES = {"p95", "p95_ms", "latency_p95", "latency_p95_ms"}
_TOKEN_METRIC_NAMES = {"tokens", "token_count", "total_tokens"}
_COST_METRIC_NAMES = {"cost", "cost_usd", "total_cost"}
_EVENT_COUNT_METRIC_NAMES = {"events", "event_count", "total_events"}
_TEXT_DELTA_KEYS = ("delta", "chunk", "token", "text", "content", "message")
_NON_CONVERSATION_MESSAGE_MARKERS = {
    "agent steps",
    "agent_steps",
    "tool",
    "tool use",
    "tool_use",
    "tool result",
    "tool_result",
    "tools",
    "status",
    "trace",
    "traces",
    "debug",
}
_TOPBAR_METRIC_NAMES = _P95_METRIC_NAMES | _TOKEN_METRIC_NAMES | _COST_METRIC_NAMES | _EVENT_COUNT_METRIC_NAMES
_ATTENTION_EVENT_LEVELS = {"warning", "error", "attention"}
_RESUMABLE_RUN_STATUSES = {WorkspaceRunStatus.PENDING, WorkspaceRunStatus.BLOCKED}
_SSE_REDACTED_VALUE = "[REDACTED]"
_SUPPORTED_WORKSPACE_STREAM_EVENTS = {
    "run.created",
    "run.branched",
    "run.branch.created",
    "run.status.updated",
    "run.stage.updated",
    "message.created",
    "workspace.build.started",
    "session.promoted",
    "session.renamed",
    "session.deleted",
    "session.archived",
    "trace.event.created",
    "guardrail.check.updated",
    "approval.created",
    "approval.resolved",
    "memory.entry.created",
    "ops.metric.updated",
    "run.completed",
    "run.failed",
    "evidence.source.created",
}
_WORKSPACE_STREAM_EVENT_ALIASES = {
    "created": "run.created",
    "run_created": "run.created",
    "workspace.run.created": "run.created",
    "status.updated": "run.status.updated",
    "status.update": "run.status.updated",
    "status_update": "run.status.updated",
    "run.updated": "run.status.updated",
    "stage.updated": "run.stage.updated",
    "stage.update": "run.stage.updated",
    "stage_update": "run.stage.updated",
    "workspace.session.promoted": "session.promoted",
    "session_promoted": "session.promoted",
    "session_renamed": "session.renamed",
    "session_deleted": "session.deleted",
    "session_archived": "session.archived",
    "trace.created": "trace.event.created",
    "trace.event": "trace.event.created",
    "trace_event": "trace.event.created",
    "guardrail.updated": "guardrail.check.updated",
    "guardrail.check.update": "guardrail.check.updated",
    "guardrail_check_updated": "guardrail.check.updated",
    "evidence.created": "evidence.source.created",
    "evidence.source.create": "evidence.source.created",
    "evidence_source_created": "evidence.source.created",
    "metric.updated": "ops.metric.updated",
    "metric.update": "ops.metric.updated",
    "ops.updated": "ops.metric.updated",
    "completed": "run.completed",
    "failed": "run.failed",
}
_PUBLIC_EVIDENCE_SOURCE_TYPES = {
    "table",
    "query",
    "document",
    "knowledge_base",
    "file",
    "api",
    "policy",
    "public_document",
    "web",
    "database",
}
_EVIDENCE_REDACTED_NAME = "[REDACTED]"
# Evidence freshness thresholds, in seconds. A source reads as "fresh" within the hour, "aging"
# within the day, and "stale" beyond it. "stale" is one of the statuses the inspector's warning
# dot treats as needing attention (STALE_FRESHNESS_STATUSES in inspectorTabDots.ts).
_EVIDENCE_FRESHNESS_AGING_AFTER_SECONDS = 60 * 60
_EVIDENCE_FRESHNESS_STALE_AFTER_SECONDS = 24 * 60 * 60
_SAFE_EVIDENCE_METADATA_KEYS = {
    "documentid",
    "sourceid",
    "chunkid",
    "page",
    "section",
    "uri",
    "url",
    "domain",
    "title",
    "score",
    "rank",
    "freshness",
    "confidence",
    "sequence",
    "messageid",
    "querymessageid",
    "workspacemessageid",
    "workspacesessionid",
    "sourceflowid",
    "toolcallid",
    "toolname",
    "policyid",
    "policyname",
    "componentname",
    "database",
    "schema",
    "table",
    "queryhash",
    "rowsscanned",
    # Derived display values for the inspector's freshness bar and stale warning dot. Both are
    # computed from timestamps, carry no source content, and must survive sanitization when a
    # component supplies them directly rather than letting the server derive them.
    "freshnessscore",
    "freshnessstatus",
}
_WORKSPACE_POLICIES_GENERATE_ERROR = (
    "Policies Generate mode is not supported in Agent Workspace runtime. "
    "Switch to Guard mode or pre-generate guard code."
)
_WORKSPACE_POLICIES_MISSING_GUARD_ARTIFACT_ERROR = "missing_guard_artifact"
_WORKSPACE_POLICIES_INVALID_GUARD_ARTIFACT_ERROR = "invalid_guard_artifact"
_WORKSPACE_POLICIES_GUARD_RESULT_FILENAMES = ("result.json", "results.json")
_SAFE_RUNTIME_METADATA_KEYS = _SAFE_EVIDENCE_METADATA_KEYS | {
    "sequence",
    "messageid",
    "querymessageid",
    "toolcallid",
    "toolname",
    "policyid",
    "policyname",
    "componentname",
    "decisionid",
    "database",
    "schema",
    "table",
    "queryhash",
    "rowsscanned",
    "restricted",
    "restrictedname",
    "namerestricted",
    "visibility",
    "access",
    "classification",
    "dataclassification",
    "source",
    # Answer-cache economics. Deliberately not named "*tokens*": the workspace secret
    # filter treats any key containing "token" as a credential, so a token *count*
    # gets stripped. Renaming the key is safer than weakening that filter.
    "generationusage",
    "usagesaved",
}
_SAFE_GUARDRAIL_METADATA_KEYS = {
    "sequence",
    "messageid",
    "workspacemessageid",
    "workspacesessionid",
    "sourceflowid",
    "toolname",
    "toolcallid",
    "policyid",
    "policyname",
    "componentname",
    "decisionid",
    "errortype",
}
_CANONICAL_RUNTIME_METADATA_KEYS = {
    "toolname": "toolName",
    "toolcallid": "toolCallId",
    "policyname": "policyName",
    "policyid": "policyId",
    "componentname": "componentName",
    "decisionid": "decisionId",
    "workspacemessageid": "workspaceMessageId",
    "workspacesessionid": "workspaceSessionId",
    "sourceflowid": "sourceFlowId",
    "source": "source",
    # The evidence inspector reads these exact camelCase keys off source metadata.
    "freshnessscore": "freshnessScore",
    "freshnessstatus": "freshnessStatus",
}
_SENSITIVE_EVIDENCE_SOURCE_NAME_KEYS = {
    "secret",
    "credential",
    "credentials",
    "token",
    "password",
    "apikey",
    "authorization",
    "rawtoolinput",
    "rawtooloutput",
    "rawsql",
    "prompt",
    "reasoning",
    "privateprompt",
    "hiddenprompt",
    "chainofthought",
}
_SUPPORTED_EVIDENCE_SOURCE_TYPES = {
    "table",
    "query",
    "document",
    "knowledge_base",
    "file",
    "api",
    "policy",
    "public_document",
    "web",
    "unknown",
    "database",
}
_SOURCE_IDENTIFYING_EVIDENCE_METADATA_KEYS = {
    "chunkid",
    "database",
    "documentid",
    "domain",
    "page",
    "schema",
    "section",
    "sourceid",
    "table",
    "title",
    "uri",
    "url",
}
_SENSITIVE_WORKSPACE_EVENT_KEY_PARTS = (
    "secret",
    "credential",
    "token",
    "apikey",
    "password",
    "privateprompt",
    "hiddenprompt",
    "reasoning",
    "chainofthought",
    "rawtoolpayload",
    "rawtoolinput",
    "rawtoolinputs",
    "rawtooloutput",
    "rawtooloutputs",
    "toolinput",
    "toolinputs",
    "tooloutput",
    "tooloutputs",
)
_TENANT_MEMORY_SCOPE = "tenant"
_TRUSTED_TENANT_ID_ATTRS = ("tenant_id", "workspace_id", "organization_id")
_TENANT_MEMORY_ROLE_ATTRS = ("role", "roles", "groups")
_TENANT_MEMORY_PERMISSION_ATTRS = ("permissions", "permission", "scopes", "scope", "capabilities", "capability")
_TENANT_MEMORY_ELEVATED_ROLES = {
    "admin",
    "owner",
    "tenant_admin",
    "tenant-admin",
    "workspace_admin",
    "workspace-admin",
    "organization_admin",
    "organization-admin",
    "org_admin",
    "org-admin",
    "memory_admin",
    "memory-admin",
}
_TENANT_MEMORY_READ_PERMISSIONS = {
    "tenant:read",
    "tenant_memory:read",
    "memory:tenant:read",
    "workspace:tenant_memory:read",
    "workspace.memory.tenant.read",
    "workspace_memory:tenant:read",
    "workspace_memory.read_tenant",
}
_TENANT_MEMORY_ROLLBACK_PERMISSIONS = _TENANT_MEMORY_READ_PERMISSIONS | {
    "tenant:rollback",
    "tenant_memory:rollback",
    "memory:tenant:rollback",
    "workspace:tenant_memory:rollback",
    "workspace.memory.tenant.rollback",
    "workspace_memory:tenant:rollback",
    "workspace_memory.rollback_tenant",
}
_TENANT_MEMORY_EXPORT_PERMISSIONS = _TENANT_MEMORY_READ_PERMISSIONS | {
    "tenant:export",
    "tenant_memory:export",
    "memory:tenant:export",
    "workspace:tenant_memory:export",
    "workspace.memory.tenant.export",
    "workspace_memory:tenant:export",
    "workspace_memory.export_tenant",
}
_TENANT_MEMORY_READ_PERMISSIONS = (
    _TENANT_MEMORY_READ_PERMISSIONS | _TENANT_MEMORY_ROLLBACK_PERMISSIONS | _TENANT_MEMORY_EXPORT_PERMISSIONS
)
_TENANT_MEMORY_READ_FLAGS = ("can_read_tenant_memory", "can_manage_tenant_memory")
_TENANT_MEMORY_ROLLBACK_FLAGS = ("can_rollback_tenant_memory", "can_manage_tenant_memory")
_TENANT_MEMORY_EXPORT_FLAGS = ("can_export_tenant_memory", "can_manage_tenant_memory")


class WorkspaceRunContinuationAdapter(Protocol):
    """Narrow adapter for products that can resume terminal workspace runs."""

    def can_continue_terminal_run(self, run: WorkspaceRun, payload: WorkspaceRunMessageCreate) -> bool:
        """Return whether a terminal run can accept a continuation message."""
        ...


class NoopWorkspaceRunContinuationAdapter:
    """Default adapter: reject terminal-run messages unless an execution path opts in."""

    def can_continue_terminal_run(self, run: WorkspaceRun, payload: WorkspaceRunMessageCreate) -> bool:  # noqa: ARG002
        return False


class WorkspaceStreamRunContinuationAdapter:
    """Adapter for Workspace SSE messages, where a run represents a conversation thread."""

    def can_continue_terminal_run(self, run: WorkspaceRun, payload: WorkspaceRunMessageCreate) -> bool:  # noqa: ARG002
        return run.status in _TERMINAL_RUN_STATUSES


@dataclass(frozen=True)
class WorkspaceAssistantCandidate:
    text: str
    company_data_used: bool | None = None
    outcome: Literal["success", "policy_denied"] = "success"
    source: str = "tool_output"


@dataclass
class WorkspaceBuildStreamState:
    visible_assistant_output_seen: bool = False
    workspace_build_started_job_id: str | None = None
    graph_run_id: str | None = None
    safe_tool_result_candidates: list[WorkspaceAssistantCandidate] = field(default_factory=list)
    safe_tool_result_texts: list[str] = field(default_factory=list)
    memory_result_texts: list[str] = field(default_factory=list)
    policy_result_texts: list[str] = field(default_factory=list)
    evidence_result_texts: list[str] = field(default_factory=list)
    suppressed_prompt_echo_count: int = 0
    message_delta_count: int = 0
    last_message_delta_text: str | None = None
    accumulated_message_delta_text: str = ""
    assistant_message_created_count: int = 0
    assistant_message_completed_count: int = 0
    hidden_add_message_count: int = 0
    trace_event_count: int = 0
    error_seen: bool = False
    build_end_seen: bool = False
    cancelled_seen: bool = False
    event_counts: dict[str, int] = field(default_factory=dict)
    last_fallback_candidate_outcome: Literal["success", "policy_denied"] | None = None


def _run_not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_RUN_NOT_FOUND)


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


def _encode_session_cursor(updated_at: datetime | None, session_id: str) -> str:
    """Encode the session-list-specific cursor from an item timestamp and stable session id."""
    cursor_updated_at = updated_at or datetime.min.replace(tzinfo=timezone.utc)
    if cursor_updated_at.tzinfo is None:
        cursor_updated_at = cursor_updated_at.replace(tzinfo=timezone.utc)
    payload = {"updated_at": cursor_updated_at.isoformat(), "session_id": session_id}
    return base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode()


def _decode_session_cursor(cursor: str) -> tuple[datetime, str]:
    """Decode the session-list-specific cursor used by list_sessions."""
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())
        updated_at = datetime.fromisoformat(payload["updated_at"])
        session_id = str(payload["session_id"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise _invalid_cursor() from exc
    return updated_at, session_id


def _encode_message_cursor(message: MessageTable) -> str:
    payload = {"timestamp": message.timestamp.isoformat(), "id": str(message.id)}
    return base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode()


def _decode_message_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())
        timestamp = datetime.fromisoformat(payload["timestamp"])
        message_id = UUID(payload["id"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise _invalid_cursor() from exc
    return timestamp, message_id


def _encode_event_cursor(event: WorkspaceRunEvent) -> str:
    payload = {"created_at": event.created_at.isoformat(), "sequence": event.sequence, "id": str(event.id)}
    return base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode()


def _decode_event_cursor(cursor: str) -> tuple[int, datetime, UUID]:
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())
        sequence = int(payload["sequence"])
        created_at = datetime.fromisoformat(payload["created_at"])
        event_id = UUID(payload["id"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise _invalid_cursor() from exc
    return sequence, created_at, event_id


def _normalize_sensitive_key(key: str) -> str:
    return "".join(character for character in key.lower() if character.isalnum())


def _is_sensitive_workspace_event_key(key: str) -> bool:
    normalized_key = _normalize_sensitive_key(key)
    if any(part in normalized_key for part in _SENSITIVE_WORKSPACE_EVENT_KEY_PARTS):
        return True
    return (
        "raw" in normalized_key
        and "tool" in normalized_key
        and any(part in normalized_key for part in ("input", "output", "payload"))
    )


def redact_workspace_event_payload(payload: Any) -> Any:
    """Recursively mask sensitive workspace stream payload values."""
    if isinstance(payload, dict):
        return {
            key: (
                _SSE_REDACTED_VALUE
                if _is_sensitive_workspace_event_key(str(key))
                else redact_workspace_event_payload(value)
            )
            for key, value in payload.items()
        }
    if isinstance(payload, list):
        return [redact_workspace_event_payload(item) for item in payload]
    if isinstance(payload, tuple):
        return [redact_workspace_event_payload(item) for item in payload]
    return payload


_SOURCE_VALUE_MAX_LENGTH = 128
_SENSITIVE_SOURCE_VALUE_PATTERNS = (
    re.compile(
        r"(?:^|[?&;\s_-])"
        r"(api[-_ ]?key|access[-_ ]?key|authorization|bearer|credential|password|secret|signature|sig|token)=",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:^|[\s:])(bearer|token)\s+[A-Za-z0-9._~+/=-]{12,}",
        re.IGNORECASE,
    ),
    re.compile(r"x-amz-(signature|credential|security-token)", re.IGNORECASE),
    re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
)


def _source_url_has_userinfo_credentials(source: str) -> bool:
    """Return whether a URL-like source embeds credentials in userinfo."""
    try:
        parsed = urlsplit(source)
    except ValueError:
        return False
    return bool(parsed.scheme and parsed.netloc and (parsed.username or parsed.password))


def _safe_workspace_source_value(source: Any) -> str | None:
    """Return a display-safe memory source or a redaction marker for secret-like values."""
    if not isinstance(source, str):
        return None
    safe_source = source.strip()
    if not safe_source:
        return None
    if _is_sensitive_workspace_event_key(safe_source):
        return _SSE_REDACTED_VALUE
    if _source_url_has_userinfo_credentials(safe_source):
        return _SSE_REDACTED_VALUE
    if any(pattern.search(safe_source) for pattern in _SENSITIVE_SOURCE_VALUE_PATTERNS):
        return _SSE_REDACTED_VALUE
    return safe_source[:_SOURCE_VALUE_MAX_LENGTH]


def _normalize_workspace_stream_event_name(event_name: str | None) -> str:
    raw_event_name = (event_name or "").strip()
    if raw_event_name in _SUPPORTED_WORKSPACE_STREAM_EVENTS:
        return raw_event_name
    lower_event_name = raw_event_name.lower()
    if alias_event_name := _WORKSPACE_STREAM_EVENT_ALIASES.get(lower_event_name):
        return alias_event_name
    normalized_event_name = lower_event_name.replace("-", ".").replace("_", ".")
    if normalized_event_name in _SUPPORTED_WORKSPACE_STREAM_EVENTS:
        return normalized_event_name
    if normalized_event_name.startswith("workspace.run."):
        normalized_event_name = normalized_event_name.removeprefix("workspace.run.")
        if normalized_event_name in _SUPPORTED_WORKSPACE_STREAM_EVENTS:
            return normalized_event_name
    return _WORKSPACE_STREAM_EVENT_ALIASES.get(normalized_event_name, "trace.event.created")


def _safe_trace_metadata_value(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return _utc_isoformat(value)
    if isinstance(value, str | int | float | bool) or value is None:
        return value
    return str(value)


def _safe_trace_metadata(
    source: dict[str, Any] | None, allowed_keys: set[str], *, canonical_keys: dict[str, str] | None = None
) -> dict[str, Any]:
    if not source:
        return {}
    redacted = redact_workspace_event_payload(source)
    safe: dict[str, Any] = {}
    for key, value in redacted.items():
        normalized_key = _normalize_sensitive_key(str(key))
        if normalized_key not in allowed_keys or _is_sensitive_workspace_event_key(str(key)):
            continue
        output_key = (canonical_keys or {}).get(normalized_key, str(key))
        safe[output_key] = _safe_trace_metadata_value(value)
    return safe


def _span_identifier(span: Any) -> str:
    return str(span.id)


def _span_type_value(span: Any) -> str:
    span_type = getattr(span, "span_type", None)
    return str(getattr(span_type, "value", span_type) or "chain")


def _span_status_value(span: Any) -> str:
    status = getattr(span, "status", None)
    return str(getattr(status, "value", status) or "unset")


def _span_timestamp(value: datetime | None) -> str | None:
    return _utc_isoformat(value) if value else None


def map_trace_to_workspace_lanes(spans: list[Any]) -> list[dict[str, Any]]:
    """Map trace spans into safe workspace lane records without prompt/tool payloads."""
    lane_counts: Counter[str] = Counter(_span_type_value(span) for span in spans)
    return [
        {
            "id": f"lane:{span_type}",
            "label": span_type.replace("_", " ").title(),
            "span_type": span_type,
            "span_count": lane_counts[span_type],
        }
        for span_type in sorted(lane_counts)
    ]


def map_trace_to_workspace_segments(spans: list[Any]) -> list[dict[str, Any]]:
    """Map trace spans into safe timeline segments, excluding inputs, outputs, prompts, and tool payloads."""
    allowed_metadata = {"attempt", "retry", "retrygroup", "retrygroupid", "maxattempts"}
    earliest_timestamp = datetime.min.replace(tzinfo=timezone.utc)
    ordered_spans = sorted(
        spans, key=lambda span: (getattr(span, "start_time", None) or earliest_timestamp, str(span.id))
    )
    return [
        {
            "id": _span_identifier(span),
            "lane_id": f"lane:{_span_type_value(span)}",
            "parent_id": str(span.parent_span_id) if getattr(span, "parent_span_id", None) else None,
            "name": str(getattr(span, "name", "")),
            "span_type": _span_type_value(span),
            "status": _span_status_value(span),
            "start_time": _span_timestamp(getattr(span, "start_time", None)),
            "end_time": _span_timestamp(getattr(span, "end_time", None)),
            "duration_ms": getattr(span, "latency_ms", 0),
            "metadata": _safe_trace_metadata(getattr(span, "attributes", None), allowed_metadata),
        }
        for span in ordered_spans
    ]


def map_transactions_to_workspace_events(events: list[WorkspaceRunEvent]) -> list[dict[str, Any]]:
    """Map workspace run events into the safe normalized trace timeline source."""
    safe_metadata_keys = {"level", "status", "stage", "attempt", "retry", "retrygroup", "retrygroupid", "maxattempts"}
    return [
        {
            "id": str(event.id),
            "sequence": event.sequence,
            "event_type": event.event_type,
            "actor": event.actor,
            "summary": event.summary,
            "created_at": _utc_isoformat(event.created_at),
            "metadata": _safe_trace_metadata(event.payload_json, safe_metadata_keys),
        }
        for event in sorted(events, key=lambda item: (item.created_at, item.sequence, str(item.id)))
    ]


async def _start_workspace_flow_build(**kwargs: Any) -> str:
    from langflow.api.build import start_flow_build

    return await start_flow_build(**kwargs)


def _workspace_sse_payload(envelope: dict[str, Any]) -> dict[str, str]:
    redacted_envelope = redact_workspace_event_payload(envelope)
    return {
        "event": str(redacted_envelope["event"]),
        "data": json.dumps(redacted_envelope, default=str, separators=(",", ":")),
    }


def _utc_isoformat(value: datetime | None = None) -> str:
    timestamp = value or datetime.now(timezone.utc)
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return timestamp.astimezone(timezone.utc).isoformat()


def _normalized_workspace_message_text(value: str | None) -> str:
    """Return a stable comparison key for workspace prompt de-duplication."""
    return " ".join((value or "").split())


def _message_workspace_run_id(message: MessageTable) -> str | None:
    metadata = message.session_metadata if isinstance(message.session_metadata, dict) else {}
    value = metadata.get("workspace_run_id")
    return str(value) if value is not None else None


def _workspace_message_timestamp_bucket(message: MessageTable) -> datetime:
    timestamp = WorkspaceRunService._normalize_datetime(message.timestamp)  # noqa: SLF001
    return timestamp.replace(microsecond=0)


def _workspace_message_role_priority(message: MessageTable) -> int:
    actor = WorkspaceRunService._derive_message_actor(message.sender, message.sender_name)  # noqa: SLF001
    if actor == "user":
        return 0
    if actor == "assistant":
        return 1
    if actor == "tool":
        return 2
    return 3


def _order_workspace_transcript_messages(messages: list[MessageTable]) -> list[MessageTable]:
    """Return causal transcript order while keeping timestamp ordering across distinct seconds."""
    return [
        message
        for _, message in sorted(
            enumerate(messages),
            key=lambda indexed_message: (
                _workspace_message_timestamp_bucket(indexed_message[1]),
                indexed_message[1].session_id,
                _workspace_message_role_priority(indexed_message[1]),
                indexed_message[0],
            ),
        )
    ]


def _is_workspace_hidden_message(message: MessageTable) -> bool:
    metadata = message.session_metadata if isinstance(message.session_metadata, dict) else {}
    return metadata.get("workspace_hidden") is True


def _parse_workspace_memory_expires_at(value: str | None) -> datetime | None:
    if value is None:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        logger.warning("Ignoring invalid workspace memory expiration timestamp")
        return None


class _WorkspaceRuntimeObservationRecorder:
    """Persist workspace runtime observations without coupling lfx to backend sessions."""

    def __init__(self, current_user: User) -> None:
        self.current_user = current_user

    async def record_guardrail_decision(
        self,
        context: WorkspaceObservationContext,
        observation: GuardrailDecisionObservation,
    ) -> None:
        if context.run_id is None:
            return
        try:
            async with session_scope() as recorder_session:
                await WorkspaceRunService.record_guardrail_decision(
                    recorder_session,
                    self.current_user,
                    UUID(context.run_id),
                    tool_name=observation.tool_name,
                    status=observation.status,
                    message=observation.message,
                    policy_name=observation.policy_name,
                    policy_id=observation.policy_id,
                    component_name=observation.component_name,
                    metadata={
                        **observation.metadata,
                        "workspace_message_id": context.message_id,
                        "workspace_session_id": context.session_id,
                        "source_flow_id": context.source_flow_id,
                    },
                )
        except Exception:  # noqa: BLE001
            logger.exception("Failed to persist workspace guardrail observation")

    async def record_evidence_source(
        self,
        context: WorkspaceObservationContext,
        observation: EvidenceSourceObservation,
    ) -> None:
        if context.run_id is None:
            return
        try:
            async with session_scope() as recorder_session:
                await WorkspaceRunService.record_evidence_source(
                    recorder_session,
                    self.current_user,
                    UUID(context.run_id),
                    source_type=observation.source_type,
                    name=observation.name,
                    confidence=observation.confidence,
                    freshness=observation.freshness,
                    metadata={
                        **observation.metadata,
                        "workspace_message_id": context.message_id,
                        "workspace_session_id": context.session_id,
                        "source_flow_id": context.source_flow_id,
                    },
                )
        except Exception:  # noqa: BLE001
            logger.exception("Failed to persist workspace evidence observation")

    async def record_memory_entry(
        self,
        context: WorkspaceObservationContext,
        observation: MemoryEntryObservation,
    ) -> None:
        if context.run_id is None:
            return
        try:
            async with session_scope() as recorder_session:
                await WorkspaceRunService.record_memory_entry(
                    recorder_session,
                    self.current_user,
                    UUID(context.run_id),
                    scope=observation.scope,
                    key=observation.key,
                    value=observation.value or "",
                    operation=observation.operation,
                    reason=observation.reason,
                    expires_at=_parse_workspace_memory_expires_at(observation.expires_at),
                    rollback_allowed=observation.rollback_allowed,
                    metadata={
                        **observation.metadata,
                        "source": observation.source,
                        "workspaceMessageId": context.message_id,
                        "workspaceSessionId": context.session_id,
                        "sourceFlowId": context.source_flow_id,
                    },
                )
        except Exception:  # noqa: BLE001
            logger.exception("Failed to persist workspace memory observation")


class WorkspaceRunService:
    """Read service for Agent Workspace run data."""

    @staticmethod
    async def _verify_flow_access(session: AsyncSession, current_user: User, flow_id: UUID) -> Flow:
        """Return a flow only when it belongs to the current user."""
        stmt = select(Flow).where(Flow.id == flow_id).where(Flow.user_id == current_user.id)
        flow = (await session.exec(stmt)).first()
        if flow is None:
            raise _run_not_found()
        return flow

    @staticmethod
    async def _verify_public_source_flow(session: AsyncSession, source_flow_id: UUID) -> Flow:
        """Return the public source flow that backs a shared workspace namespace."""
        flow = (await session.exec(select(Flow).where(Flow.id == source_flow_id))).first()
        if flow is None or flow.access_type != AccessTypeEnum.PUBLIC:
            raise _run_not_found()
        return flow

    @staticmethod
    def _shared_workspace_flow_id(current_user: User, source_flow_id: UUID) -> UUID:
        """Return the current user's virtual shared-workspace persistence flow ID.

        The source flow is the public artifact users can open and run. The
        virtual flow ID is the per-user persistence namespace where workspace
        runs and messages for that public artifact are stored.
        """
        return compute_virtual_flow_id(current_user.id, source_flow_id)

    @staticmethod
    async def _shared_workspace_flow_id_for_source(
        session: AsyncSession, current_user: User, source_flow_id: UUID
    ) -> UUID:
        """Verify the public source flow and return this user's virtual flow ID.

        The source flow is the public artifact users can open and run. The
        virtual flow ID is the per-user persistence namespace where workspace
        runs and messages for that public artifact are stored.
        """
        await WorkspaceRunService._verify_public_source_flow(session, source_flow_id)
        return WorkspaceRunService._shared_workspace_flow_id(current_user, source_flow_id)

    @staticmethod
    async def shared_workspace_flow_id_for_source(
        session: AsyncSession, current_user: User, source_flow_id: UUID
    ) -> UUID:
        """Verify a public source flow and return this user's virtual workspace flow ID."""
        return await WorkspaceRunService._shared_workspace_flow_id_for_source(session, current_user, source_flow_id)

    @staticmethod
    async def _verify_shared_run_access(session: AsyncSession, current_user: User, run_id: UUID) -> WorkspaceRun:
        """Return a shared-workspace run only when it belongs to the current user namespace.

        Shared workspace runs are persisted under a server-derived virtual flow
        ID. Authorization must derive that namespace from the authenticated user
        and the server-written source-flow metadata instead of accepting any
        client-provided flow, tenant, or virtual namespace identifiers.
        """
        run = (await session.exec(select(WorkspaceRun).where(WorkspaceRun.id == run_id))).first()
        if run is None:
            raise _run_not_found()

        source_flow_id = WorkspaceRunService._shared_source_flow_id_from_metadata(run.metadata_json)
        await WorkspaceRunService._verify_public_source_flow(session, source_flow_id)
        virtual_flow_id = WorkspaceRunService._shared_workspace_flow_id(current_user, source_flow_id)
        if run.flow_id != virtual_flow_id or run.created_by != current_user.id:
            raise _run_not_found()
        return run

    @staticmethod
    async def _verify_run_access(
        session: AsyncSession, current_user: User, run_id: UUID, *, require_run_ownership: bool = False
    ) -> WorkspaceRun:
        """Return a run only when the current user is allowed to access it."""
        stmt = (
            select(WorkspaceRun)
            .join(Flow, WorkspaceRun.flow_id == Flow.id)
            .where(WorkspaceRun.id == run_id)
            .where(Flow.user_id == current_user.id)
        )
        if require_run_ownership:
            stmt = stmt.where(WorkspaceRun.created_by == current_user.id)

        run = (await session.exec(stmt)).first()
        if run is None:
            raise _run_not_found()
        return run

    @staticmethod
    async def verify_owned_run_access(session: AsyncSession, current_user: User, run_id: UUID) -> WorkspaceRun:
        """Return a run only when the flow and run are owned by the current user."""
        return await WorkspaceRunService._verify_run_access(session, current_user, run_id, require_run_ownership=True)

    @staticmethod
    async def verify_accessible_run_access(
        session: AsyncSession,
        current_user: User,
        run_id: UUID,
        *,
        require_run_ownership: bool = True,
    ) -> WorkspaceRun:
        """Return an owner/private or current-user shared-workspace run without leaking existence."""
        try:
            return await WorkspaceRunService._verify_run_access(
                session, current_user, run_id, require_run_ownership=require_run_ownership
            )
        except HTTPException as exc:
            if exc.status_code != status.HTTP_404_NOT_FOUND:
                raise

        return await WorkspaceRunService._verify_shared_run_access(session, current_user, run_id)

    @staticmethod
    def _normalize_datetime(value: datetime) -> datetime:
        """Normalize stored timestamps to timezone-aware UTC datetimes."""
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @staticmethod
    def _format_time_label(created_at: datetime | None, started_at: datetime | None = None) -> str:
        """Return a compact relative time label for a run timestamp."""
        reference_time = started_at or created_at
        if reference_time is None:
            return "now"
        elapsed = datetime.now(timezone.utc) - WorkspaceRunService._normalize_datetime(reference_time)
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
    def _run_time_label(run: WorkspaceRun) -> str:
        return WorkspaceRunService._format_time_label(run.created_at, run.started_at)

    @staticmethod
    def _make_session_id(run_id: UUID | None = None) -> str:
        """Generate a stable session ID; Agent Workspace display titles are mutable separately."""
        return f"workspace-run-{run_id or uuid4()}"

    @staticmethod
    def _build_run_list_item(run: WorkspaceRun) -> WorkspaceRunListItem:
        return WorkspaceRunListItem(
            id=run.id,
            title=run.title or "Untitled run",
            agent_name=WorkspaceRunService._metadata_text(run.metadata_json, "agent_name", "agentName"),
            status=run.status,
            time_label=WorkspaceRunService._format_time_label(run.created_at, run.started_at),
        )

    @staticmethod
    def _build_session_list_item(run: WorkspaceRun) -> WorkspaceSessionListItem:
        """Build a session row from a stable session ID and mutable run display title."""
        updated_at = run.updated_at or run.created_at
        metadata_title = WorkspaceRunService._metadata_optional_text(run.metadata_json, "display_title", "displayTitle")
        is_shared_default = bool(
            run.session_id and run.session_id == str(run.flow_id) and (run.metadata_json or {}).get("source_flow_id")
        )
        title = (
            metadata_title or (_DEFAULT_WORKSPACE_SESSION_TITLE if is_shared_default else run.title) or "Untitled run"
        )
        return WorkspaceSessionListItem(
            id=run.session_id or WorkspaceRunService._make_session_id(run.id),
            title=title,
            agent_name=WorkspaceRunService._metadata_text(run.metadata_json, "agent_name", "agentName"),
            status=run.status,
            time_label=WorkspaceRunService._format_time_label(updated_at, run.started_at),
            run_id=run.id,
            updated_at=updated_at,
        )

    @staticmethod
    def _build_default_session_list_item(session_id: str = _DEFAULT_WORKSPACE_SESSION_ID) -> WorkspaceSessionListItem:
        """Return the stable frontend default session row without requiring a database record."""
        return WorkspaceSessionListItem(
            id=session_id,
            title=_DEFAULT_WORKSPACE_SESSION_TITLE,
            has_messages=False,
            run_id=None,
            status=None,
            is_default=True,
        )

    @staticmethod
    def _session_item_matches_query(item: WorkspaceSessionListItem, query: str | None) -> bool:
        if not query:
            return True
        normalized_query = query.casefold()
        return any(normalized_query in value.casefold() for value in (item.id, item.title, item.agent_name) if value)

    @staticmethod
    def _session_sort_key(item: WorkspaceSessionListItem) -> tuple[datetime, str]:
        updated_at = item.updated_at or datetime.min.replace(tzinfo=timezone.utc)
        return (WorkspaceRunService._normalize_datetime(updated_at), item.id)

    @staticmethod
    def _is_default_session_id(session_id: str) -> bool:
        return session_id in {_DEFAULT_WORKSPACE_SESSION_ID, _DEFAULT_WORKSPACE_SESSION_TITLE}

    @staticmethod
    def _metadata_is_archived(metadata: dict[str, Any] | None) -> bool:
        return (metadata or {}).get("archived") is True

    @staticmethod
    def _is_archived_run(run: WorkspaceRun) -> bool:
        return WorkspaceRunService._metadata_is_archived(run.metadata_json)

    @staticmethod
    def _normalize_usage_window_now(now: datetime | None = None) -> datetime:
        """Return a timezone-aware UTC timestamp for usage-window calculations."""
        if now is None:
            return datetime.now(timezone.utc)
        return WorkspaceRunService._normalize_datetime(now)

    @staticmethod
    def _run_usage_interval(run: WorkspaceRun, now: datetime) -> tuple[datetime, datetime]:
        run_start = WorkspaceRunService._normalize_datetime(run.started_at or run.created_at)
        if run.completed_at:
            run_end = WorkspaceRunService._normalize_datetime(run.completed_at)
        elif run.failed_at:
            run_end = WorkspaceRunService._normalize_datetime(run.failed_at)
        elif run.status in {WorkspaceRunStatus.RUNNING, WorkspaceRunStatus.PENDING, WorkspaceRunStatus.BLOCKED}:
            run_end = now
        elif run.updated_at:
            run_end = WorkspaceRunService._normalize_datetime(run.updated_at)
        else:
            run_end = run_start
        return run_start, max(run_start, run_end)

    @staticmethod
    def _interval_overlaps(
        start: datetime | None, end: datetime | None, window_start: datetime, window_end: datetime
    ) -> bool:
        if start is None:
            return False
        normalized_start = WorkspaceRunService._normalize_datetime(start)
        normalized_end = WorkspaceRunService._normalize_datetime(end or start)
        return normalized_start <= window_end and normalized_end >= window_start

    @staticmethod
    def _clamp_interval_ms(start: datetime, end: datetime, window_start: datetime, window_end: datetime) -> int:
        clamped_start = max(WorkspaceRunService._normalize_datetime(start), window_start)
        clamped_end = min(WorkspaceRunService._normalize_datetime(end), window_end)
        return max(0, int((clamped_end - clamped_start).total_seconds() * 1000))

    @staticmethod
    def _merge_intervals_ms(intervals: list[tuple[datetime, datetime]]) -> int:
        if not intervals:
            return 0
        sorted_intervals = sorted(intervals, key=lambda interval: interval[0])
        merged: list[tuple[datetime, datetime]] = []
        for start, end in sorted_intervals:
            if not merged or start > merged[-1][1]:
                merged.append((start, end))
            else:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        return sum(max(0, int((end - start).total_seconds() * 1000)) for start, end in merged)

    @staticmethod
    def _run_span_working_time_ms(
        spans: list[SpanTable], window_start: datetime, window_end: datetime, now: datetime
    ) -> int:
        intervals: list[tuple[datetime, datetime]] = []
        for span in spans:
            span_start = WorkspaceRunService._normalize_datetime(span.start_time)
            span_end = max(WorkspaceRunService._normalize_datetime(span.end_time or now), span_start)
            if not WorkspaceRunService._interval_overlaps(span_start, span_end, window_start, window_end):
                continue
            intervals.append((max(span_start, window_start), min(span_end, window_end)))
        return WorkspaceRunService._merge_intervals_ms(intervals)

    @staticmethod
    def _span_token_total(span: SpanTable) -> int:
        attributes = span.attributes or {}
        input_tokens = max(0, safe_int_tokens(attributes.get("gen_ai.usage.input_tokens")))
        output_tokens = max(0, safe_int_tokens(attributes.get("gen_ai.usage.output_tokens")))
        if input_tokens or output_tokens:
            return max(0, input_tokens + output_tokens)
        return max(0, safe_int_tokens(attributes.get("total_tokens") or attributes.get("totalTokens")))

    @staticmethod
    def _run_trace_token_total(
        spans: list[SpanTable], window_start: datetime, window_end: datetime, trace: TraceTable | None = None
    ) -> int:
        parent_ids = {span.parent_span_id for span in spans if span.parent_span_id is not None}
        total = 0
        for span in spans:
            if span.id in parent_ids:
                continue
            effective_timestamp = span.end_time or span.start_time
            effective_timestamp = WorkspaceRunService._normalize_datetime(effective_timestamp)
            if window_start <= effective_timestamp <= window_end:
                total += WorkspaceRunService._span_token_total(span)
        if total > 0 or trace is None:
            return total
        trace_total = max(0, safe_int_tokens(trace.total_tokens))
        if trace_total <= 0:
            return 0
        trace_start = WorkspaceRunService._normalize_datetime(trace.start_time)
        effective_timestamp = WorkspaceRunService._normalize_datetime(trace.end_time or trace.start_time)
        if window_start <= trace_start and effective_timestamp <= window_end:
            return trace_total
        return 0

    @staticmethod
    def _run_latest_token_metric_total(
        metrics: list[WorkspaceOpsMetric], window_start: datetime, window_end: datetime
    ) -> int:
        window_metrics = [
            metric
            for metric in metrics
            if window_start <= WorkspaceRunService._normalize_datetime(metric.recorded_at) <= window_end
        ]
        if not window_metrics:
            return 0
        metric = sorted(window_metrics, key=lambda item: (item.recorded_at, item.id), reverse=True)[0]
        return max(0, safe_int_tokens(metric.value))

    @staticmethod
    def _message_usage_total_from_properties(properties: Any) -> int:
        if not isinstance(properties, dict):
            return 0
        usage = properties.get("usage")
        if not isinstance(usage, dict):
            return 0
        explicit_total = WorkspaceRunService._first_positive_token_value(usage, ("total_tokens", "totalTokens"))
        if explicit_total:
            return explicit_total
        input_tokens = WorkspaceRunService._first_positive_token_value(
            usage, ("input_tokens", "inputTokens", "prompt_tokens", "promptTokens")
        )
        output_tokens = WorkspaceRunService._first_positive_token_value(
            usage, ("output_tokens", "outputTokens", "completion_tokens", "completionTokens")
        )
        return max(0, input_tokens + output_tokens)

    @staticmethod
    def _first_positive_token_value(usage: dict[str, Any], keys: tuple[str, ...]) -> int:
        for key in keys:
            value = max(0, safe_int_tokens(usage.get(key)))
            if value > 0:
                return value
        return 0

    @staticmethod
    def _message_usage_includes_tool_usage(properties: Any) -> bool:
        return isinstance(properties, dict) and (
            properties.get("usage_includes_tool_usage") is True
            or properties.get("usageIncludesToolUsage") is True
            or properties.get("usage_includes_child_usage") is True
            or properties.get("usageIncludesChildUsage") is True
        )

    @staticmethod
    def _message_has_agent_steps_content(message: MessageTable) -> bool:
        content_blocks = message.content_blocks
        if not isinstance(content_blocks, list):
            return False
        for block in content_blocks:
            title = block.get("title") if isinstance(block, dict) else getattr(block, "title", None)
            if isinstance(title, str) and title.strip().lower() == "agent steps":
                return True
        return False

    @staticmethod
    def _is_aggregate_usage_message(message: MessageTable) -> bool:
        return WorkspaceRunService._message_usage_includes_tool_usage(
            message.properties
        ) or WorkspaceRunService._message_has_agent_steps_content(message)

    @staticmethod
    def _counted_usage_messages(
        messages: list[MessageTable], window_start: datetime, window_end: datetime
    ) -> list[MessageTable]:
        counted_messages: list[MessageTable] = []
        current_turn_messages: list[MessageTable] = []

        def flush_turn() -> None:
            if not current_turn_messages:
                return
            assistant_messages_with_usage = [
                message
                for message in current_turn_messages
                if WorkspaceRunService._derive_message_actor(message.sender, message.sender_name) == "assistant"
                and WorkspaceRunService._message_usage_total_from_properties(message.properties) > 0
            ]
            aggregate_messages = [
                message
                for message in assistant_messages_with_usage
                if WorkspaceRunService._is_aggregate_usage_message(message)
            ]
            counted_messages.extend(aggregate_messages or assistant_messages_with_usage)
            current_turn_messages.clear()

        for message in sorted(messages, key=lambda item: (item.timestamp, item.id)):
            timestamp = WorkspaceRunService._normalize_datetime(message.timestamp)
            if not window_start <= timestamp <= window_end:
                continue
            if WorkspaceRunService._derive_message_actor(message.sender, message.sender_name) == "user":
                flush_turn()
            current_turn_messages.append(message)

        flush_turn()
        return counted_messages

    @staticmethod
    def _run_message_usage_total(messages: list[MessageTable], window_start: datetime, window_end: datetime) -> int:
        return sum(
            WorkspaceRunService._message_usage_total_from_properties(message.properties)
            for message in WorkspaceRunService._counted_usage_messages(messages, window_start, window_end)
        )

    @staticmethod
    def _run_message_usage_includes_tool_usage(
        messages: list[MessageTable], window_start: datetime, window_end: datetime
    ) -> bool:
        return any(
            WorkspaceRunService._is_aggregate_usage_message(message)
            for message in WorkspaceRunService._counted_usage_messages(messages, window_start, window_end)
        )

    @staticmethod
    async def get_user_usage_window(
        session: AsyncSession,
        current_user: User,
        *,
        window_hours: int = 24,
        window_minutes: int | None = None,
        flow_id: UUID | None = None,
        source_flow_id: UUID | None = None,
        now: datetime | None = None,
    ) -> WorkspaceUserUsageWindowResponse:
        """Aggregate the current user's read-only Agent Workspace usage over a rolling UTC window."""
        safe_window_hours = min(168, max(1, int(window_hours or 24)))
        safe_window_minutes = (
            min(10080, max(1, window_minutes)) if window_minutes is not None else safe_window_hours * 60
        )
        window_end = WorkspaceRunService._normalize_usage_window_now(now)
        window_start = window_end - timedelta(minutes=safe_window_minutes)

        scope: Literal["global", "flow", "shared_flow"]
        resolved_flow_id: UUID | None = flow_id
        if source_flow_id is not None:
            resolved_flow_id = await WorkspaceRunService._shared_workspace_flow_id_for_source(
                session, current_user, source_flow_id
            )
            scope = "shared_flow"
        elif flow_id is not None:
            await WorkspaceRunService._verify_flow_access(session, current_user, flow_id)
            scope = "flow"
        else:
            scope = "global"

        active_statuses = {WorkspaceRunStatus.RUNNING, WorkspaceRunStatus.PENDING, WorkspaceRunStatus.BLOCKED}
        stmt = (
            select(WorkspaceRun)
            .where(WorkspaceRun.created_by == current_user.id)
            .where(WorkspaceRun.created_at <= window_end)
            .where(
                or_(
                    WorkspaceRun.started_at >= window_start,
                    WorkspaceRun.completed_at >= window_start,
                    WorkspaceRun.failed_at >= window_start,
                    WorkspaceRun.updated_at >= window_start,
                    col(WorkspaceRun.status).in_(active_statuses),
                )
            )
        )
        if resolved_flow_id is not None:
            stmt = stmt.where(WorkspaceRun.flow_id == resolved_flow_id)
        all_runs = list((await session.exec(stmt)).all())
        candidate_runs: list[WorkspaceRun] = []
        archived_run_ids: set[UUID] = set()
        run_intervals: dict[UUID, tuple[datetime, datetime]] = {}
        for run in all_runs:
            if WorkspaceRunService._is_archived_run(run):
                archived_run_ids.add(run.id)
                continue
            run_start, run_end = WorkspaceRunService._run_usage_interval(run, window_end)
            if WorkspaceRunService._interval_overlaps(run_start, run_end, window_start, window_end):
                candidate_runs.append(run)
                run_intervals[run.id] = (run_start, run_end)

        run_ids = [run.id for run in candidate_runs]
        trace_ids = [run.trace_id for run in candidate_runs if run.trace_id is not None]

        traces_by_id: dict[UUID, TraceTable] = {}
        spans_by_trace: dict[UUID, list[SpanTable]] = defaultdict(list)
        if trace_ids:
            trace_rows = list((await session.exec(select(TraceTable).where(col(TraceTable.id).in_(trace_ids)))).all())
            traces_by_id = {trace.id: trace for trace in trace_rows}
            span_rows = list(
                (
                    await session.exec(
                        select(
                            SpanTable.id,
                            SpanTable.trace_id,
                            SpanTable.parent_span_id,
                            SpanTable.start_time,
                            SpanTable.end_time,
                            SpanTable.attributes,
                        ).where(col(SpanTable.trace_id).in_(trace_ids))
                    )
                ).all()
            )
            for span_id, span_trace_id, parent_span_id, start_time, end_time, attributes in span_rows:
                span = SpanTable(
                    id=span_id,
                    trace_id=span_trace_id,
                    parent_span_id=parent_span_id,
                    name="usage-window-span",
                    start_time=start_time,
                    end_time=end_time,
                    attributes=attributes or {},
                )
                spans_by_trace[span.trace_id].append(span)

        metrics_by_run: dict[UUID, list[WorkspaceOpsMetric]] = defaultdict(list)
        if run_ids:
            metric_rows = list(
                (
                    await session.exec(
                        select(WorkspaceOpsMetric)
                        .where(col(WorkspaceOpsMetric.run_id).in_(run_ids))
                        .where(func.lower(WorkspaceOpsMetric.name).in_(_TOKEN_METRIC_NAMES))
                        .where(WorkspaceOpsMetric.recorded_at >= window_start)
                        .where(WorkspaceOpsMetric.recorded_at <= window_end)
                    )
                ).all()
            )
            for metric in metric_rows:
                metrics_by_run[metric.run_id].append(metric)

        messages_by_run: dict[UUID, list[MessageTable]] = defaultdict(list)
        if run_ids:
            run_id_strings = [str(run_id) for run_id in run_ids]
            run_flow_ids = list({run.flow_id for run in candidate_runs})
            run_session_ids = list({run.session_id for run in candidate_runs if run.session_id})
            namespace_message_predicate = (col(MessageTable.flow_id).in_(run_flow_ids)) & (
                col(MessageTable.session_id).in_(run_session_ids)
            )
            message_rows = list(
                (
                    await session.exec(
                        select(MessageTable)
                        .where(MessageTable.timestamp >= window_start)
                        .where(MessageTable.timestamp <= window_end)
                        .where(
                            or_(
                                col(MessageTable.run_id).in_(run_ids),
                                col(MessageTable.session_metadata)["workspace_run_id"].as_string().in_(run_id_strings),
                                namespace_message_predicate,
                            )
                        )
                    )
                ).all()
            )
            runs_by_id = {run.id: run for run in candidate_runs}
            runs_by_namespace: dict[tuple[UUID, str], list[WorkspaceRun]] = defaultdict(list)
            for run in candidate_runs:
                if run.session_id:
                    runs_by_namespace[(run.flow_id, run.session_id)].append(run)
            appended_message_ids_by_run: dict[UUID, set[UUID]] = defaultdict(set)
            for message in message_rows:
                message_user_id = (message.session_metadata or {}).get("user_id")
                if message_user_id is not None and str(message_user_id) != str(current_user.id):
                    continue
                metadata_run_uuid: UUID | None = None
                metadata_run_id = (message.session_metadata or {}).get("workspace_run_id")
                if isinstance(metadata_run_id, str):
                    try:
                        metadata_run_uuid = UUID(metadata_run_id)
                    except ValueError:
                        metadata_run_uuid = None
                if message.run_id in archived_run_ids or metadata_run_uuid in archived_run_ids:
                    continue
                matched_run_ids: set[UUID] = set()
                if message.run_id in runs_by_id:
                    matched_run_ids.add(message.run_id)
                if metadata_run_uuid in runs_by_id:
                    matched_run_ids.add(metadata_run_uuid)
                if not matched_run_ids:
                    message_timestamp = WorkspaceRunService._normalize_datetime(message.timestamp)
                    namespace_matches: list[WorkspaceRun] = []
                    for namespace_run in runs_by_namespace.get((message.flow_id, message.session_id), []):
                        run_start, run_end = run_intervals[namespace_run.id]
                        if WorkspaceRunService._interval_overlaps(
                            message_timestamp, message_timestamp, run_start, run_end
                        ):
                            namespace_matches.append(namespace_run)
                    if namespace_matches:
                        owning_run = max(
                            namespace_matches,
                            key=lambda item: (
                                WorkspaceRunService._normalize_datetime(item.started_at or item.created_at),
                                str(item.id),
                            ),
                        )
                        matched_run_ids.add(owning_run.id)
                for matched_run_id in matched_run_ids:
                    matched_run = runs_by_id[matched_run_id]
                    if message.flow_id != matched_run.flow_id or message.session_id != matched_run.session_id:
                        continue
                    if message.id in appended_message_ids_by_run[matched_run_id]:
                        continue
                    messages_by_run[matched_run_id].append(message)
                    appended_message_ids_by_run[matched_run_id].add(message.id)

        total_tokens = 0
        agent_working_time_ms = 0
        active_run_count = 0
        for run in candidate_runs:
            run_start, run_end = run_intervals[run.id]
            spans = spans_by_trace.get(run.trace_id, []) if run.trace_id else []
            span_working_time_ms = WorkspaceRunService._run_span_working_time_ms(
                spans, window_start, window_end, run_end
            )
            if span_working_time_ms:
                agent_working_time_ms += span_working_time_ms
            elif not spans and run.started_at is not None:
                agent_working_time_ms += WorkspaceRunService._clamp_interval_ms(
                    run_start, run_end, window_start, window_end
                )
            if run.status in active_statuses:
                active_run_count += 1
            run_messages = messages_by_run.get(run.id, [])
            message_tokens = WorkspaceRunService._run_message_usage_total(run_messages, window_start, window_end)
            message_includes_tool_usage = WorkspaceRunService._run_message_usage_includes_tool_usage(
                run_messages, window_start, window_end
            )
            trace = traces_by_id.get(run.trace_id) if run.trace_id else None
            trace_tokens = WorkspaceRunService._run_trace_token_total(spans, window_start, window_end, trace)
            if trace_tokens > 0:
                total_tokens += max(trace_tokens, message_tokens) if message_includes_tool_usage else trace_tokens
                continue
            metric_tokens = WorkspaceRunService._run_latest_token_metric_total(
                metrics_by_run.get(run.id, []), window_start, window_end
            )
            if metric_tokens > 0:
                total_tokens += metric_tokens
                continue
            total_tokens += message_tokens

        return WorkspaceUserUsageWindowResponse(
            window_start=window_start,
            window_end=window_end,
            window_hours=safe_window_minutes / 60,
            window_minutes=safe_window_minutes,
            total_tokens=total_tokens,
            agent_working_time_ms=agent_working_time_ms,
            run_count=len(candidate_runs),
            active_run_count=active_run_count,
            scope=scope,
            source_flow_id=source_flow_id,
            flow_id=resolved_flow_id,
            computed_at=window_end,
        )

    @staticmethod
    def _session_primary_run_sort_key(run: WorkspaceRun) -> tuple[int, datetime, str]:
        # Overlay priority is explicit: active RUNNING/BLOCKED runs win over terminal runs,
        # then newest update/create timestamp, then run id for deterministic ties.
        is_active = run.status in {WorkspaceRunStatus.RUNNING, WorkspaceRunStatus.BLOCKED}
        return (
            1 if is_active else 0,
            WorkspaceRunService._normalize_datetime(run.updated_at or run.created_at),
            str(run.id),
        )

    @staticmethod
    def _primary_run_for_session(runs: list[WorkspaceRun]) -> WorkspaceRun | None:
        """Choose the run overlay for a conversation session without changing conversation scope."""
        return max(
            runs,
            key=WorkspaceRunService._session_primary_run_sort_key,
            default=None,
        )

    @staticmethod
    async def _owned_runs_for_session(
        session: AsyncSession,
        current_user: User,
        flow_id: UUID,
        session_id: str,
        *,
        include_archived: bool = False,
    ) -> list[WorkspaceRun]:
        runs = (
            await session.exec(
                select(WorkspaceRun)
                .where(WorkspaceRun.flow_id == flow_id)
                .where(WorkspaceRun.created_by == current_user.id)
                .where(WorkspaceRun.session_id == session_id)
            )
        ).all()
        if include_archived:
            return list(runs)
        return [run for run in runs if not WorkspaceRunService._is_archived_run(run)]

    @staticmethod
    async def _owned_messages_for_session(
        session: AsyncSession, current_user: User, flow_id: UUID, session_id: str
    ) -> list[MessageTable]:
        message_user_id = col(MessageTable.session_metadata)["user_id"].as_string()
        return list(
            (
                await session.exec(
                    select(MessageTable)
                    .where(MessageTable.flow_id == flow_id)
                    .where(MessageTable.session_id == session_id)
                    .where(message_user_id == str(current_user.id))
                    .order_by(MessageTable.timestamp.desc(), MessageTable.id.desc())
                )
            ).all()
        )

    @staticmethod
    def _message_session_title(messages: list[MessageTable], session_id: str) -> str:
        for message in messages:
            metadata = message.session_metadata or {}
            display_title = metadata.get("display_title") or metadata.get("displayTitle")
            if isinstance(display_title, str) and display_title.strip():
                return display_title.strip()
        return session_id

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
    def _parse_status_filter(status: str | None) -> list[WorkspaceRunStatus]:
        """Parse comma-separated enum statuses and frontend aliases into run statuses."""
        if not status:
            return []
        aliases = {
            "active": [WorkspaceRunStatus.RUNNING],
            "pending": [WorkspaceRunStatus.PENDING, WorkspaceRunStatus.BLOCKED],
            "failed": [WorkspaceRunStatus.FAILED],
        }
        statuses: list[WorkspaceRunStatus] = []
        invalid: list[str] = []
        for raw_value in status.split(","):
            value = raw_value.strip()
            if not value:
                continue
            normalized_value = value.lower()
            if normalized_value == "all":
                return []
            if normalized_value in aliases:
                statuses.extend(aliases[normalized_value])
                continue
            try:
                statuses.append(WorkspaceRunStatus(value.upper()))
            except ValueError:
                invalid.append(value)
        if invalid:
            allowed = ", ".join(member.value for member in WorkspaceRunStatus)
            raise HTTPException(
                status_code=422, detail=f"Invalid status filter: {', '.join(invalid)}. Allowed: {allowed}"
            )
        return statuses

    @staticmethod
    def _safe_metadata_updates(update_data: dict[str, Any]) -> dict[str, Any]:
        """Return only mutable display flags allowed in workspace run metadata."""
        safe_updates = {key: update_data[key] for key in ("scope_locked", "pinned") if key in update_data}
        metadata = update_data.get("metadata")
        if isinstance(metadata, dict):
            safe_updates.update({key: metadata[key] for key in ("scope_locked", "pinned") if key in metadata})
        return safe_updates

    @staticmethod
    def _metadata_bool(metadata: dict[str, Any] | None, *keys: str) -> bool:
        """Return an explicit boolean display flag from run metadata."""
        if not metadata:
            return False
        for key in keys:
            value = metadata.get(key)
            if isinstance(value, bool):
                return value
        return False

    @staticmethod
    def _derive_tenant_and_scope(current_user: User, payload: WorkspaceRunCreate) -> tuple[str | None, str | None]:
        """Derive tenant/scope values from trusted server-side identity when available.

        Tenant ownership never comes from WorkspaceRunCreate because clients can
        forge request fields. Only trusted attributes attached to the
        authenticated current user are allowed to stamp WorkspaceRun.tenant_id.
        WorkspaceRun.scope is intentionally constrained to ``user`` until this
        service grows explicit tenant-scoped workspace-run authorization.
        """
        tenant_id = next(
            (
                str(value)
                for attr in _TRUSTED_TENANT_ID_ATTRS
                if (value := getattr(current_user, attr, None)) is not None
            ),
            None,
        )
        scope = payload.scope if payload.scope == "user" else "user"
        return tenant_id, scope

    @staticmethod
    def _user_sender_name(current_user: User) -> str:
        """Return the best available human-readable name for a message sender."""
        for attr in ("name", "full_name", "username"):
            value = getattr(current_user, attr, None)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return "User"

    @staticmethod
    def _workspace_message_session_metadata(
        *,
        run: WorkspaceRun,
        current_user: User,
        evidence_scope_id: UUID | None = None,
        agent_name: str | None = None,
    ) -> dict[str, str]:
        """Build workspace-safe metadata linking the message to trusted server-side context."""
        return {
            "workspace_run_id": str(run.id),
            "user_id": str(current_user.id),
            **({"evidence_scope_id": str(evidence_scope_id)} if evidence_scope_id else {}),
            **({"agent_name": agent_name} if agent_name else {}),
        }

    @staticmethod
    def _build_workspace_message(
        *,
        current_user: User,
        run: WorkspaceRun,
        text: str,
        files: list[str] | None = None,
        evidence_scope_id: UUID | None = None,
        agent_name: str | None = None,
    ) -> MessageTable:
        """Build a MessageTable row using the workspace message persistence contract."""
        if not run.session_id:
            run.session_id = WorkspaceRunService._make_session_id(run.id)
        return MessageTable(
            text=text,
            sender="User",
            sender_name=WorkspaceRunService._user_sender_name(current_user),
            session_id=run.session_id,
            flow_id=run.flow_id,
            files=files or [],
            content_blocks=[],
            category="message",
            session_metadata=WorkspaceRunService._workspace_message_session_metadata(
                run=run,
                current_user=current_user,
                evidence_scope_id=evidence_scope_id,
                agent_name=agent_name,
            ),
        )

    @staticmethod
    async def _create_initial_message(
        session: AsyncSession,
        current_user: User,
        flow_id: UUID,
        run: WorkspaceRun,
        initial_message: str,
        files: list[str] | None = None,
        evidence_scope_id: UUID | None = None,
        agent_name: str | None = None,
    ) -> MessageTable:
        """Persist and return a refreshed initial workspace message."""
        message = WorkspaceRunService._build_workspace_message(
            current_user=current_user,
            run=run,
            text=initial_message,
            files=files,
            evidence_scope_id=evidence_scope_id,
            agent_name=agent_name,
        )
        message.flow_id = flow_id
        await aadd_messagetables([message], session)
        await session.refresh(message)
        return message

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
        await WorkspaceRunService._verify_flow_access(session, current_user, flow_id)

        stmt = (
            select(WorkspaceRun)
            .where(WorkspaceRun.flow_id == flow_id)
            .where(WorkspaceRun.created_by == current_user.id)
        )
        if q:
            query = f"%{q}%"
            stmt = stmt.where(
                or_(
                    col(WorkspaceRun.title).ilike(query),
                    col(WorkspaceRun.metadata_json)["agent_name"].as_string().ilike(query),
                    col(WorkspaceRun.metadata_json)["agentName"].as_string().ilike(query),
                )
            )
        statuses = WorkspaceRunService._parse_status_filter(status)
        if statuses:
            stmt = stmt.where(col(WorkspaceRun.status).in_(statuses))
        if cursor:
            cursor_created_at, cursor_id = _decode_run_cursor(cursor)
            cursor_created_at = WorkspaceRunService._normalize_datetime(cursor_created_at)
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
    async def _list_sessions_for_flow(
        session: AsyncSession,
        current_user: User,
        flow_id: UUID,
        q: str | None = None,
        status: str | None = None,
        limit: int = 20,
        cursor: str | None = None,
        default_session_id: str = _DEFAULT_WORKSPACE_SESSION_ID,
    ) -> WorkspaceSessionListResponse:
        """Return cursor-paginated workspace sessions scoped to the supplied storage flow ID.

        The cursor is specific to the adapted session list and encodes
        ``(updated_at or datetime.min, session_id)`` instead of a database row id
        because default and message-only sessions may not have WorkspaceRun rows.
        """
        default_item = WorkspaceRunService._build_default_session_list_item(default_session_id)
        statuses = WorkspaceRunService._parse_status_filter(status)
        include_default = not cursor and WorkspaceRunService._session_item_matches_query(default_item, q)

        runs = (
            await session.exec(
                select(WorkspaceRun)
                .where(WorkspaceRun.flow_id == flow_id)
                .where(WorkspaceRun.created_by == current_user.id)
                .where(col(WorkspaceRun.session_id).isnot(None))
                .where(WorkspaceRun.session_id != "")
            )
        ).all()

        archived_session_ids: set[str] = set()
        latest_runs_by_session: dict[str, WorkspaceRun] = {}
        for run in runs:
            if not run.session_id:
                continue
            if WorkspaceRunService._is_archived_run(run):
                archived_session_ids.add(run.session_id)
                continue
            existing = latest_runs_by_session.get(run.session_id)
            if existing is None or WorkspaceRunService._session_primary_run_sort_key(
                run
            ) > WorkspaceRunService._session_primary_run_sort_key(existing):
                latest_runs_by_session[run.session_id] = run

        items_by_session = {
            session_id: WorkspaceRunService._build_session_list_item(run)
            for session_id, run in latest_runs_by_session.items()
        }

        # Message-only workspace sessions are user-scoped so a flow owner or
        # shared-flow caller cannot see another user's historical/default session messages.
        message_user_id = col(MessageTable.session_metadata)["user_id"].as_string()
        message_rows = (
            await session.exec(
                select(MessageTable)
                .where(MessageTable.flow_id == flow_id)
                .where(col(MessageTable.session_id).isnot(None))
                .where(MessageTable.session_id != "")
                .where(message_user_id == str(current_user.id))
                .order_by(MessageTable.timestamp.desc(), MessageTable.id.desc())
            )
        ).all()

        latest_messages_by_session: dict[str, list[MessageTable]] = {}
        for message in message_rows:
            if not message.session_id:
                continue
            latest_messages_by_session.setdefault(message.session_id, []).append(message)

        for message_session_id, messages in latest_messages_by_session.items():
            latest_message_at = messages[0].timestamp
            if message_session_id in items_by_session:
                items_by_session[message_session_id].has_messages = True
                continue
            if message_session_id in archived_session_ids:
                continue
            items_by_session[message_session_id] = WorkspaceSessionListItem(
                id=message_session_id,
                title=WorkspaceRunService._message_session_title(messages, message_session_id),
                has_messages=True,
                run_id=None,
                status=None,
                updated_at=latest_message_at,
                time_label=WorkspaceRunService._format_time_label(latest_message_at),
            )

        if default_session_id in items_by_session:
            items_by_session[default_session_id].is_default = True
            include_default = False

        session_items = [
            item
            for item in items_by_session.values()
            if WorkspaceRunService._session_item_matches_query(item, q)
            and (not statuses or (item.status is not None and item.status in statuses))
        ]
        session_items.sort(
            key=lambda item: (WorkspaceRunService._session_sort_key(item)[0], item.id),
            reverse=True,
        )

        if cursor:
            cursor_updated_at, cursor_session_id = _decode_session_cursor(cursor)
            cursor_key = (WorkspaceRunService._normalize_datetime(cursor_updated_at), cursor_session_id)
            session_items = [
                item for item in session_items if (WorkspaceRunService._session_sort_key(item)[0], item.id) < cursor_key
            ]

        non_default_limit = limit - 1 if include_default else limit
        page = session_items[: max(non_default_limit, 0) + 1]
        visible_non_default = page[: max(non_default_limit, 0)]
        if visible_non_default and len(page) > len(visible_non_default):
            next_cursor = _encode_session_cursor(visible_non_default[-1].updated_at, visible_non_default[-1].id)
        elif include_default and non_default_limit == 0 and session_items:
            next_cursor = _encode_session_cursor(
                datetime.max.replace(tzinfo=timezone.utc), _SESSION_CURSOR_AFTER_DEFAULT_ID
            )
        else:
            next_cursor = None
        items = ([default_item] if include_default else []) + visible_non_default
        return WorkspaceSessionListResponse(items=items, next_cursor=next_cursor)

    @staticmethod
    async def list_sessions(
        session: AsyncSession,
        current_user: User,
        flow_id: UUID,
        q: str | None = None,
        status: str | None = None,
        limit: int = 20,
        cursor: str | None = None,
    ) -> WorkspaceSessionListResponse:
        """Return a cursor-paginated list of workspace sessions for a flow owned by the current user."""
        await WorkspaceRunService._verify_flow_access(session, current_user, flow_id)
        return await WorkspaceRunService._list_sessions_for_flow(
            session=session,
            current_user=current_user,
            flow_id=flow_id,
            q=q,
            status=status,
            limit=limit,
            cursor=cursor,
        )

    @staticmethod
    async def list_shared_sessions(
        session: AsyncSession,
        current_user: User,
        source_flow_id: UUID,
        virtual_flow_id: UUID | None = None,
        q: str | None = None,
        status: str | None = None,
        limit: int = 20,
        cursor: str | None = None,
    ) -> WorkspaceSessionListResponse:
        """Return workspace sessions for a public source flow in the user's virtual namespace."""
        if virtual_flow_id is None:
            virtual_flow_id = await WorkspaceRunService._shared_workspace_flow_id_for_source(
                session, current_user, source_flow_id
            )
        else:
            await WorkspaceRunService._verify_public_source_flow(session, source_flow_id)
        return await WorkspaceRunService._list_sessions_for_flow(
            session=session,
            current_user=current_user,
            flow_id=virtual_flow_id,
            q=q,
            status=status,
            limit=limit,
            cursor=cursor,
            default_session_id=str(virtual_flow_id),
        )

    @staticmethod
    async def _rename_session_for_flow(
        session: AsyncSession,
        current_user: User,
        flow_id: UUID,
        session_id: str,
        payload: WorkspaceSessionRenameRequest,
    ) -> WorkspaceSessionListItem:
        """Rename a mutable display title scoped to the supplied storage flow ID."""
        if WorkspaceRunService._is_default_session_id(session_id):
            raise HTTPException(status_code=400, detail="Default session cannot be renamed")

        runs = await WorkspaceRunService._owned_runs_for_session(session, current_user, flow_id, session_id)
        primary_run = WorkspaceRunService._primary_run_for_session(runs)
        now = datetime.now(timezone.utc)
        if primary_run is not None:
            primary_run.title = payload.title
            primary_run.metadata_json = {
                **(primary_run.metadata_json or {}),
                "display_title": payload.title,
                "display_title_source": "manual",
                "display_title_updated_at": now.isoformat(),
            }
            primary_run.updated_at = now
            session.add(primary_run)
            await session.commit()
            await session.refresh(primary_run)
            return WorkspaceRunService._build_session_list_item(primary_run)

        messages = await WorkspaceRunService._owned_messages_for_session(session, current_user, flow_id, session_id)
        if not messages:
            raise _run_not_found()

        updated_at = now.isoformat()
        for message in messages:
            message.session_metadata = {
                **(message.session_metadata or {}),
                "display_title": payload.title,
                "display_title_source": "manual",
                "display_title_updated_at": updated_at,
            }
            session.add(message)
        await session.commit()
        latest_message_at = messages[0].timestamp
        return WorkspaceSessionListItem(
            id=session_id,
            title=payload.title,
            has_messages=True,
            run_id=None,
            status=None,
            updated_at=latest_message_at,
            time_label=WorkspaceRunService._format_time_label(latest_message_at),
        )

    @staticmethod
    async def rename_session(
        session: AsyncSession,
        current_user: User,
        flow_id: UUID,
        session_id: str,
        payload: WorkspaceSessionRenameRequest,
    ) -> WorkspaceSessionListItem:
        """Rename a mutable display title without changing the stable Agent Workspace session ID."""
        await WorkspaceRunService._verify_flow_access(session, current_user, flow_id)
        return await WorkspaceRunService._rename_session_for_flow(session, current_user, flow_id, session_id, payload)

    @staticmethod
    async def rename_shared_session(
        session: AsyncSession,
        current_user: User,
        source_flow_id: UUID,
        session_id: str,
        payload: WorkspaceSessionRenameRequest,
        virtual_flow_id: UUID | None = None,
    ) -> WorkspaceSessionListItem:
        """Rename a workspace session for a public source flow in the user's virtual namespace."""
        if virtual_flow_id is None:
            virtual_flow_id = await WorkspaceRunService._shared_workspace_flow_id_for_source(
                session, current_user, source_flow_id
            )
        else:
            await WorkspaceRunService._verify_public_source_flow(session, source_flow_id)
        return await WorkspaceRunService._rename_session_for_flow(
            session, current_user, virtual_flow_id, session_id, payload
        )

    @staticmethod
    async def _delete_session_for_flow(
        session: AsyncSession, current_user: User, flow_id: UUID, session_id: str
    ) -> None:
        """Archive/delete user-visible state for the supplied storage flow ID.

        Run-backed sessions keep their WorkspaceRun.session_id and are hidden from
        future list_sessions results via safe run metadata. Message-only sessions
        remove only rows owned by the current user. The default session remains a
        synthetic future list item after any owned visible state is cleared.
        """
        runs = await WorkspaceRunService._owned_runs_for_session(
            session, current_user, flow_id, session_id, include_archived=True
        )
        now = datetime.now(timezone.utc)
        for run in runs:
            metadata = {**(run.metadata_json or {})}
            metadata.update({"archived": True, "archived_at": _utc_isoformat(now), "archived_by": str(current_user.id)})
            if WorkspaceRunService._is_default_session_id(session_id):
                metadata.pop("display_title", None)
                metadata.pop("displayTitle", None)
            run.metadata_json = metadata
            run.updated_at = now
            session.add(run)

        message_user_id = col(MessageTable.session_metadata)["user_id"].as_string()
        await session.exec(
            delete(MessageTable)
            .where(MessageTable.flow_id == flow_id)
            .where(MessageTable.session_id == session_id)
            .where(message_user_id == str(current_user.id))
        )
        await session.commit()

    @staticmethod
    async def delete_session(session: AsyncSession, current_user: User, flow_id: UUID, session_id: str) -> None:
        """Archive/delete user-visible state while preserving stable session ID semantics."""
        await WorkspaceRunService._verify_flow_access(session, current_user, flow_id)
        await WorkspaceRunService._delete_session_for_flow(session, current_user, flow_id, session_id)

    @staticmethod
    async def delete_shared_session(
        session: AsyncSession,
        current_user: User,
        source_flow_id: UUID,
        session_id: str,
        virtual_flow_id: UUID | None = None,
    ) -> None:
        """Delete a workspace session for a public source flow in the user's virtual namespace."""
        if virtual_flow_id is None:
            virtual_flow_id = await WorkspaceRunService._shared_workspace_flow_id_for_source(
                session, current_user, source_flow_id
            )
        else:
            await WorkspaceRunService._verify_public_source_flow(session, source_flow_id)
        await WorkspaceRunService._delete_session_for_flow(session, current_user, virtual_flow_id, session_id)

    @staticmethod
    async def _create_run_for_flow(
        session: AsyncSession,
        current_user: User,
        flow_id: UUID,
        payload: WorkspaceRunCreate,
        *,
        source_flow_id: UUID | None = None,
    ) -> WorkspaceRunSummary:
        """Create a workspace run using the supplied storage flow ID."""
        now = datetime.now(timezone.utc)
        run_id = uuid4()
        # Both private and shared run creation enter through this helper, so
        # tenant/scope derivation is identical for owned flows and public shared
        # flows. Do not move these assignments to route payload handling: the
        # current user is the only trusted source for tenant identity.
        tenant_id, scope = WorkspaceRunService._derive_tenant_and_scope(current_user, payload)
        session_id = payload.session_id or WorkspaceRunService._make_session_id(run_id)
        run = WorkspaceRun(
            id=run_id,
            flow_id=flow_id,
            title=payload.title,
            status=WorkspaceRunStatus.PENDING,
            tenant_id=tenant_id,
            environment=payload.environment,
            scope=scope,
            created_by=current_user.id,
            session_id=session_id,
            created_at=now,
            updated_at=now,
            metadata_json={"source_flow_id": str(source_flow_id)} if source_flow_id else None,
        )
        session.add(run)
        await session.flush()

        # Shared runs persist under a server-derived virtual flow ID. The public
        # source flow ID and virtual persistence ID are emitted only as sanitized
        # metadata so clients can display provenance without supplying or
        # authorizing against those values.
        shared_flow_metadata = (
            {"source_flow_id": str(source_flow_id), "virtual_flow_id": str(flow_id)} if source_flow_id else {}
        )
        session_promoted_payload = WorkspaceRunService._sanitize_public_metadata(
            {
                "flow_id": str(flow_id),
                **shared_flow_metadata,
                "run_id": str(run.id),
                "session_id": session_id,
                "session_id_client_provided": payload.session_id is not None,
            }
        )
        session.add(
            WorkspaceRunEvent(
                run_id=run.id,
                sequence=await WorkspaceRunService._next_event_sequence(session, run.id),
                event_type="session.promoted",
                actor="system",
                summary="Workspace session promoted to a run",
                payload_json=session_promoted_payload,
            )
        )
        await session.flush()

        run_created_payload = WorkspaceRunService._sanitize_public_metadata(
            {
                "flow_id": str(flow_id),
                **shared_flow_metadata,
                "run_id": str(run.id),
                "session_id": session_id,
                "status": run.status.value,
                "title": run.title,
            }
        )
        session.add(
            WorkspaceRunEvent(
                run_id=run.id,
                sequence=await WorkspaceRunService._next_event_sequence(session, run.id),
                event_type="run.created",
                actor="system",
                summary="Workspace run created",
                payload_json=run_created_payload,
            )
        )
        await session.flush()

        if payload.initial_message:
            initial_message = await WorkspaceRunService._create_initial_message(
                session,
                current_user,
                flow_id,
                run,
                payload.initial_message,
                files=payload.files,
                evidence_scope_id=payload.evidence_scope_id,
                agent_name=payload.agent_name,
            )
            initial_message_payload = WorkspaceRunMessageCreate(
                text=payload.initial_message,
                files=payload.files,
                evidence_scope_id=payload.evidence_scope_id,
                agent_name=payload.agent_name,
            )
            session.add(
                WorkspaceRunEvent(
                    run_id=run.id,
                    sequence=await WorkspaceRunService._next_event_sequence(session, run.id),
                    event_type="message.created",
                    actor="user",
                    summary=(
                        f"Initial user message accepted ({len(payload.initial_message)} chars, "
                        f"{len(payload.files)} files)"
                    ),
                    payload_json=WorkspaceRunService._build_message_created_event_payload(
                        message=initial_message,
                        run=run,
                        payload=initial_message_payload,
                    ),
                )
            )
            await session.flush()

        await session.commit()
        await session.refresh(run)
        return WorkspaceRunService._build_run_summary(run)

    @staticmethod
    async def create_run(
        session: AsyncSession,
        current_user: User,
        flow_id: UUID,
        payload: WorkspaceRunCreate,
    ) -> WorkspaceRunSummary:
        """Create a workspace run for a flow owned by the current user."""
        await WorkspaceRunService._verify_flow_access(session, current_user, flow_id)
        return await WorkspaceRunService._create_run_for_flow(session, current_user, flow_id, payload)

    @staticmethod
    async def create_shared_run(
        session: AsyncSession,
        current_user: User,
        source_flow_id: UUID,
        payload: WorkspaceRunCreate,
    ) -> WorkspaceRunSummary:
        """Create a workspace run for a public source flow in the user's virtual namespace."""
        virtual_flow_id = await WorkspaceRunService._shared_workspace_flow_id_for_source(
            session, current_user, source_flow_id
        )
        shared_payload = payload
        if payload.session_id is None or WorkspaceRunService._is_default_session_id(payload.session_id):
            shared_payload = payload.model_copy(update={"session_id": str(virtual_flow_id)})
        return await WorkspaceRunService._create_run_for_flow(
            session, current_user, virtual_flow_id, shared_payload, source_flow_id=source_flow_id
        )

    @staticmethod
    def _can_copy_evidence_scope(current_user: User, source_run: WorkspaceRun) -> bool:  # noqa: ARG004
        """Return whether evidence may be copied from an owned source run."""
        return True

    @staticmethod
    def _can_copy_memory_scope(current_user: User, source_run: WorkspaceRun) -> bool:  # noqa: ARG004
        """Return whether memory values may be copied from an owned source run."""
        return True

    @staticmethod
    def _can_copy_tool_choices(current_user: User, source_run: WorkspaceRun) -> bool:  # noqa: ARG004
        """Return whether tool choices may be copied from an owned source run."""
        return True

    @staticmethod
    def _require_branch_copy_permission(*, allowed: bool, resource: str) -> None:
        """Reject a restricted branch copy without persisting a partially copied child run."""
        if not allowed:
            raise HTTPException(status_code=403, detail=f"Copying {resource} is not permitted")

    @staticmethod
    async def _verify_branch_boundary_message(
        session: AsyncSession, source_run: WorkspaceRun, from_message_id: UUID | None
    ) -> None:
        """Validate that a branch boundary message belongs to the source run conversation."""
        if from_message_id is None:
            return
        message = (
            await session.exec(
                select(MessageTable)
                .where(MessageTable.id == from_message_id)
                .where(MessageTable.flow_id == source_run.flow_id)
                .where(MessageTable.session_id == source_run.session_id)
            )
        ).first()
        if message is None:
            raise _run_not_found()

    @staticmethod
    async def branch_run(
        session: AsyncSession,
        current_user: User,
        source_run_id: UUID,
        payload: WorkspaceRunBranchCreate,
    ) -> WorkspaceRunSummary:
        """Create a child run from an owner/private or current-user shared source without mutating it."""
        source_run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, source_run_id, require_run_ownership=True
        )
        await WorkspaceRunService._verify_branch_boundary_message(session, source_run, payload.from_message_id)

        if payload.copy_evidence_scope:
            WorkspaceRunService._require_branch_copy_permission(
                allowed=WorkspaceRunService._can_copy_evidence_scope(current_user, source_run),
                resource="evidence scope",
            )
        if payload.copy_memory_scope:
            WorkspaceRunService._require_branch_copy_permission(
                allowed=WorkspaceRunService._can_copy_memory_scope(current_user, source_run),
                resource="memory scope",
            )
        if payload.copy_tool_choices:
            WorkspaceRunService._require_branch_copy_permission(
                allowed=WorkspaceRunService._can_copy_tool_choices(current_user, source_run),
                resource="tool choices",
            )

        child_id = uuid4()
        now = datetime.now(timezone.utc)
        source_metadata = source_run.metadata_json or {}
        child_metadata = {
            **WorkspaceRunService._safe_metadata_updates({"metadata": source_metadata}),
        }
        source_flow_id = WorkspaceRunService._metadata_uuid(source_metadata, "source_flow_id", "sourceFlowId")
        if source_flow_id is not None:
            child_metadata["source_flow_id"] = str(source_flow_id)

        child_run = WorkspaceRun(
            id=child_id,
            flow_id=source_run.flow_id,
            session_id=WorkspaceRunService._make_session_id(child_id),
            title=payload.title,
            status=WorkspaceRunStatus.PENDING,
            tenant_id=source_run.tenant_id,
            environment=source_run.environment,
            scope=source_run.scope,
            created_by=current_user.id,
            parent_run_id=source_run.id,
            created_at=now,
            updated_at=now,
            metadata_json=child_metadata or None,
        )
        session.add(child_run)
        await session.flush()

        copied_counts = {"evidence_sources": 0, "memory_entries": 0, "tool_choices": 0}
        if payload.copy_evidence_scope:
            evidence_sources = (
                await session.exec(
                    select(WorkspaceEvidenceSource).where(WorkspaceEvidenceSource.run_id == source_run.id)
                )
            ).all()
            for source in evidence_sources:
                session.add(
                    WorkspaceEvidenceSource(
                        run_id=child_run.id,
                        name=source.name,
                        source_type=source.source_type,
                        freshness=source.freshness,
                        confidence=source.confidence,
                        metadata_json=WorkspaceRunService._safe_runtime_metadata(source.metadata_json) or None,
                    )
                )
            copied_counts["evidence_sources"] = len(evidence_sources)

        if payload.copy_memory_scope:
            memory_entries = (
                await session.exec(select(WorkspaceMemoryEntry).where(WorkspaceMemoryEntry.run_id == source_run.id))
            ).all()
            for entry in memory_entries:
                session.add(
                    WorkspaceMemoryEntry(
                        run_id=child_run.id,
                        scope=entry.scope,
                        key=entry.key,
                        value=entry.value,
                        operation=entry.operation,
                        rollback_allowed=entry.rollback_allowed,
                        trace_event_id=entry.trace_event_id,
                        rolled_back_entry_id=entry.rolled_back_entry_id,
                        reason=entry.reason,
                        expires_at=entry.expires_at,
                        metadata_json=entry.metadata_json,
                    )
                )
            copied_counts["memory_entries"] = len(memory_entries)

        if payload.copy_tool_choices:
            tool_choices = (
                await session.exec(select(WorkspaceToolChoice).where(WorkspaceToolChoice.run_id == source_run.id))
            ).all()
            for choice in tool_choices:
                session.add(
                    WorkspaceToolChoice(
                        run_id=child_run.id,
                        name=choice.name,
                        reason=choice.reason,
                        score=choice.score,
                        selected=choice.selected,
                    )
                )
            copied_counts["tool_choices"] = len(tool_choices)

        audit_payload = redact_workspace_event_payload(
            {
                "source_run_id": str(source_run.id),
                "child_run_id": str(child_run.id),
                "from_message_id": str(payload.from_message_id) if payload.from_message_id else None,
                "copied": copied_counts,
            }
        )
        session.add(
            WorkspaceRunEvent(
                run_id=source_run.id,
                sequence=await WorkspaceRunService._next_event_sequence(session, source_run.id),
                event_type="run.branched",
                actor="user",
                summary="Created child run from source run",
                payload_json=audit_payload,
            )
        )
        session.add(
            WorkspaceRunEvent(
                run_id=child_run.id,
                sequence=await WorkspaceRunService._next_event_sequence(session, child_run.id),
                event_type="run.branch.created",
                actor="user",
                summary="Created as branch of source run",
                payload_json=audit_payload,
            )
        )

        if payload.initial_message:
            await WorkspaceRunService._create_initial_message(
                session, current_user, child_run.flow_id, child_run, payload.initial_message
            )
        await session.commit()
        await session.refresh(child_run)
        return WorkspaceRunService._build_run_summary(child_run)

    @staticmethod
    async def update_run(
        session: AsyncSession,
        current_user: User,
        run_id: UUID,
        payload: WorkspaceRunUpdate,
    ) -> WorkspaceRunSummary:
        """Update safe display fields for an owner/private or current-user shared workspace run."""
        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        update_data = payload.model_dump(exclude_unset=True)

        if "title" in update_data:
            run.title = update_data["title"]

        metadata_updates = WorkspaceRunService._safe_metadata_updates(update_data)
        if metadata_updates:
            run.metadata_json = {**(run.metadata_json or {}), **metadata_updates}

        run.updated_at = datetime.now(timezone.utc)
        session.add(run)
        await session.commit()
        await session.refresh(run)
        return WorkspaceRunService._build_run_summary(run)

    @staticmethod
    async def cancel_run(
        session: AsyncSession,
        current_user: User,
        run_id: UUID,
        payload: WorkspaceRunCancelRequest,
    ) -> WorkspaceRunCancelResponse:
        """Soft-cancel an accessible workspace run without guaranteeing the execution worker/task is stopped.

        The persisted run is marked as failed and a ``run.failed`` event is appended
        for stream compatibility. This method does not hold or invoke an execution
        worker/task cancellation handle, so callers must treat it as a persisted
        run-state transition rather than proof that background execution stopped.
        """
        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        if run.status in _TERMINAL_RUN_STATUSES:
            raise HTTPException(status_code=409, detail="Run is already terminal")

        now = datetime.now(timezone.utc)
        cancelled_at = _utc_isoformat(now)
        cancel_metadata: dict[str, Any] = {
            "cancelled": True,
            "cancelled_at": cancelled_at,
            "cancelled_by": str(current_user.id),
        }
        if payload.reason:
            cancel_metadata["cancel_reason"] = payload.reason

        run.status = WorkspaceRunStatus.FAILED
        run.failed_at = now
        run.updated_at = now
        run.metadata_json = {**(run.metadata_json or {}), **cancel_metadata}

        event_payload = WorkspaceRunService._sanitize_public_metadata(
            redact_workspace_event_payload(
                {
                    "run_id": str(run.id),
                    "status": WorkspaceRunStatus.FAILED.value,
                    **cancel_metadata,
                }
            )
        )
        event = WorkspaceRunEvent(
            run_id=run.id,
            sequence=await WorkspaceRunService._next_event_sequence(session, run.id),
            event_type="run.failed",
            actor="user",
            summary="Workspace run soft-cancelled by user",
            payload_json=event_payload if isinstance(event_payload, dict) else {},
            created_at=now,
        )

        session.add(run)
        session.add(event)
        await session.commit()
        await session.refresh(run)
        await session.refresh(event)
        return WorkspaceRunCancelResponse(
            event_id=event.id,
            status=run.status,
            metadata=cancel_metadata,
            run=WorkspaceRunService._build_run_summary(run),
        )

    @staticmethod
    async def get_run_topbar(session: AsyncSession, current_user: User, run_id: UUID) -> WorkspaceRunTopBarResponse:
        """Return the payload-free TopBar summary for an accessible workspace run."""
        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )

        stages = list(
            (
                await session.exec(
                    select(WorkspaceRunStage)
                    .where(WorkspaceRunStage.run_id == run.id)
                    .order_by(WorkspaceRunStage.position, WorkspaceRunStage.started_at)
                )
            ).all()
        )
        pending_approval_count = (
            await session.exec(
                select(func.count())
                .select_from(WorkspaceApprovalRequest)
                .where(WorkspaceApprovalRequest.run_id == run.id)
                .where(func.upper(WorkspaceApprovalRequest.status) == "PENDING")
            )
        ).one()

        event_level = col(WorkspaceRunEvent.payload_json)["level"].as_string()
        event_level_counts = (
            await session.exec(
                select(event_level, func.count())
                .select_from(WorkspaceRunEvent)
                .where(WorkspaceRunEvent.run_id == run.id)
                .group_by(event_level)
            )
        ).all()
        normalized_level_counts: Counter[str | None] = Counter()
        for level, count in event_level_counts:
            normalized_level_counts[WorkspaceRunService._normalize_event_level(level)] += int(count)
        event_count = sum(normalized_level_counts.values())
        warning_count = normalized_level_counts["warning"]
        error_count = normalized_level_counts["error"]
        attention_count = sum(normalized_level_counts[level] for level in _ATTENTION_EVENT_LEVELS)

        metrics = list(
            (
                await session.exec(
                    select(WorkspaceOpsMetric)
                    .where(WorkspaceOpsMetric.run_id == run.id)
                    .where(func.lower(WorkspaceOpsMetric.name).in_(_TOPBAR_METRIC_NAMES))
                    .order_by(col(WorkspaceOpsMetric.recorded_at).desc(), col(WorkspaceOpsMetric.id).desc())
                )
            ).all()
        )
        display = WorkspaceRunService._build_display_info(
            run,
            stages,
            metrics,
            pending_approval_count=int(pending_approval_count),
            event_count=event_count,
            notification_attention_count=attention_count,
        )
        metrics_text = WorkspaceRunTopBarMetricsText.model_validate(display.metrics_text)

        return WorkspaceRunTopBarResponse(
            id=run.id,
            title=display.top_bar_title,
            status=display.status_text,
            environment=display.environment_chip_text,
            scope=display.scope_chip_text,
            tenant=display.tenant_chip_text,
            display=display,
            stages=[WorkspaceRunTopBarStage.model_validate(stage, from_attributes=True) for stage in stages],
            metrics_text=metrics_text,
            approval_summary=WorkspaceRunTopBarApprovalSummary(pending_count=int(pending_approval_count)),
            notification_summary=WorkspaceRunTopBarNotificationSummary(
                warning_count=warning_count,
                error_count=error_count,
                attention_count=attention_count,
            ),
        )

    @staticmethod
    async def get_run_detail(session: AsyncSession, current_user: User, run_id: UUID) -> WorkspaceRunDetail:
        """Return a run detail payload after verifying generic workspace run access."""
        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )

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
        evidence_sources = list(
            (
                await session.exec(
                    select(WorkspaceEvidenceSource)
                    .where(WorkspaceEvidenceSource.run_id == run_id)
                    .order_by(WorkspaceEvidenceSource.created_at)
                )
            ).all()
        )
        evidence_sources.sort(key=WorkspaceRunService._evidence_source_sort_key)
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
                .order_by(col(WorkspaceOpsMetric.recorded_at).desc(), col(WorkspaceOpsMetric.id).desc())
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
            display=WorkspaceRunService._build_display_info(
                run,
                stages,
                metrics,
                pending_approval_count=sum(1 for request in approval_requests if request.status.upper() == "PENDING"),
                event_count=len(events),
                notification_attention_count=WorkspaceRunService._count_attention_events(events),
            ),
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
            guardrail_checks=[WorkspaceRunService._build_guardrail_check_read(check) for check in guardrail_checks],
            guardrail_events=[WorkspaceRunService._build_guardrail_event_read(event) for event in guardrail_events],
            evidence_sources=[
                WorkspaceRunService._build_evidence_source_read(current_user, source) for source in evidence_sources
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
    def _parse_optional_csv_filter(value: str | None) -> set[str]:
        if not value:
            return set()
        return {entry.strip().lower() for entry in value.split(",") if entry.strip()}

    @staticmethod
    def _normalize_event_level(level: Any) -> str | None:
        """Normalize event levels for both event reads and TopBar notification counts."""
        if level is None:
            return None
        normalized = str(level).strip().lower()
        return normalized or None

    @staticmethod
    def _event_payload_level(event: WorkspaceRunEvent) -> str | None:
        payload = event.payload_json or {}
        level = payload.get("level") if isinstance(payload, dict) else None
        return WorkspaceRunService._normalize_event_level(level)

    @staticmethod
    def _count_attention_events(events: list[WorkspaceRunEvent]) -> int:
        """Count events whose normalized level needs TopBar attention."""
        return sum(WorkspaceRunService._event_payload_level(event) in _ATTENTION_EVENT_LEVELS for event in events)

    @staticmethod
    def _build_event_list_item(event: WorkspaceRunEvent) -> WorkspaceRunEventItem:
        return WorkspaceRunEventItem(
            id=event.id,
            run_id=event.run_id,
            sequence=event.sequence,
            event_type=event.event_type,
            actor=event.actor,
            summary=event.summary,
            level=WorkspaceRunService._event_payload_level(event),
            payload=WorkspaceRunService._canonical_runtime_event_payload(
                redact_workspace_event_payload(event.payload_json or {})
            ),
            created_at=event.created_at,
        )

    @staticmethod
    async def list_run_events(
        session: AsyncSession,
        current_user: User,
        run_id: UUID,
        level: str | None = None,
        event_type: str | None = None,
        limit: int = _DEFAULT_EVENT_LIST_LIMIT,
        cursor: str | None = None,
    ) -> WorkspaceRunEventListResponse:
        """Return paginated, redacted events for an accessible workspace run."""
        await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        normalized_limit = min(max(1, limit), _MAX_WORKSPACE_LIST_LIMIT)
        event_types = WorkspaceRunService._parse_optional_csv_filter(event_type)
        levels = WorkspaceRunService._parse_optional_csv_filter(level)

        stmt = (
            select(WorkspaceRunEvent)
            .where(WorkspaceRunEvent.run_id == run_id)
            .order_by(WorkspaceRunEvent.created_at, WorkspaceRunEvent.sequence, WorkspaceRunEvent.id)
        )
        if event_types:
            stmt = stmt.where(func.lower(WorkspaceRunEvent.event_type).in_(event_types))
        if levels:
            stmt = stmt.where(func.lower(WorkspaceRunEvent.payload_json["level"].as_string()).in_(levels))
        if cursor:
            sequence, created_at, event_id = _decode_event_cursor(cursor)
            created_at = WorkspaceRunService._normalize_datetime(created_at)
            stmt = stmt.where(
                or_(
                    WorkspaceRunEvent.created_at > created_at,
                    (WorkspaceRunEvent.created_at == created_at) & (WorkspaceRunEvent.sequence > sequence),
                    (WorkspaceRunEvent.created_at == created_at)
                    & (WorkspaceRunEvent.sequence == sequence)
                    & (WorkspaceRunEvent.id > event_id),
                )
            )

        rows = (await session.exec(stmt.limit(normalized_limit + 1))).all()
        items = rows[:normalized_limit]
        next_cursor = _encode_event_cursor(items[-1]) if len(rows) > normalized_limit and items else None
        return WorkspaceRunEventListResponse(
            items=[WorkspaceRunService._build_event_list_item(event) for event in items],
            next_cursor=next_cursor,
        )

    @staticmethod
    def _empty_trace_response(trace_id: UUID | None = None) -> WorkspaceTraceResponse:
        return WorkspaceTraceResponse(trace_id=trace_id, lanes=[], segments=[], raw_events=[], retry_groups=[])

    @staticmethod
    async def _workspace_trace_events(session: AsyncSession, run_id: UUID) -> list[WorkspaceRunEvent]:
        return (
            await session.exec(
                select(WorkspaceRunEvent)
                .where(WorkspaceRunEvent.run_id == run_id)
                .order_by(WorkspaceRunEvent.created_at, WorkspaceRunEvent.sequence, WorkspaceRunEvent.id)
            )
        ).all()

    @staticmethod
    def _build_workspace_retry_groups(
        segments: list[dict[str, Any]], raw_events: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        grouped: dict[str, dict[str, Any]] = {}
        for segment in segments:
            metadata = segment.get("metadata") if isinstance(segment.get("metadata"), dict) else {}
            group_id = metadata.get("retry_group_id") or metadata.get("retryGroupId") or metadata.get("retrygroupid")
            if not group_id:
                continue
            group = grouped.setdefault(
                str(group_id), {"id": str(group_id), "attempts": [], "event_ids": [], "segment_ids": []}
            )
            group["segment_ids"].append(segment["id"])
            if metadata.get("attempt") is not None:
                group["attempts"].append(metadata["attempt"])

        for event in raw_events:
            metadata = event.get("metadata") if isinstance(event.get("metadata"), dict) else {}
            group_id = metadata.get("retry_group_id") or metadata.get("retryGroupId") or metadata.get("retrygroupid")
            if not group_id:
                continue
            group = grouped.setdefault(
                str(group_id), {"id": str(group_id), "attempts": [], "event_ids": [], "segment_ids": []}
            )
            group["event_ids"].append(event["id"])
            if metadata.get("attempt") is not None:
                group["attempts"].append(metadata["attempt"])

        retry_groups = []
        for group in grouped.values():
            attempts = sorted({str(attempt) for attempt in group["attempts"]})
            retry_groups.append(
                {
                    "id": group["id"],
                    "attempt_count": len(attempts) or len(group["segment_ids"]) or len(group["event_ids"]),
                    "attempts": attempts,
                    "segment_ids": group["segment_ids"],
                    "event_ids": group["event_ids"],
                }
            )
        return sorted(retry_groups, key=lambda group: group["id"])

    @staticmethod
    async def get_run_trace(session: AsyncSession, current_user: User, run_id: UUID) -> WorkspaceTraceResponse:
        """Return safe trace lanes, segments, events, and retry groups after verifying run access."""
        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        if not run.trace_id:
            return WorkspaceRunService._empty_trace_response()

        trace_stmt = select(TraceTable).where(TraceTable.id == run.trace_id).where(TraceTable.flow_id == run.flow_id)
        trace = (await session.exec(trace_stmt)).first()
        if trace is None:
            return WorkspaceRunService._empty_trace_response(run.trace_id)

        trace_events = await WorkspaceRunService._workspace_trace_events(session, run.id)
        raw_events = map_transactions_to_workspace_events(trace_events)

        spans = (
            await session.exec(
                select(SpanTable).where(SpanTable.trace_id == trace.id).order_by(SpanTable.start_time, SpanTable.id)
            )
        ).all()
        lanes = map_trace_to_workspace_lanes(spans)
        segments = map_trace_to_workspace_segments(spans)
        return WorkspaceTraceResponse(
            trace_id=trace.id,
            lanes=lanes,
            segments=segments,
            raw_events=raw_events,
            retry_groups=WorkspaceRunService._build_workspace_retry_groups(segments, raw_events),
        )

    @staticmethod
    async def get_run_trace_summary(
        session: AsyncSession, current_user: User, run_id: UUID
    ) -> WorkspaceTraceSummaryResponse:
        """Return a compact, payload-free trace summary for an accessible workspace run."""
        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        replay_available = False
        if run.trace_id:
            trace_stmt = (
                select(TraceTable.id).where(TraceTable.id == run.trace_id).where(TraceTable.flow_id == run.flow_id)
            )
            replay_available = (await session.exec(trace_stmt)).first() is not None

        trace_events = await WorkspaceRunService._workspace_trace_events(session, run.id)
        events = map_transactions_to_workspace_events(trace_events)
        timeline = [
            {
                "sequence": event["sequence"],
                "event_type": event["event_type"],
                "actor": event["actor"],
                "summary": event["summary"],
                "created_at": event["created_at"],
                "level": event["metadata"].get("level"),
                "status": event["metadata"].get("status"),
            }
            for event in events[:_MAX_WORKSPACE_LIST_LIMIT]
        ]
        actors = [event["actor"] for event in events if event.get("actor")]
        handoff = (
            {"from": actors[-2], "to": actors[-1]}
            if len(actors) >= _MIN_HANDOFF_ACTORS and actors[-2] != actors[-1]
            else {}
        )
        return WorkspaceTraceSummaryResponse(
            timeline=timeline,
            handoff=handoff,
            replay_available=replay_available,
        )

    @staticmethod
    async def get_run_guardrails(
        session: AsyncSession, current_user: User, run_id: UUID
    ) -> WorkspaceRunGuardrailsResponse:
        """Return guardrail checks and events for an accessible workspace run."""
        await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        checks = (
            await session.exec(
                select(WorkspaceGuardrailCheck)
                .where(WorkspaceGuardrailCheck.run_id == run_id)
                .order_by(WorkspaceGuardrailCheck.created_at)
            )
        ).all()
        events = (
            await session.exec(
                select(WorkspaceGuardrailEvent)
                .where(WorkspaceGuardrailEvent.run_id == run_id)
                .order_by(WorkspaceGuardrailEvent.created_at)
            )
        ).all()
        return WorkspaceRunGuardrailsResponse(
            summary=WorkspaceRunService._build_guardrails(checks),
            checks=[WorkspaceRunService._build_guardrail_check_read(check) for check in checks],
            events=[WorkspaceRunService._build_guardrail_event_read(event) for event in events],
        )

    @staticmethod
    def _runtime_metadata_has_truthy_flag(metadata: dict[str, Any], *keys: str) -> bool:
        for key in keys:
            value = metadata.get(key)
            if isinstance(value, str):
                if value.strip().lower() in {"1", "true", "yes", "restricted", "private", "confidential"}:
                    return True
                continue
            if value:
                return True
        return False

    @staticmethod
    def _safe_runtime_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
        """Return allowlisted runtime metadata safe for workspace clients and stream events."""
        return _safe_trace_metadata(metadata, _SAFE_RUNTIME_METADATA_KEYS)

    @staticmethod
    def _safe_guardrail_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
        """Return the strict guardrail audit metadata allowlist safe for clients."""
        return _safe_trace_metadata(metadata, _SAFE_GUARDRAIL_METADATA_KEYS)

    @staticmethod
    def _canonical_runtime_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
        """Return client-facing runtime metadata with canonical camelCase bridge keys."""
        if not metadata:
            return {}
        canonical: dict[str, Any] = {}
        for key, value in metadata.items():
            canonical[_CANONICAL_RUNTIME_METADATA_KEYS.get(_normalize_sensitive_key(str(key)), str(key))] = value
        return canonical

    @staticmethod
    def _canonical_runtime_event_payload(payload: Any) -> Any:
        """Canonicalize safe runtime metadata inside event payloads without mutating stored rows."""
        if isinstance(payload, dict):
            canonical_payload: dict[str, Any] = {}
            for key, value in payload.items():
                if key == "metadata" and isinstance(value, dict):
                    canonical_payload[key] = WorkspaceRunService._canonical_runtime_metadata(value)
                else:
                    canonical_payload[key] = WorkspaceRunService._canonical_runtime_event_payload(value)
            return canonical_payload
        if isinstance(payload, list):
            return [WorkspaceRunService._canonical_runtime_event_payload(item) for item in payload]
        return payload

    @staticmethod
    def _build_guardrail_check_read(check: WorkspaceGuardrailCheck) -> WorkspaceGuardrailCheckRead:
        return WorkspaceGuardrailCheckRead(
            id=check.id,
            run_id=check.run_id,
            name=check.name,
            status=check.status,
            detail=check.detail,
            metadata=WorkspaceRunService._canonical_runtime_metadata(
                WorkspaceRunService._safe_guardrail_metadata(check.metadata_json)
            ),
            created_at=check.created_at,
        )

    @staticmethod
    def _build_guardrail_event_read(event: WorkspaceGuardrailEvent) -> WorkspaceGuardrailEventRead:
        return WorkspaceGuardrailEventRead(
            id=event.id,
            run_id=event.run_id,
            check_id=event.check_id,
            status=event.status,
            message=event.message,
            metadata=WorkspaceRunService._canonical_runtime_metadata(
                WorkspaceRunService._safe_guardrail_metadata(event.metadata_json)
            ),
            created_at=event.created_at,
        )

    @staticmethod
    def _short_workspace_summary(summary: str | None, *, fallback: str) -> str:
        text = (summary or fallback).strip() or fallback
        return (
            text
            if len(text) <= _MAX_WORKSPACE_EVENT_SUMMARY_LENGTH
            else f"{text[:_WORKSPACE_EVENT_SUMMARY_ELLIPSIS_LENGTH].rstrip()}..."
        )

    @staticmethod
    def _normalize_guardrail_status(status_value: str) -> str:
        normalized = (status_value or "").strip().lower()
        if normalized in {"pass", "passed", "allow", "allowed", "success", "ok"}:
            return "pass"
        if normalized in {"warning", "warn", "soft_fail", "review", "needs_review"}:
            return "warning"
        if normalized in {"failed", "fail", "blocked", "deny", "denied", "error"}:
            return "failed"
        return "warning"

    @staticmethod
    def _guardrail_event_level(status_value: str) -> str:
        if status_value == "failed":
            return "error"
        if status_value == "warning":
            return "warning"
        return "info"

    @staticmethod
    def _safe_guardrail_message(message: str) -> str:
        """Return a client-safe guardrail display message without sensitive runtime context."""
        text = (message or "").strip()
        if not text:
            return "Guardrail decision recorded."
        normalized = _normalize_sensitive_key(text)
        normalized_words = f" {' '.join(text.lower().split())} "
        has_prompt_labeled_runtime_content = (
            re.search(
                r"(?:^|\b)(?:user\s+|system\s+)?prompt\s*(?=[:=]|\b)",
                text,
                flags=re.IGNORECASE,
            )
            is not None
        )
        if (
            has_prompt_labeled_runtime_content
            or any(part in normalized for part in _SENSITIVE_WORKSPACE_EVENT_KEY_PARTS)
        ) or any(
            sql_marker in normalized_words
            for sql_marker in (
                " select ",
                " insert ",
                " update ",
                " delete ",
                " merge ",
                " from ",
                " where ",
                " drop ",
                " alter ",
                " create ",
            )
        ):
            return "Guardrail decision recorded. Sensitive runtime details were redacted."
        return WorkspaceRunService._short_workspace_summary(text, fallback="Guardrail decision recorded.")

    @staticmethod
    def _normalize_evidence_source_type(source_type: str) -> str:
        normalized = (source_type or "").strip().lower().replace("-", "_").replace(" ", "_")
        return normalized if normalized in _SUPPORTED_EVIDENCE_SOURCE_TYPES else "unknown"

    @staticmethod
    async def record_guardrail_decision(
        session: AsyncSession,
        current_user: User,
        run_id: UUID,
        *,
        tool_name: str,
        status: str,
        message: str,
        policy_name: str | None = None,
        policy_id: str | None = None,
        component_name: str | None = "Policies",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Record a server-side policy/ToolGuard decision for a workspace run."""
        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        normalized_status = WorkspaceRunService._normalize_guardrail_status(status)
        safe_message = WorkspaceRunService._safe_guardrail_message(message)
        safe_metadata = WorkspaceRunService._safe_guardrail_metadata(
            {
                **(metadata or {}),
                "tool_name": tool_name,
                "policy_name": policy_name,
                "policy_id": policy_id,
                "component_name": component_name,
            }
        )
        check_name = policy_name or tool_name or component_name or "Guardrail"
        identity_filters = [
            WorkspaceGuardrailCheck.run_id == run.id,
            WorkspaceGuardrailCheck.name == check_name,
        ]
        if policy_id is not None:
            identity_filters.append(WorkspaceGuardrailCheck.metadata_json["policy_id"].as_string() == policy_id)
        else:
            identity_filters.append(WorkspaceGuardrailCheck.metadata_json["policy_id"].as_string().is_(None))
        existing_check = (
            await session.exec(
                select(WorkspaceGuardrailCheck).where(*identity_filters).order_by(WorkspaceGuardrailCheck.created_at)
            )
        ).first()
        if existing_check is None:
            existing_check = WorkspaceGuardrailCheck(
                run_id=run.id,
                name=check_name,
                status=normalized_status,
                detail=safe_message,
                metadata_json=safe_metadata or None,
            )
        else:
            existing_check.status = normalized_status
            existing_check.detail = safe_message
            existing_check.metadata_json = {**(existing_check.metadata_json or {}), **safe_metadata} or None
        session.add(existing_check)
        await session.flush()

        guardrail_event = WorkspaceGuardrailEvent(
            run_id=run.id,
            check_id=existing_check.id,
            status=normalized_status,
            message=safe_message,
            metadata_json=safe_metadata or None,
        )
        session.add(guardrail_event)
        summary = WorkspaceRunService._short_workspace_summary(
            f"{check_name} {normalized_status} for {tool_name}",
            fallback="Guardrail decision recorded",
        )
        session.add(
            WorkspaceRunEvent(
                run_id=run.id,
                sequence=await WorkspaceRunService._next_event_sequence(session, run.id),
                event_type="guardrail.check.updated",
                actor="system",
                summary=summary,
                payload_json=redact_workspace_event_payload(
                    {
                        "check_id": str(existing_check.id),
                        "status": normalized_status,
                        "level": WorkspaceRunService._guardrail_event_level(normalized_status),
                        "message": safe_message,
                        "metadata": safe_metadata,
                    }
                ),
            )
        )
        await session.commit()

    @staticmethod
    async def record_evidence_source(
        session: AsyncSession,
        current_user: User,
        run_id: UUID,
        *,
        source_type: str,
        name: str | None,
        confidence: float | None = None,
        freshness: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Record a server-side company-data evidence source for a workspace run."""
        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        normalized_source_type = WorkspaceRunService._normalize_evidence_source_type(source_type)
        runtime_metadata = dict(metadata or {})
        freshness_candidate = freshness if freshness is not None else runtime_metadata.get("freshness")
        if isinstance(freshness_candidate, float) and not math.isfinite(freshness_candidate):
            freshness_candidate = None
        if not isinstance(freshness_candidate, (str, int, float, bool)):
            freshness_candidate = None
        metadata_confidence = runtime_metadata.get("confidence")
        effective_confidence = confidence
        if effective_confidence is None and metadata_confidence is not None:
            try:
                effective_confidence = float(metadata_confidence)
            except (TypeError, ValueError):
                effective_confidence = None
        if effective_confidence is not None and not math.isfinite(effective_confidence):
            effective_confidence = None
        if freshness_candidate is not None:
            runtime_metadata["freshness"] = freshness_candidate
        else:
            runtime_metadata.pop("freshness", None)
        if effective_confidence is not None:
            runtime_metadata["confidence"] = effective_confidence
        else:
            runtime_metadata.pop("confidence", None)
        raw_metadata_restricts_source_name = any(
            _normalize_sensitive_key(str(key)) in _SENSITIVE_EVIDENCE_SOURCE_NAME_KEYS
            or _is_sensitive_workspace_event_key(str(key))
            for key in runtime_metadata
        )
        safe_metadata = WorkspaceRunService._safe_runtime_metadata(runtime_metadata)
        if raw_metadata_restricts_source_name:
            safe_metadata["restrictedName"] = True
        effective_freshness = safe_metadata.get("freshness")
        source = WorkspaceEvidenceSource(
            run_id=run.id,
            name=name or "Unnamed source",
            source_type=normalized_source_type,
            confidence=effective_confidence,
            freshness=str(effective_freshness) if effective_freshness is not None else None,
            metadata_json=safe_metadata or None,
        )
        session.add(source)
        await session.flush()
        event_metadata = WorkspaceRunService._safe_evidence_metadata(
            safe_metadata,
            include_source_identifiers=WorkspaceRunService._can_view_evidence_source_name(current_user, source),
        )
        summary = WorkspaceRunService._short_workspace_summary(
            f"Evidence source referenced: {normalized_source_type}",
            fallback="Evidence source referenced",
        )
        session.add(
            WorkspaceRunEvent(
                run_id=run.id,
                sequence=await WorkspaceRunService._next_event_sequence(session, run.id),
                event_type="evidence.source.created",
                actor="system",
                summary=summary,
                payload_json=redact_workspace_event_payload(
                    {
                        "source_id": str(source.id),
                        "source_type": normalized_source_type,
                        "metadata": event_metadata,
                    }
                ),
            )
        )
        await session.commit()

    @staticmethod
    async def record_memory_entry(
        session: AsyncSession,
        current_user: User,
        run_id: UUID,
        *,
        key: str,
        value: str | None,
        scope: str = "run",
        operation: str = "write",
        source: str | None = None,
        reason: str | None = None,
        rollback_allowed: bool = False,
        expires_at: datetime | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> WorkspaceMemoryEntryRead:
        """Record a server-side runtime memory observation for a workspace run."""
        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        allowed_scopes = {"run", "session", "user", "tenant"}
        privacy_scopes = {"private", "sensitive", "restricted"}
        safe_scope = (scope or "run").strip().lower()
        if safe_scope not in allowed_scopes | privacy_scopes:
            raise HTTPException(status_code=422, detail="Invalid memory scope")
        if not WorkspaceRunService._can_read_memory_scope(current_user, run, safe_scope):
            raise HTTPException(status_code=403, detail="Memory writes are not permitted for this scope")

        # "reuse" marks a row written because a cached answer was served into this
        # run, as opposed to a new memory being stored.
        allowed_operations = {"write", "store", "update", "delete", "rollback", "reuse"}
        operation_aliases = {"create": "write", "created": "write"}
        raw_operation = (operation or "write").strip().lower()
        safe_operation = operation_aliases.get(raw_operation, raw_operation)
        safe_operation = safe_operation if safe_operation in allowed_operations else "write"

        safe_key = (key or "memory").strip()[:512] or "memory"
        safe_value = WorkspaceRunService._safe_memory_value(value or "")
        runtime_metadata = dict(metadata or {})
        if source is not None:
            runtime_metadata["source"] = source
        safe_metadata = WorkspaceRunService._safe_runtime_metadata(runtime_metadata)
        if source is not None and not _is_sensitive_workspace_event_key("source"):
            sanitized_source = _safe_workspace_source_value(redact_workspace_event_payload(source))
            if sanitized_source:
                safe_metadata["source"] = sanitized_source
        if (
            any(
                bool(runtime_metadata.get(flag))
                for flag in (
                    "sensitive",
                    "restricted",
                    "restricted_value",
                    "restrictedValue",
                    "value_restricted",
                    "valueRestricted",
                )
            )
            or safe_scope in privacy_scopes
            or _is_sensitive_workspace_event_key(safe_key)
        ):
            safe_metadata["restricted"] = True

        entry = WorkspaceMemoryEntry(
            run_id=run.id,
            scope=safe_scope,
            key=safe_key,
            value=safe_value,
            operation=safe_operation,
            reason=WorkspaceRunService._short_workspace_summary(reason, fallback="Memory updated") if reason else None,
            expires_at=expires_at,
            rollback_allowed=rollback_allowed,
            metadata_json=safe_metadata or None,
        )
        session.add(entry)
        await session.flush()
        event = WorkspaceRunEvent(
            run_id=run.id,
            sequence=await WorkspaceRunService._next_event_sequence(session, run.id),
            event_type="memory.entry.created",
            actor="system",
            summary="Workspace memory entry created",
            payload_json=redact_workspace_event_payload(
                {
                    "memory_entry_id": str(entry.id),
                    "scope": safe_scope,
                    "key": safe_key,
                    "operation": safe_operation,
                    "source": safe_metadata.get("source"),
                    "value_length": len(safe_value),
                    "metadata": safe_metadata,
                }
            ),
        )
        session.add(event)
        await session.flush()
        entry.trace_event_id = event.id
        session.add(entry)
        await session.commit()
        await session.refresh(entry)
        await session.refresh(event)
        return WorkspaceMemoryEntryRead.model_validate(entry, from_attributes=True)

    @staticmethod
    def _server_tenant_id(current_user: User) -> str | None:
        """Return the trusted tenant identifier from server-side user state."""
        return next(
            (
                str(value)
                for attr in _TRUSTED_TENANT_ID_ATTRS
                if (value := getattr(current_user, attr, None)) is not None
            ),
            None,
        )

    @staticmethod
    def _identity_values_from_attrs(current_user: User, attrs: tuple[str, ...]) -> set[str]:
        """Return normalized role/permission values from server-attached user identity attributes."""
        values: set[str] = set()
        for attr in attrs:
            value = getattr(current_user, attr, None)
            if value is None:
                continue
            if isinstance(value, str):
                values.update(item.strip().lower() for item in value.replace(",", " ").split() if item.strip())
                continue
            if isinstance(value, dict):
                values.update(str(key).strip().lower() for key, enabled in value.items() if enabled)
                values.update(
                    str(item).strip().lower() for item in value.values() if isinstance(item, str) and item.strip()
                )
                continue
            if isinstance(value, list | tuple | set | frozenset):
                values.update(str(item).strip().lower() for item in value if str(item).strip())
                continue
            values.add(str(value).strip().lower())
        return values

    @staticmethod
    def _has_tenant_memory_capability(current_user: User, *, permissions: set[str], flags: tuple[str, ...]) -> bool:
        """Return whether the server identity grants elevated tenant-memory authority."""
        if getattr(current_user, "is_superuser", False):
            return True
        if any(bool(getattr(current_user, flag, False)) for flag in flags):
            return True
        roles = WorkspaceRunService._identity_values_from_attrs(current_user, _TENANT_MEMORY_ROLE_ATTRS)
        if roles & _TENANT_MEMORY_ELEVATED_ROLES:
            return True
        user_permissions = WorkspaceRunService._identity_values_from_attrs(
            current_user, _TENANT_MEMORY_PERMISSION_ATTRS
        )
        return bool(user_permissions & permissions)

    @staticmethod
    def _run_is_owned_by_user(current_user: User, run: WorkspaceRun) -> bool:
        """Return whether the run was created by the current authenticated user."""
        return run.created_by is not None and str(run.created_by) == str(current_user.id)

    @staticmethod
    def _scope_is_tenant(scope: str | None) -> bool:
        """Return whether a memory scope is tenant-scoped."""
        return (scope or "").strip().lower() == _TENANT_MEMORY_SCOPE

    @staticmethod
    def _tenant_matches_run(current_user: User, run: WorkspaceRun) -> bool:
        """Return whether trusted server-side tenant identity matches the run tenant."""
        if getattr(current_user, "is_superuser", False):
            return True
        server_tenant_id = WorkspaceRunService._server_tenant_id(current_user)
        return bool(run.tenant_id and server_tenant_id and server_tenant_id == run.tenant_id)

    @staticmethod
    def _can_access_tenant_memory_scope(
        current_user: User, run: WorkspaceRun, *, permissions: set[str], flags: tuple[str, ...]
    ) -> bool:
        """Return whether tenant-scoped memory is visible for this trusted identity."""
        return WorkspaceRunService._tenant_matches_run(
            current_user, run
        ) and WorkspaceRunService._has_tenant_memory_capability(current_user, permissions=permissions, flags=flags)

    @staticmethod
    def _tenant_filter_is_allowed(current_user: User, tenant_id: str | None) -> bool:
        """Validate client tenant filters against server-side user permissions."""
        if tenant_id is None or getattr(current_user, "is_superuser", False):
            return True
        server_tenant_id = WorkspaceRunService._server_tenant_id(current_user)
        return server_tenant_id is None or tenant_id == server_tenant_id

    @staticmethod
    def _safe_evidence_metadata(
        metadata: dict[str, Any] | None, *, include_source_identifiers: bool = True
    ) -> dict[str, Any]:
        """Return evidence metadata that is safe for API clients."""
        safe_metadata = _safe_trace_metadata(metadata, _SAFE_EVIDENCE_METADATA_KEYS)
        if include_source_identifiers:
            return safe_metadata
        return {
            key: value
            for key, value in safe_metadata.items()
            if _normalize_sensitive_key(str(key)) not in _SOURCE_IDENTIFYING_EVIDENCE_METADATA_KEYS
        }

    @staticmethod
    def _can_view_evidence_source_name(current_user: User, source: WorkspaceEvidenceSource) -> bool:
        """Apply a server-side allowlist/permission rule before exposing source names."""
        metadata = source.metadata_json or {}
        restricted = WorkspaceRunService._runtime_metadata_has_truthy_flag(
            metadata,
            "restricted",
            "restricted_name",
            "restrictedName",
            "name_restricted",
            "nameRestricted",
        )
        visibility = str(metadata.get("visibility") or metadata.get("access") or "").strip().lower()
        classification = (
            str(
                metadata.get("classification")
                or metadata.get("dataClassification")
                or metadata.get("data_classification")
                or ""
            )
            .strip()
            .lower()
        )
        if any(
            _normalize_sensitive_key(str(key)) in _SENSITIVE_EVIDENCE_SOURCE_NAME_KEYS
            or _is_sensitive_workspace_event_key(str(key))
            for key in metadata
        ):
            return False
        if restricted or visibility in {"restricted", "private", "confidential"}:
            return False
        if classification in {"restricted", "private", "confidential"}:
            return False
        if getattr(current_user, "is_superuser", False):
            return True
        return source.source_type.strip().lower() in _PUBLIC_EVIDENCE_SOURCE_TYPES

    @staticmethod
    def _build_evidence_source_item(current_user: User, source: WorkspaceEvidenceSource) -> WorkspaceEvidenceSourceItem:
        name_is_visible = WorkspaceRunService._can_view_evidence_source_name(current_user, source)
        metadata = WorkspaceRunService._canonical_runtime_metadata(
            WorkspaceRunService._safe_evidence_metadata(
                source.metadata_json,
                include_source_identifiers=name_is_visible,
            )
        )
        freshness = source.freshness
        derived = WorkspaceRunService._derive_evidence_freshness_display(source.created_at)
        if derived is not None:
            derived_label, derived_score, derived_status = derived
            # A component-supplied value always wins. Derivation only fills the gap so the
            # inspector's "Server-provided freshness for each source" panel is never empty, and so
            # the stale warning dot -- which matches on freshnessStatus -- becomes reachable.
            if not freshness:
                freshness = derived_label
            metadata.setdefault("freshnessScore", derived_score)
            metadata.setdefault("freshnessStatus", derived_status)
        return WorkspaceEvidenceSourceItem(
            id=source.id,
            run_id=source.run_id,
            name=source.name if name_is_visible else _EVIDENCE_REDACTED_NAME,
            name_redacted=not name_is_visible,
            source_type=source.source_type,
            confidence=source.confidence,
            freshness=freshness,
            metadata=metadata,
            created_at=source.created_at,
        )

    @staticmethod
    def _build_evidence_source_read(current_user: User, source: WorkspaceEvidenceSource) -> WorkspaceEvidenceSourceRead:
        name_is_visible = WorkspaceRunService._can_view_evidence_source_name(current_user, source)
        return WorkspaceEvidenceSourceRead(
            id=source.id,
            run_id=source.run_id,
            name=source.name if name_is_visible else _EVIDENCE_REDACTED_NAME,
            source_type=source.source_type,
            freshness=source.freshness,
            confidence=source.confidence,
            created_at=source.created_at,
        )

    @staticmethod
    def _derive_evidence_freshness_display(created_at: datetime | None) -> tuple[str, float, str] | None:
        """Derive display freshness for one evidence source from when it was recorded.

        An evidence row is written at the moment a component reads its source, so the row's
        `created_at` is the as-of time of the data behind the answer. Freshness is therefore
        computed relative to *now* rather than stored at write time: a run reopened a week later
        correctly reports as stale, and the value never has to be backfilled.

        Returns `(label, score, status)`. `label` reuses the same compact relative format the rest
        of the workspace shows ("now", "5m", "3h", "2d"); `score` is the 0-100 scale the inspector
        freshness bar expects; `status` uses the vocabulary the stale warning dot matches.
        """
        if created_at is None:
            return None
        elapsed = datetime.now(timezone.utc) - WorkspaceRunService._normalize_datetime(created_at)
        age_seconds = max(0, int(elapsed.total_seconds()))
        label = WorkspaceRunService._format_time_label(created_at)
        score = round(max(0.0, 1 - age_seconds / _EVIDENCE_FRESHNESS_STALE_AFTER_SECONDS) * 100, 1)
        if age_seconds >= _EVIDENCE_FRESHNESS_STALE_AFTER_SECONDS:
            status = "stale"
        elif age_seconds >= _EVIDENCE_FRESHNESS_AGING_AFTER_SECONDS:
            status = "aging"
        else:
            status = "fresh"
        return label, score, status

    @staticmethod
    def _derive_evidence_freshness_status(sources: list[WorkspaceEvidenceSource]) -> str | None:
        """Return the worst freshness status across sources; a run is only as fresh as its stalest."""
        ranked = {"fresh": 0, "aging": 1, "stale": 2}
        worst: str | None = None
        for source in sources:
            derived = WorkspaceRunService._derive_evidence_freshness_display(source.created_at)
            if derived is None:
                continue
            status = derived[2]
            if worst is None or ranked[status] > ranked[worst]:
                worst = status
        return worst

    @staticmethod
    def _derive_evidence_freshness(sources: list[WorkspaceEvidenceSource]) -> str | None:
        for source in sources:
            if source.freshness:
                return source.freshness
        # No component supplied a freshness value. Summarize with the oldest source so the run is
        # never reported as fresher than the stalest evidence behind it.
        oldest = min(
            (source for source in sources if source.created_at is not None),
            key=lambda source: WorkspaceRunService._normalize_datetime(source.created_at),
            default=None,
        )
        if oldest is None:
            return None
        derived = WorkspaceRunService._derive_evidence_freshness_display(oldest.created_at)
        return derived[0] if derived is not None else None

    @staticmethod
    def _derive_evidence_confidence(sources: list[WorkspaceEvidenceSource]) -> float | None:
        confidence_values = [source.confidence for source in sources if source.confidence is not None]
        if not confidence_values:
            return None
        return max(confidence_values)

    @staticmethod
    def _optional_numeric_metadata(metadata: dict[str, Any] | None, key: str) -> float | None:
        if not metadata:
            return None
        value = metadata.get(key)
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _evidence_source_sort_key(source: WorkspaceEvidenceSource) -> tuple[int, float, int, float, datetime, str]:
        sequence = WorkspaceRunService._optional_numeric_metadata(source.metadata_json, "sequence")
        rank = WorkspaceRunService._optional_numeric_metadata(source.metadata_json, "rank")
        return (
            0 if sequence is not None else 1,
            sequence if sequence is not None else 0,
            0 if rank is not None else 1,
            rank if rank is not None else 0,
            source.created_at,
            str(source.id),
        )

    @staticmethod
    async def get_run_evidence(session: AsyncSession, current_user: User, run_id: UUID) -> WorkspaceRunEvidenceResponse:
        """Return evidence summary and sources for an accessible workspace run."""
        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        sources = list(
            (
                await session.exec(
                    select(WorkspaceEvidenceSource)
                    .where(WorkspaceEvidenceSource.run_id == run.id)
                    .order_by(WorkspaceEvidenceSource.created_at)
                )
            ).all()
        )
        sources.sort(key=WorkspaceRunService._evidence_source_sort_key)
        evidence_sources = [WorkspaceRunService._build_evidence_source_item(current_user, source) for source in sources]
        summary = WorkspaceRunService._metadata_dict(run.metadata_json, "evidence")
        # The inspector reads the run-level freshness status off summary.freshnessStatus. Only add
        # it when sources exist, so an evidence-free run keeps returning an empty summary.
        summary_freshness_status = WorkspaceRunService._derive_evidence_freshness_status(sources)
        if summary_freshness_status is not None:
            summary.setdefault("freshnessStatus", summary_freshness_status)
        return WorkspaceRunEvidenceResponse(
            summary=summary,
            evidence_sources=evidence_sources,
            sources=evidence_sources,
            confidence=WorkspaceRunService._derive_evidence_confidence(sources),
            freshness=WorkspaceRunService._derive_evidence_freshness(sources),
        )

    @staticmethod
    async def list_evidence_scopes(
        session: AsyncSession, current_user: User, flow_id: UUID | None = None, tenant_id: str | None = None
    ) -> WorkspaceEvidenceScopeListResponse:
        """Return server-authorized evidence scopes for owned flows.

        A client-provided tenant filter can only narrow results after the
        current user's server-side tenant permissions are checked.
        """
        if flow_id is not None:
            await WorkspaceRunService._verify_flow_access(session, current_user, flow_id)
        if not WorkspaceRunService._tenant_filter_is_allowed(current_user, tenant_id):
            return WorkspaceEvidenceScopeListResponse(items=[])

        server_tenant_id = WorkspaceRunService._server_tenant_id(current_user)
        effective_tenant_id = tenant_id if tenant_id is not None else server_tenant_id

        scope_counts: dict[tuple[str, str | None], int] = {}
        persisted_scope_ids: dict[tuple[str, str | None], UUID] = {}
        persisted_stmt = select(WorkspaceEvidenceScope).join(Flow, WorkspaceEvidenceScope.flow_id == Flow.id)
        if flow_id is not None:
            persisted_stmt = persisted_stmt.where(WorkspaceEvidenceScope.flow_id == flow_id)
        if not getattr(current_user, "is_superuser", False):
            persisted_stmt = persisted_stmt.where(
                Flow.user_id == current_user.id,
                or_(WorkspaceEvidenceScope.user_id == current_user.id, WorkspaceEvidenceScope.user_id.is_(None)),
            )
        if effective_tenant_id is not None:
            persisted_stmt = persisted_stmt.where(WorkspaceEvidenceScope.tenant_id == effective_tenant_id)
        persisted_scopes = (await session.exec(persisted_stmt.order_by(WorkspaceEvidenceScope.scope))).all()
        for scope in persisted_scopes:
            if scope.scope:
                key = (scope.scope, scope.tenant_id)
                scope_counts.setdefault(key, 0)
                persisted_scope_ids.setdefault(key, scope.id)

        run_stmt = select(WorkspaceRun.scope, WorkspaceRun.tenant_id, func.count(WorkspaceRun.id)).join(
            Flow, WorkspaceRun.flow_id == Flow.id
        )
        if flow_id is not None:
            run_stmt = run_stmt.where(WorkspaceRun.flow_id == flow_id)
        if not getattr(current_user, "is_superuser", False):
            run_stmt = run_stmt.where(Flow.user_id == current_user.id, WorkspaceRun.created_by == current_user.id)
        if effective_tenant_id is not None:
            run_stmt = run_stmt.where(WorkspaceRun.tenant_id == effective_tenant_id)
        run_stmt = run_stmt.where(WorkspaceRun.scope.is_not(None)).group_by(WorkspaceRun.scope, WorkspaceRun.tenant_id)
        rows = (await session.exec(run_stmt)).all()
        for scope, row_tenant_id, count in rows:
            if scope:
                key = (scope, row_tenant_id)
                scope_counts[key] = scope_counts.get(key, 0) + int(count)

        return WorkspaceEvidenceScopeListResponse(
            items=[
                WorkspaceEvidenceScopeRead(
                    scope=scope,
                    id=persisted_scope_ids.get((scope, row_tenant_id)),
                    tenant_id=row_tenant_id,
                    run_count=count,
                    disabled=(scope, row_tenant_id) not in persisted_scope_ids,
                    disabled_reason=(
                        None
                        if (scope, row_tenant_id) in persisted_scope_ids
                        else "This evidence scope cannot be selected because it has no persisted UUID id."
                    ),
                )
                for (scope, row_tenant_id), count in sorted(scope_counts.items())
            ]
        )

    @staticmethod
    def _derive_message_actor(sender: str, sender_name: str) -> str:
        """Map legacy MessageTable sender fields to the workspace frontend actor contract."""
        sender_values = {sender.strip().lower(), sender_name.strip().lower()}
        if sender_values & {"tool", "function"}:
            return "tool"
        if sender_values & {"user", "human"}:
            return "user"
        return "assistant"

    @staticmethod
    def _build_message_read(message: MessageTable) -> WorkspaceRunMessageRead:
        """Return a frontend-compatible message record for a workspace run."""
        return WorkspaceRunMessageRead(
            id=message.id,
            flow_id=message.flow_id,
            session_id=message.session_id,
            sender=message.sender,
            sender_name=message.sender_name,
            actor=WorkspaceRunService._derive_message_actor(message.sender, message.sender_name),
            text=message.text,
            files=message.files or [],
            error=message.error,
            edit=message.edit,
            category=message.category,
            timestamp=message.timestamp,
            content_blocks=WorkspaceRunService._sanitize_public_metadata(message.content_blocks or []),
            properties=WorkspaceRunService._sanitize_public_metadata(message.properties or {}),
            session_metadata=WorkspaceRunService._sanitize_public_metadata(message.session_metadata),
        )

    @staticmethod
    def _build_attachment_read(attachment: WorkspaceRunAttachment) -> WorkspaceRunAttachmentRead:
        metadata = attachment.metadata_json or {}
        size_bytes = metadata.get("size_bytes")
        file_path = attachment.uri or ""
        return WorkspaceRunAttachmentRead(
            id=attachment.id,
            filename=attachment.name,
            mime_type=attachment.content_type,
            size_bytes=int(size_bytes) if isinstance(size_bytes, int | float | str) else 0,
            created_at=attachment.created_at,
            uri=file_path,
            file_path=file_path,
        )

    @staticmethod
    async def list_run_messages(
        session: AsyncSession,
        current_user: User,
        run_id: UUID,
        order_by: str | None = "timestamp",
        limit: int | None = _DEFAULT_MESSAGE_LIST_LIMIT,
        cursor: str | None = None,
    ) -> WorkspaceRunMessageListResponse:
        """Return cursor-paginated messages for an accessible workspace run."""
        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        if not run.session_id:
            return WorkspaceRunMessageListResponse(items=[], next_cursor=None)

        if (order_by or "timestamp") != "timestamp":
            raise HTTPException(status_code=422, detail="Invalid order_by value. Allowed: timestamp")

        page_limit = _DEFAULT_MESSAGE_LIST_LIMIT if limit is None else min(limit, _MAX_WORKSPACE_LIST_LIMIT)
        if page_limit < 1:
            raise HTTPException(status_code=422, detail="limit must be greater than or equal to 1")

        stmt = (
            select(MessageTable)
            .where(MessageTable.flow_id == run.flow_id)
            .where(MessageTable.session_id == run.session_id)
        )
        if cursor:
            cursor_timestamp, cursor_id = _decode_message_cursor(cursor)
            cursor_timestamp = WorkspaceRunService._normalize_datetime(cursor_timestamp)
            stmt = stmt.where(
                or_(
                    MessageTable.timestamp > cursor_timestamp,
                    (MessageTable.timestamp == cursor_timestamp) & (col(MessageTable.id) > cursor_id),
                )
            )

        page = await WorkspaceRunService._fetch_deduped_workspace_message_page(
            session=session,
            run=run,
            base_stmt=stmt,
            page_limit=page_limit,
        )
        next_cursor = _encode_message_cursor(page[page_limit - 1]) if len(page) > page_limit else None
        ordered_page = _order_workspace_transcript_messages(page[:page_limit])
        return WorkspaceRunMessageListResponse(
            items=[WorkspaceRunService._build_message_read(message) for message in ordered_page],
            next_cursor=next_cursor,
        )

    @staticmethod
    async def _fetch_deduped_workspace_message_page(
        *,
        session: AsyncSession,
        run: WorkspaceRun,
        base_stmt: Any,
        page_limit: int,
    ) -> list[MessageTable]:
        """Fetch a message page while hiding legacy workspace prompt echoes before mapping.

        Workspace streams persist the user prompt before running the graph. Older
        runtimes can also persist an identical ChatInput user row without the
        trusted workspace_run_id metadata. Fetch in bounded chunks and de-dup
        before applying the public page size so callers do not receive short
        pages solely because a hidden legacy echo was present.
        """
        page: list[MessageTable] = []
        raw_cursor: MessageTable | None = None
        batch_limit = min(max(page_limit * 2, page_limit + 1), _MAX_WORKSPACE_LIST_LIMIT + 1)

        while len(page) <= page_limit:
            stmt = base_stmt
            if raw_cursor is not None:
                stmt = stmt.where(
                    or_(
                        MessageTable.timestamp > raw_cursor.timestamp,
                        (MessageTable.timestamp == raw_cursor.timestamp) & (col(MessageTable.id) > raw_cursor.id),
                    )
                )
            batch = (
                await session.exec(
                    stmt.order_by(col(MessageTable.timestamp).asc(), col(MessageTable.id).asc()).limit(batch_limit)
                )
            ).all()
            if not batch:
                break
            raw_cursor = batch[-1]
            for message in batch:
                WorkspaceRunService._append_workspace_message_if_visible(page, run, message)
                if len(page) > page_limit:
                    break
            if len(batch) < batch_limit:
                break
        return page

    @staticmethod
    def _append_workspace_message_if_visible(
        page: list[MessageTable], run: WorkspaceRun, message: MessageTable
    ) -> None:
        """Append a message unless it is a legacy duplicate of this workspace run prompt."""
        if _is_workspace_hidden_message(message):
            return
        actor = WorkspaceRunService._derive_message_actor(message.sender, message.sender_name)
        if actor != "user":
            page.append(message)
            return

        message_workspace_run_id = _message_workspace_run_id(message)
        message_text = _normalized_workspace_message_text(message.text)
        for index, existing in enumerate(page):
            if not WorkspaceRunService._is_workspace_prompt_duplicate_pair(
                run=run,
                first=existing,
                second=message,
                first_run_id=_message_workspace_run_id(existing),
                second_run_id=message_workspace_run_id,
                first_text=_normalized_workspace_message_text(existing.text),
                second_text=message_text,
            ):
                continue
            existing_run_id = _message_workspace_run_id(existing)
            if existing_run_id == str(run.id) and message_workspace_run_id != str(run.id):
                return
            if message_workspace_run_id == str(run.id) and existing_run_id != str(run.id):
                page[index] = message
                return
        page.append(message)

    @staticmethod
    def _is_workspace_prompt_duplicate_pair(
        *,
        run: WorkspaceRun,
        first: MessageTable,
        second: MessageTable,
        first_run_id: str | None,
        second_run_id: str | None,
        first_text: str,
        second_text: str,
    ) -> bool:
        if first.session_id != second.session_id or first_text != second_text or not first_text:
            return False
        if WorkspaceRunService._derive_message_actor(first.sender, first.sender_name) != "user":
            return False
        if WorkspaceRunService._derive_message_actor(second.sender, second.sender_name) != "user":
            return False
        run_id = str(run.id)
        if {first_run_id, second_run_id} != {run_id, None}:
            return False
        first_timestamp = WorkspaceRunService._normalize_datetime(first.timestamp)
        second_timestamp = WorkspaceRunService._normalize_datetime(second.timestamp)
        return abs((second_timestamp - first_timestamp).total_seconds()) < _WORKSPACE_PROMPT_ECHO_DEDUP_SECONDS

    @staticmethod
    async def _next_event_sequence(session: AsyncSession, run_id: UUID) -> int:
        """Return the next append-only event sequence for a workspace run."""
        result = await session.exec(
            select(func.coalesce(func.max(WorkspaceRunEvent.sequence), 0)).where(WorkspaceRunEvent.run_id == run_id)
        )
        return int(result.one()) + 1

    @staticmethod
    def _can_export_trace(current_user: User, run: WorkspaceRun) -> bool:  # noqa: ARG004
        """Return whether the current user may export sanitized trace summaries."""
        return True

    @staticmethod
    def _can_export_evidence(current_user: User, run: WorkspaceRun) -> bool:  # noqa: ARG004
        """Return whether the current user may export sanitized evidence references."""
        return True

    @staticmethod
    def _can_export_memory(current_user: User, run: WorkspaceRun) -> bool:
        """Return whether the current owner may export sanitized memory values for a run."""
        if not WorkspaceRunService._run_is_owned_by_user(current_user, run):
            return False

        metadata = run.metadata_json or {}
        export_policy = metadata.get("export") if isinstance(metadata.get("export"), dict) else {}
        export_allowed = bool(
            metadata.get("allow_memory_export")
            or metadata.get("allowMemoryExport")
            or export_policy.get("allow_memory")
            or export_policy.get("allowMemory")
        )
        if not export_allowed:
            return False

        if not WorkspaceRunService._scope_is_tenant(run.scope):
            return True

        return WorkspaceRunService._can_access_tenant_memory_scope(
            current_user,
            run,
            permissions=_TENANT_MEMORY_EXPORT_PERMISSIONS,
            flags=_TENANT_MEMORY_EXPORT_FLAGS,
        )

    @staticmethod
    def _can_export_ops(current_user: User, run: WorkspaceRun) -> bool:  # noqa: ARG004
        """Return whether the current user may export sanitized ops metrics."""
        return True

    @staticmethod
    def _build_export_message(message: MessageTable) -> WorkspaceRunExportMessage:
        read = WorkspaceRunService._build_message_read(message)
        return WorkspaceRunExportMessage(
            id=read.id,
            timestamp=read.timestamp,
            actor=read.actor,
            text=read.text,
            error=read.error,
            category=read.category,
            content_blocks=read.content_blocks,
        )

    @staticmethod
    def _build_export_memory_entry(
        current_user: User, run: WorkspaceRun, entry: WorkspaceMemoryEntry
    ) -> WorkspaceRunExportMemoryEntry:
        ledger_entry = WorkspaceRunService._build_memory_ledger_entry(current_user, run, entry)
        return WorkspaceRunExportMemoryEntry.model_validate(ledger_entry.model_dump())

    @staticmethod
    def _build_export_ops_metric(metric: WorkspaceOpsMetric) -> WorkspaceRunExportOpsMetric:
        return WorkspaceRunExportOpsMetric(
            id=metric.id,
            name=metric.name,
            value=metric.value,
            unit=metric.unit,
            status=metric.status,
            recorded_at=metric.recorded_at,
        )

    @staticmethod
    def _memory_scope_requires_tenant_permission(entry: WorkspaceMemoryEntry) -> bool:
        """Return whether the memory row carries tenant-scoped data."""
        return WorkspaceRunService._scope_is_tenant(entry.scope)

    @staticmethod
    def _can_read_memory_scope(current_user: User, run: WorkspaceRun, scope: str | None) -> bool:
        """Return whether an accessible run's memory scope is readable by this server identity."""
        if not WorkspaceRunService._run_is_owned_by_user(current_user, run):
            return False
        if not WorkspaceRunService._scope_is_tenant(scope):
            return True
        return WorkspaceRunService._can_access_tenant_memory_scope(
            current_user,
            run,
            permissions=_TENANT_MEMORY_READ_PERMISSIONS,
            flags=_TENANT_MEMORY_READ_FLAGS,
        )

    @staticmethod
    def _can_rollback_memory_scope(current_user: User, run: WorkspaceRun, entry: WorkspaceMemoryEntry) -> bool:
        """Return whether an accessible run's memory entry can be rolled back by this server identity."""
        if not WorkspaceRunService._run_is_owned_by_user(current_user, run):
            return False
        if not WorkspaceRunService._can_read_memory_scope(current_user, run, entry.scope):
            return False
        if not WorkspaceRunService._memory_scope_requires_tenant_permission(entry):
            return True
        return WorkspaceRunService._can_access_tenant_memory_scope(
            current_user,
            run,
            permissions=_TENANT_MEMORY_ROLLBACK_PERMISSIONS,
            flags=_TENANT_MEMORY_ROLLBACK_FLAGS,
        )

    @staticmethod
    def _can_access_memory_entry_scope(current_user: User, run: WorkspaceRun, entry: WorkspaceMemoryEntry) -> bool:
        """Return whether the current user can view a memory row's scope."""
        return WorkspaceRunService._can_read_memory_scope(current_user, run, entry.scope)

    @staticmethod
    def _require_memory_scope_read_access(current_user: User, run: WorkspaceRun, scope: str | None) -> None:
        """Reject scoped memory reads without leaking foreign-run existence."""
        if not WorkspaceRunService._run_is_owned_by_user(current_user, run):
            raise _run_not_found()
        if not WorkspaceRunService._can_read_memory_scope(current_user, run, scope):
            raise HTTPException(status_code=403, detail="Memory scope access is not permitted")

    @staticmethod
    def _require_memory_entry_scope_access(current_user: User, run: WorkspaceRun, entry: WorkspaceMemoryEntry) -> None:
        """Reject a scoped memory read when tenant permissions are insufficient."""
        WorkspaceRunService._require_memory_scope_read_access(current_user, run, entry.scope)

    @staticmethod
    def _require_memory_entry_rollback_access(
        current_user: User, run: WorkspaceRun, entry: WorkspaceMemoryEntry
    ) -> None:
        """Reject scoped memory rollback without leaking foreign-run or foreign-entry existence."""
        if not WorkspaceRunService._run_is_owned_by_user(current_user, run):
            raise _run_not_found()
        if not WorkspaceRunService._can_rollback_memory_scope(current_user, run, entry):
            raise HTTPException(status_code=403, detail="Memory rollback is not permitted for this scope")

    @staticmethod
    def _require_memory_entry_export_access(current_user: User, run: WorkspaceRun, entry: WorkspaceMemoryEntry) -> None:
        """Reject scoped memory export without leaking foreign-run existence."""
        if not WorkspaceRunService._run_is_owned_by_user(current_user, run):
            raise _run_not_found()
        if not WorkspaceRunService._can_export_memory(current_user, run):
            raise HTTPException(status_code=403, detail="Memory export is not allowed for this run")
        if WorkspaceRunService._memory_scope_requires_tenant_permission(
            entry
        ) and not WorkspaceRunService._can_access_tenant_memory_scope(
            current_user,
            run,
            permissions=_TENANT_MEMORY_EXPORT_PERMISSIONS,
            flags=_TENANT_MEMORY_EXPORT_FLAGS,
        ):
            raise HTTPException(status_code=403, detail="Memory export is not permitted for this scope")

    @staticmethod
    def _safe_memory_value(value: str) -> str:
        """Return a string memory value with raw payload-like structures sanitized."""
        sanitized = WorkspaceRunService._sanitize_public_metadata(redact_workspace_event_payload(value))
        return str(sanitized)

    @staticmethod
    def _memory_entry_is_restricted(entry: WorkspaceMemoryEntry) -> bool:
        """Return whether a memory row should be represented with a redacted value."""
        metadata = entry.metadata_json or {}
        sanitized_metadata = WorkspaceRunService._sanitize_public_metadata(redact_workspace_event_payload(metadata))
        metadata_dict = sanitized_metadata if isinstance(sanitized_metadata, dict) else {}
        visibility = str(metadata_dict.get("visibility") or metadata_dict.get("access") or "").strip().lower()
        classification = str(metadata_dict.get("classification") or metadata_dict.get("data_classification") or "")
        classification = classification.strip().lower()
        return bool(
            metadata_dict.get("sensitive")
            or metadata_dict.get("restricted")
            or metadata_dict.get("restricted_value")
            or metadata_dict.get("value_restricted")
            or visibility in {"restricted", "private", "confidential"}
            or classification in {"restricted", "private", "confidential", "secret"}
            or entry.scope.strip().lower() in {"restricted", "private", "sensitive"}
            or _is_sensitive_workspace_event_key(entry.key)
        )

    @staticmethod
    def _build_memory_ledger_entry(
        current_user: User,
        run: WorkspaceRun,
        entry: WorkspaceMemoryEntry,
        *,
        include_restricted_values: bool = False,
    ) -> WorkspaceMemoryLedgerEntryRead:
        """Build a frontend ledger row with scoped access and value redaction applied."""
        WorkspaceRunService._require_memory_entry_scope_access(current_user, run, entry)
        restricted = WorkspaceRunService._memory_entry_is_restricted(entry)
        value = (
            None
            if restricted and not include_restricted_values
            else WorkspaceRunService._safe_memory_value(entry.value)
        )
        safe_metadata = WorkspaceRunService._sanitize_public_metadata(
            redact_workspace_event_payload(entry.metadata_json)
        )
        raw_source = safe_metadata.get("source") if isinstance(safe_metadata, dict) else None
        source = _safe_workspace_source_value(raw_source)
        # A reuse row reports what it avoided; a write reports what it cost. Both are
        # plain counts, so they survive redaction and are safe to show.
        raw_tokens = None
        if isinstance(safe_metadata, dict):
            raw_tokens = safe_metadata.get("usageSaved") or safe_metadata.get("generationUsage")
        tokens_saved = raw_tokens if isinstance(raw_tokens, int) and raw_tokens > 0 else None
        return WorkspaceMemoryLedgerEntryRead(
            id=entry.id,
            scope=entry.scope,
            operation=entry.operation,
            key=entry.key,
            value=value,
            redacted_value=_SSE_REDACTED_VALUE if value is None else None,
            reason=entry.reason,
            expires_at=entry.expires_at,
            rollback_allowed=entry.rollback_allowed,
            created_at=entry.created_at,
            trace_event_id=entry.trace_event_id,
            source=source,
            tokens_saved=tokens_saved,
        )

    @staticmethod
    def _safe_metric_metadata(metric: WorkspaceOpsMetric) -> dict[str, Any]:
        """Return metric metadata without raw prompts, payloads, credentials, or tool IO."""
        metadata = WorkspaceRunService._sanitize_public_metadata(redact_workspace_event_payload(metric.metadata_json))
        return metadata if isinstance(metadata, dict) else {}

    @staticmethod
    def _metric_metadata_text(metadata: dict[str, Any], *keys: str) -> str | None:
        for key in keys:
            value = metadata.get(key)
            if value is not None:
                return str(value)
        return None

    @staticmethod
    def _metric_metadata_float(metadata: dict[str, Any], *keys: str) -> float | None:
        for key in keys:
            value = metadata.get(key)
            if value is None:
                continue
            try:
                return float(value)
            except (TypeError, ValueError):
                continue
        return None

    @staticmethod
    def _is_latency_metric_name(name: str) -> bool:
        normalized = name.lower().replace("-", "_").replace(".", "_")
        return normalized in {
            "p50",
            "p50_ms",
            "latency_p50",
            "latency_p50_ms",
            "p95",
            "p95_ms",
            "latency_p95",
            "latency_p95_ms",
        }

    @staticmethod
    def _build_ops_eval_metrics(metrics: list[WorkspaceOpsMetric]) -> list[WorkspaceOpsEvalMetric]:
        eval_metrics: list[WorkspaceOpsEvalMetric] = []
        for metric in metrics:
            metadata = WorkspaceRunService._safe_metric_metadata(metric)
            kind = str(metadata.get("kind") or metadata.get("type") or metadata.get("category") or "").lower()
            threshold = WorkspaceRunService._metric_metadata_float(
                metadata, "threshold", "target", "min_score", "minScore"
            )
            if threshold is None and kind not in {"eval", "evaluation", "eval_metric", "ops_eval"}:
                continue
            eval_metrics.append(
                WorkspaceOpsEvalMetric(
                    id=metric.id,
                    name=WorkspaceRunService._metric_metadata_text(metadata, "display_name", "displayName", "name")
                    or metric.name,
                    score=metric.value,
                    threshold=threshold if threshold is not None else 1.0,
                    status=metric.status or "",
                )
            )
        return eval_metrics

    @staticmethod
    def _build_ops_signals(metrics: list[WorkspaceOpsMetric]) -> list[WorkspaceOpsSignal]:
        signals: list[WorkspaceOpsSignal] = []
        allowed_tones = {"default", "success", "warning"}
        for metric in metrics:
            metadata = WorkspaceRunService._safe_metric_metadata(metric)
            kind = str(metadata.get("kind") or metadata.get("type") or metadata.get("category") or "").lower()
            if kind not in {"signal", "ops_signal", "anomaly", "loop_signal"}:
                continue
            tone = WorkspaceRunService._metric_metadata_text(metadata, "tone")
            signals.append(
                WorkspaceOpsSignal(
                    id=metric.id,
                    label=WorkspaceRunService._metric_metadata_text(metadata, "label", "display_name", "displayName")
                    or metric.name,
                    value=WorkspaceRunService._metric_metadata_text(metadata, "display_value", "displayValue", "value")
                    or f"{metric.value:g}{f' {metric.unit}' if metric.unit else ''}",
                    tone=tone if tone in allowed_tones else None,
                )
            )
        return signals

    @staticmethod
    def _build_latency_samples(metrics: list[WorkspaceOpsMetric]) -> list[WorkspaceLatencySample]:
        samples_by_timestamp: dict[datetime, dict[str, float]] = {}
        for metric in metrics:
            metadata = WorkspaceRunService._safe_metric_metadata(metric)
            p50 = WorkspaceRunService._metric_metadata_float(metadata, "p50_ms", "p50Ms", "p50")
            p95 = WorkspaceRunService._metric_metadata_float(metadata, "p95_ms", "p95Ms", "p95")
            if p50 is not None and p95 is not None:
                samples_by_timestamp[metric.recorded_at] = {"p50": p50, "p95": p95}
                continue
            normalized_name = metric.name.lower().replace("-", "_").replace(".", "_")
            if not WorkspaceRunService._is_latency_metric_name(metric.name):
                continue
            sample = samples_by_timestamp.setdefault(metric.recorded_at, {})
            if normalized_name in {"p50", "p50_ms", "latency_p50", "latency_p50_ms"}:
                sample["p50"] = metric.value
            elif normalized_name in {"p95", "p95_ms", "latency_p95", "latency_p95_ms"}:
                sample["p95"] = metric.value
        return [
            WorkspaceLatencySample(timestamp=timestamp, p50_ms=values["p50"], p95_ms=values["p95"])
            for timestamp, values in sorted(samples_by_timestamp.items())
            if "p50" in values and "p95" in values
        ]

    @staticmethod
    def _build_regression_watch(metrics: list[WorkspaceOpsMetric]) -> WorkspaceRegressionWatch:
        watch = WorkspaceRegressionWatch()
        for metric in metrics:
            metadata = WorkspaceRunService._safe_metric_metadata(metric)
            kind = str(metadata.get("kind") or metadata.get("type") or metadata.get("category") or "").lower()
            normalized_name = metric.name.lower().replace("-", "_").replace(".", "_")
            if kind not in {"regression", "regression_watch"} and normalized_name not in {
                "regression_open_count",
                "regression_open",
            }:
                continue
            trend_points = metadata.get("trend_points") or metadata.get("trendPoints") or []
            if not isinstance(trend_points, list):
                trend_points = []
            watch = WorkspaceRegressionWatch(
                open_count=int(
                    WorkspaceRunService._metric_metadata_float(metadata, "open_count", "openCount") or metric.value
                ),
                label=WorkspaceRunService._metric_metadata_text(metadata, "label") or watch.label,
                trend_points=[float(point) for point in trend_points if isinstance(point, int | float)],
            )
        return watch

    @staticmethod
    def _json_scalar(value: Any) -> Any:
        if isinstance(value, dict):
            return {str(key): WorkspaceRunService._json_scalar(child) for key, child in value.items()}
        if isinstance(value, list):
            return [WorkspaceRunService._json_scalar(item) for item in value]
        if value is None or isinstance(value, str | int | float | bool):
            return value
        return str(value)

    @staticmethod
    def _render_export_markdown(export: WorkspaceRunExport) -> str:
        data = export.model_dump(mode="json", by_alias=True, exclude_none=True)
        lines = [f"# {data['run']['title']}", "", "## Run summary"]
        for key, value in data["run"].items():
            lines.append(f"- **{key}**: {WorkspaceRunService._json_scalar(value)}")
        lines.extend(["", "## Messages"])
        messages = data.get("messages", [])
        if messages:
            lines.extend(
                f"- **{message.get('actor') or 'message'}** ({message.get('timestamp')}): {message.get('text', '')}"
                for message in messages
            )
        else:
            lines.append("No messages.")
        for section_name in ("trace", "evidence", "memory", "opsMetrics"):
            if section_name not in data:
                continue
            title = "Ops metrics" if section_name == "opsMetrics" else section_name.replace("_", " ").title()
            lines.extend(
                ["", f"## {title}", "```json", json.dumps(data[section_name], indent=2, sort_keys=True), "```"]
            )
        lines.extend(["", "## Audit", "```json", json.dumps(data["audit"], indent=2, sort_keys=True), "```"])
        return "\n".join(lines) + "\n"

    @staticmethod
    async def export_run(
        session: AsyncSession,
        current_user: User,
        run_id: UUID,
        *,
        format: str,  # noqa: A002
        include_trace: bool,
        include_evidence: bool,
        include_memory: bool,
        include_ops: bool,
    ) -> WorkspaceRunExport | str:
        """Generate a frontend-safe run export after verifying owned-run access."""
        normalized_format = format.strip().lower()
        if normalized_format not in {"json", "markdown"}:
            raise HTTPException(status_code=422, detail="Invalid export format. Allowed: json, markdown")

        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        messages: list[WorkspaceRunExportMessage] = []
        if run.session_id:
            message_rows = (
                await session.exec(
                    select(MessageTable)
                    .where(MessageTable.flow_id == run.flow_id)
                    .where(MessageTable.session_id == run.session_id)
                    .order_by(col(MessageTable.timestamp).asc(), col(MessageTable.id).asc())
                )
            ).all()
            messages = [
                WorkspaceRunService._build_export_message(message)
                for message in message_rows
                if not _is_workspace_hidden_message(message)
            ]

        included_sections = ["run", "messages"]
        export = WorkspaceRunExport(
            run=WorkspaceRunService._build_run_summary(run),
            messages=messages,
            audit=WorkspaceRunExportAuditMetadata(
                generated_at=datetime.now(timezone.utc),
                format=normalized_format,
                included_sections=[],
            ),
        )

        if include_trace and WorkspaceRunService._can_export_trace(current_user, run):
            trace_summary = await WorkspaceRunService.get_run_trace_summary(session, current_user, run.id)
            trace = await WorkspaceRunService.get_run_trace(session, current_user, run.id)
            export.trace = WorkspaceRunExportTrace(
                summary=trace_summary,
                trace_id=trace.trace_id,
                lanes=trace.lanes,
                segments=trace.segments,
                events=trace.raw_events,
                retry_groups=trace.retry_groups,
            )
            included_sections.append("trace")

        if include_evidence and WorkspaceRunService._can_export_evidence(current_user, run):
            evidence = await WorkspaceRunService.get_run_evidence(session, current_user, run.id)
            export.evidence = WorkspaceRunExportEvidence(
                summary=evidence.summary,
                sources=evidence.sources,
                confidence=evidence.confidence,
                freshness=evidence.freshness,
            )
            included_sections.append("evidence")

        if include_memory:
            if not WorkspaceRunService._can_export_memory(current_user, run):
                raise HTTPException(status_code=403, detail="Memory export is not allowed for this run")
            memory_rows = (
                await session.exec(
                    select(WorkspaceMemoryEntry)
                    .where(WorkspaceMemoryEntry.run_id == run.id)
                    .order_by(col(WorkspaceMemoryEntry.created_at).desc(), col(WorkspaceMemoryEntry.id).desc())
                )
            ).all()
            for entry in memory_rows:
                WorkspaceRunService._require_memory_entry_export_access(current_user, run, entry)
            export.memory = [
                WorkspaceRunService._build_export_memory_entry(current_user, run, entry) for entry in memory_rows
            ]
            included_sections.append("memory")

        if include_ops and WorkspaceRunService._can_export_ops(current_user, run):
            metric_rows = (
                await session.exec(
                    select(WorkspaceOpsMetric)
                    .where(WorkspaceOpsMetric.run_id == run.id)
                    .order_by(col(WorkspaceOpsMetric.recorded_at).desc(), col(WorkspaceOpsMetric.id).desc())
                )
            ).all()
            export.ops_metrics = [WorkspaceRunService._build_export_ops_metric(metric) for metric in metric_rows]
            included_sections.append("ops_metrics")

        export.audit.included_sections = included_sections
        session.add(
            WorkspaceRunEvent(
                run_id=run.id,
                sequence=await WorkspaceRunService._next_event_sequence(session, run.id),
                event_type="run.exported",
                actor="user",
                summary="Workspace run exported",
                payload_json=redact_workspace_event_payload(
                    {"format": normalized_format, "included_sections": included_sections}
                ),
            )
        )
        await session.commit()

        if normalized_format == "markdown":
            return WorkspaceRunService._render_export_markdown(export)
        return export

    @staticmethod
    async def get_run_memory(session: AsyncSession, current_user: User, run_id: UUID) -> WorkspaceRunMemoryResponse:
        """Return scoped, redacted memory ledger rows for an accessible workspace run."""
        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        entries = (
            await session.exec(
                select(WorkspaceMemoryEntry)
                .where(WorkspaceMemoryEntry.run_id == run.id)
                .order_by(col(WorkspaceMemoryEntry.created_at).asc(), col(WorkspaceMemoryEntry.id).asc())
            )
        ).all()
        return WorkspaceRunMemoryResponse(
            items=[WorkspaceRunService._build_memory_ledger_entry(current_user, run, entry) for entry in entries]
        )

    @staticmethod
    async def rollback_memory_entry(
        session: AsyncSession,
        current_user: User,
        run_id: UUID,
        memory_entry_id: UUID,
        payload: WorkspaceMemoryRollbackRequest | None = None,
    ) -> WorkspaceMemoryRollbackResponse:
        """Append a rollback record for a workspace memory entry on an accessible run."""
        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        entry = (
            await session.exec(
                select(WorkspaceMemoryEntry)
                .where(WorkspaceMemoryEntry.id == memory_entry_id)
                .where(WorkspaceMemoryEntry.run_id == run.id)
            )
        ).first()
        if entry is None:
            raise _run_not_found()
        if not entry.rollback_allowed:
            raise HTTPException(status_code=400, detail="Memory entry rollback is not allowed")
        WorkspaceRunService._require_memory_entry_rollback_access(current_user, run, entry)

        reason = payload.reason if payload is not None else f"Rollback of memory entry {entry.id}"
        rollback_entry = WorkspaceMemoryEntry(
            run_id=run.id,
            scope=entry.scope,
            key=entry.key,
            value=entry.value,
            operation="rollback",
            rollback_allowed=False,
            trace_event_id=entry.trace_event_id,
            rolled_back_entry_id=entry.id,
            reason=reason,
            expires_at=entry.expires_at,
            metadata_json=WorkspaceRunService._sanitize_public_metadata(
                redact_workspace_event_payload({"source_memory_entry_id": str(entry.id)})
            ),
        )
        session.add(rollback_entry)
        session.add(
            WorkspaceRunEvent(
                run_id=run.id,
                sequence=await WorkspaceRunService._next_event_sequence(session, run.id),
                event_type="memory.rollback.created",
                actor="user",
                summary="Workspace memory rollback created",
                payload_json=redact_workspace_event_payload(
                    {
                        "memory_entry_id": str(memory_entry_id),
                        "rollback_entry_id": str(rollback_entry.id),
                        "reason": reason,
                    }
                ),
            )
        )
        await session.commit()
        await session.refresh(rollback_entry)
        ledger_entry = WorkspaceRunService._build_memory_ledger_entry(current_user, run, rollback_entry)
        return WorkspaceMemoryRollbackResponse(
            **ledger_entry.model_dump(),
            run_id=run.id,
            memory_entry_id=memory_entry_id,
        )

    @staticmethod
    async def export_run_memory(
        session: AsyncSession, current_user: User, run_id: UUID, export_format: str = "json"
    ) -> WorkspaceRunMemoryExportResponse:
        """Export sanitized memory ledger rows for an accessible workspace run."""
        normalized_format = export_format.strip().lower()
        if normalized_format != "json":
            raise HTTPException(status_code=422, detail="Invalid export format. Allowed: json")

        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        if not WorkspaceRunService._can_export_memory(current_user, run):
            raise HTTPException(status_code=403, detail="Memory export is not allowed for this run")

        entries = (
            await session.exec(
                select(WorkspaceMemoryEntry)
                .where(WorkspaceMemoryEntry.run_id == run.id)
                .order_by(col(WorkspaceMemoryEntry.created_at).asc(), col(WorkspaceMemoryEntry.id).asc())
            )
        ).all()
        for entry in entries:
            WorkspaceRunService._require_memory_entry_export_access(current_user, run, entry)
        memory = [WorkspaceRunService._build_memory_ledger_entry(current_user, run, entry) for entry in entries]
        session.add(
            WorkspaceRunEvent(
                run_id=run.id,
                sequence=await WorkspaceRunService._next_event_sequence(session, run.id),
                event_type="memory.exported",
                actor="user",
                summary="Workspace run memory exported",
                payload_json=redact_workspace_event_payload(
                    {
                        "format": normalized_format,
                        "entry_count": len(memory),
                        "sanitized": True,
                    }
                ),
            )
        )
        await session.commit()
        return WorkspaceRunMemoryExportResponse(run_id=run.id, memory=memory)

    @staticmethod
    async def get_run_ops(session: AsyncSession, current_user: User, run_id: UUID) -> WorkspaceRunOpsResponse:
        """Return structured ops metrics for an accessible workspace run."""
        await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        metrics = list(
            (
                await session.exec(
                    select(WorkspaceOpsMetric)
                    .where(WorkspaceOpsMetric.run_id == run_id)
                    .order_by(col(WorkspaceOpsMetric.recorded_at).asc(), col(WorkspaceOpsMetric.id).asc())
                )
            ).all()
        )
        return WorkspaceRunOpsResponse(
            items=[WorkspaceOpsMetricRead.model_validate(metric, from_attributes=True) for metric in metrics],
            ops_eval_metrics=WorkspaceRunService._build_ops_eval_metrics(metrics),
            ops_signals=WorkspaceRunService._build_ops_signals(metrics),
            latency_samples=WorkspaceRunService._build_latency_samples(metrics),
            regression_watch=WorkspaceRunService._build_regression_watch(metrics),
            computed_at=max((metric.recorded_at for metric in metrics), default=None),
        )

    @staticmethod
    async def list_run_approvals(
        session: AsyncSession, current_user: User, run_id: UUID
    ) -> WorkspaceApprovalRequestListResponse:
        """Return approvals for an accessible workspace run."""
        await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        approvals = (
            await session.exec(
                select(WorkspaceApprovalRequest)
                .where(WorkspaceApprovalRequest.run_id == run_id)
                .order_by(col(WorkspaceApprovalRequest.created_at).desc())
            )
        ).all()
        return WorkspaceApprovalRequestListResponse(
            items=[
                WorkspaceApprovalRequestRead.model_validate(approval, from_attributes=True) for approval in approvals
            ]
        )

    @staticmethod
    async def resolve_approval(
        session: AsyncSession,
        current_user: User,
        approval_id: UUID,
        payload: WorkspaceApprovalRequestResolve,
    ) -> WorkspaceApprovalRequestRead:
        """Resolve an approval only when its run is accessible to the current user."""
        approval = (
            await session.exec(select(WorkspaceApprovalRequest).where(WorkspaceApprovalRequest.id == approval_id))
        ).first()
        if approval is None:
            raise _run_not_found()
        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, approval.run_id, require_run_ownership=True
        )
        if approval.status.upper() != "PENDING":
            raise HTTPException(status_code=409, detail="Approval request has already been resolved")

        now = datetime.now(timezone.utc)
        status_by_action = {"approve": "APPROVED", "deny": "DENIED", "review": "REVIEWED"}
        approval.status = status_by_action[payload.action]
        approval.resolved_at = now
        approval.resolved_by = current_user.id
        approval.resolution_comment = payload.comment
        session.add(approval)
        session.add(
            WorkspaceRunEvent(
                run_id=run.id,
                sequence=await WorkspaceRunService._next_event_sequence(session, run.id),
                event_type="approval.resolved",
                actor="user",
                summary=f"Approval resolved as {approval.status}",
                payload_json=redact_workspace_event_payload(
                    {
                        "approval_id": str(approval.id),
                        "action": payload.action,
                        "status": approval.status,
                        "resolved_by": str(current_user.id),
                        "comment": payload.comment,
                    }
                ),
            )
        )

        pending_approval = (
            await session.exec(
                select(WorkspaceApprovalRequest.id)
                .where(WorkspaceApprovalRequest.run_id == run.id)
                .where(WorkspaceApprovalRequest.status == "PENDING")
                .where(WorkspaceApprovalRequest.id != approval.id)
                .limit(1)
            )
        ).first()
        if pending_approval is None and run.status == WorkspaceRunStatus.BLOCKED:
            previous_status = run.status
            run.status = WorkspaceRunStatus.RUNNING
            run.updated_at = now
            session.add(run)
            session.add(
                WorkspaceRunEvent(
                    run_id=run.id,
                    sequence=await WorkspaceRunService._next_event_sequence(session, run.id),
                    event_type="run.status.updated",
                    actor="system",
                    summary=f"Run status changed from {previous_status.value} to {run.status.value}",
                    payload_json=redact_workspace_event_payload(
                        {"previous_status": previous_status.value, "status": run.status.value}
                    ),
                )
            )

        await session.commit()
        await session.refresh(approval)
        return WorkspaceApprovalRequestRead.model_validate(approval, from_attributes=True)

    @staticmethod
    def _build_message_created_event_payload(
        *,
        message: MessageTable,
        run: WorkspaceRun,
        payload: WorkspaceRunMessageCreate,
    ) -> dict[str, Any]:
        """Return a redacted, workspace-safe event payload for message creation."""
        return WorkspaceRunService._sanitize_public_metadata(
            {
                "message_id": str(message.id),
                "flow_id": str(message.flow_id),
                "session_id": message.session_id,
                "workspace_run_id": str(run.id),
                "files_count": len(payload.files),
                "evidence_scope_id": str(payload.evidence_scope_id) if payload.evidence_scope_id else None,
                "agent_name": payload.agent_name,
                "text_length": len(payload.text),
            }
        )

    @staticmethod
    def _log_session_title_generation_task_result(
        task: asyncio.Future[Any],
        *,
        run_id: UUID,
        message_id: UUID,
    ) -> None:
        """Log unexpected failures from background title-generation tasks.

        The callback must consume task exceptions so the event loop does not emit
        unhandled-task warnings, but failures should still be observable.
        """
        if task.cancelled():
            return
        try:
            exc = task.exception()
        except Exception as callback_exc:  # noqa: BLE001
            logger.warning(
                "Failed to inspect workspace session title generation task "
                f"for run_id={run_id}, message_id={message_id}: {callback_exc!s}"
            )
            return
        if exc is not None:
            logger.warning(
                f"Workspace session title generation task failed for run_id={run_id}, message_id={message_id}: {exc!s}"
            )

    @staticmethod
    def _schedule_session_title_generation(
        *,
        current_user: User,
        run_id: UUID,
        message_id: UUID,
        request: WorkspaceSessionDisplayTitleGenerationRequest | None,
    ) -> None:
        """Schedule optional AI session-title generation without blocking message acceptance."""
        if not request or not request.enabled:
            return

        async def generate_title() -> None:
            async with session_scope() as title_session:
                run = await title_session.get(WorkspaceRun, run_id)
                message = await title_session.get(MessageTable, message_id)
                if run is None or message is None:
                    return
                await WorkspaceSessionTitleGenerationService.generate_for_first_user_message(
                    session=title_session,
                    current_user=current_user,
                    run=run,
                    first_user_message=message,
                    request=request,
                )

        title_generation_task = asyncio.create_task(generate_title())
        title_generation_task.add_done_callback(
            partial(
                WorkspaceRunService._log_session_title_generation_task_result,
                run_id=run_id,
                message_id=message_id,
            )
        )

    @staticmethod
    async def _generate_session_title_event(
        *,
        session: AsyncSession,
        current_user: User,
        run: WorkspaceRun,
        message: MessageTable,
        request: WorkspaceSessionDisplayTitleGenerationRequest | None,
    ) -> WorkspaceRunEvent | None:
        """Best-effort AI session-title generation for stream sends.

        Title generation must never fail the prompt stream; skipped/failed generation
        simply means no extra session.renamed event is emitted.
        """
        if not request or not request.enabled:
            return None
        try:
            result = await WorkspaceSessionTitleGenerationService.generate_for_first_user_message(
                session=session,
                current_user=current_user,
                run=run,
                first_user_message=message,
                request=request,
            )
        except Exception as exc:  # noqa: BLE001
            await logger.awarning(
                f"Workspace session title generation skipped during stream for run_id={run.id}, "
                f"message_id={message.id}: {exc!s}"
            )
            return None
        if result.status != "updated" or result.event is None:
            return None
        return result.event

    @staticmethod
    def _start_session_title_generation_event_task(
        *,
        current_user: User,
        run_id: UUID,
        message_id: UUID,
        request: WorkspaceSessionDisplayTitleGenerationRequest | None,
    ) -> asyncio.Future[WorkspaceRunEvent | None] | None:
        """Start title generation in a separate DB session so streaming can continue immediately."""
        if not request or not request.enabled:
            return None

        async def generate_title_event() -> WorkspaceRunEvent | None:
            async with session_scope() as title_session:
                run = await title_session.get(WorkspaceRun, run_id)
                message = await title_session.get(MessageTable, message_id)
                if run is None or message is None:
                    return None
                return await WorkspaceRunService._generate_session_title_event(
                    session=title_session,
                    current_user=current_user,
                    run=run,
                    message=message,
                    request=request,
                )

        title_generation_task = asyncio.create_task(generate_title_event())
        title_generation_task.add_done_callback(
            partial(
                WorkspaceRunService._log_session_title_generation_task_result,
                run_id=run_id,
                message_id=message_id,
            )
        )
        return title_generation_task

    @staticmethod
    async def _completed_session_title_generation_event(
        task: asyncio.Future[WorkspaceRunEvent | None],
    ) -> WorkspaceRunEvent | None:
        """Return a completed title event without letting task failures affect streaming."""
        try:
            return task.result()
        except Exception as exc:  # noqa: BLE001
            await logger.awarning(f"Workspace session title generation task failed: {exc!s}")
            return None

    @staticmethod
    async def _await_session_title_generation_event(
        task: asyncio.Future[WorkspaceRunEvent | None],
        *,
        timeout_seconds: float = _SESSION_TITLE_STREAM_WAIT_SECONDS,
    ) -> WorkspaceRunEvent | None:
        """Wait briefly for a title event without cancelling slow background generation."""
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=timeout_seconds)
        except asyncio.TimeoutError:
            return None
        return await WorkspaceRunService._completed_session_title_generation_event(task)

    @staticmethod
    def _should_replay_session_renamed_event(run: WorkspaceRun, event: WorkspaceRunEvent) -> bool:
        """Return whether a persisted session rename event still reflects the current run title."""
        payload = event.payload_json or {}
        session_payload = payload.get("session")
        event_title = None
        if isinstance(session_payload, dict):
            event_title = session_payload.get("title")
        if event_title is None:
            event_title = payload.get("title")

        if not isinstance(event_title, str) or not event_title.strip():
            return False
        if event_title != run.title:
            return False

        metadata = run.metadata_json or {}
        current_source = metadata.get("display_title_source")
        event_source = payload.get("source") or payload.get("display_title_source")
        return not (current_source == "manual" and event_source == "ai")

    @staticmethod
    def _build_session_renamed_stream_envelope(run: WorkspaceRun, event: WorkspaceRunEvent) -> dict[str, Any]:
        """Build reducer-compatible session.renamed stream payload from the persisted event."""
        payload = dict(event.payload_json or {})
        session_payload = payload.get("session")
        if isinstance(session_payload, dict):
            session_payload = {
                **session_payload,
                "status": run.status.value,
                "timeLabel": WorkspaceRunService._run_time_label(run),
            }
            payload["session"] = session_payload
        return {
            "event": "session.renamed",
            "run_id": str(event.run_id or run.id),
            "timestamp": _utc_isoformat(event.created_at),
            "payload": payload,
        }

    @staticmethod
    async def send_run_message(
        session: AsyncSession,
        current_user: User,
        run_id: UUID,
        payload: WorkspaceRunMessageCreate,
        continuation_adapter: WorkspaceRunContinuationAdapter | None = None,
    ) -> WorkspaceRunMessageCreateResponse:
        """Accept and persist a user message for an accessible workspace run."""
        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        continuation_adapter = continuation_adapter or NoopWorkspaceRunContinuationAdapter()
        WorkspaceRunService._raise_if_run_cannot_accept_message(
            run,
            payload=payload,
            continuation_adapter=continuation_adapter,
        )
        if not run.session_id:
            run.session_id = WorkspaceRunService._make_session_id(run.id)

        message = WorkspaceRunService._build_workspace_message(
            current_user=current_user,
            run=run,
            text=payload.text,
            files=payload.files,
            evidence_scope_id=payload.evidence_scope_id,
            agent_name=payload.agent_name,
        )

        previous_status = run.status
        terminal_continuation_allowed = (
            run.status in _TERMINAL_RUN_STATUSES and continuation_adapter.can_continue_terminal_run(run, payload)
        )
        if run.status in _RESUMABLE_RUN_STATUSES or terminal_continuation_allowed:
            run.status = WorkspaceRunStatus.RUNNING
            if terminal_continuation_allowed:
                run.completed_at = None
                run.failed_at = None
        run.updated_at = datetime.now(timezone.utc)

        session.add(message)
        session.add(run)
        await session.flush()

        event = WorkspaceRunEvent(
            run_id=run.id,
            sequence=await WorkspaceRunService._next_event_sequence(session, run.id),
            event_type="message.created",
            actor="user",
            summary=f"User message accepted ({len(payload.text)} chars, {len(payload.files)} files)",
            payload_json=WorkspaceRunService._build_message_created_event_payload(
                message=message,
                run=run,
                payload=payload,
            ),
        )
        session.add(event)
        await session.commit()
        await session.refresh(run)
        await session.refresh(message)
        await session.refresh(event)
        WorkspaceRunService._schedule_session_title_generation(
            current_user=current_user,
            run_id=run.id,
            message_id=message.id,
            request=payload.session_display_title_generation,
        )

        response = WorkspaceRunMessageCreateResponse.model_validate(WorkspaceRunService._build_message_read(message))
        response.execution_metadata = {
            "run_id": str(run.id),
            "run_status": run.status.value,
            "previous_run_status": previous_status.value,
            "event_id": str(event.id),
            "event_sequence": event.sequence,
            "continuation_requested": terminal_continuation_allowed,
            "execution_continued": False,
        }
        return response

    @staticmethod
    async def stream_run_message_response(
        session: AsyncSession,
        current_user: User,
        run_id: UUID,
        payload: WorkspaceRunMessageCreate,
    ) -> EventSourceResponse:
        """Return an SSE response that executes a workspace run message through the playground pipeline."""
        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        WorkspaceRunService._raise_if_run_cannot_accept_message(
            run,
            payload=payload,
            continuation_adapter=WorkspaceStreamRunContinuationAdapter(),
        )
        if not run.session_id:
            run.session_id = WorkspaceRunService._make_session_id(run.id)
            session.add(run)
            await session.commit()
            await session.refresh(run)
        return EventSourceResponse(
            WorkspaceRunService.stream_run_message(
                session=session,
                current_user=current_user,
                run=run,
                payload=payload,
            ),
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @staticmethod
    def _raise_if_run_cannot_accept_message(
        run: WorkspaceRun,
        *,
        payload: WorkspaceRunMessageCreate | None = None,
        continuation_adapter: WorkspaceRunContinuationAdapter | None = None,
    ) -> None:
        """Reject follow-up message attempts for active or terminal workspace runs."""
        if run.status in _ACTIVE_RUN_STATUSES:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Cannot send a new message while the workspace run is still running.",
                    "reason": "workspace_run_active",
                },
            )

        if run.status in _TERMINAL_RUN_STATUSES and not (
            payload is not None
            and continuation_adapter is not None
            and continuation_adapter.can_continue_terminal_run(run, payload)
        ):
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Cannot send messages to a completed or failed workspace run.",
                    "reason": "workspace_run_terminal",
                },
            )

    @staticmethod
    async def _workspace_runtime_preflight_error(
        *,
        session: AsyncSession,
        run: WorkspaceRun,
        execution_flow_id: UUID,
        normalized_flow_data_out: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        """Return a safe preflight failure payload for workspace-incompatible flow state."""
        flow = await session.get(Flow, execution_flow_id)
        if flow is None or not isinstance(flow.data, dict):
            return None

        payload = {"data": copy.deepcopy(flow.data)}
        migration_report = migrate_flow_payload(payload)
        migrated_flow_data = payload.get("data") if isinstance(payload.get("data"), dict) else flow.data

        unresolved_custom_components = WorkspaceRunService._find_unresolved_custom_component_nodes(migrated_flow_data)
        if unresolved_custom_components:
            first = unresolved_custom_components[0]
            return {
                "error": "Custom component code is missing or could not be resolved.",
                "trace_payload": {
                    "reason": "custom_component_unresolved",
                    "component": first["component"],
                    "missingComponents": [],
                    "nodeLocations": unresolved_custom_components,
                    "sourceFlowId": str(execution_flow_id),
                    "runId": str(run.id),
                },
            }

        missing_components = []
        inline_custom_component_diagnostics = []
        for record in migration_report.records:
            if record.error is None or record.error.code != "component-not-found-with-hint":
                continue
            component_name = str(record.legacy_value or "")
            node_id = str(record.node_id or "")
            node = WorkspaceRunService._find_flow_node(
                migrated_flow_data,
                node_id=node_id,
                component_type=component_name,
            )
            diagnostic = WorkspaceRunService._workspace_preflight_component_resolution_diagnostic(
                node,
                component_type=component_name,
                node_id=node_id,
                resolved_as="missing",
                reason="component-not-found-with-hint",
            )
            if WorkspaceRunService._is_inline_custom_component_node(node):
                diagnostic["resolved_as"] = "inline_custom"
                diagnostic["reason"] = "inline_custom_component_unregistered_but_code_present"
                inline_custom_component_diagnostics.append(diagnostic)
                await logger.ainfo(f"workspace_preflight_component_resolution {diagnostic}")
                continue
            missing_components.append({"component": component_name, "nodeId": node_id})
            await logger.ainfo(f"workspace_preflight_component_resolution {diagnostic}")
        if missing_components:
            component_name = str(missing_components[0]["component"])
            return {
                "error": f"Missing component: {component_name}",
                "trace_payload": {
                    "reason": "workspace_flow_preflight_failed",
                    "missingComponents": missing_components,
                    "nodeLocations": [
                        {"nodeId": item["nodeId"], "component": item["component"]} for item in missing_components
                    ],
                    "sourceFlowId": str(execution_flow_id),
                    "runId": str(run.id),
                },
            }
        for diagnostic in inline_custom_component_diagnostics:
            await WorkspaceRunService._append_raw_build_trace_event(
                session,
                run,
                source_event="workspace_preflight_component_resolution",
                payload=diagnostic,
                summary="inline_custom_component_unregistered_but_code_present",
            )

        flow_data = copy.deepcopy(flow.data)
        normalized_guard_result_filenames = WorkspaceRunService._normalize_policies_guard_result_filenames(flow_data)

        generate_mode_nodes = WorkspaceRunService._find_policies_generate_mode_nodes(flow_data)
        if generate_mode_nodes:
            return {
                "error": _WORKSPACE_POLICIES_GENERATE_ERROR,
                "trace_payload": {
                    "reason": "workspace_flow_preflight_failed",
                    "missingComponents": [],
                    "nodeLocations": generate_mode_nodes,
                    "sourceFlowId": str(execution_flow_id),
                    "runId": str(run.id),
                },
            }
        invalid_guard_nodes = WorkspaceRunService._find_invalid_policies_guard_artifact_nodes(flow_data)
        if invalid_guard_nodes:
            first_reason = str(invalid_guard_nodes[0].get("reason") or _WORKSPACE_POLICIES_INVALID_GUARD_ARTIFACT_ERROR)
            return {
                "error": first_reason,
                "trace_payload": {
                    "reason": first_reason,
                    "missingComponents": [],
                    "nodeLocations": invalid_guard_nodes,
                    "sourceFlowId": str(execution_flow_id),
                    "runId": str(run.id),
                },
            }
        if normalized_guard_result_filenames and normalized_flow_data_out is not None:
            normalized_flow_data_out.append(flow_data)
        return None

    @staticmethod
    def _iter_policies_nodes(
        flow_data: dict[str, Any],
    ) -> list[tuple[int, dict[str, Any], dict[str, Any], dict[str, Any]]]:
        inner = flow_data.get("data") if isinstance(flow_data.get("data"), dict) else flow_data
        nodes = inner.get("nodes") if isinstance(inner, dict) else None
        if not isinstance(nodes, list):
            return []
        policies_nodes: list[tuple[int, dict[str, Any], dict[str, Any], dict[str, Any]]] = []
        for index, node in enumerate(nodes):
            if not isinstance(node, dict):
                continue
            data = node.get("data")
            if not isinstance(data, dict):
                continue
            type_value = str(data.get("type") or "")
            node_payload = data.get("node")
            node_payload = node_payload if isinstance(node_payload, dict) else {}
            display_name = str(node_payload.get("display_name") or node_payload.get("displayName") or "")
            if "PoliciesComponent" not in type_value and type_value != "policies" and display_name != "Policies":
                continue
            template = node_payload.get("template")
            template = template if isinstance(template, dict) else {}
            policies_nodes.append((index, node, data, template))
        return policies_nodes

    @staticmethod
    def _find_unresolved_custom_component_nodes(flow_data: dict[str, Any]) -> list[dict[str, Any]]:
        inner = flow_data.get("data") if isinstance(flow_data.get("data"), dict) else flow_data
        nodes = inner.get("nodes") if isinstance(inner, dict) else None
        if not isinstance(nodes, list):
            return []
        unresolved: list[dict[str, Any]] = []
        for index, node in enumerate(nodes):
            if not isinstance(node, dict):
                continue
            data = node.get("data")
            data = data if isinstance(data, dict) else {}
            type_value = str(data.get("type") or "")
            node_payload = data.get("node")
            node_payload = node_payload if isinstance(node_payload, dict) else {}
            template = node_payload.get("template")
            template = template if isinstance(template, dict) else {}
            display_name = str(node_payload.get("display_name") or node_payload.get("displayName") or "")
            is_custom = (
                type_value
                in {
                    "custom_component",
                    "CustomComponent",
                    "CustomComponent-ZYwGU",
                    "ext:workspace:CustomComponent@ZYwGU",
                }
                or type_value.startswith("CustomComponent-")
                or display_name in {"Custom Component", "CustomComponent-ZYwGU"}
            )
            if not is_custom:
                continue
            code_value = WorkspaceRunService._template_field_value(template, "code")
            if not isinstance(code_value, str) or not code_value.strip():
                unresolved.append(
                    {
                        "nodeId": str(node.get("id") or data.get("id") or f"<unindexed-{index}>"),
                        "component": type_value or display_name or "CustomComponent",
                        "reason": "custom_component_unresolved",
                        "message": "Custom component code is missing or could not be resolved.",
                    }
                )
        return unresolved

    @staticmethod
    def _node_id_starts_with_custom_component(node: dict[str, Any] | None) -> bool:
        if not isinstance(node, dict):
            return False
        data = node.get("data")
        data = data if isinstance(data, dict) else {}
        node_payload = data.get("node")
        node_payload = node_payload if isinstance(node_payload, dict) else {}
        candidate_ids = (node.get("id"), data.get("id"), node_payload.get("id"))
        return any(str(candidate or "").startswith("CustomComponent-") for candidate in candidate_ids)

    @staticmethod
    def _node_inline_code_value(node: dict[str, Any] | None) -> str:
        if not isinstance(node, dict):
            return ""
        data = node.get("data")
        data = data if isinstance(data, dict) else {}
        node_payload = data.get("node")
        node_payload = node_payload if isinstance(node_payload, dict) else {}
        template = node_payload.get("template")
        template = template if isinstance(template, dict) else {}
        code_value = WorkspaceRunService._template_field_value(template, "code")
        if isinstance(code_value, str):
            return code_value
        if isinstance(code_value, list):
            return "\n".join(item for item in code_value if isinstance(item, str))
        return ""

    @staticmethod
    def _node_metadata_module(node: dict[str, Any] | None) -> str:
        if not isinstance(node, dict):
            return ""
        data = node.get("data")
        data = data if isinstance(data, dict) else {}
        node_payload = data.get("node")
        node_payload = node_payload if isinstance(node_payload, dict) else {}
        metadata = node_payload.get("metadata") or data.get("metadata")
        metadata = metadata if isinstance(metadata, dict) else {}
        return str(metadata.get("module") or metadata.get("module_name") or "")

    @staticmethod
    def _node_display_name(node: dict[str, Any] | None) -> str:
        if not isinstance(node, dict):
            return ""
        data = node.get("data")
        data = data if isinstance(data, dict) else {}
        node_payload = data.get("node")
        node_payload = node_payload if isinstance(node_payload, dict) else {}
        return str(
            node_payload.get("display_name") or node_payload.get("displayName") or data.get("display_name") or ""
        )

    @staticmethod
    def _node_component_type(node: dict[str, Any] | None) -> str:
        if not isinstance(node, dict):
            return ""
        data = node.get("data")
        data = data if isinstance(data, dict) else {}
        node_payload = data.get("node")
        node_payload = node_payload if isinstance(node_payload, dict) else {}
        return str(data.get("type") or node_payload.get("type") or node.get("type") or "")

    @staticmethod
    def _code_defines_custom_class_name(code: str, component_type: str) -> bool:
        try:
            module = ast.parse(code)
        except SyntaxError:
            return True
        normalized_component_type = re.sub(r"[^A-Za-z0-9]", "", component_type or "").lower()
        for item in module.body:
            if isinstance(item, ast.ClassDef):
                normalized_class_name = item.name.lower()
                if normalized_class_name and normalized_class_name != normalized_component_type:
                    return True
        return False

    @staticmethod
    def _is_inline_custom_component_node(node: dict[str, Any] | None) -> bool:
        """Return whether a saved flow node is an inline Langflow Custom Component with code."""
        if not isinstance(node, dict):
            return False
        code_value = WorkspaceRunService._node_inline_code_value(node)
        if not code_value.strip():
            return False
        data = node.get("data")
        data = data if isinstance(data, dict) else {}
        node_payload = data.get("node")
        node_payload = node_payload if isinstance(node_payload, dict) else {}
        component_type = WorkspaceRunService._node_component_type(node)
        metadata_module = WorkspaceRunService._node_metadata_module(node)
        display_name = WorkspaceRunService._node_display_name(node)
        custom_identity = (
            WorkspaceRunService._node_id_starts_with_custom_component(node)
            or str(data.get("type") or "").startswith("CustomComponent-")
            or str(node_payload.get("type") or "").startswith("CustomComponent-")
            or metadata_module.startswith("custom_components.")
            or WorkspaceRunService._code_defines_custom_class_name(code_value, component_type)
        )
        return bool(custom_identity and display_name)

    @staticmethod
    def _find_flow_node(
        flow_data: dict[str, Any], *, node_id: str | None = None, component_type: str | None = None
    ) -> dict[str, Any] | None:
        inner = flow_data.get("data") if isinstance(flow_data.get("data"), dict) else flow_data
        nodes = inner.get("nodes") if isinstance(inner, dict) else None
        if not isinstance(nodes, list):
            return None
        for node in nodes:
            if not isinstance(node, dict):
                continue
            data = node.get("data")
            data = data if isinstance(data, dict) else {}
            node_payload = data.get("node")
            node_payload = node_payload if isinstance(node_payload, dict) else {}
            candidate_ids = {
                str(node.get("id") or ""),
                str(data.get("id") or ""),
                str(node_payload.get("id") or ""),
            }
            if node_id and node_id in candidate_ids:
                return node
            if component_type and component_type in {
                str(data.get("type") or ""),
                str(node_payload.get("type") or ""),
                str(node.get("type") or ""),
            }:
                return node
        return None

    @staticmethod
    def _workspace_preflight_component_resolution_diagnostic(
        node: dict[str, Any] | None,
        *,
        component_type: str,
        node_id: str,
        resolved_as: str,
        reason: str,
    ) -> dict[str, Any]:
        resolved_node_id = node_id
        if isinstance(node, dict):
            data = node.get("data")
            data = data if isinstance(data, dict) else {}
            node_payload = data.get("node")
            node_payload = node_payload if isinstance(node_payload, dict) else {}
            resolved_node_id = str(node.get("id") or data.get("id") or node_payload.get("id") or node_id)
        return {
            "reason": reason,
            "node_id": resolved_node_id,
            "nodeId": resolved_node_id,
            "display_name": WorkspaceRunService._node_display_name(node),
            "component_type": component_type,
            "component": component_type,
            "metadata_module": WorkspaceRunService._node_metadata_module(node),
            "inline_code_present": bool(WorkspaceRunService._node_inline_code_value(node).strip()),
            "resolved_as": resolved_as,
        }

    @staticmethod
    def _sanitize_inline_custom_component_error_message(message: str) -> str:
        sanitized = re.sub(
            r"(?i)(secret\s+token|secret|token|api[-_ ]?key|password|credential|authorization|bearer)(?:\s+|[=:]+)\S+",
            "[REDACTED]",
            message,
        )
        sanitized = re.sub(r"[A-Za-z0-9._~+/=-]{16,}", "[REDACTED]", sanitized)
        return sanitized[:500]

    @staticmethod
    def _classify_inline_custom_component_error(message: str) -> str:
        lowered = message.lower()
        if any(marker in lowered for marker in ("syntaxerror", "indentationerror", "compile", "invalid syntax")):
            return "custom_component_compile_failed"
        return "custom_component_runtime_failed"

    @staticmethod
    async def _map_inline_custom_component_error(
        *,
        session: AsyncSession,
        run: WorkspaceRun,
        error_payload: dict[str, Any],
    ) -> dict[str, Any]:
        execution_flow_id, _ = WorkspaceRunService._workspace_run_flow_ids(run)
        flow = await session.get(Flow, execution_flow_id)
        flow_data = flow.data if flow is not None and isinstance(flow.data, dict) else {}
        inner = flow_data.get("data") if isinstance(flow_data.get("data"), dict) else flow_data
        nodes = inner.get("nodes") if isinstance(inner, dict) else []
        inline_nodes = [
            node
            for node in nodes
            if isinstance(node, dict) and WorkspaceRunService._is_inline_custom_component_node(node)
        ]
        if not inline_nodes:
            return error_payload
        node = WorkspaceRunService._inline_custom_component_node_for_payload(error_payload, inline_nodes)
        if node is None:
            return error_payload
        message = WorkspaceRunService._inline_custom_component_error_text(error_payload)
        if not message:
            return error_payload
        return WorkspaceRunService._inline_custom_component_error_payload(
            node,
            error_payload=error_payload,
            message=message,
        )

    @staticmethod
    async def _map_inline_custom_component_end_vertex_error(
        *,
        session: AsyncSession,
        run: WorkspaceRun,
        build_data: dict[str, Any],
    ) -> dict[str, Any] | None:
        if WorkspaceRunService._vertex_build_data_is_valid(build_data) is not False:
            return None
        execution_flow_id, _ = WorkspaceRunService._workspace_run_flow_ids(run)
        flow = await session.get(Flow, execution_flow_id)
        flow_data = flow.data if flow is not None and isinstance(flow.data, dict) else {}
        inner = flow_data.get("data") if isinstance(flow_data.get("data"), dict) else flow_data
        nodes = inner.get("nodes") if isinstance(inner, dict) else []
        inline_nodes = [
            node
            for node in nodes
            if isinstance(node, dict) and WorkspaceRunService._is_inline_custom_component_node(node)
        ]
        node = WorkspaceRunService._inline_custom_component_node_for_payload(build_data, inline_nodes)
        if node is None:
            return None
        message = WorkspaceRunService._inline_custom_component_error_text(build_data)
        if not message:
            message = "Inline custom component vertex failed before producing output."
        return WorkspaceRunService._inline_custom_component_error_payload(
            node,
            error_payload=build_data,
            message=message,
        )

    @staticmethod
    def _inline_custom_component_error_payload(
        node: dict[str, Any],
        *,
        error_payload: dict[str, Any],
        message: str,
    ) -> dict[str, Any]:
        component_type = WorkspaceRunService._node_component_type(node)
        data = node.get("data") if isinstance(node.get("data"), dict) else {}
        node_payload = data.get("node") if isinstance(data.get("node"), dict) else {}
        node_id = str(node.get("id") or data.get("id") or node_payload.get("id") or "")
        reason = WorkspaceRunService._classify_inline_custom_component_error(message)
        return {
            "error": reason,
            "reason": reason,
            "node_id": node_id,
            "nodeId": node_id,
            "display_name": WorkspaceRunService._node_display_name(node),
            "component_type": component_type,
            "metadata_module": WorkspaceRunService._node_metadata_module(node),
            "error_type": str(error_payload.get("error_type") or error_payload.get("type") or "Exception"),
            "message": WorkspaceRunService._sanitize_inline_custom_component_error_message(message),
        }

    @staticmethod
    def _inline_custom_component_error_text(payload: dict[str, Any]) -> str:
        for key in ("message", "detail", "exception", "text"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value
        error_value = payload.get("error")
        if isinstance(error_value, str) and error_value.strip():
            return error_value
        for key in ("errors", "messages"):
            value = payload.get(key)
            if isinstance(value, list):
                for item in value:
                    if isinstance(item, str) and item.strip():
                        return item
                    if isinstance(item, dict):
                        nested = WorkspaceRunService._inline_custom_component_error_text(item)
                        if nested:
                            return nested
        return ""

    @staticmethod
    def _inline_custom_component_node_for_payload(
        payload: dict[str, Any], inline_nodes: list[dict[str, Any]]
    ) -> dict[str, Any] | None:
        payload_identifiers = WorkspaceRunService._inline_custom_component_payload_identifiers(payload)
        if not payload_identifiers:
            return None
        for node in inline_nodes:
            node_identifiers = WorkspaceRunService._inline_custom_component_node_identifiers(node)
            if payload_identifiers & node_identifiers:
                return node
        return None

    @staticmethod
    def _inline_custom_component_node_identifiers(node: dict[str, Any]) -> set[str]:
        data = node.get("data") if isinstance(node.get("data"), dict) else {}
        node_payload = data.get("node") if isinstance(data.get("node"), dict) else {}
        identifiers = {
            str(node.get("id") or ""),
            str(data.get("id") or ""),
            str(node_payload.get("id") or ""),
            WorkspaceRunService._node_component_type(node),
            WorkspaceRunService._node_display_name(node),
            WorkspaceRunService._node_metadata_module(node),
        }
        return {identifier.lower() for identifier in identifiers if identifier}

    @staticmethod
    def _inline_custom_component_payload_identifiers(payload: Any) -> set[str]:
        identifier_keys = {
            "component",
            "component_name",
            "componentName",
            "component_type",
            "componentType",
            "display_name",
            "displayName",
            "id",
            "metadata_module",
            "module",
            "name",
            "node_id",
            "nodeId",
            "type",
            "vertex_id",
            "vertexId",
            "vertex_name",
            "vertexName",
        }
        identifiers: set[str] = set()
        if isinstance(payload, dict):
            for key, value in payload.items():
                if key in identifier_keys and isinstance(value, str) and value:
                    identifiers.add(value.lower())
                elif isinstance(value, dict | list):
                    identifiers.update(WorkspaceRunService._inline_custom_component_payload_identifiers(value))
        elif isinstance(payload, list):
            for item in payload:
                identifiers.update(WorkspaceRunService._inline_custom_component_payload_identifiers(item))
        return identifiers

    @staticmethod
    def _vertex_build_data_is_valid(build_data: dict[str, Any]) -> bool | None:
        for container in (build_data, build_data.get("data") if isinstance(build_data.get("data"), dict) else {}):
            if not isinstance(container, dict):
                continue
            for key in ("valid", "success", "ok"):
                value = container.get(key)
                if isinstance(value, bool):
                    return value
        return None

    @staticmethod
    def _find_policies_generate_mode_nodes(flow_data: dict[str, Any]) -> list[dict[str, Any]]:
        generate_nodes: list[dict[str, Any]] = []
        for index, node, data, template in WorkspaceRunService._iter_policies_nodes(flow_data):
            mode_value = WorkspaceRunService._template_field_value(template, "mode")
            if mode_value == "🛠️ Generate":
                generate_nodes.append(
                    {
                        "nodeId": str(node.get("id") or data.get("id") or f"<unindexed-{index}>"),
                        "component": "Policies",
                        "mode": mode_value,
                    }
                )
        return generate_nodes

    @staticmethod
    def _find_invalid_policies_guard_artifact_nodes(flow_data: dict[str, Any]) -> list[dict[str, Any]]:
        invalid_nodes: list[dict[str, Any]] = []
        for index, node, data, template in WorkspaceRunService._iter_policies_nodes(flow_data):
            mode_value = WorkspaceRunService._template_field_value(template, "mode")
            if mode_value != "🛡️ Guard":
                continue
            enabled = WorkspaceRunService._template_field_value(template, "enabled")
            if enabled is False:
                continue
            artifact_error = WorkspaceRunService._policies_guard_artifact_error(template)
            if artifact_error is None:
                continue
            invalid_nodes.append(
                {
                    "nodeId": str(node.get("id") or data.get("id") or f"<unindexed-{index}>"),
                    "component": "Policies",
                    "mode": mode_value,
                    "reason": artifact_error,
                }
            )
        return invalid_nodes

    @staticmethod
    def _policies_guard_artifact_error(template: dict[str, Any]) -> str | None:
        """Validate that Guard mode carries generated ToolGuard artifacts without importing ToolGuard."""
        result_raw = WorkspaceRunService._policies_guard_result_value(template)
        if not isinstance(result_raw, str) or not result_raw.strip():
            return _WORKSPACE_POLICIES_MISSING_GUARD_ARTIFACT_ERROR
        try:
            result = json.loads(result_raw)
        except json.JSONDecodeError:
            return _WORKSPACE_POLICIES_INVALID_GUARD_ARTIFACT_ERROR
        if not isinstance(result, dict):
            return _WORKSPACE_POLICIES_INVALID_GUARD_ARTIFACT_ERROR

        required_files: list[str] = []
        domain = result.get("domain")
        if not isinstance(domain, dict):
            return _WORKSPACE_POLICIES_INVALID_GUARD_ARTIFACT_ERROR
        if not WorkspaceRunService._has_non_empty_string(result, "out_dir"):
            return _WORKSPACE_POLICIES_INVALID_GUARD_ARTIFACT_ERROR
        for field_name in ("app_api_class_name", "app_api_impl_class_name"):
            if not WorkspaceRunService._has_non_empty_string(domain, field_name):
                return _WORKSPACE_POLICIES_INVALID_GUARD_ARTIFACT_ERROR
        if not isinstance(domain.get("app_api_size"), int):
            return _WORKSPACE_POLICIES_INVALID_GUARD_ARTIFACT_ERROR
        for key in ("app_types", "app_api", "app_api_impl"):
            if not WorkspaceRunService._valid_policies_guard_file_twin(domain.get(key)):
                return _WORKSPACE_POLICIES_INVALID_GUARD_ARTIFACT_ERROR
            file_info = domain[key]
            required_files.append(file_info["file_name"])

        tools = result.get("tools")
        if not isinstance(tools, dict):
            return _WORKSPACE_POLICIES_INVALID_GUARD_ARTIFACT_ERROR
        for tool in tools.values():
            if not isinstance(tool, dict):
                return _WORKSPACE_POLICIES_INVALID_GUARD_ARTIFACT_ERROR
            tool_spec = tool.get("tool")
            if not WorkspaceRunService._valid_policies_guard_tool_spec(tool_spec):
                return _WORKSPACE_POLICIES_INVALID_GUARD_ARTIFACT_ERROR
            test_files = tool.get("test_files")
            if not isinstance(test_files, list):
                return _WORKSPACE_POLICIES_INVALID_GUARD_ARTIFACT_ERROR
            for test_file in test_files:
                if not WorkspaceRunService._valid_policies_guard_file_twin(test_file):
                    return _WORKSPACE_POLICIES_INVALID_GUARD_ARTIFACT_ERROR
            guard_file = tool.get("guard_file")
            if not WorkspaceRunService._valid_policies_guard_file_twin(guard_file):
                return _WORKSPACE_POLICIES_INVALID_GUARD_ARTIFACT_ERROR
            if not isinstance(tool.get("guard_fn_name"), str) or not tool["guard_fn_name"].strip():
                return _WORKSPACE_POLICIES_INVALID_GUARD_ARTIFACT_ERROR
            required_files.append(guard_file["file_name"])
            item_guard_files = tool.get("item_guard_files", [])
            if not isinstance(item_guard_files, list):
                return _WORKSPACE_POLICIES_INVALID_GUARD_ARTIFACT_ERROR
            for item_guard_file in item_guard_files:
                if not WorkspaceRunService._valid_policies_guard_file_twin(item_guard_file):
                    return _WORKSPACE_POLICIES_INVALID_GUARD_ARTIFACT_ERROR
                required_files.append(item_guard_file["file_name"])

        for file_name in required_files:
            value = WorkspaceRunService._template_field_value(template, file_name)
            if not isinstance(value, str) or not value.strip():
                return _WORKSPACE_POLICIES_MISSING_GUARD_ARTIFACT_ERROR
        return None

    @staticmethod
    def _valid_policies_guard_file_twin(value: Any) -> bool:
        return (
            isinstance(value, dict)
            and isinstance(value.get("file_name"), str)
            and bool(value["file_name"].strip())
            and isinstance(value.get("content"), str)
        )

    @staticmethod
    def _valid_policies_guard_tool_spec(value: Any) -> bool:
        return (
            isinstance(value, dict)
            and WorkspaceRunService._has_non_empty_string(value, "tool_name")
            and isinstance(value.get("policy_items"), list)
        )

    @staticmethod
    def _has_non_empty_string(value: dict[str, Any], field_name: str) -> bool:
        field_value = value.get(field_name)
        return isinstance(field_value, str) and bool(field_value.strip())

    @staticmethod
    def _normalize_policies_guard_result_filenames(flow_data: dict[str, Any]) -> bool:
        normalized = False
        for _, _, _, template in WorkspaceRunService._iter_policies_nodes(flow_data):
            if "result.json" not in template and "results.json" in template:
                template["result.json"] = copy.deepcopy(template["results.json"])
                normalized = True
        return normalized

    @staticmethod
    def _workspace_build_data_request(normalized_flow_data: list[dict[str, Any]]) -> FlowDataRequest | None:
        if not normalized_flow_data:
            return None
        flow_data = normalized_flow_data[-1]
        inner = flow_data.get("data") if isinstance(flow_data.get("data"), dict) else flow_data
        return FlowDataRequest.model_validate(inner)

    @staticmethod
    def _policies_guard_result_value(template: dict[str, Any]) -> Any:
        for filename in _WORKSPACE_POLICIES_GUARD_RESULT_FILENAMES:
            value = WorkspaceRunService._template_field_value(template, filename)
            if value is not None:
                return value
        return None

    @staticmethod
    def _template_field_value(template: dict[str, Any], field_name: str) -> Any:
        field = template.get(field_name)
        if isinstance(field, dict) and "value" in field:
            return field["value"]
        return field

    @staticmethod
    async def stream_run_message(
        *,
        session: AsyncSession,
        current_user: User,
        run: WorkspaceRun,
        payload: WorkspaceRunMessageCreate,
    ) -> AsyncIterator[dict[str, str]]:
        """Persist the user message, execute the flow, and map build events to workspace SSE envelopes."""
        existing_run_message_count = 0
        if run.status == WorkspaceRunStatus.RUNNING:
            existing_run_message_count = (
                await session.exec(
                    select(func.count())
                    .select_from(MessageTable)
                    .where(col(MessageTable.session_metadata)["workspace_run_id"].as_string() == str(run.id))
                )
            ).one()
        stream_message_statuses = {WorkspaceRunStatus.PENDING, WorkspaceRunStatus.COMPLETED, WorkspaceRunStatus.FAILED}
        if run.status not in stream_message_statuses and (
            run.status != WorkspaceRunStatus.RUNNING or existing_run_message_count > 0
        ):
            error_event = await WorkspaceRunService._append_raw_build_trace_event(
                session,
                run,
                source_event="workspace_run_message",
                payload={
                    "reason": "workspace_run_not_resumable",
                    "status": run.status.value,
                    "runId": str(run.id),
                },
                summary="workspace_run_not_resumable",
            )
            yield _workspace_sse_payload(
                WorkspaceRunService._build_workspace_error_envelope(
                    run,
                    {
                        "error": f"Workspace run cannot accept a message while {run.status.value}",
                        "reason": "workspace_run_not_resumable",
                    },
                )
            )
            yield _workspace_sse_payload(WorkspaceRunService._build_run_event_stream_envelope(error_event))
            return
        message = WorkspaceRunService._build_workspace_message(
            current_user=current_user,
            run=run,
            text=payload.text,
            files=payload.files,
            evidence_scope_id=payload.evidence_scope_id,
            agent_name=payload.agent_name,
        )
        previous_status = run.status
        now = datetime.now(timezone.utc)
        continuation = previous_status in {WorkspaceRunStatus.COMPLETED, WorkspaceRunStatus.FAILED}
        run.status = WorkspaceRunStatus.RUNNING
        run.updated_at = now
        if continuation:
            run.completed_at = None
            run.failed_at = None
        if run.started_at is None:
            run.started_at = now
        session.add(message)
        session.add(run)
        await session.flush()
        status_event = await WorkspaceRunService._append_run_status_event(
            session,
            run=run,
            previous_status=previous_status,
            status=WorkspaceRunStatus.RUNNING,
            payload={
                "continuation": continuation,
                "continuation_message_id": str(message.id) if continuation else None,
            },
        )
        message_event = WorkspaceRunEvent(
            run_id=run.id,
            sequence=await WorkspaceRunService._next_event_sequence(session, run.id),
            event_type="message.created",
            actor="user",
            summary=f"User message accepted ({len(payload.text)} chars, {len(payload.files)} files)",
            payload_json=WorkspaceRunService._build_message_created_event_payload(
                message=message,
                run=run,
                payload=payload,
            ),
        )
        session.add(message_event)
        await session.commit()
        await session.refresh(run)
        await session.refresh(message)
        await session.refresh(status_event)
        await session.refresh(message_event)
        title_event_task = WorkspaceRunService._start_session_title_generation_event_task(
            current_user=current_user,
            run_id=run.id,
            message_id=message.id,
            request=payload.session_display_title_generation,
        )
        title_event_emitted = False

        emitted_message_ids: set[UUID] = {message.id}
        initial_envelopes: list[dict[str, Any]] = [
            WorkspaceRunService._build_run_event_stream_envelope(status_event),
            WorkspaceRunService._build_message_stream_envelope("message.created", run, message),
        ]

        queue_service = get_queue_service()
        execution_flow_id, persistence_flow_id = WorkspaceRunService._workspace_run_flow_ids(run)
        source_flow_id = str(execution_flow_id)
        recorder = _WorkspaceRuntimeObservationRecorder(current_user)
        completed = False
        failed = False
        build_stream_state = WorkspaceBuildStreamState()
        event_task = None
        normalized_flow_data: list[dict[str, Any]] = []
        try:
            with workspace_observation_context(
                run_id=str(run.id),
                session_id=run.session_id,
                message_id=str(message.id),
                source_flow_id=source_flow_id,
                user_id=str(current_user.id),
            ):
                async with set_workspace_observation_recorder(recorder):
                    preflight_error = await WorkspaceRunService._workspace_runtime_preflight_error(
                        session=session,
                        run=run,
                        execution_flow_id=execution_flow_id,
                        normalized_flow_data_out=normalized_flow_data,
                    )
                    if preflight_error is not None:
                        failed = True
                        trace_event = await WorkspaceRunService._append_raw_build_trace_event(
                            session,
                            run,
                            source_event="workspace_flow_preflight",
                            payload=preflight_error["trace_payload"],
                            summary="workspace_flow_preflight_failed",
                        )
                        status_event = await WorkspaceRunService._mark_run_failed(
                            session,
                            run,
                            summary=preflight_error["error"],
                            error_payload={
                                "error": preflight_error["error"],
                                "reason": "workspace_flow_preflight_failed",
                            },
                        )
                        initial_envelopes.extend(
                            [
                                WorkspaceRunService._build_run_event_stream_envelope(trace_event),
                                WorkspaceRunService._build_workspace_error_envelope(
                                    run,
                                    {
                                        "error": preflight_error["error"],
                                        "reason": "workspace_flow_preflight_failed",
                                    },
                                ),
                                WorkspaceRunService._build_run_event_stream_envelope(status_event),
                            ]
                        )
                        for envelope in initial_envelopes:
                            yield _workspace_sse_payload(
                                await record_response_elapsed(session, envelope, started_at=message.timestamp)
                            )
                        return

                    # Answer reuse. In shadow mode the lookup only records what it
                    # would have done (is_servable is always False) and the build
                    # below runs regardless. With shadow mode off, a servable hit --
                    # sources re-verified unchanged, strong tokens only, verbatim
                    # answer on record -- is emitted directly and the build is
                    # skipped, which is the entire saving.
                    cache_decision = await get_answer_cache_service().lookup(
                        session,
                        current_user,
                        run_id=run.id,
                        flow_id=run.flow_id,
                        question=payload.text,
                    )
                    if cache_decision.is_servable and cache_decision.answer_text:
                        assistant_message = await WorkspaceRunService.upsert_workspace_assistant_message_for_turn(
                            session,
                            current_user,
                            run,
                            message,
                            text=cache_decision.answer_text,
                            source="answer_cache",
                            complete=True,
                        )
                        emitted_message_ids.add(assistant_message.id)
                        serve_event = WorkspaceRunEvent(
                            run_id=run.id,
                            sequence=await WorkspaceRunService._next_event_sequence(session, run.id),
                            event_type="answer.served_from_cache",
                            actor="system",
                            summary="Answer served from cache; every source re-verified unchanged",
                            payload_json=redact_workspace_event_payload(
                                {
                                    "cache_entry_id": str(cache_decision.entry_id),
                                    "similarity": cache_decision.similarity,
                                    "lookup_ms": cache_decision.lookup_ms,
                                }
                            ),
                        )
                        session.add(serve_event)
                        await session.commit()
                        await session.refresh(serve_event)
                        await get_answer_cache_service().mark_served(session, entry_id=cache_decision.entry_id)
                        # The serving run gets its own ledger row: without it the run
                        # that benefited from memory shows an empty Memory tab, which
                        # reads as "memory did nothing" on exactly the run where it
                        # did everything. Failure here must not lose the served answer.
                        memory_event = None
                        try:
                            await WorkspaceRunService.record_memory_entry(
                                session,
                                current_user,
                                run.id,
                                key=payload.text.strip()[:512],
                                value=cache_decision.answer_preview or "",
                                scope="user",
                                operation="reuse",
                                source="answer_cache",
                                reason="Answer reused from cache; every source re-verified unchanged",
                                # The receipt inherits the cached answer's lifetime so
                                # the row states when the reused answer stops being
                                # valid, rather than reading as "No expiry".
                                expires_at=cache_decision.expires_at,
                                rollback_allowed=False,
                                metadata={
                                    "cacheEntryId": str(cache_decision.entry_id),
                                    "similarity": cache_decision.similarity,
                                    # What this reuse avoided. Recorded per event so
                                    # the saving is metered rather than estimated.
                                    "usageSaved": cache_decision.generation_tokens,
                                },
                            )
                            memory_event = (
                                await session.exec(
                                    select(WorkspaceRunEvent)
                                    .where(WorkspaceRunEvent.run_id == run.id)
                                    .where(WorkspaceRunEvent.event_type == "memory.entry.created")
                                    .order_by(col(WorkspaceRunEvent.sequence).desc())
                                    .limit(1)
                                )
                            ).first()
                        except Exception as reuse_exc:  # noqa: BLE001
                            await logger.awarning(f"Answer cache could not ledger the served answer: {reuse_exc!s}")
                        completion_event = await WorkspaceRunService._mark_run_completed(session, run)
                        for envelope in [
                            *initial_envelopes,
                            WorkspaceRunService._build_message_stream_envelope(
                                "message.created", run, assistant_message
                            ),
                            WorkspaceRunService._build_message_stream_envelope(
                                "message.completed", run, assistant_message
                            ),
                            WorkspaceRunService._build_run_event_stream_envelope(serve_event),
                            *(
                                [WorkspaceRunService._build_run_event_stream_envelope(memory_event)]
                                if memory_event is not None
                                else []
                            ),
                            WorkspaceRunService._build_run_event_stream_envelope(completion_event),
                        ]:
                            yield _workspace_sse_payload(
                                await record_response_elapsed(session, envelope, started_at=message.timestamp)
                            )
                        # Returning here skips the whole build path, including the
                        # record() call at the tail -- which must not run, or it would
                        # overwrite the entry's stored answer with this run's empty
                        # stream. Session titling still gets its chance first.
                        if not title_event_emitted and title_event_task is not None:
                            title_event = await WorkspaceRunService._await_session_title_generation_event(
                                title_event_task
                            )
                            if title_event is not None:
                                yield _workspace_sse_payload(
                                    WorkspaceRunService._build_session_renamed_stream_envelope(run, title_event)
                                )
                        return

                    try:
                        job_id = await _start_workspace_flow_build(
                            flow_id=persistence_flow_id,
                            background_tasks=BackgroundTasks(),
                            inputs=InputValueRequest(input_value=payload.text, session=run.session_id, type="chat"),
                            data=WorkspaceRunService._workspace_build_data_request(normalized_flow_data),
                            files=payload.files or None,
                            stop_component_id=None,
                            start_component_id=None,
                            log_builds=True,
                            current_user=current_user,
                            queue_service=queue_service,
                            flow_name=None,
                            source_flow_id=execution_flow_id if execution_flow_id != persistence_flow_id else None,
                        )
                        build_stream_state.workspace_build_started_job_id = job_id
                        register_job_owner = getattr(queue_service, "register_job_owner", None)
                        if register_job_owner is not None:
                            try:
                                await register_job_owner(job_id, current_user.id)
                            except Exception:
                                cancel_job = getattr(queue_service, "cancel_job", None)
                                if cancel_job is not None:
                                    try:
                                        await cancel_job(job_id)
                                    except Exception as cancel_exc:  # noqa: BLE001
                                        await logger.awarning(
                                            "Workspace build cancellation failed after owner registration error: "
                                            f"{cancel_exc!s}"
                                        )
                                raise
                    except Exception as exc:  # noqa: BLE001
                        failed = True
                        trace_event = await WorkspaceRunService._append_raw_build_trace_event(
                            session,
                            run,
                            source_event="workspace_build_start",
                            payload={"reason": "workspace_build_start_failed", "error": str(exc), "runId": str(run.id)},
                            summary="workspace_build_start_failed",
                        )
                        status_event = await WorkspaceRunService._mark_run_failed(
                            session,
                            run,
                            summary="Workspace build failed to start",
                            error_payload={"error": str(exc), "reason": "workspace_build_start_failed"},
                        )
                        initial_envelopes.extend(
                            [
                                WorkspaceRunService._build_run_event_stream_envelope(trace_event),
                                WorkspaceRunService._build_workspace_error_envelope(
                                    run, {"error": str(exc), "reason": "workspace_build_start_failed"}
                                ),
                                WorkspaceRunService._build_run_event_stream_envelope(status_event),
                            ]
                        )
                        for envelope in initial_envelopes:
                            yield _workspace_sse_payload(
                                await record_response_elapsed(session, envelope, started_at=message.timestamp)
                            )
                        return
                    _, queue_event_manager, event_task, _ = queue_service.get_queue_data(job_id)
                    build_started_event = WorkspaceRunEvent(
                        run_id=run.id,
                        sequence=await WorkspaceRunService._next_event_sequence(session, run.id),
                        event_type="workspace.build.started",
                        actor="system",
                        summary="Workspace build job started",
                        payload_json={
                            "job_id": job_id,
                            "run_id": str(run.id),
                            "source_flow_id": source_flow_id,
                            "virtual_flow_id": str(persistence_flow_id),
                            "flow_id": str(persistence_flow_id),
                            "session_id": run.session_id,
                        },
                    )
                    session.add(build_started_event)
                    await session.commit()
                    await session.refresh(build_started_event)
                    initial_envelopes.append(WorkspaceRunService._build_run_event_stream_envelope(build_started_event))
                    for envelope in initial_envelopes:
                        yield _workspace_sse_payload(
                            await record_response_elapsed(session, envelope, started_at=message.timestamp)
                        )
                    if title_event_task is not None and title_event_task.done():
                        title_event = await WorkspaceRunService._completed_session_title_generation_event(
                            title_event_task
                        )
                        title_event_emitted = True
                        if title_event is not None:
                            yield _workspace_sse_payload(
                                WorkspaceRunService._build_session_renamed_stream_envelope(run, title_event)
                            )
                    async for envelope in WorkspaceRunService._workspace_envelopes_from_build_queue(
                        session=session,
                        run=run,
                        queue_service=queue_service,
                        job_id=job_id,
                        prompt_text=payload.text,
                        current_user=current_user,
                        since_message_id_or_timestamp=message,
                        emitted_message_ids=emitted_message_ids,
                        state=build_stream_state,
                    ):
                        if envelope["event"] == "workspace.error":
                            failed = True
                        if envelope["event"] == "run.status.updated":
                            envelope_payload = envelope.get("payload", {})
                            status_payload = envelope_payload.get("payload", envelope_payload)
                            status_value = status_payload.get("status") if isinstance(status_payload, dict) else None
                            completed = completed or status_value == WorkspaceRunStatus.COMPLETED.value
                            failed = failed or status_value == WorkspaceRunStatus.FAILED.value
                        yield _workspace_sse_payload(
                            await record_response_elapsed(session, envelope, started_at=message.timestamp)
                        )
                        if not title_event_emitted and title_event_task is not None and title_event_task.done():
                            title_event = await WorkspaceRunService._completed_session_title_generation_event(
                                title_event_task
                            )
                            title_event_emitted = True
                            if title_event is not None:
                                yield _workspace_sse_payload(
                                    WorkspaceRunService._build_session_renamed_stream_envelope(run, title_event)
                                )
        except (asyncio.CancelledError, GeneratorExit):
            if event_task is not None:
                event_task.cancel()
            if "queue_event_manager" in locals():
                queue_event_manager.on_end(data={})
            if run.status not in {WorkspaceRunStatus.COMPLETED, WorkspaceRunStatus.FAILED}:
                await WorkspaceRunService._mark_run_failed(
                    session,
                    run,
                    summary="Workspace run message stream aborted",
                    error_payload={"error": "Stream aborted"},
                )
            raise
        except Exception as exc:  # noqa: BLE001
            failed = True
            error_event = await WorkspaceRunService._mark_run_failed(
                session,
                run,
                summary="Workspace run message stream failed",
                error_payload={"error": str(exc)},
            )
            yield _workspace_sse_payload(WorkspaceRunService._build_workspace_error_envelope(run, {"error": str(exc)}))
            yield _workspace_sse_payload(WorkspaceRunService._build_run_event_stream_envelope(error_event))
        finally:
            # Do not cancel the backing build task on normal stream finalization.
            # Cancellation is reserved for explicit client aborts and timeout paths.
            pass

        if not title_event_emitted and title_event_task is not None:
            title_event = await WorkspaceRunService._await_session_title_generation_event(title_event_task)
            if title_event is not None:
                yield _workspace_sse_payload(
                    WorkspaceRunService._build_session_renamed_stream_envelope(run, title_event)
                )

        if not failed and not completed:
            backing_terminal, _terminal_reason = await WorkspaceRunService._workspace_backing_build_terminal(
                session,
                job_id if "job_id" in locals() else None,
                build_stream_state.graph_run_id,
                event_task,
                build_stream_state,
            )
            if not backing_terminal:
                return
            if build_stream_state.visible_assistant_output_seen:
                token_envelopes = await WorkspaceRunService._persist_token_stream_assistant_output_if_needed(
                    session,
                    run,
                    state=build_stream_state,
                    prompt_text=payload.text,
                    current_user=current_user,
                    user_message=message,
                    emitted_message_ids=emitted_message_ids,
                )
                for token_envelope in token_envelopes:
                    WorkspaceRunService._update_build_stream_state_for_envelope(
                        build_stream_state, token_envelope, payload.text
                    )
                    yield _workspace_sse_payload(
                        await record_response_elapsed(session, token_envelope, started_at=message.timestamp)
                    )
                completion_event = await WorkspaceRunService._mark_run_completed(session, run)
                yield _workspace_sse_payload(WorkspaceRunService._build_run_event_stream_envelope(completion_event))
            else:
                fallback_envelopes = await WorkspaceRunService._synthesize_safe_fallback_assistant_output(
                    session,
                    run,
                    state=build_stream_state,
                    prompt_text=payload.text,
                    current_user=current_user,
                    user_message=message,
                    since_message_id_or_timestamp=message,
                    emitted_message_ids=emitted_message_ids,
                )
                if fallback_envelopes:
                    for envelope in fallback_envelopes:
                        WorkspaceRunService._update_build_stream_state_for_envelope(
                            build_stream_state, envelope, payload.text
                        )
                        yield _workspace_sse_payload(
                            await record_response_elapsed(session, envelope, started_at=message.timestamp)
                        )
                    if build_stream_state.last_fallback_candidate_outcome == "policy_denied":
                        terminal_event = await WorkspaceRunService._mark_run_failed(
                            session,
                            run,
                            summary="Workspace run message build failed",
                            error_payload={"reason": "policy_denied"},
                        )
                    else:
                        terminal_event = await WorkspaceRunService._mark_run_completed(session, run)
                    yield _workspace_sse_payload(WorkspaceRunService._build_run_event_stream_envelope(terminal_event))
                else:
                    async for envelope in WorkspaceRunService._fail_workspace_build_without_visible_output(
                        session,
                        run,
                        state=build_stream_state,
                        job_id=job_id if "job_id" in locals() else None,
                        reason="no_visible_assistant_response",
                        error="Workspace build ended without a visible assistant response",
                        since_message_id_or_timestamp=message,
                    ):
                        yield _workspace_sse_payload(
                            await record_response_elapsed(session, envelope, started_at=message.timestamp)
                        )

        # Every completion path converges here, so recording happens once rather than
        # being duplicated across each _mark_run_completed call site. Only successful
        # runs are recorded: a failed run's output is not an answer worth reusing.
        # record() never raises, so it cannot turn a finished run into a failed stream.
        # Compare by value, not identity: run.status may come back from SQLAlchemy as
        # the raw string rather than the enum member, and `is` silently fails then.
        run_status_value = getattr(run.status, "value", run.status)
        if run_status_value == WorkspaceRunStatus.COMPLETED.value:
            recorded_entry = await get_answer_cache_service().record(
                session,
                current_user,
                run=run,
                question=payload.text,
                answer_text=build_stream_state.accumulated_message_delta_text or None,
                message_id=message.id,
                # A run spans many messages; scope evidence to this exchange so the
                # cached answer only claims sources this question actually read.
                since=WorkspaceRunService._normalize_datetime(message.timestamp),
            )
            # Recording happens after the build has finished streaming, so its
            # memory.entry.created event has no natural point in the stream. Emitting
            # it here is what lets an open Memory tab refresh itself: without it the
            # row lands in the database but the client is never told, and the tab
            # only catches up when something else forces a refetch (switching tabs).
            if recorded_entry is not None:
                memory_event = (
                    await session.exec(
                        select(WorkspaceRunEvent)
                        .where(WorkspaceRunEvent.run_id == run.id)
                        .where(WorkspaceRunEvent.event_type == "memory.entry.created")
                        .order_by(col(WorkspaceRunEvent.sequence).desc())
                        .limit(1)
                    )
                ).first()
                if memory_event is not None:
                    yield _workspace_sse_payload(WorkspaceRunService._build_run_event_stream_envelope(memory_event))

    @staticmethod
    async def _workspace_job_failure_reason(
        *,
        session: AsyncSession,
        workspace_build_started_job_id: str | None = None,
        graph_run_id: str | None = None,
        job_id: str | None = None,
        visible_assistant_output_seen: bool,
    ) -> tuple[str, str] | None:
        """Return a workspace-safe failure reason when the backing job has reached a terminal state."""
        selected_job_id = graph_run_id or workspace_build_started_job_id or job_id
        if not selected_job_id:
            return None
        try:
            job_uuid = UUID(str(selected_job_id))
        except ValueError:
            return None
        job = await session.get(Job, job_uuid)
        if job is None:
            return None
        if job.status == JobStatus.CANCELLED:
            return "build_cancelled", "Workspace build job was cancelled"
        if job.status == JobStatus.TIMED_OUT:
            return "workspace_build_timeout", "Workspace build job timed out"
        if job.status == JobStatus.FAILED:
            return "build_job_failed", "Workspace build job failed"
        if job.status == JobStatus.COMPLETED and not visible_assistant_output_seen:
            return (
                "build_completed_without_visible_assistant_response",
                "Workspace build completed without a visible assistant response",
            )
        return None

    @staticmethod
    def _workspace_run_staleness_thresholds() -> tuple[timedelta, timedelta]:
        """Return no-start and idle thresholds for stale workspace run reconciliation."""
        first_event_timeout = WORKSPACE_BUILD_FIRST_EVENT_TIMEOUT_S or 30
        idle_timeout = WORKSPACE_BUILD_IDLE_TIMEOUT_S or 120
        return timedelta(seconds=first_event_timeout), timedelta(seconds=idle_timeout)

    @staticmethod
    async def reconcile_stale_workspace_runs(session: AsyncSession, now: datetime | None = None) -> int:
        """Fail stale RUNNING workspace runs that no longer have an active stream to finish them.

        A RUNNING run is stale when it never recorded ``workspace.build.started`` before the first-event timeout,
        or when build activity started but no workspace event has been recorded past the idle timeout. The method
        appends a trace event before marking each run FAILED so diagnostics can explain the terminal transition.
        """
        now = WorkspaceRunService._normalize_datetime(now or datetime.now(timezone.utc))
        no_start_threshold, idle_threshold = WorkspaceRunService._workspace_run_staleness_thresholds()
        running_runs = (
            await session.exec(select(WorkspaceRun).where(WorkspaceRun.status == WorkspaceRunStatus.RUNNING))
        ).all()
        reconciled = 0
        for run in running_runs:
            run_updated_at = WorkspaceRunService._normalize_datetime(run.updated_at)
            if now - run_updated_at < min(no_start_threshold, idle_threshold):
                continue
            events = (
                await session.exec(
                    select(WorkspaceRunEvent)
                    .where(WorkspaceRunEvent.run_id == run.id)
                    .order_by(WorkspaceRunEvent.sequence.desc(), WorkspaceRunEvent.created_at.desc())
                )
            ).all()
            build_started_event = next(
                (event for event in events if event.event_type == "workspace.build.started"),
                None,
            )
            if build_started_event is None:
                if now - run_updated_at < no_start_threshold:
                    continue
                reason = "workspace_build_timeout"
                error = "Workspace build did not start before the timeout"
            else:
                last_event_at = max(WorkspaceRunService._normalize_datetime(event.created_at) for event in events)
                if now - last_event_at < idle_threshold:
                    continue
                payload = build_started_event.payload_json or {}
                raw_payload = payload.get("payload") if isinstance(payload.get("payload"), dict) else payload
                job_failure = await WorkspaceRunService._workspace_job_failure_reason(
                    session=session,
                    job_id=str(raw_payload.get("job_id")) if isinstance(raw_payload, dict) else None,
                    visible_assistant_output_seen=await WorkspaceRunService._run_has_visible_assistant_output(
                        session, run
                    ),
                )
                if job_failure is not None:
                    reason, error = job_failure
                else:
                    reason = "workspace_build_timeout"
                    error = "Workspace build stopped producing events before completing"

            await WorkspaceRunService._append_raw_build_trace_event(
                session,
                run,
                source_event="workspace_run_reconcile",
                payload={"reason": reason, "run_id": str(run.id)},
                summary=reason,
            )
            await WorkspaceRunService._mark_run_failed(
                session,
                run,
                summary=error,
                error_payload={"error": error, "reason": reason},
            )
            reconciled += 1
        return reconciled

    @staticmethod
    async def _run_has_visible_assistant_output(session: AsyncSession, run: WorkspaceRun) -> bool:
        messages = (
            await session.exec(
                select(MessageTable).where(
                    col(MessageTable.session_metadata)["workspace_run_id"].as_string() == str(run.id)
                )
            )
        ).all()
        for message in messages:
            if WorkspaceRunService._derive_message_actor(message.sender, message.sender_name) != "assistant":
                continue
            metadata = message.session_metadata or {}
            if metadata.get("workspace_hidden") is True or metadata.get("workspaceHidden") is True:
                continue
            if message.text and message.text.strip():
                return True
        return False

    @staticmethod
    def _workspace_run_flow_ids(run: WorkspaceRun) -> tuple[UUID, UUID]:
        """Return the execution and persistence flow IDs for a workspace run."""
        metadata = run.metadata_json or {}
        source_flow_id = metadata.get("source_flow_id") or metadata.get("sourceFlowId")
        if not source_flow_id:
            return run.flow_id, run.flow_id
        try:
            execution_flow_id = UUID(str(source_flow_id))
        except ValueError:
            execution_flow_id = run.flow_id
        return execution_flow_id, run.flow_id

    @staticmethod
    async def _workspace_backing_build_terminal(
        session: AsyncSession,
        workspace_build_started_job_id: str | None,
        graph_run_id: str | None,
        event_task: asyncio.Task | None,
        state: WorkspaceBuildStreamState,
    ) -> tuple[bool, str | None]:
        """Return whether the backing graph build is terminal.

        Fallback/failure finalization must wait for the real graph build rather
        than treating a quiet/closed stream queue as terminal.
        """
        if state.build_end_seen:
            return True, "build_end_seen"
        if event_task is not None and event_task.done():
            if event_task.cancelled():
                return True, "event_task_cancelled"
            return True, "event_task_done"
        selected_job_id = graph_run_id or workspace_build_started_job_id
        selected_label = "graph_run_id" if graph_run_id else "workspace_build_started_job_id"
        if selected_job_id:
            try:
                job_uuid = UUID(str(selected_job_id))
            except ValueError:
                return True, "build_cancelled"
            if job_uuid is not None:
                job = await session.get(Job, job_uuid)
                if job is not None:
                    if job.status in {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED, JobStatus.TIMED_OUT}:
                        return True, f"{selected_label}_job_{job.status.value}"
                    return False, f"{selected_label}_job_{job.status.value}"
        if event_task is None:
            return True, "queue_sentinel_no_event_task"
        return False, None

    @staticmethod
    def _extract_graph_run_id_from_build_payload(value: Any, workspace_run_id: UUID) -> str | None:
        """Extract the backing graph job UUID from a build payload without returning the workspace run id."""
        workspace_run_id_str = str(workspace_run_id)
        graph_keys = {"graph_run_id", "graphRunId"}
        run_keys = {"run_id", "runId"}
        seen: set[int] = set()

        def valid_uuid(candidate: Any) -> str | None:
            if not isinstance(candidate, str):
                return None
            try:
                parsed = UUID(candidate)
            except ValueError:
                return None
            parsed_str = str(parsed)
            if parsed_str == workspace_run_id_str:
                return None
            return parsed_str

        def walk(node: Any, depth: int = 0) -> str | None:
            if depth > 8:
                return None
            if isinstance(node, dict):
                node_id = id(node)
                if node_id in seen:
                    return None
                seen.add(node_id)
                for key in graph_keys:
                    if extracted := valid_uuid(node.get(key)):
                        return extracted
                session_metadata = node.get("session_metadata")
                if isinstance(session_metadata, dict):
                    for key in graph_keys:
                        if extracted := valid_uuid(session_metadata.get(key)):
                            return extracted
                session_metadata = node.get("sessionMetadata")
                if isinstance(session_metadata, dict):
                    for key in graph_keys:
                        if extracted := valid_uuid(session_metadata.get(key)):
                            return extracted
                properties = node.get("properties")
                if isinstance(properties, dict):
                    for key in graph_keys:
                        if extracted := valid_uuid(properties.get(key)):
                            return extracted
                for key in run_keys:
                    if extracted := valid_uuid(node.get(key)):
                        return extracted
                for child in node.values():
                    if extracted := walk(child, depth + 1):
                        return extracted
            elif isinstance(node, list | tuple):
                node_id = id(node)
                if node_id in seen:
                    return None
                seen.add(node_id)
                for child in node[:50]:
                    if extracted := walk(child, depth + 1):
                        return extracted
            return None

        return walk(value)

    @staticmethod
    async def _workspace_envelopes_from_build_queue(
        *,
        session: AsyncSession,
        run: WorkspaceRun,
        queue_service: Any,
        job_id: str,
        prompt_text: str | None = None,
        current_user: User | None = None,
        since_message_id_or_timestamp: UUID | datetime | MessageTable | None = None,
        emitted_message_ids: set[UUID] | None = None,
        state: WorkspaceBuildStreamState | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Map raw build queue events into workspace stream envelopes."""
        emitted_message_ids = emitted_message_ids if emitted_message_ids is not None else set()
        state = state or WorkspaceBuildStreamState()
        state.workspace_build_started_job_id = state.workspace_build_started_job_id or job_id
        main_queue, _, event_task, _ = queue_service.get_queue_data(job_id)
        heartbeat_task = WorkspaceRunService._start_workspace_build_heartbeat(queue_service, job_id)
        first_event_seen = False
        build_started_at = asyncio.get_running_loop().time()
        raw_build_event_counts: Counter[str] = Counter()
        graph_tasks = await initialize_task_stages(session, run)

        async def stage_envelope():
            event = WorkspaceRunEvent(
                run_id=run.id,
                sequence=await WorkspaceRunService._next_event_sequence(session, run.id),
                event_type="run.stage.updated",
                actor="system",
                summary="Graph task progress updated",
                payload_json={
                    "stages": [
                        {
                            "id": str(task.id),
                            "label": task.label,
                            "status": task.status.value,
                            "taskLabel": (task.metadata_json or {}).get("task_label"),
                        }
                        for task in graph_tasks.values()
                    ]
                },
            )
            session.add(event)
            await session.commit()
            await session.refresh(event)
            return WorkspaceRunService._build_run_event_stream_envelope(event)

        if graph_tasks:
            yield await stage_envelope()

        async def cancel_running_build_task() -> None:
            from langflow.api.build import cancel_flow_build

            try:
                cancelled = await cancel_flow_build(job_id=job_id, queue_service=queue_service)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                await logger.awarning(f"Workspace build timeout cancellation failed for job_id {job_id}", exc_info=True)
                return
            if not cancelled:
                await logger.awarning(
                    f"Workspace build timeout cancellation could not be confirmed for job_id {job_id}"
                )

        async def fail_for_build_task_state(
            default_reason: str,
            default_error: str,
            *,
            cancel_running: bool = False,
        ) -> AsyncIterator[dict[str, Any]]:
            reason = default_reason
            error = default_error
            should_cancel_running = cancel_running
            job_failure = None
            if default_reason != "build_task_completed_without_terminal_event":
                job_failure = await WorkspaceRunService._workspace_job_failure_reason(
                    session=session,
                    workspace_build_started_job_id=job_id,
                    graph_run_id=state.graph_run_id,
                    visible_assistant_output_seen=state.visible_assistant_output_seen,
                )
            if job_failure is not None:
                reason, error = job_failure
                should_cancel_running = False
            if event_task is not None:
                if event_task.cancelled():
                    state.cancelled_seen = True
                    if job_failure is None:
                        reason = "build_task_cancelled"
                        error = "Workspace build task was cancelled before completing"
                    should_cancel_running = False
                elif event_task.done():
                    task_exception = event_task.exception()
                    if job_failure is None and task_exception is not None:
                        reason = "build_task_exception"
                        error = "Workspace build task failed"
                    elif job_failure is None and default_reason != "build_task_completed_without_terminal_event":
                        reason = "build_completed_without_visible_assistant_response"
                        error = "Workspace build completed without a visible assistant response"
                    should_cancel_running = False
            if should_cancel_running:
                await cancel_running_build_task()
            fallback_envelopes = await WorkspaceRunService._try_synthesize_safe_fallback_before_terminal(
                session,
                run,
                state=state,
                prompt_text=prompt_text,
                current_user=current_user,
                user_message=since_message_id_or_timestamp
                if isinstance(since_message_id_or_timestamp, MessageTable)
                else None,
                since_message_id_or_timestamp=since_message_id_or_timestamp,
                emitted_message_ids=emitted_message_ids,
                allowed_outcomes={"success", "policy_denied"},
            )
            if fallback_envelopes:
                for envelope in fallback_envelopes:
                    WorkspaceRunService._update_build_stream_state_for_envelope(state, envelope, prompt_text)
                    yield envelope
                clean_completed_without_terminal = reason == "build_task_completed_without_terminal_event"
                if state.last_fallback_candidate_outcome == "policy_denied":
                    failed_event = await WorkspaceRunService._mark_run_failed(
                        session,
                        run,
                        summary="Workspace run message build failed",
                        error_payload={"reason": reason, "error": error},
                    )
                    yield WorkspaceRunService._build_run_event_stream_envelope(failed_event)
                elif clean_completed_without_terminal:
                    completed_event = await WorkspaceRunService._mark_run_completed(session, run)
                    yield WorkspaceRunService._build_run_event_stream_envelope(completed_event)
                else:
                    failed_event = await WorkspaceRunService._mark_run_failed(
                        session,
                        run,
                        summary="Workspace run message build failed",
                        error_payload={"reason": reason, "error": error},
                    )
                    yield WorkspaceRunService._build_run_event_stream_envelope(failed_event)
                return
            async for failed_envelope in WorkspaceRunService._fail_workspace_build_without_visible_output(
                session,
                run,
                state=state,
                job_id=job_id,
                reason=reason,
                error=error,
                raw_build_event_counts=dict(raw_build_event_counts),
                event_task=event_task,
                since_message_id_or_timestamp=since_message_id_or_timestamp,
            ):
                yield failed_envelope

        async def complete_or_fail_after_completed_assistant():
            job_failure = await WorkspaceRunService._workspace_job_failure_reason(
                session=session,
                workspace_build_started_job_id=job_id,
                graph_run_id=state.graph_run_id,
                visible_assistant_output_seen=state.visible_assistant_output_seen,
            )
            if job_failure is not None:
                async for envelope in fail_for_build_task_state(*job_failure):
                    yield envelope
                return
            completed_event = await WorkspaceRunService._mark_run_completed(session, run)
            envelope = WorkspaceRunService._build_run_event_stream_envelope(completed_event)
            WorkspaceRunService._update_build_stream_state_for_envelope(state, envelope, prompt_text)
            yield envelope

        try:
            while True:
                timeout_reason = (
                    "workspace_build_idle_timeout" if first_event_seen else "workspace_build_first_event_timeout"
                )
                timeout_error = (
                    "Workspace build stopped producing events before completing"
                    if first_event_seen
                    else "Workspace build did not produce an initial event"
                )
                timeout_seconds = (
                    WORKSPACE_BUILD_IDLE_TIMEOUT_S if first_event_seen else WORKSPACE_BUILD_FIRST_EVENT_TIMEOUT_S
                )
                effective_timeout_reason = timeout_reason
                effective_timeout_error = timeout_error
                if WORKSPACE_BUILD_MAX_DURATION_S is not None:
                    elapsed_seconds = asyncio.get_running_loop().time() - build_started_at
                    remaining_seconds = WORKSPACE_BUILD_MAX_DURATION_S - elapsed_seconds
                    if remaining_seconds <= 0:
                        async for envelope in fail_for_build_task_state(
                            "workspace_build_max_duration_timeout",
                            "Workspace build exceeded the maximum duration",
                            cancel_running=True,
                        ):
                            yield envelope
                        break
                    if remaining_seconds <= timeout_seconds:
                        timeout_seconds = remaining_seconds
                        effective_timeout_reason = "workspace_build_max_duration_timeout"
                        effective_timeout_error = "Workspace build exceeded the maximum duration"
                try:
                    _event_id, value, _put_time = await asyncio.wait_for(main_queue.get(), timeout=timeout_seconds)
                except TimeoutError:
                    async for envelope in fail_for_build_task_state(
                        effective_timeout_reason, effective_timeout_error, cancel_running=True
                    ):
                        yield envelope
                    break
                if value is None:
                    terminal, terminal_reason = await WorkspaceRunService._workspace_backing_build_terminal(
                        session, job_id, state.graph_run_id, event_task, state
                    )
                    if not terminal:
                        await WorkspaceRunService._append_raw_build_trace_event(
                            session,
                            run,
                            source_event="workspace.build.queue_none_non_terminal",
                            payload={
                                "reason": "queue_none_non_terminal",
                                "workspace_run_id": str(run.id),
                                "workspace_build_started_job_id": job_id,
                                "graph_run_id": state.graph_run_id,
                                "event_task_done": event_task.done() if event_task is not None else None,
                                "job_status": terminal_reason,
                                "build_end_seen": state.build_end_seen,
                                "visible_assistant_output_seen": state.visible_assistant_output_seen,
                            },
                            summary="queue_none_non_terminal",
                        )
                        await asyncio.sleep(0.05)
                        continue
                    if not state.visible_assistant_output_seen:
                        async for envelope in fail_for_build_task_state(
                            terminal_reason or "build_terminal_without_visible_assistant_response",
                            "Workspace build ended without a visible assistant response",
                        ):
                            yield envelope
                    elif terminal_reason == "event_task_done" and state.assistant_message_completed_count > 0:
                        async for envelope in complete_or_fail_after_completed_assistant():
                            yield envelope
                    elif (
                        terminal_reason == "event_task_cancelled"
                        or (terminal_reason == "event_task_done" and state.assistant_message_completed_count <= 0)
                        or (isinstance(terminal_reason, str) and terminal_reason.lower().endswith("_failed"))
                    ):
                        async for envelope in fail_for_build_task_state(
                            terminal_reason or "build_terminal_without_completed_message",
                            "Workspace build ended before completing the visible assistant response",
                        ):
                            yield envelope
                    break
                try:
                    raw_event = json.loads(value.decode("utf-8"))
                except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                    envelope = WorkspaceRunService._build_workspace_error_envelope(
                        run, {"error": f"Invalid build event: {exc!s}"}
                    )
                    WorkspaceRunService._update_build_stream_state_for_envelope(state, envelope)
                    yield envelope
                    continue
                event_type = raw_event.get("event")
                raw_build_event_counts[str(event_type)] += 1
                discovered_graph_run_id = WorkspaceRunService._extract_graph_run_id_from_build_payload(
                    raw_event, run.id
                )
                if discovered_graph_run_id is not None:
                    state.graph_run_id = discovered_graph_run_id
                if not first_event_seen:
                    first_event_seen = True
                    diagnostic_event = await WorkspaceRunService._append_raw_build_trace_event(
                        session,
                        run,
                        source_event="workspace.build.first_event",
                        payload={
                            "reason": "workspace.build.first_event",
                            "job_id": job_id,
                            "workspace_build_started_job_id": state.workspace_build_started_job_id or job_id,
                            "graph_run_id": state.graph_run_id,
                            "run_id": str(run.id),
                            "session_id": run.session_id,
                            "event_type": str(event_type),
                        },
                        summary="workspace.build.first_event",
                    )
                    envelope = WorkspaceRunService._build_run_event_stream_envelope(diagnostic_event)
                    WorkspaceRunService._update_build_stream_state_for_envelope(state, envelope)
                    yield envelope
                state.event_counts[str(event_type)] = state.event_counts.get(str(event_type), 0) + 1
                raw_data = raw_event.get("data")
                data = raw_data if isinstance(raw_data, dict) else {}
                changed_tasks = update_task_stages(graph_tasks, event_type, data)
                if changed_tasks:
                    for task in changed_tasks:
                        session.add(task)
                    yield await stage_envelope()
                if event_type not in {
                    "end_vertex",
                    "vertex.end",
                    "vertex.completed",
                    "endVertex",
                } and not WorkspaceRunService._is_user_build_message(data):
                    WorkspaceRunService._remember_safe_tool_result(
                        state, WorkspaceRunService._extract_safe_workspace_assistant_candidate(data)
                    )
                if event_type == "token":
                    envelope = WorkspaceRunService._build_message_delta_envelope(run, raw_data)
                    if envelope is not None:
                        WorkspaceRunService._update_build_stream_state_for_envelope(state, envelope, prompt_text)
                        delta_text = str(envelope.get("payload", {}).get("delta") or "")
                        if WorkspaceRunService._is_prompt_echo_text(delta_text, prompt_text):
                            trace_event = await WorkspaceRunService._record_prompt_echo_suppressed(
                                session,
                                run,
                                source_event="token",
                                text=delta_text,
                                state=state,
                            )
                            yield WorkspaceRunService._build_run_event_stream_envelope(trace_event)
                            continue
                        yield envelope
                elif event_type == "add_message":
                    if WorkspaceRunService._is_duplicate_prompt_build_message(data, prompt_text):
                        await WorkspaceRunService._delete_duplicate_prompt_build_message(
                            session, run, data, prompt_text
                        )
                        continue
                    async for envelope in WorkspaceRunService._build_message_envelopes_from_add_message(
                        session,
                        run,
                        data,
                        prompt_text=prompt_text,
                        emitted_message_ids=emitted_message_ids,
                        state=state,
                    ):
                        WorkspaceRunService._update_build_stream_state_for_envelope(state, envelope, prompt_text)
                        yield envelope
                elif event_type in {"end_vertex", "vertex.end", "vertex.completed", "endVertex"}:
                    inline_custom_error = await WorkspaceRunService._map_inline_custom_component_end_vertex_error(
                        session=session,
                        run=run,
                        build_data=data.get("build_data") if isinstance(data.get("build_data"), dict) else data,
                    )
                    if inline_custom_error is not None:
                        state.error_seen = True
                        trace_event = await WorkspaceRunService._append_raw_build_trace_event(
                            session,
                            run,
                            source_event="workspace_inline_custom_component_error",
                            payload=inline_custom_error,
                            summary=str(inline_custom_error["reason"]),
                        )
                        error_event = await WorkspaceRunService._mark_run_failed(
                            session,
                            run,
                            summary="Workspace run message build failed",
                            error_payload=inline_custom_error,
                        )
                        for envelope in (
                            WorkspaceRunService._build_workspace_error_envelope(run, inline_custom_error),
                            WorkspaceRunService._build_run_event_stream_envelope(trace_event),
                            WorkspaceRunService._build_run_event_stream_envelope(error_event),
                        ):
                            WorkspaceRunService._update_build_stream_state_for_envelope(state, envelope)
                            yield envelope
                        break
                    async for envelope in WorkspaceRunService._build_message_envelopes_from_end_vertex(
                        session,
                        run,
                        data,
                        prompt_text=prompt_text,
                        emitted_message_ids=emitted_message_ids,
                        state=state,
                        current_user=current_user,
                        user_message=since_message_id_or_timestamp
                        if isinstance(since_message_id_or_timestamp, MessageTable)
                        else None,
                    ):
                        WorkspaceRunService._update_build_stream_state_for_envelope(state, envelope, prompt_text)
                        yield envelope
                elif event_type == "remove_message":
                    envelope = WorkspaceRunService._build_message_removed_envelope(run, data)
                    WorkspaceRunService._update_build_stream_state_for_envelope(state, envelope)
                    yield envelope
                elif event_type == "error":
                    state.error_seen = True
                    policy_denial_candidate = WorkspaceRunService._extract_safe_workspace_assistant_candidate(data)
                    if policy_denial_candidate is None:
                        policy_denial_candidate = next(
                            (
                                candidate
                                for candidate in reversed(state.safe_tool_result_candidates)
                                if candidate.outcome == "policy_denied" or "SMOKE_POLICY_DENIED" in candidate.text
                            ),
                            None,
                        )
                    data = await WorkspaceRunService._map_inline_custom_component_error(
                        session=session,
                        run=run,
                        error_payload=data,
                    )
                    trace_envelope = None
                    if data.get("reason") in {
                        "custom_component_compile_failed",
                        "custom_component_runtime_failed",
                    }:
                        trace_event = await WorkspaceRunService._append_raw_build_trace_event(
                            session,
                            run,
                            source_event="workspace_inline_custom_component_error",
                            payload=data,
                            summary=str(data["reason"]),
                        )
                        trace_envelope = WorkspaceRunService._build_run_event_stream_envelope(trace_event)
                    if policy_denial_candidate is not None:
                        WorkspaceRunService._remember_safe_tool_result(state, policy_denial_candidate)
                    denial_envelopes: list[dict[str, Any]] = []
                    if policy_denial_candidate is not None and (
                        policy_denial_candidate.outcome == "policy_denied"
                        or "SMOKE_POLICY_DENIED" in policy_denial_candidate.text
                    ):
                        denial_envelopes = await WorkspaceRunService._try_synthesize_safe_fallback_before_terminal(
                            session,
                            run,
                            state=state,
                            prompt_text=prompt_text,
                            current_user=current_user,
                            user_message=since_message_id_or_timestamp
                            if isinstance(since_message_id_or_timestamp, MessageTable)
                            else None,
                            since_message_id_or_timestamp=since_message_id_or_timestamp,
                            emitted_message_ids=emitted_message_ids,
                            allowed_outcomes={"policy_denied"},
                        )
                    error_event = await WorkspaceRunService._mark_run_failed(
                        session,
                        run,
                        summary="Workspace run message build failed",
                        error_payload=data,
                    )
                    error_envelopes = [
                        *denial_envelopes,
                        WorkspaceRunService._build_workspace_error_envelope(run, data),
                    ]
                    if trace_envelope is not None:
                        error_envelopes.append(trace_envelope)
                    error_envelopes.append(WorkspaceRunService._build_run_event_stream_envelope(error_event))
                    for envelope in error_envelopes:
                        WorkspaceRunService._update_build_stream_state_for_envelope(state, envelope)
                        yield envelope
                    break
                elif event_type in {"cancel", "cancelled", "canceled"}:
                    state.cancelled_seen = True
                    async for envelope in WorkspaceRunService._fail_workspace_build_without_visible_output(
                        session,
                        run,
                        state=state,
                        job_id=job_id,
                        reason="build_cancelled",
                        error="Workspace build was cancelled before producing a visible assistant response",
                        raw_build_event_counts=dict(raw_build_event_counts),
                        event_task=event_task,
                        since_message_id_or_timestamp=since_message_id_or_timestamp,
                    ):
                        yield envelope
                    break
                # Only the graph-level "end" event terminates the workspace stream.
                #
                # "build_end" is NOT graph-scoped: it is emitted exclusively by the
                # component-as-tool wrapper (lfx/base/tools/component_tool.py) in a `finally:`
                # block after each tool invocation, carrying {"id": <component id>}. Treating it
                # as terminal ended the stream the instant an agent called its first tool, which
                # broke this branch out of the loop and finalized the run while the graph was
                # still running -- the agent's tokens, its non-empty add_message, and the
                # remaining end_vertex events all arrived after nobody was listening. The run was
                # then marked FAILED with "no_visible_assistant_response" even though the build
                # went on to complete successfully and persist the full assistant answer.
                #
                # This affected every tool-calling agent flow; tool-free flows never emit
                # "build_end" and so never hit it.
                elif event_type == "end":
                    state.build_end_seen = True
                    if state.visible_assistant_output_seen:
                        token_envelopes = await WorkspaceRunService._persist_token_stream_assistant_output_if_needed(
                            session,
                            run,
                            state=state,
                            prompt_text=prompt_text,
                            current_user=current_user,
                            user_message=since_message_id_or_timestamp
                            if isinstance(since_message_id_or_timestamp, MessageTable)
                            else None,
                            emitted_message_ids=emitted_message_ids,
                        )
                        for token_envelope in token_envelopes:
                            WorkspaceRunService._update_build_stream_state_for_envelope(
                                state, token_envelope, prompt_text
                            )
                            yield token_envelope
                        completion_event = await WorkspaceRunService._mark_run_completed(session, run)
                        envelope = WorkspaceRunService._build_run_event_stream_envelope(completion_event)
                        WorkspaceRunService._update_build_stream_state_for_envelope(state, envelope, prompt_text)
                        yield envelope
                    else:
                        fallback_envelopes = await WorkspaceRunService._synthesize_safe_fallback_assistant_output(
                            session,
                            run,
                            state=state,
                            prompt_text=prompt_text,
                            current_user=current_user,
                            user_message=since_message_id_or_timestamp
                            if isinstance(since_message_id_or_timestamp, MessageTable)
                            else None,
                            since_message_id_or_timestamp=since_message_id_or_timestamp,
                            emitted_message_ids=emitted_message_ids,
                        )
                        if fallback_envelopes:
                            for envelope in fallback_envelopes:
                                WorkspaceRunService._update_build_stream_state_for_envelope(
                                    state, envelope, prompt_text
                                )
                                yield envelope
                            if state.last_fallback_candidate_outcome == "policy_denied":
                                terminal_event = await WorkspaceRunService._mark_run_failed(
                                    session,
                                    run,
                                    summary="Workspace run message build failed",
                                    error_payload={"reason": "policy_denied"},
                                )
                            else:
                                terminal_event = await WorkspaceRunService._mark_run_completed(session, run)
                            envelope = WorkspaceRunService._build_run_event_stream_envelope(terminal_event)
                            WorkspaceRunService._update_build_stream_state_for_envelope(state, envelope, prompt_text)
                            yield envelope
                        else:
                            async for envelope in WorkspaceRunService._fail_workspace_build_without_visible_output(
                                session,
                                run,
                                state=state,
                                job_id=job_id,
                                reason="no_visible_assistant_response",
                                error="Workspace build ended without a visible assistant response",
                                raw_build_event_counts=dict(raw_build_event_counts),
                                event_task=event_task,
                                since_message_id_or_timestamp=since_message_id_or_timestamp,
                            ):
                                yield envelope
                    break
                if (
                    event_task is not None
                    and event_task.done()
                    and type(main_queue) is asyncio.Queue
                    and main_queue.empty()
                ):
                    if state.assistant_message_completed_count > 0:
                        async for envelope in complete_or_fail_after_completed_assistant():
                            yield envelope
                    else:
                        async for envelope in fail_for_build_task_state(
                            "build_task_completed_without_terminal_event",
                            "Workspace build task completed without a terminal event",
                        ):
                            yield envelope
                    break
        finally:
            if heartbeat_task is not None:
                heartbeat_task.cancel()

    @staticmethod
    def _start_workspace_build_heartbeat(queue_service: Any, job_id: str | None) -> asyncio.Task | None:
        """Refresh queue activity while the workspace stream waits for quiet build output."""
        touch_activity = getattr(queue_service, "touch_activity", None)
        if job_id is None or touch_activity is None:
            return None

        async def heartbeat() -> None:
            from langflow.api.build import STREAMING_ACTIVITY_REFRESH_S

            try:
                await touch_activity(job_id)
            except Exception:  # noqa: BLE001
                await logger.adebug(f"Workspace build heartbeat touch failed for job_id {job_id}", exc_info=True)
            while True:
                await asyncio.sleep(STREAMING_ACTIVITY_REFRESH_S)
                try:
                    await touch_activity(job_id)
                except Exception:  # noqa: BLE001
                    await logger.awarning(f"Workspace build heartbeat touch failed for job_id {job_id}", exc_info=True)

        return asyncio.create_task(heartbeat())

    @staticmethod
    def _is_assistant_message_envelope(envelope: dict[str, Any]) -> bool:
        payload = envelope.get("payload")
        if not isinstance(payload, dict):
            return False
        actor = payload.get("actor")
        if isinstance(actor, str) and actor.strip().lower() == "assistant":
            return True
        sender = payload.get("sender") or payload.get("sender_name") or payload.get("senderName")
        return isinstance(sender, str) and sender.strip().lower() in {"machine", "ai", "assistant"}

    @staticmethod
    def _envelope_has_visible_assistant_output(envelope: dict[str, Any], prompt_text: str | None = None) -> bool:
        event = envelope.get("event")
        payload = envelope.get("payload")
        if event == "message.delta":
            delta = str(payload.get("delta") or "") if isinstance(payload, dict) else ""
            return bool(delta.strip()) and not WorkspaceRunService._is_prompt_echo_text(delta, prompt_text)
        if event not in {"message.created", "message.completed"}:
            return False
        if not WorkspaceRunService._is_assistant_message_envelope(envelope):
            return False
        if not isinstance(payload, dict):
            return False
        if payload.get("workspaceHidden") is True or payload.get("workspace_hidden") is True:
            return False
        text = WorkspaceRunService._extract_renderable_message_text(payload)
        return bool(text) and not WorkspaceRunService._is_prompt_echo_text(text, prompt_text)

    @staticmethod
    def _update_build_stream_state_for_envelope(
        state: WorkspaceBuildStreamState, envelope: dict[str, Any], prompt_text: str | None = None
    ) -> None:
        event = str(envelope.get("event") or "")
        state.event_counts[event] = state.event_counts.get(event, 0) + 1
        if event == "message.delta":
            payload = envelope.get("payload")
            delta = payload.get("delta") if isinstance(payload, dict) else None
            if isinstance(delta, str) and delta and not WorkspaceRunService._is_prompt_echo_text(delta, prompt_text):
                state.accumulated_message_delta_text += delta
            if WorkspaceRunService._envelope_has_visible_assistant_output(envelope, prompt_text):
                state.visible_assistant_output_seen = True
                state.message_delta_count += 1
                if isinstance(delta, str) and delta.strip():
                    state.last_message_delta_text = delta
        elif event == "message.created" and WorkspaceRunService._is_assistant_message_envelope(envelope):
            if WorkspaceRunService._envelope_has_visible_assistant_output(envelope, prompt_text):
                state.visible_assistant_output_seen = True
                state.assistant_message_created_count += 1
            else:
                state.hidden_add_message_count += 1
        elif event == "message.completed" and WorkspaceRunService._is_assistant_message_envelope(envelope):
            if state.visible_assistant_output_seen:
                state.assistant_message_completed_count += 1
        elif event == "trace.event.created":
            state.trace_event_count += 1
            payload = envelope.get("payload")
            summary = payload.get("summary") if isinstance(payload, dict) else None
            if isinstance(summary, str) and "add_message" in summary:
                state.hidden_add_message_count += 1
        elif event == "workspace.error":
            state.error_seen = True
        # Graph-level "end" only. See the note on the build-event dispatch in
        # _workspace_envelopes_from_build_queue: "build_end" is emitted per component-as-tool
        # invocation, not once per graph build, so it must never mark the graph build as ended.
        elif event == "end":
            state.build_end_seen = True

    @staticmethod
    def _safe_build_stream_state_payload(state: WorkspaceBuildStreamState) -> dict[str, Any]:
        return {
            "visible_assistant_output_seen": state.visible_assistant_output_seen,
            "suppressed_prompt_echo_count": state.suppressed_prompt_echo_count,
            "safe_tool_result_count": len(state.safe_tool_result_candidates),
            "memory_result_count": len(state.memory_result_texts),
            "policy_result_count": len(state.policy_result_texts),
            "evidence_result_count": len(state.evidence_result_texts),
            "message_delta_count": state.message_delta_count,
            "last_message_delta_text": state.last_message_delta_text,
            "accumulated_message_delta_preview": state.accumulated_message_delta_text[-200:],
            "accumulated_message_delta_length": len(state.accumulated_message_delta_text),
            "assistant_message_created_count": state.assistant_message_created_count,
            "assistant_message_completed_count": state.assistant_message_completed_count,
            "hidden_add_message_count": state.hidden_add_message_count,
            "trace_event_count": state.trace_event_count,
            "error_seen": state.error_seen,
            "build_end_seen": state.build_end_seen,
            "cancelled_seen": state.cancelled_seen,
            "event_counts": dict(state.event_counts),
        }

    @staticmethod
    def _remember_safe_tool_result(
        state: WorkspaceBuildStreamState | None, candidate: WorkspaceAssistantCandidate | None
    ) -> None:
        if state is None or candidate is None:
            return
        text = candidate.text.strip()[:10000]
        if not text or not WorkspaceRunService._safe_workspace_visible_text_can_be_visible(text):
            return
        if candidate.outcome != "policy_denied" and not WorkspaceRunService._text_contains_safe_workspace_marker(text):
            return
        candidate = WorkspaceAssistantCandidate(
            text=text,
            company_data_used=candidate.company_data_used,
            outcome=candidate.outcome,
            source=candidate.source,
        )
        key = (_normalized_workspace_message_text(text), candidate.company_data_used, candidate.outcome)
        existing_keys = {
            (_normalized_workspace_message_text(item.text), item.company_data_used, item.outcome)
            for item in state.safe_tool_result_candidates
        }
        if key not in existing_keys:
            state.safe_tool_result_candidates.append(candidate)
        if text not in state.safe_tool_result_texts:
            state.safe_tool_result_texts.append(text)
        if (
            any(marker in text for marker in ("MEM_STORED:", "MEM_RECALLED:", "MEM_CLEARED:"))
            and text not in state.memory_result_texts
        ):
            state.memory_result_texts.append(text)
        if ("SMOKE_POLICY_ALLOWED" in text or "SMOKE_POLICY_DENIED" in text) and text not in state.policy_result_texts:
            state.policy_result_texts.append(text)

    @staticmethod
    def _remember_safe_tool_result_candidate(
        state: WorkspaceBuildStreamState | None, candidate: WorkspaceAssistantCandidate | None
    ) -> None:
        WorkspaceRunService._remember_safe_tool_result(state, candidate)

    @staticmethod
    async def _latest_safe_memory_result_text(
        session: AsyncSession, run: WorkspaceRun, prompt_text: str | None
    ) -> str | None:
        prompt = prompt_text or ""
        normalized_prompt = prompt.lower()
        if "memory_key" not in normalized_prompt and "workspace memory" not in normalized_prompt:
            return None
        key_match = re.search(r"memory_key\s*=\s*([A-Za-z0-9_.:-]+)", prompt)
        wanted_key = key_match.group(1) if key_match else None
        is_retrieve_prompt = "retriev" in normalized_prompt or "recall" in normalized_prompt
        is_write_prompt = any(token in normalized_prompt for token in ("store", "write", "update"))
        if not is_retrieve_prompt and not is_write_prompt and "clear" not in normalized_prompt:
            return None
        turn_started_at = WorkspaceRunService._normalize_datetime(run.updated_at or run.started_at or run.created_at)
        stmt = (
            select(WorkspaceMemoryEntry)
            .where(WorkspaceMemoryEntry.run_id == run.id)
            .order_by(col(WorkspaceMemoryEntry.created_at).desc(), col(WorkspaceMemoryEntry.id).desc())
            .limit(20)
        )
        entries = (await session.exec(stmt)).all()
        for entry in entries:
            if wanted_key and entry.key != wanted_key:
                continue
            key = WorkspaceRunService._short_workspace_summary(entry.key, fallback="memory")
            op = (entry.operation or "").strip().lower()
            restricted = WorkspaceRunService._memory_entry_is_restricted(entry)
            entry_created_at = WorkspaceRunService._normalize_datetime(entry.created_at)
            if is_retrieve_prompt or op in {"retrieve", "read"}:
                value = "" if restricted else f"={entry.value}"
                return f"MEM_RECALLED: {key}{value}\nCompany data used: no."
            if op in {"delete", "clear"}:
                if entry_created_at < turn_started_at:
                    continue
                return f"MEM_CLEARED: {key}\nCompany data used: no."
            if entry_created_at < turn_started_at:
                continue
            value = "" if restricted else f"={entry.value}"
            return f"MEM_STORED: {key}{value}\nCompany data used: no."
        return None

    @staticmethod
    async def _workspace_memory_fallback_turn_context(
        session: AsyncSession, since_message_id_or_timestamp: UUID | datetime | MessageTable | str | None
    ) -> tuple[datetime | None, str | None]:
        if isinstance(since_message_id_or_timestamp, MessageTable):
            return (
                WorkspaceRunService._normalize_datetime(since_message_id_or_timestamp.timestamp),
                since_message_id_or_timestamp.text,
            )
        if isinstance(since_message_id_or_timestamp, datetime):
            return WorkspaceRunService._normalize_datetime(since_message_id_or_timestamp), None
        if isinstance(since_message_id_or_timestamp, UUID):
            message = await session.get(MessageTable, since_message_id_or_timestamp)
            if message is not None:
                return WorkspaceRunService._normalize_datetime(message.timestamp), message.text
        if isinstance(since_message_id_or_timestamp, str):
            try:
                message = await session.get(MessageTable, UUID(since_message_id_or_timestamp))
            except ValueError:
                return None, None
            if message is not None:
                return WorkspaceRunService._normalize_datetime(message.timestamp), message.text
        return None, None

    @staticmethod
    def _requested_workspace_memory_key(prompt_text: str | None) -> str | None:
        if not prompt_text:
            return None
        key_match = re.search(r"memory_key\s*=\s*([A-Za-z0-9_.:-]+)", prompt_text)
        return key_match.group(1) if key_match else None

    @staticmethod
    async def _latest_visible_assistant_output_since(
        session: AsyncSession, run: WorkspaceRun, since_timestamp: datetime | None
    ) -> MessageTable | None:
        stmt = select(MessageTable).where(
            col(MessageTable.session_metadata)["workspace_run_id"].as_string() == str(run.id)
        )
        if since_timestamp is not None:
            stmt = stmt.where(MessageTable.timestamp >= since_timestamp)
        messages = (
            await session.exec(stmt.order_by(col(MessageTable.timestamp).desc(), col(MessageTable.id).desc()))
        ).all()
        for message in messages:
            if WorkspaceRunService._derive_message_actor(message.sender, message.sender_name) != "assistant":
                continue
            metadata = message.session_metadata or {}
            if metadata.get("workspace_hidden") is True or metadata.get("workspaceHidden") is True:
                continue
            if message.text and message.text.strip():
                return message
        return None

    @staticmethod
    def _workspace_memory_prompt_intent(prompt_text: str | None) -> tuple[bool, bool, bool]:
        normalized_prompt = (prompt_text or "").lower()
        is_retrieve_prompt = "retriev" in normalized_prompt or "recall" in normalized_prompt
        is_clear_prompt = "clear" in normalized_prompt or "delete" in normalized_prompt
        is_write_prompt = any(token in normalized_prompt for token in ("store", "write", "update", "save", "set"))
        return is_retrieve_prompt, is_clear_prompt, is_write_prompt

    @staticmethod
    def _safe_workspace_memory_value_for_fallback(value: str | None) -> str | None:
        if value is None:
            return None
        safe_value = WorkspaceRunService._safe_memory_value(str(value))
        if (
            not safe_value
            or safe_value == _SSE_REDACTED_VALUE
            or WorkspaceRunService._vertex_text_contains_sensitive_value(safe_value)
        ):
            return None
        return safe_value

    @staticmethod
    def _workspace_memory_fallback_text_from_ledger_entry(
        ledger_entry: WorkspaceMemoryLedgerEntryRead,
        *,
        fallback_kind: Literal["store", "recall", "clear"],
    ) -> str | None:
        safe_key = WorkspaceRunService._short_workspace_summary(str(ledger_entry.key), fallback="memory")
        if not safe_key or safe_key == _SSE_REDACTED_VALUE:
            return None
        if fallback_kind == "clear":
            return f"MEM_CLEARED: {safe_key}\nCompany data used: no."
        safe_value = WorkspaceRunService._safe_workspace_memory_value_for_fallback(ledger_entry.value)
        if safe_value is None:
            return None
        marker = "MEM_RECALLED" if fallback_kind == "recall" else "MEM_STORED"
        return f"{marker}: {safe_key}={safe_value}\nCompany data used: no."

    @staticmethod
    def _workspace_memory_fallback_kind(
        operation: str, *, is_retrieve_prompt: bool, is_clear_prompt: bool, is_write_prompt: bool
    ) -> Literal["store", "recall", "clear"] | None:
        if is_retrieve_prompt or operation in {"retrieve", "read", "recall"}:
            return "recall"
        if is_clear_prompt or operation in {"delete", "clear"}:
            return "clear"
        if is_write_prompt or operation in {"store", "stored", "write", "create", "created", "update", "upsert", "set"}:
            return "store"
        return None

    @staticmethod
    async def _build_safe_memory_fallback_message(
        session: AsyncSession,
        current_user: User,
        run: WorkspaceRun,
        since_message_id_or_timestamp: UUID | datetime | MessageTable | str | None,
    ) -> str | None:
        """Build a last-resort assistant message from a safe memory operation in the current turn."""
        since_timestamp, prompt_text = await WorkspaceRunService._workspace_memory_fallback_turn_context(
            session, since_message_id_or_timestamp
        )
        wanted_key = WorkspaceRunService._requested_workspace_memory_key(prompt_text)
        is_retrieve_prompt, is_clear_prompt, is_write_prompt = WorkspaceRunService._workspace_memory_prompt_intent(
            prompt_text
        )
        if not any((is_retrieve_prompt, is_clear_prompt, is_write_prompt, wanted_key)):
            return None
        stmt = (
            select(WorkspaceMemoryEntry)
            .where(WorkspaceMemoryEntry.run_id == run.id)
            .order_by(col(WorkspaceMemoryEntry.created_at).desc(), col(WorkspaceMemoryEntry.id).desc())
            .limit(50)
        )
        if since_timestamp is not None:
            stmt = stmt.where(WorkspaceMemoryEntry.created_at >= since_timestamp)
        entries = (await session.exec(stmt)).all()
        for entry in entries:
            if wanted_key and entry.key != wanted_key:
                continue
            operation = (entry.operation or "").strip().lower()
            fallback_kind = WorkspaceRunService._workspace_memory_fallback_kind(
                operation,
                is_retrieve_prompt=is_retrieve_prompt,
                is_clear_prompt=is_clear_prompt,
                is_write_prompt=is_write_prompt,
            )
            if fallback_kind is None:
                continue
            try:
                ledger_entry = WorkspaceRunService._build_memory_ledger_entry(current_user, run, entry)
            except HTTPException:
                return None
            fallback_text = WorkspaceRunService._workspace_memory_fallback_text_from_ledger_entry(
                ledger_entry, fallback_kind=fallback_kind
            )
            if fallback_text is None:
                return None
            return fallback_text
        return None

    @staticmethod
    def _workspace_output_text_block(text: str) -> dict[str, Any]:
        return {
            "title": "Output",
            "contents": [
                {
                    "type": "text",
                    "text": text,
                    "duration": None,
                    "header": {"title": "Output", "icon": "MessageSquare"},
                }
            ],
            "allow_markdown": True,
            "media_url": None,
        }

    @staticmethod
    def _workspace_assistant_fallback_row_is_eligible(
        message: MessageTable, *, prompt_text: str | None, candidate_text: str | None = None
    ) -> bool:
        text = message.text.strip() if isinstance(message.text, str) else ""
        if not text:
            return False
        category = str(message.category or "message").strip().lower()
        if category not in {"", "message"}:
            return False
        metadata = message.session_metadata or {}
        if metadata.get("workspace_hidden") is True or metadata.get("workspaceHidden") is True:
            return False
        if WorkspaceRunService._is_prompt_echo_text(text, prompt_text):
            return False
        if text.startswith(("{", "[")):
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, (dict, list)):
                return False
        if not WorkspaceRunService._safe_workspace_visible_text_can_be_visible(text):
            return False
        if candidate_text:
            marker = candidate_text.strip()
            if marker and (marker in text or text in marker):
                return True
        return True

    @staticmethod
    def _workspace_message_finality_score(message: MessageTable) -> int:
        metadata = message.session_metadata if isinstance(message.session_metadata, dict) else {}
        properties = message.properties if isinstance(message.properties, dict) else {}
        source = str(metadata.get("source") or properties.get("source_event") or "").lower()
        text = message.text.strip() if isinstance(message.text, str) else ""
        score = len(text)
        if source in {"tool_output_fallback", "token_stream"}:
            score -= 10000
        if source in {"add_message", "message_completed", "final_answer"}:
            score += 10000
        if WorkspaceRunService._text_contains_safe_workspace_marker(text):
            score += 1000
        return score

    @staticmethod
    async def _find_workspace_assistant_message_for_turn(
        session: AsyncSession,
        run: WorkspaceRun,
        user_message: MessageTable,
        *,
        prompt_text: str | None = None,
        candidate_text: str | None = None,
    ) -> MessageTable | None:
        stmt = (
            select(MessageTable)
            .where(MessageTable.flow_id == run.flow_id)
            .where(MessageTable.session_id == (run.session_id or WorkspaceRunService._make_session_id(run.id)))
            .where(col(MessageTable.session_metadata)["workspace_run_id"].as_string() == str(run.id))
            .order_by(col(MessageTable.timestamp).desc(), col(MessageTable.id).desc())
        )
        messages = (await session.exec(stmt)).all()
        strict: list[MessageTable] = []
        fallback: list[MessageTable] = []
        end_timestamp = run.completed_at or run.failed_at or datetime.now(timezone.utc)
        if end_timestamp.tzinfo is None:
            end_timestamp = end_timestamp.replace(tzinfo=timezone.utc)
        user_timestamp = user_message.timestamp
        if user_timestamp is not None and user_timestamp.tzinfo is None:
            user_timestamp = user_timestamp.replace(tzinfo=timezone.utc)
        for message in messages:
            if WorkspaceRunService._derive_message_actor(message.sender, message.sender_name) != "assistant":
                continue
            metadata = message.session_metadata or {}
            if metadata.get("workspace_hidden") is True or metadata.get("workspaceHidden") is True:
                continue
            if metadata.get("parent_message_id") == str(user_message.id) or metadata.get("workspace_turn_id") == str(
                user_message.id
            ):
                strict.append(message)
                continue
            message_timestamp = message.timestamp
            if message_timestamp is not None and message_timestamp.tzinfo is None:
                message_timestamp = message_timestamp.replace(tzinfo=timezone.utc)
            if message_timestamp and user_timestamp and message_timestamp < user_timestamp:
                continue
            if message_timestamp and message_timestamp > end_timestamp:
                continue
            if WorkspaceRunService._workspace_assistant_fallback_row_is_eligible(
                message, prompt_text=prompt_text or user_message.text, candidate_text=candidate_text
            ):
                fallback.append(message)
        candidates = [(message, True) for message in strict] + [(message, False) for message in fallback]
        if not candidates:
            return None
        message, _is_strict = max(
            candidates,
            key=lambda item: (WorkspaceRunService._workspace_message_finality_score(item[0]), item[1]),
        )
        return message

    @staticmethod
    async def _hide_duplicate_workspace_assistant_messages_for_turn(
        session: AsyncSession, run: WorkspaceRun, user_message: MessageTable, canonical: MessageTable
    ) -> None:
        stmt = (
            select(MessageTable)
            .where(MessageTable.flow_id == run.flow_id)
            .where(MessageTable.session_id == (run.session_id or WorkspaceRunService._make_session_id(run.id)))
            .where(col(MessageTable.session_metadata)["workspace_run_id"].as_string() == str(run.id))
        )
        changed = False
        for message in (await session.exec(stmt)).all():
            if message.id == canonical.id:
                continue
            if WorkspaceRunService._derive_message_actor(message.sender, message.sender_name) != "assistant":
                continue
            metadata = message.session_metadata or {}
            same_turn = metadata.get("parent_message_id") == str(user_message.id) or metadata.get(
                "workspace_turn_id"
            ) == str(user_message.id)
            if not same_turn and not WorkspaceRunService._workspace_assistant_fallback_row_is_eligible(
                message, prompt_text=user_message.text
            ):
                continue
            metadata = dict(metadata)
            metadata["workspace_hidden"] = True
            metadata["deduped_by_message_id"] = str(canonical.id)
            message.session_metadata = metadata
            session.add(message)
            changed = True
        if changed:
            await session.commit()

    @staticmethod
    async def upsert_workspace_assistant_message_for_turn(
        session: AsyncSession,
        current_user: User,
        run: WorkspaceRun,
        user_message: MessageTable,
        *,
        text: str,
        source: str,
        content_blocks: list[dict[str, Any]] | None = None,
        complete: bool = True,
    ) -> MessageTable:
        visible_text = text.strip()
        existing = await WorkspaceRunService._find_workspace_assistant_message_for_turn(
            session, run, user_message, prompt_text=user_message.text, candidate_text=visible_text
        )
        incoming_candidate = WorkspaceRunService._extract_safe_workspace_assistant_candidate(visible_text)
        is_policy_denial_fallback = (
            incoming_candidate is not None and incoming_candidate.outcome == "policy_denied"
        ) or "SMOKE_POLICY_DENIED" in visible_text
        should_preserve_existing_text = (
            existing is not None
            and not is_policy_denial_fallback
            and source in {"tool_output_fallback", "token_stream"}
            and WorkspaceRunService._workspace_message_finality_score(existing) > len(visible_text)
        )
        target_text = (
            (existing.text or "").strip() if should_preserve_existing_text and existing is not None else visible_text
        )
        blocks = content_blocks or [WorkspaceRunService._workspace_output_text_block(target_text)]
        if not any(
            isinstance(block, dict)
            and str(block.get("title") or "").strip().lower() == "output"
            and isinstance(block.get("contents"), list)
            for block in blocks
        ):
            blocks = [*blocks, WorkspaceRunService._workspace_output_text_block(target_text)]
        metadata = {
            **(
                existing.session_metadata
                if existing is not None and isinstance(existing.session_metadata, dict)
                else {}
            ),
            "workspace_run_id": str(run.id),
            "user_id": str(current_user.id),
            "parent_message_id": str(user_message.id),
            "workspace_turn_id": str(user_message.id),
            "source": source,
        }
        metadata.pop("workspace_hidden", None)
        metadata.pop("workspaceHidden", None)
        properties = {
            **(existing.properties if existing is not None and isinstance(existing.properties, dict) else {}),
            "state": "complete" if complete else "streaming",
            "source_event": source,
        }
        if existing is None:
            message = MessageTable(
                flow_id=run.flow_id,
                run_id=run.id,
                session_id=run.session_id or WorkspaceRunService._make_session_id(run.id),
                sender="Machine",
                sender_name="AI",
                text=target_text,
                files=[],
                error=False,
                edit=False,
                category="message",
                content_blocks=blocks,
                properties=properties,
                session_metadata=metadata,
            )
        else:
            message = existing
            message.sender = message.sender or "Machine"
            message.sender_name = message.sender_name or "AI"
            message.text = target_text
            message.category = "message"
            message.content_blocks = blocks
            message.properties = properties
            message.session_metadata = metadata
            message.error = False
        session.add(message)
        await session.commit()
        await session.refresh(message)
        await WorkspaceRunService._hide_duplicate_workspace_assistant_messages_for_turn(
            session, run, user_message, message
        )
        return message

    @staticmethod
    async def _stamp_existing_workspace_assistant_message_for_turn(
        session: AsyncSession,
        current_user: User,
        run: WorkspaceRun,
        user_message: MessageTable,
        message: MessageTable,
        *,
        source: str,
        complete: bool = True,
    ) -> MessageTable:
        metadata = dict(message.session_metadata) if isinstance(message.session_metadata, dict) else {}
        metadata.update(
            {
                "workspace_run_id": str(run.id),
                "user_id": str(current_user.id),
                "parent_message_id": str(user_message.id),
                "workspace_turn_id": str(user_message.id),
                "source": source,
            }
        )
        metadata.pop("workspace_hidden", None)
        metadata.pop("workspaceHidden", None)
        properties = dict(message.properties) if isinstance(message.properties, dict) else {}
        properties.update({"state": "complete" if complete else "streaming", "source_event": source})
        message.run_id = run.id
        message.flow_id = run.flow_id
        message.session_id = run.session_id or WorkspaceRunService._make_session_id(run.id)
        message.sender = message.sender or "Machine"
        message.sender_name = message.sender_name or "AI"
        message.category = "message"
        message.properties = properties
        message.session_metadata = metadata
        text = message.text.strip() if isinstance(message.text, str) else ""
        blocks = message.content_blocks if isinstance(message.content_blocks, list) else []
        if text and not any(
            isinstance(block, dict)
            and str(block.get("title") or "").strip().lower() == "output"
            and isinstance(block.get("contents"), list)
            for block in blocks
        ):
            blocks = [*blocks, WorkspaceRunService._workspace_output_text_block(text)]
        message.content_blocks = blocks
        session.add(message)
        await session.commit()
        await session.refresh(message)
        await WorkspaceRunService._hide_duplicate_workspace_assistant_messages_for_turn(
            session, run, user_message, message
        )
        return message

    @staticmethod
    async def _try_synthesize_safe_fallback_before_terminal(
        session: AsyncSession,
        run: WorkspaceRun,
        *,
        state: WorkspaceBuildStreamState,
        prompt_text: str | None,
        current_user: User | None = None,
        user_message: MessageTable | None = None,
        since_message_id_or_timestamp: UUID | datetime | MessageTable | str | None = None,
        emitted_message_ids: set[UUID] | None = None,
        allowed_outcomes: set[Literal["success", "policy_denied"]] | None = None,
    ) -> list[dict[str, Any]]:
        emitted_message_ids = emitted_message_ids if emitted_message_ids is not None else set()
        state.last_fallback_candidate_outcome = None
        force_policy_denied_candidate = allowed_outcomes == {"policy_denied"}
        if state.visible_assistant_output_seen and not force_policy_denied_candidate:
            return []

        since_timestamp, _ = await WorkspaceRunService._workspace_memory_fallback_turn_context(
            session, since_message_id_or_timestamp
        )
        if user_message is None and isinstance(since_message_id_or_timestamp, MessageTable):
            user_message = since_message_id_or_timestamp

        # 1. Normal persisted assistant messages win and are never overwritten by fallback,
        # except for policy-denied terminal events, which must replace partial output
        # with the canonical denial assistant message before the run fails.
        if user_message is not None and not force_policy_denied_candidate:
            existing_turn_message = await WorkspaceRunService._find_workspace_assistant_message_for_turn(
                session, run, user_message
            )
            if existing_turn_message is not None and (existing_turn_message.text or "").strip():
                emitted_message_ids.add(existing_turn_message.id)
                state.visible_assistant_output_seen = True
                return [
                    WorkspaceRunService._build_message_stream_envelope("message.created", run, existing_turn_message),
                    WorkspaceRunService._build_message_stream_envelope("message.completed", run, existing_turn_message),
                ]
        existing_assistant_message = (
            await WorkspaceRunService._latest_visible_assistant_output_since(session, run, since_timestamp)
            if since_timestamp is not None and not force_policy_denied_candidate
            else None
        )
        if existing_assistant_message is not None:
            emitted_message_ids.add(existing_assistant_message.id)
            state.visible_assistant_output_seen = True
            return [
                WorkspaceRunService._build_message_stream_envelope("message.created", run, existing_assistant_message),
                WorkspaceRunService._build_message_stream_envelope(
                    "message.completed", run, existing_assistant_message
                ),
            ]

        # 2/3. AgentFinish/Output text normally arrives as add_message; when only
        # deltas arrived, make them canonical before considering tool output.
        text = (
            None
            if force_policy_denied_candidate
            else state.accumulated_message_delta_text.strip()
            if state.accumulated_message_delta_text
            else None
        )
        source = "token_stream"

        # 4. Last-resort tool output fallback, using only captured safe visible text.
        if not text:
            source = "tool_output_fallback"
            allowed = allowed_outcomes or {"success", "policy_denied"}
            for candidate in reversed(state.safe_tool_result_candidates):
                if candidate.outcome in allowed and not WorkspaceRunService._is_prompt_echo_text(
                    candidate.text, prompt_text
                ):
                    text = WorkspaceRunService._format_workspace_assistant_candidate(candidate)
                    state.last_fallback_candidate_outcome = candidate.outcome
                    break
            if not text:
                for legacy_text in reversed(state.safe_tool_result_texts):
                    candidate = WorkspaceRunService._extract_safe_workspace_assistant_candidate(legacy_text)
                    if (
                        candidate is not None
                        and candidate.outcome in (allowed_outcomes or {"success", "policy_denied"})
                        and not WorkspaceRunService._is_prompt_echo_text(candidate.text, prompt_text)
                    ):
                        text = WorkspaceRunService._format_workspace_assistant_candidate(candidate)
                        state.last_fallback_candidate_outcome = candidate.outcome
                        break

        if not text or WorkspaceRunService._is_prompt_echo_text(text, prompt_text):
            return []
        text_candidate = WorkspaceRunService._extract_safe_workspace_assistant_candidate(text)
        if text_candidate is not None:
            text = WorkspaceRunService._format_workspace_assistant_candidate(text_candidate)
        elif text.startswith(("{", "[")) or not WorkspaceRunService._safe_workspace_visible_text_can_be_visible(text):
            return []

        if current_user is None or user_message is None:
            return []
        message = await WorkspaceRunService.upsert_workspace_assistant_message_for_turn(
            session,
            current_user,
            run,
            user_message,
            text=text,
            source=source,
            complete=True,
        )
        emitted_message_ids.add(message.id)
        state.visible_assistant_output_seen = True
        trace_event = await WorkspaceRunService._append_raw_build_trace_event(
            session,
            run,
            source_event="workspace_message_mapping",
            payload={
                "reason": "safe_tool_result_fallback_synthesized",
                "run_id": str(run.id),
                "message_id": str(message.id),
                "source": source,
                "text_length": len(text),
            },
            summary="safe_tool_result_fallback_synthesized",
        )
        return [
            WorkspaceRunService._build_run_event_stream_envelope(trace_event),
            WorkspaceRunService._build_message_stream_envelope("message.created", run, message),
            WorkspaceRunService._build_message_stream_envelope("message.completed", run, message),
        ]

    @staticmethod
    async def _synthesize_safe_fallback_assistant_output(
        session: AsyncSession,
        run: WorkspaceRun,
        *,
        state: WorkspaceBuildStreamState,
        prompt_text: str | None,
        current_user: User | None = None,
        user_message: MessageTable | None = None,
        since_message_id_or_timestamp: UUID | datetime | MessageTable | str | None = None,
        emitted_message_ids: set[UUID] | None = None,
    ) -> list[dict[str, Any]]:
        return await WorkspaceRunService._try_synthesize_safe_fallback_before_terminal(
            session,
            run,
            state=state,
            prompt_text=prompt_text,
            current_user=current_user,
            user_message=user_message,
            since_message_id_or_timestamp=since_message_id_or_timestamp,
            emitted_message_ids=emitted_message_ids,
            allowed_outcomes={"success", "policy_denied"},
        )

    @staticmethod
    def _workspace_text_is_smoke_marker(text: str) -> bool:
        return any(
            marker in text
            for marker in ("MEM_STORED", "MEM_RECALLED", "MEM_CLEARED", "SMOKE_POLICY_ALLOWED", "SMOKE_POLICY_DENIED")
        )

    @staticmethod
    def _format_workspace_assistant_candidate(candidate: WorkspaceAssistantCandidate) -> str:
        stripped = candidate.text.strip()[:10000]
        if re.search(r"(?im)^\s*Company data used:\s*(yes|no)\.?\s*$", stripped):
            return stripped
        company_data_used = candidate.company_data_used
        if company_data_used is None and (
            any(marker in stripped for marker in ("MEM_STORED", "MEM_RECALLED", "MEM_CLEARED", "SMOKE_POLICY_ALLOWED"))
            or candidate.outcome == "policy_denied"
        ):
            company_data_used = False
        if company_data_used is True:
            return f"{stripped}\nCompany data used: yes."
        if company_data_used is False:
            return f"{stripped}\nCompany data used: no."
        return stripped

    @staticmethod
    async def _persist_token_stream_assistant_output_if_needed(
        session: AsyncSession,
        run: WorkspaceRun,
        *,
        state: WorkspaceBuildStreamState,
        prompt_text: str | None,
        current_user: User | None,
        user_message: MessageTable | None,
        emitted_message_ids: set[UUID],
    ) -> list[dict[str, Any]]:
        if state.assistant_message_created_count > 0 or state.assistant_message_completed_count > 0:
            return []
        if state.message_delta_count <= 0 or not state.accumulated_message_delta_text.strip():
            return []
        if current_user is None or user_message is None:
            return []
        text = state.accumulated_message_delta_text
        if WorkspaceRunService._is_prompt_echo_text(text, prompt_text):
            return []
        existing = await WorkspaceRunService._find_workspace_assistant_message_for_turn(session, run, user_message)
        if existing is not None and (existing.text or "").strip():
            emitted_message_ids.add(existing.id)
            return []
        same_text_message = await WorkspaceRunService._latest_visible_assistant_output_since(
            session, run, WorkspaceRunService._normalize_datetime(user_message.timestamp)
        )
        if same_text_message is not None and _normalized_workspace_message_text(
            same_text_message.text
        ) == _normalized_workspace_message_text(text):
            message = await WorkspaceRunService._stamp_existing_workspace_assistant_message_for_turn(
                session, current_user, run, user_message, same_text_message, source="token_stream", complete=True
            )
            emitted_message_ids.add(message.id)
            return [
                WorkspaceRunService._build_message_stream_envelope("message.created", run, message),
                WorkspaceRunService._build_message_stream_envelope("message.completed", run, message),
            ]
        message = await WorkspaceRunService.upsert_workspace_assistant_message_for_turn(
            session,
            current_user,
            run,
            user_message,
            text=text,
            source="token_stream",
            complete=True,
        )
        emitted_message_ids.add(message.id)
        return [
            WorkspaceRunService._build_message_stream_envelope("message.created", run, message),
            WorkspaceRunService._build_message_stream_envelope("message.completed", run, message),
        ]

    @staticmethod
    async def _fail_workspace_build_without_visible_output(
        session: AsyncSession,
        run: WorkspaceRun,
        *,
        state: WorkspaceBuildStreamState,
        job_id: str | None,
        reason: str,
        error: str,
        raw_build_event_counts: dict[str, int] | None = None,
        event_task: asyncio.Task | None = None,
        since_message_id_or_timestamp: UUID | datetime | MessageTable | str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        allow_visible_output_reconciliation = reason in {
            "no_visible_assistant_response",
            "build_completed_without_visible_assistant_response",
        }
        if allow_visible_output_reconciliation:
            since_timestamp, _ = await WorkspaceRunService._workspace_memory_fallback_turn_context(
                session, since_message_id_or_timestamp
            )
            current_turn_assistant = (
                await WorkspaceRunService._latest_visible_assistant_output_since(session, run, since_timestamp)
                if since_timestamp is not None
                else None
            )
            if current_turn_assistant is not None:
                state.visible_assistant_output_seen = True
                status_event = await WorkspaceRunService._mark_run_completed(session, run)
                envelope = WorkspaceRunService._build_run_event_stream_envelope(status_event)
                WorkspaceRunService._update_build_stream_state_for_envelope(state, envelope)
                yield envelope
                return

        selected_backing_job_id = state.graph_run_id or state.workspace_build_started_job_id or job_id
        selected_backing_job_status = None
        if selected_backing_job_id:
            try:
                selected_job = await session.get(Job, UUID(str(selected_backing_job_id)))
            except ValueError:
                selected_job = None
            if selected_job is not None:
                selected_backing_job_status = selected_job.status.value
        diagnostic_payload = {
            "reason": reason,
            "state": WorkspaceRunService._safe_build_stream_state_payload(state),
            "event_counts": dict(raw_build_event_counts or state.event_counts),
            "visible_assistant_output_seen": state.visible_assistant_output_seen,
            "job_id": job_id,
            "workspace_build_started_job_id": state.workspace_build_started_job_id or job_id,
            "graph_run_id": state.graph_run_id,
            "selected_backing_job_id": selected_backing_job_id,
            "selected_backing_job_status": selected_backing_job_status,
            "event_task_done": event_task.done() if event_task is not None else None,
            "build_end_seen": state.build_end_seen,
            "run_id": str(run.id),
            "session_id": run.session_id,
        }
        diagnostic_event = await WorkspaceRunService._append_raw_build_trace_event(
            session,
            run,
            source_event="workspace_build_stream",
            payload=diagnostic_payload,
            summary=reason,
        )
        status_event = await WorkspaceRunService._mark_run_failed(
            session,
            run,
            summary=error,
            error_payload={"error": error, "reason": reason},
        )
        for envelope in (
            WorkspaceRunService._build_workspace_error_envelope(run, {"error": error, "reason": reason}),
            WorkspaceRunService._build_run_event_stream_envelope(diagnostic_event),
            WorkspaceRunService._build_run_event_stream_envelope(status_event),
        ):
            WorkspaceRunService._update_build_stream_state_for_envelope(state, envelope)
            yield envelope

    @staticmethod
    def _is_user_build_message(data: dict[str, Any]) -> bool:
        """Return whether build event metadata identifies the message as user-authored."""
        user_like_actors = {"user", "human", "you"}
        for key in ("sender", "sender_name", "senderName", "actor", "role"):
            value = data.get(key)
            if isinstance(value, str) and value.strip().lower() in user_like_actors:
                return True
        return False

    @staticmethod
    def _has_explicit_stream_delta(data: dict[str, Any]) -> bool:
        """Return whether an add_message payload is a stream chunk, not a final text/content update."""
        return any(isinstance(data.get(key), str) and data.get(key).strip() for key in ("delta", "chunk", "token"))

    @staticmethod
    def _is_duplicate_prompt_build_message(data: dict[str, Any], prompt_text: str | None) -> bool:
        """Return whether an add_message build event repeats the already-persisted user prompt."""
        if prompt_text is None or not WorkspaceRunService._is_user_build_message(data):
            return False
        text = data.get("text")
        return isinstance(text, str) and (
            _normalized_workspace_message_text(text) == _normalized_workspace_message_text(prompt_text)
        )

    @staticmethod
    async def _delete_duplicate_prompt_build_message(
        session: AsyncSession, run: WorkspaceRun, data: dict[str, Any], prompt_text: str | None
    ) -> None:
        """Remove an unstamped runtime echo of the workspace prompt when the runtime persisted one."""
        if prompt_text is None:
            return

        message = await WorkspaceRunService._find_duplicate_prompt_build_message(session, run, data, prompt_text)
        if message is None:
            return
        await session.delete(message)
        await session.commit()

    @staticmethod
    async def _find_duplicate_prompt_build_message(
        session: AsyncSession, run: WorkspaceRun, data: dict[str, Any], prompt_text: str
    ) -> MessageTable | None:
        message_id = data.get("id") or data.get("message_id") or data.get("messageId")
        if message_id:
            try:
                message = await session.get(MessageTable, UUID(str(message_id)))
            except ValueError:
                message = None
            if message is not None and WorkspaceRunService._is_unstamped_prompt_echo(message, prompt_text):
                return message

        execution_flow_id, persistence_flow_id = WorkspaceRunService._workspace_run_flow_ids(run)
        candidate_flow_ids = [persistence_flow_id]
        if execution_flow_id != persistence_flow_id:
            candidate_flow_ids.append(execution_flow_id)

        for flow_id in candidate_flow_ids:
            stmt = (
                select(MessageTable)
                .where(MessageTable.flow_id == flow_id)
                .where(MessageTable.session_id == run.session_id)
                .order_by(col(MessageTable.timestamp).desc(), col(MessageTable.id).desc())
                .limit(10)
            )
            for message in (await session.exec(stmt)).all():
                if WorkspaceRunService._is_unstamped_prompt_echo(message, prompt_text):
                    return message
        return None

    @staticmethod
    def _is_unstamped_prompt_echo(message: MessageTable, prompt_text: str | None) -> bool:
        if prompt_text is None:
            return False
        if _message_workspace_run_id(message) is not None:
            return False
        if WorkspaceRunService._derive_message_actor(message.sender, message.sender_name) != "user":
            return False
        return _normalized_workspace_message_text(message.text) == _normalized_workspace_message_text(prompt_text)

    @staticmethod
    async def _build_message_envelopes_from_add_message(
        session: AsyncSession,
        run: WorkspaceRun,
        data: dict[str, Any],
        *,
        prompt_text: str | None = None,
        emitted_message_ids: set[UUID] | None = None,
        state: WorkspaceBuildStreamState | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        emitted_message_ids = emitted_message_ids if emitted_message_ids is not None else set()
        build_message_id = WorkspaceRunService._message_id_from_build_data(data)
        if build_message_id is not None and build_message_id in emitted_message_ids:
            return
        if build_message_id is not None and WorkspaceRunService._has_explicit_stream_delta(data):
            delta_envelope = WorkspaceRunService._build_message_delta_envelope(run, data)
            if delta_envelope is not None:
                yield delta_envelope
            return

        existing_message = await WorkspaceRunService._message_from_build_event(
            session, run, data, prompt_text=prompt_text
        )
        if state is not None:
            discovered_graph_run_id = WorkspaceRunService._extract_graph_run_id_from_build_payload(data, run.id)
            if discovered_graph_run_id is None and existing_message is not None:
                discovered_graph_run_id = WorkspaceRunService._extract_graph_run_id_from_build_payload(
                    existing_message.session_metadata, run.id
                )
            if discovered_graph_run_id is not None:
                state.graph_run_id = discovered_graph_run_id
        if existing_message is not None and WorkspaceRunService._is_existing_message_stream_chunk(
            existing_message, data
        ):
            delta_envelope = WorkspaceRunService._build_message_delta_envelope(run, data)
            if delta_envelope is not None:
                yield delta_envelope
            return
        if existing_message is not None and not WorkspaceRunService._is_non_conversation_assistant_message(
            existing_message
        ):
            existing_actor = WorkspaceRunService._derive_message_actor(
                existing_message.sender, existing_message.sender_name
            )
            existing_text = existing_message.text if isinstance(existing_message.text, str) else ""
            if (
                existing_actor == "assistant"
                and not WorkspaceRunService._is_user_build_message(data)
                and existing_text.strip()
                and WorkspaceRunService._safe_vertex_text_can_be_visible(existing_text)
            ):
                existing_message = await WorkspaceRunService._update_message_from_build_data(
                    session, run, existing_message, data, prompt_text=prompt_text
                )
                if WorkspaceRunService._message_looks_like_prompt_echo(existing_message, prompt_text):
                    WorkspaceRunService._mark_workspace_hidden_message(existing_message)
                    session.add(existing_message)
                    trace_event = await WorkspaceRunService._record_prompt_echo_suppressed(
                        session,
                        run,
                        source_event="add_message",
                        text=existing_message.text,
                        message_id=existing_message.id,
                        state=state,
                    )
                    await session.commit()
                    yield WorkspaceRunService._build_run_event_stream_envelope(trace_event)
                    return
                emitted_message_ids.add(existing_message.id)
                if state is not None:
                    state.visible_assistant_output_seen = True
                if _is_workspace_hidden_message(existing_message):
                    WorkspaceRunService._clear_workspace_hidden_message(existing_message)
                    session.add(existing_message)
                    await session.commit()
                    await session.refresh(existing_message)
                yield WorkspaceRunService._build_message_stream_envelope("message.created", run, existing_message)
                existing_state = WorkspaceRunService._message_state(existing_message, data)
                if existing_state in {None, "complete", "completed", "done", "final"}:
                    yield WorkspaceRunService._build_message_stream_envelope("message.completed", run, existing_message)
                return

        promoted_message = await WorkspaceRunService._promote_safe_workspace_tool_output_message(
            session,
            run,
            data,
            prompt_text=prompt_text,
            emitted_message_ids=emitted_message_ids,
            source_event="add_message",
        )
        if promoted_message is not None:
            if build_message_id is not None:
                existing_build_message = await session.get(MessageTable, build_message_id)
                existing_is_partial = (
                    existing_build_message is not None
                    and WorkspaceRunService._is_partial_assistant_message(existing_build_message, data)
                )
                if (
                    existing_build_message is not None
                    and WorkspaceRunService._is_non_conversation_assistant_message(existing_build_message)
                    and not existing_is_partial
                ):
                    await session.delete(existing_build_message)
                    await session.commit()
                if not existing_is_partial:
                    emitted_message_ids.add(build_message_id)
            if state is not None:
                state.visible_assistant_output_seen = True
            yield WorkspaceRunService._build_message_stream_envelope("message.created", run, promoted_message)
            yield WorkspaceRunService._build_message_stream_envelope("message.completed", run, promoted_message)
            return

        message = existing_message
        if message is None:
            if WorkspaceRunService._message_looks_like_prompt_echo(data, prompt_text):
                trace_event = await WorkspaceRunService._record_prompt_echo_suppressed(
                    session,
                    run,
                    source_event="add_message",
                    text=WorkspaceRunService._extract_renderable_message_text(data),
                    state=state,
                )
                yield WorkspaceRunService._build_run_event_stream_envelope(trace_event)
                return
            message = await WorkspaceRunService._persist_synthetic_message_from_build_data(
                session, run, data, prompt_text=prompt_text, state=state
            )
            if message is not None:
                synthetic_state = WorkspaceRunService._message_state(message, data)
                is_partial_synthetic = synthetic_state in {"partial", "streaming", "in_progress", "pending"}
                actor = WorkspaceRunService._derive_message_actor(message.sender, message.sender_name)
                suppress_duplicate_streamed_final = (
                    actor == "assistant"
                    and build_message_id is None
                    and state is not None
                    and state.message_delta_count > 0
                    and state.visible_assistant_output_seen
                    and state.accumulated_message_delta_text == message.text
                    and synthetic_state in {None, "complete", "completed", "done", "final"}
                )
                if is_partial_synthetic and actor == "assistant":
                    WorkspaceRunService._mark_workspace_hidden_message(message)
                    session.add(message)
                    raw_event = await WorkspaceRunService._append_raw_build_trace_event(
                        session,
                        run,
                        source_event="add_message",
                        payload=WorkspaceRunService._trace_payload_from_message(message, data),
                        summary="Build add_message partial agent step captured as trace",
                    )
                    await session.commit()
                    yield WorkspaceRunService._build_run_event_stream_envelope(raw_event)
                    return
                emitted_message_ids.add(message.id)
                if build_message_id is not None:
                    emitted_message_ids.add(build_message_id)
                if not suppress_duplicate_streamed_final:
                    yield WorkspaceRunService._build_message_stream_envelope("message.created", run, message)
                    if actor == "assistant" and synthetic_state in {None, "complete", "completed", "done", "final"}:
                        yield WorkspaceRunService._build_message_stream_envelope("message.completed", run, message)
                return
            promoted_message = await WorkspaceRunService._promote_safe_workspace_tool_output_message(
                session,
                run,
                data,
                prompt_text=prompt_text,
                emitted_message_ids=emitted_message_ids,
                source_event="add_message",
            )
            if promoted_message is not None:
                if build_message_id is not None:
                    emitted_message_ids.add(build_message_id)
                if state is not None:
                    state.visible_assistant_output_seen = True
                yield WorkspaceRunService._build_message_stream_envelope("message.created", run, promoted_message)
                yield WorkspaceRunService._build_message_stream_envelope("message.completed", run, promoted_message)
                return
            if build_message_id is not None:
                emitted_message_ids.add(build_message_id)
            raw_event = await WorkspaceRunService._append_raw_build_trace_event(
                session,
                run,
                source_event="add_message",
                payload=data,
                summary="Build add_message event captured without renderable chat text",
            )
            yield WorkspaceRunService._build_run_event_stream_envelope(raw_event)
            return
        if message.id in emitted_message_ids:
            return
        if WorkspaceRunService._is_existing_message_stream_chunk(message, data):
            delta_envelope = WorkspaceRunService._build_message_delta_envelope(run, data)
            if delta_envelope is not None:
                yield delta_envelope
            return
        data_visible_text = WorkspaceRunService._extract_renderable_message_text(data)
        has_direct_final_text = isinstance(data.get("text"), str) and bool(data.get("text", "").strip())
        has_non_conversation_blocks = WorkspaceRunService._has_non_conversation_marker(
            data.get("category"), data.get("content_blocks") or data.get("contentBlocks")
        )
        if (
            data_visible_text
            and not WorkspaceRunService._payload_looks_non_conversation(data)
            and (has_direct_final_text or not has_non_conversation_blocks)
            and not WorkspaceRunService._is_user_build_message(data)
            and not WorkspaceRunService._is_existing_message_stream_chunk(message, data)
        ):
            message = await WorkspaceRunService._update_message_from_build_data(
                session, run, message, data, prompt_text=prompt_text
            )
            if WorkspaceRunService._message_looks_like_prompt_echo(message, prompt_text):
                WorkspaceRunService._mark_workspace_hidden_message(message)
                session.add(message)
                trace_event = await WorkspaceRunService._record_prompt_echo_suppressed(
                    session,
                    run,
                    source_event="add_message",
                    text=message.text,
                    message_id=message.id,
                    state=state,
                )
                await session.commit()
                yield WorkspaceRunService._build_run_event_stream_envelope(trace_event)
                return
            emitted_message_ids.add(message.id)
            if state is not None:
                state.visible_assistant_output_seen = True
            if _is_workspace_hidden_message(message):
                WorkspaceRunService._clear_workspace_hidden_message(message)
                session.add(message)
                await session.commit()
                await session.refresh(message)
            yield WorkspaceRunService._build_message_stream_envelope("message.created", run, message)
            actor = WorkspaceRunService._derive_message_actor(message.sender, message.sender_name)
            message_state = WorkspaceRunService._message_state(message, data)
            if actor == "assistant" and message_state in {None, "complete", "completed", "done", "final"}:
                yield WorkspaceRunService._build_message_stream_envelope("message.completed", run, message)
            return
        if WorkspaceRunService._is_partial_assistant_message(message, data):
            promoted_message = await WorkspaceRunService._promote_safe_workspace_tool_output_message(
                session,
                run,
                WorkspaceRunService._trace_payload_from_message(message, data),
                prompt_text=prompt_text,
                emitted_message_ids=emitted_message_ids,
                source_event="add_message",
                build_message=data,
            )
            if promoted_message is not None:
                if state is not None:
                    state.visible_assistant_output_seen = True
                yield WorkspaceRunService._build_message_stream_envelope("message.created", run, promoted_message)
                yield WorkspaceRunService._build_message_stream_envelope("message.completed", run, promoted_message)
                return
            WorkspaceRunService._mark_workspace_hidden_message(message)
            session.add(message)
            raw_event = await WorkspaceRunService._append_raw_build_trace_event(
                session,
                run,
                source_event="add_message",
                payload=WorkspaceRunService._trace_payload_from_message(message, data),
                summary="Build add_message partial agent step captured as trace",
            )
            yield WorkspaceRunService._build_run_event_stream_envelope(raw_event)
            return
        if WorkspaceRunService._is_terminal_empty_non_conversation_assistant_message(message, data):
            promoted_message = await WorkspaceRunService._promote_safe_workspace_tool_output_message(
                session,
                run,
                WorkspaceRunService._trace_payload_from_message(message, data),
                prompt_text=prompt_text,
                emitted_message_ids=emitted_message_ids,
                source_event="add_message",
                build_message=data,
            )
            emitted_message_ids.add(message.id)
            if promoted_message is not None:
                await session.delete(message)
                await session.commit()
                if state is not None:
                    state.visible_assistant_output_seen = True
                yield WorkspaceRunService._build_message_stream_envelope("message.created", run, promoted_message)
                yield WorkspaceRunService._build_message_stream_envelope("message.completed", run, promoted_message)
                return
            raw_event = await WorkspaceRunService._append_raw_build_trace_event(
                session,
                run,
                source_event="add_message",
                payload=WorkspaceRunService._trace_payload_from_message(message, data),
                summary="Build add_message event captured as a non-conversation assistant event",
            )
            await session.delete(message)
            await session.commit()
            yield WorkspaceRunService._build_run_event_stream_envelope(raw_event)
            return
        message = await WorkspaceRunService._update_message_from_build_data(
            session, run, message, data, prompt_text=prompt_text
        )
        if WorkspaceRunService._message_looks_like_prompt_echo(message, prompt_text):
            WorkspaceRunService._mark_workspace_hidden_message(message)
            session.add(message)
            trace_event = await WorkspaceRunService._record_prompt_echo_suppressed(
                session,
                run,
                source_event="add_message",
                text=message.text,
                message_id=message.id,
                state=state,
            )
            await session.commit()
            yield WorkspaceRunService._build_run_event_stream_envelope(trace_event)
            return
        emitted_message_ids.add(message.id)
        if _is_workspace_hidden_message(message):
            WorkspaceRunService._clear_workspace_hidden_message(message)
            session.add(message)
            await session.commit()
            await session.refresh(message)
        yield WorkspaceRunService._build_message_stream_envelope("message.created", run, message)
        actor = WorkspaceRunService._derive_message_actor(message.sender, message.sender_name)
        state = WorkspaceRunService._message_state(message, data)
        if actor == "assistant" and state in {None, "complete", "completed", "done", "final"}:
            yield WorkspaceRunService._build_message_stream_envelope("message.completed", run, message)

    @staticmethod
    async def _promote_safe_workspace_tool_output_message(
        session: AsyncSession,
        run: WorkspaceRun,
        payload: dict[str, Any],
        *,
        prompt_text: str | None,
        emitted_message_ids: set[UUID],
        source_event: str,
        build_message: dict[str, Any] | None = None,
    ) -> MessageTable | None:
        _ = (source_event, build_message, emitted_message_ids, prompt_text, payload)
        # Tool results are not canonical assistant messages while the build is still
        # producing add_message/end_vertex events.  They are only remembered by the
        # stream state and may be used by the post-build fallback after normal
        # Agent/ChatOutput messages and tokens have had a chance to win.
        return None

        safe_visible_text = WorkspaceRunService._extract_safe_workspace_visible_output(payload)
        if not safe_visible_text or WorkspaceRunService._is_prompt_echo(safe_visible_text, prompt_text):
            return None
        existing = await WorkspaceRunService._find_emitted_current_run_assistant_message_by_text(
            session, run, safe_visible_text, emitted_message_ids
        )
        if existing is not None:
            return None

        message = await WorkspaceRunService._persist_synthetic_message_from_build_data(
            session,
            run,
            {
                "text": safe_visible_text,
                "sender": "Machine",
                "sender_name": "AI",
                "properties": {"state": "complete", "source_event": source_event},
                "session_metadata": {"source": "workspace_tool_result"},
            },
            prompt_text=prompt_text,
        )
        if message is not None:
            emitted_message_ids.add(message.id)
        return message

    @staticmethod
    async def _build_message_envelopes_from_end_vertex(
        session: AsyncSession,
        run: WorkspaceRun,
        data: dict[str, Any],
        *,
        prompt_text: str | None = None,
        emitted_message_ids: set[UUID] | None = None,
        state: WorkspaceBuildStreamState | None = None,
        current_user: User | None = None,
        user_message: MessageTable | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Map EventManager vertex completion build_data into safe workspace-visible output."""
        emitted_message_ids = emitted_message_ids if emitted_message_ids is not None else set()
        build_data = data.get("build_data") if isinstance(data.get("build_data"), dict) else data
        if not isinstance(build_data, dict):
            return

        extracted_text = WorkspaceRunService._extract_safe_visible_text_from_vertex_build_data(build_data)
        if not extracted_text:
            trace_event = await WorkspaceRunService._append_raw_build_trace_event(
                session,
                run,
                source_event="end_vertex",
                payload=WorkspaceRunService._safe_vertex_trace_payload(
                    build_data, reason="vertex_output_not_chat_visible"
                ),
                summary="vertex_output_not_chat_visible",
            )
            yield WorkspaceRunService._build_run_event_stream_envelope(trace_event)
            return
        if WorkspaceRunService._is_prompt_echo(extracted_text, prompt_text):
            trace_event = await WorkspaceRunService._record_prompt_echo_suppressed(
                session,
                run,
                source_event="end_vertex",
                text=extracted_text,
                state=state,
            )
            yield WorkspaceRunService._build_run_event_stream_envelope(trace_event)
            return

        vertex_message_metadata = WorkspaceRunService._vertex_message_metadata_for_text(build_data, extracted_text)
        if WorkspaceRunService._is_user_build_message(vertex_message_metadata):
            trace_event = await WorkspaceRunService._append_raw_build_trace_event(
                session,
                run,
                source_event="end_vertex",
                payload=WorkspaceRunService._safe_vertex_trace_payload(
                    build_data, reason="vertex_output_user_authored"
                ),
                summary="vertex_output_user_authored",
            )
            yield WorkspaceRunService._build_run_event_stream_envelope(trace_event)
            return

        WorkspaceRunService._remember_safe_tool_result(
            state, WorkspaceRunService._extract_safe_workspace_assistant_candidate(extracted_text)
        )

        # Smoke-policy/memory markers are tool/intermediate outputs; keep them only
        # as fallback candidates so they cannot beat a later Agent/ChatOutput final
        # answer with the required suffix. Non-marker end-vertex text remains a
        # normal ChatOutput-style final answer path.
        defer_marker_to_turn_fallback = (
            WorkspaceRunService._workspace_text_is_smoke_marker(extracted_text)
            and current_user is not None
            and user_message is not None
        )
        if defer_marker_to_turn_fallback:
            return

        existing = await WorkspaceRunService._find_emitted_current_run_assistant_message_by_text(
            session, run, extracted_text, emitted_message_ids
        )
        if existing is not None:
            return

        if (
            state is not None
            and state.message_delta_count > 0
            and state.accumulated_message_delta_text == extracted_text
        ):
            return

        message = await WorkspaceRunService._persist_synthetic_message_from_build_data(
            session,
            run,
            {
                "text": extracted_text,
                "sender": WorkspaceRunService._synthetic_message_text_field(
                    vertex_message_metadata, "sender", fallback="Machine"
                ),
                "sender_name": WorkspaceRunService._synthetic_message_text_field(
                    vertex_message_metadata, "sender_name", "senderName", fallback="AI"
                ),
                "files": WorkspaceRunService._safe_vertex_message_files(vertex_message_metadata),
                "properties": {"state": "complete", "source_event": "end_vertex"},
                "session_metadata": {"source": "workspace_chat_output"},
            },
            prompt_text=prompt_text,
            state=state,
        )
        if message is None:
            return
        emitted_message_ids.add(message.id)
        if state is not None:
            state.visible_assistant_output_seen = True
        yield WorkspaceRunService._build_message_stream_envelope("message.created", run, message)
        yield WorkspaceRunService._build_message_stream_envelope("message.completed", run, message)

    @staticmethod
    async def _find_emitted_current_run_assistant_message_by_text(
        session: AsyncSession, run: WorkspaceRun, text: str, emitted_message_ids: set[UUID]
    ) -> MessageTable | None:
        if not emitted_message_ids:
            return None
        stmt = (
            select(MessageTable)
            .where(col(MessageTable.id).in_(emitted_message_ids))
            .where(MessageTable.run_id == run.id)
            .where(MessageTable.flow_id == run.flow_id)
            .where(MessageTable.session_id == (run.session_id or WorkspaceRunService._make_session_id(run.id)))
            .where(MessageTable.text == text)
            .order_by(col(MessageTable.timestamp).desc(), col(MessageTable.id).desc())
            .limit(10)
        )
        for message in (await session.exec(stmt)).all():
            if WorkspaceRunService._derive_message_actor(
                message.sender, message.sender_name
            ) == "assistant" and not _is_workspace_hidden_message(message):
                return message
        return None

    @staticmethod
    def _safe_vertex_trace_payload(build_data: dict[str, Any], *, reason: str) -> dict[str, Any]:
        return {
            "reason": reason,
            "component_name": WorkspaceRunService._vertex_component_name(build_data),
            "output_names": WorkspaceRunService._vertex_mapping_keys(build_data, "outputs"),
            "result_names": WorkspaceRunService._vertex_mapping_keys(build_data, "results"),
        }

    @staticmethod
    def _vertex_message_metadata_for_text(build_data: dict[str, Any], text: str) -> dict[str, Any]:
        matched = WorkspaceRunService._find_vertex_message_payload_for_text(build_data, text)
        return matched if isinstance(matched, dict) else {}

    @staticmethod
    def _find_vertex_message_payload_for_text(value: Any, text: str) -> dict[str, Any] | None:
        if isinstance(value, list):
            for item in value:
                matched = WorkspaceRunService._find_vertex_message_payload_for_text(item, text)
                if matched is not None:
                    return matched
            return None
        if not isinstance(value, dict):
            return None

        for key in ("outputs", "results"):
            child = value.get(key)
            if isinstance(child, dict):
                for item in child.values():
                    matched = WorkspaceRunService._find_vertex_message_payload_for_text(item, text)
                    if matched is not None:
                        return matched
        for child_key, child in value.items():
            if child_key in {"outputs", "results"}:
                continue
            if isinstance(child, dict | list):
                matched = WorkspaceRunService._find_vertex_message_payload_for_text(child, text)
                if matched is not None:
                    return matched

        renderable_text = WorkspaceRunService._extract_renderable_message_text(value)
        content_blocks_text = WorkspaceRunService._extract_renderable_content_blocks_text(
            value.get("content_blocks") or value.get("contentBlocks")
        )
        direct_text_matches = any(value.get(key) == text for key in ("message", "value", "text"))
        if text in (renderable_text, content_blocks_text) or direct_text_matches:
            return value

        return None

    @staticmethod
    def _safe_vertex_message_files(data: dict[str, Any]) -> list[str]:
        raw_files = data.get("files")
        if not isinstance(raw_files, list):
            return []
        sanitized_files = WorkspaceRunService._sanitize_public_metadata(redact_workspace_event_payload(raw_files))
        if not isinstance(sanitized_files, list):
            return []
        return [
            item
            for item in sanitized_files
            if (
                isinstance(item, str)
                and item.strip()
                and not WorkspaceRunService._vertex_text_contains_sensitive_value(item)
            )
        ]

    @staticmethod
    def _vertex_mapping_keys(build_data: dict[str, Any], key: str) -> list[str]:
        container = build_data.get("data") if isinstance(build_data.get("data"), dict) else build_data
        value = container.get(key) if isinstance(container, dict) else None
        return [str(item) for item in value] if isinstance(value, dict) else []

    @staticmethod
    def _extract_safe_visible_text_from_vertex_build_data(build_data: dict[str, Any]) -> str | None:
        if not WorkspaceRunService._vertex_build_data_is_chat_visible(build_data):
            return WorkspaceRunService._find_safe_marker_text(build_data)
        candidates: list[str] = []
        WorkspaceRunService._collect_vertex_text_candidates(build_data.get("data", build_data), candidates)
        for candidate in candidates:
            text = WorkspaceRunService._redact_renderable_text_field("text", candidate).strip()
            if text and WorkspaceRunService._safe_vertex_text_can_be_visible(text):
                return text
        return None

    @staticmethod
    def _normalized_prompt_echo_text(text: str | None) -> str:
        return re.sub(r"\s+", " ", str(text or "")).strip().lower()

    @staticmethod
    def _normalize_prompt_echo_text(text: str | None) -> str:
        return WorkspaceRunService._normalized_prompt_echo_text(text)

    @staticmethod
    def _is_prompt_echo_text(candidate_text: str | None, prompt_text: str | None) -> bool:
        candidate = WorkspaceRunService._normalized_prompt_echo_text(candidate_text)
        prompt = WorkspaceRunService._normalized_prompt_echo_text(prompt_text)
        if not candidate or not prompt:
            return False
        if candidate == prompt:
            return True
        if prompt in candidate and len(prompt) > _WORKSPACE_PROMPT_ECHO_MIN_SUBSTRING_LENGTH:
            return True
        if candidate in prompt and len(candidate) > _WORKSPACE_PROMPT_ECHO_MIN_SUBSTRING_LENGTH:
            return True
        candidate_tokens = set(re.findall(r"\w+", candidate))
        prompt_tokens = set(re.findall(r"\w+", prompt))
        if len(candidate) > _WORKSPACE_PROMPT_ECHO_MIN_SUBSTRING_LENGTH and candidate_tokens:
            overlap = len(candidate_tokens & prompt_tokens) / max(len(candidate_tokens), 1)
            if overlap > _WORKSPACE_PROMPT_ECHO_TOKEN_OVERLAP_THRESHOLD:
                return True
        instruction_prefixes = (
            "remember this test value",
            "reply with",
            "use workspace memory probe",
            "use the sql business data",
            "final answer format",
        )
        return any(candidate.startswith(prefix) and prompt.startswith(prefix) for prefix in instruction_prefixes)

    @staticmethod
    def _is_prompt_echo(candidate_text: str | None, prompt_text: str | None) -> bool:
        return WorkspaceRunService._is_prompt_echo_text(candidate_text, prompt_text)

    @staticmethod
    def _message_looks_like_prompt_echo(message: MessageTable | dict[str, Any], prompt_text: str | None) -> bool:
        if isinstance(message, MessageTable):
            text = message.text
            actor = WorkspaceRunService._derive_message_actor(message.sender, message.sender_name)
            return actor == "assistant" and WorkspaceRunService._is_prompt_echo_text(text, prompt_text)
        actor_value = (
            message.get("actor")
            or message.get("sender")
            or message.get("sender_name")
            or message.get("senderName")
            or ""
        )
        actor = str(actor_value).lower()
        if actor and actor not in {"assistant", "ai", "machine"}:
            return False
        return WorkspaceRunService._is_prompt_echo_text(
            WorkspaceRunService._extract_renderable_message_text(message), prompt_text
        )

    @staticmethod
    async def _record_prompt_echo_suppressed(
        session: AsyncSession,
        run: WorkspaceRun,
        *,
        source_event: str,
        text: str | None,
        message_id: UUID | None = None,
        state: WorkspaceBuildStreamState | None = None,
    ) -> WorkspaceRunEvent:
        if state is not None:
            state.suppressed_prompt_echo_count += 1
        payload: dict[str, Any] = {
            "reason": "assistant_prompt_echo_suppressed",
            "source_event": source_event,
            "run_id": str(run.id),
            "text_length": len(text or ""),
        }
        if message_id is not None:
            payload["message_id"] = str(message_id)
        return await WorkspaceRunService._append_raw_build_trace_event(
            session,
            run,
            source_event="workspace_message_mapping",
            payload=payload,
            summary="assistant_prompt_echo_suppressed",
        )

    @staticmethod
    def _vertex_build_data_is_chat_visible(build_data: dict[str, Any]) -> bool:
        component_name = WorkspaceRunService._vertex_component_name(build_data).lower()
        visible_names = {
            "smokepolicyprobe",
            "chatoutput",
        }
        if any(name in component_name for name in visible_names):
            return True
        for key in ("is_chat_output", "chat_visible", "chatVisible", "final", "terminal", "is_final", "isFinal"):
            if build_data.get(key) is True:
                return True
            data = build_data.get("data")
            if isinstance(data, dict) and data.get(key) is True:
                return True
        if "outputparser" in component_name:
            return False
        return False

    @staticmethod
    def _vertex_component_name(build_data: dict[str, Any]) -> str:
        candidates: list[Any] = []
        for container in (build_data, build_data.get("data") if isinstance(build_data.get("data"), dict) else {}):
            if not isinstance(container, dict):
                continue
            candidates.extend(
                container.get(key)
                for key in (
                    "component_name",
                    "componentName",
                    "component_type",
                    "componentType",
                    "id",
                    "type",
                    "name",
                    "display_name",
                    "displayName",
                    "vertex_name",
                    "vertexName",
                )
            )
        return " ".join(str(candidate) for candidate in candidates if isinstance(candidate, str))

    @staticmethod
    def _find_safe_marker_text(value: Any) -> str | None:
        candidates: list[str] = []
        WorkspaceRunService._collect_vertex_text_candidates(value, candidates)
        for candidate in candidates:
            text = candidate.strip()
            if WorkspaceRunService._text_contains_safe_workspace_marker(
                text
            ) and WorkspaceRunService._safe_vertex_text_can_be_visible(text):
                return WorkspaceRunService._redact_renderable_text_field("text", text).strip()
        return None

    @staticmethod
    def _collect_vertex_text_candidates(value: Any, candidates: list[str]) -> None:
        if isinstance(value, str):
            if value.strip():
                candidates.append(value)
            return
        if isinstance(value, list):
            for item in value:
                WorkspaceRunService._collect_vertex_text_candidates(item, candidates)
            return
        if not isinstance(value, dict) or WorkspaceRunService._payload_looks_non_conversation(value):
            return
        for key in ("outputs", "results"):
            child = value.get(key)
            if isinstance(child, dict):
                for item in child.values():
                    WorkspaceRunService._collect_vertex_text_candidates(item, candidates)
        content_blocks_text = WorkspaceRunService._extract_renderable_content_blocks_text(
            value.get("content_blocks") or value.get("contentBlocks")
        )
        if content_blocks_text:
            candidates.append(content_blocks_text)
        for key in ("message", "value", "text"):
            child = value.get(key)
            if isinstance(child, str) and child.strip():
                candidates.append(child)
            elif isinstance(child, dict):
                renderable_text = WorkspaceRunService._extract_renderable_message_text(child)
                if renderable_text:
                    candidates.append(renderable_text)
                WorkspaceRunService._collect_vertex_text_candidates(child, candidates)
        data = value.get("data")
        if isinstance(data, dict):
            text = data.get("text")
            if isinstance(text, str) and text.strip():
                candidates.append(text)
            else:
                WorkspaceRunService._collect_vertex_text_candidates(data, candidates)
        artifacts = value.get("artifacts")
        if isinstance(artifacts, dict) and (artifacts.get("chat_visible") is True or artifacts.get("final") is True):
            WorkspaceRunService._collect_vertex_text_candidates(artifacts, candidates)

    @staticmethod
    def _text_contains_safe_workspace_marker(text: str) -> bool:
        if any(marker in text for marker in ("MEM_STORED:", "MEM_RECALLED:", "MEM_CLEARED:")):
            return True
        if "SMOKE_POLICY_ALLOWED" in text or "SMOKE_POLICY_DENIED" in text:
            return True
        return "Active customers by support plan:" in text and ("Business:" in text or "Enterprise:" in text)

    @staticmethod
    def _safe_vertex_text_can_be_visible(text: str) -> bool:
        normalized = text.lower()
        forbidden = (
            "raw sql",
            " raw_tool",
            "raw tool",
            "raw payload",
            "chain-of-thought",
            "chain of thought",
            "reasoning:",
        )
        if any(item in normalized for item in forbidden):
            return False
        if WorkspaceRunService._vertex_text_contains_sql_statement(text):
            return False
        return not WorkspaceRunService._vertex_text_contains_sensitive_value(text)

    @staticmethod
    def _vertex_text_contains_sql_statement(text: str) -> bool:
        return bool(
            re.search(r"\bselect\b[\s\S]{0,500}\bfrom\b", text, re.IGNORECASE)
            or re.search(r"\b(insert\s+into|update\s+\S+\s+set|delete\s+from)\b", text, re.IGNORECASE)
        )

    @staticmethod
    def _vertex_text_contains_sensitive_value(text: str) -> bool:
        if _source_url_has_userinfo_credentials(text):
            return True
        if any(pattern.search(text) for pattern in _SENSITIVE_SOURCE_VALUE_PATTERNS):
            return True
        return bool(
            re.search(
                r"\b(api[-_ ]?key|access[-_ ]?key|authorization|credential|password|secret|token)\s*[:=]\s*\S{6,}",
                text,
                re.IGNORECASE,
            )
        )

    @staticmethod
    def _is_existing_message_stream_chunk(message: MessageTable, data: dict[str, Any]) -> bool:
        if WorkspaceRunService._derive_message_actor(message.sender, message.sender_name) != "assistant":
            return False
        if WorkspaceRunService._message_state(message, data) is not None:
            return False
        if any(isinstance(data.get(key), str) and data.get(key).strip() for key in ("text", "result", "output")):
            return False
        return any(isinstance(data.get(key), str) and data.get(key).strip() for key in ("delta", "chunk"))

    @staticmethod
    def _message_id_from_build_data(data: dict[str, Any]) -> UUID | None:
        message_id = data.get("id") or data.get("message_id") or data.get("messageId")
        if not message_id:
            return None
        try:
            return UUID(str(message_id))
        except ValueError:
            return None

    @staticmethod
    async def _update_message_from_build_data(
        session: AsyncSession,
        run: WorkspaceRun,
        message: MessageTable,
        data: dict[str, Any],
        *,
        prompt_text: str | None = None,
    ) -> MessageTable:
        text = WorkspaceRunService._extract_renderable_message_text(data)
        if WorkspaceRunService._derive_message_actor(
            message.sender, message.sender_name
        ) == "assistant" and WorkspaceRunService._is_prompt_echo_text(text, prompt_text):
            if isinstance(text, str) and text.strip() and message.text != text:
                message.text = text
            WorkspaceRunService._mark_workspace_hidden_message(message)
            session.add(message)
            await session.commit()
            await session.refresh(message)
            return message
        changed = False
        if isinstance(text, str) and text.strip() and message.text != text:
            message.text = text
            changed = True

        properties = data.get("properties")
        sanitized_properties = WorkspaceRunService._sanitize_public_metadata(redact_workspace_event_payload(properties))
        if isinstance(sanitized_properties, dict) and sanitized_properties != (message.properties or {}):
            message.properties = sanitized_properties
            changed = True

        metadata = WorkspaceRunService._synthetic_message_session_metadata(run, data, base=message.session_metadata)
        if metadata != (message.session_metadata or {}):
            message.session_metadata = metadata
            changed = True

        if message.run_id != run.id:
            message.run_id = run.id
            changed = True
        if message.flow_id != run.flow_id:
            message.flow_id = run.flow_id
            changed = True
        if message.session_id != (run.session_id or WorkspaceRunService._make_session_id(run.id)):
            message.session_id = run.session_id or WorkspaceRunService._make_session_id(run.id)
            changed = True

        if changed:
            session.add(message)
            await session.commit()
            await session.refresh(message)
        return message

    @staticmethod
    def _synthetic_message_session_metadata(
        run: WorkspaceRun, data: dict[str, Any], *, base: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        metadata = dict(base) if isinstance(base, dict) else {}
        raw_metadata = data.get("session_metadata") or data.get("sessionMetadata")
        if isinstance(raw_metadata, dict):
            sanitized_metadata = WorkspaceRunService._sanitize_public_metadata(
                redact_workspace_event_payload(raw_metadata)
            )
            if isinstance(sanitized_metadata, dict):
                metadata.update(sanitized_metadata)
        metadata["workspace_run_id"] = str(run.id)
        if run.created_by is not None:
            metadata["user_id"] = str(run.created_by)
        return metadata

    @staticmethod
    async def _persist_synthetic_message_from_build_data(
        session: AsyncSession,
        run: WorkspaceRun,
        data: dict[str, Any],
        *,
        prompt_text: str | None = None,
        state: WorkspaceBuildStreamState | None = None,
    ) -> MessageTable | None:
        text = WorkspaceRunService._extract_renderable_message_text(data)
        if text is None:
            return None

        actor = "user" if WorkspaceRunService._is_user_build_message(data) else "assistant"
        if actor == "assistant" and WorkspaceRunService._is_prompt_echo_text(text, prompt_text):
            await WorkspaceRunService._record_prompt_echo_suppressed(
                session,
                run,
                source_event=str((data.get("properties") or {}).get("source_event") or "synthetic_message"),
                text=text,
                state=state,
            )
            return None
        sender = WorkspaceRunService._synthetic_message_text_field(
            data, "sender", fallback="User" if actor == "user" else "Machine"
        )
        sender_name = WorkspaceRunService._synthetic_message_text_field(
            data, "sender_name", "senderName", fallback="User" if actor == "user" else "AI"
        )
        message_id = WorkspaceRunService._message_id_from_build_data(data) or uuid4()
        metadata = WorkspaceRunService._synthetic_message_session_metadata(run, data)

        properties = data.get("properties")
        sanitized_properties = WorkspaceRunService._sanitize_public_metadata(redact_workspace_event_payload(properties))
        if not isinstance(sanitized_properties, dict):
            sanitized_properties = {}
        raw_files = data.get("files")
        sanitized_files = WorkspaceRunService._sanitize_public_metadata(redact_workspace_event_payload(raw_files))
        files = sanitized_files if isinstance(sanitized_files, list) else []

        message = MessageTable(
            id=message_id,
            flow_id=run.flow_id,
            run_id=run.id,
            session_id=run.session_id or WorkspaceRunService._make_session_id(run.id),
            sender=sender,
            sender_name=sender_name,
            text=text,
            files=files,
            error=False,
            edit=False,
            category="message",
            content_blocks=[],
            properties=sanitized_properties,
            session_metadata=metadata,
        )
        session.add(message)
        await session.commit()
        await session.refresh(message)
        return message

    @staticmethod
    def _synthetic_message_text_field(data: dict[str, Any], *keys: str, fallback: str) -> str:
        for key in keys:
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value
        return fallback

    @staticmethod
    def _is_non_conversation_assistant_message(message: MessageTable) -> bool:
        """Return whether an assistant message only carries runtime trace/status metadata."""
        if WorkspaceRunService._derive_message_actor(message.sender, message.sender_name) != "assistant":
            return False
        if isinstance(message.text, str) and message.text.strip():
            return False
        return WorkspaceRunService._has_non_conversation_marker(message.category, message.content_blocks)

    @staticmethod
    def _message_state(message: MessageTable, build_data: dict[str, Any] | None = None) -> str | None:
        """Return the normalized runtime state carried by a message or build event."""
        candidates: list[Any] = []
        if isinstance(build_data, dict):
            build_properties = build_data.get("properties")
            if isinstance(build_properties, dict):
                candidates.append(build_properties.get("state"))
            candidates.append(build_data.get("state"))
        properties = getattr(message, "properties", None)
        if isinstance(properties, dict):
            candidates.append(properties.get("state"))
        elif properties is not None:
            candidates.append(getattr(properties, "state", None))
        for candidate in candidates:
            if isinstance(candidate, str):
                normalized = candidate.strip().lower()
                if normalized:
                    return normalized
        return None

    @staticmethod
    def _mark_workspace_hidden_message(message: MessageTable) -> None:
        metadata = dict(message.session_metadata) if isinstance(message.session_metadata, dict) else {}
        metadata["workspace_hidden"] = True
        message.session_metadata = metadata

    @staticmethod
    def _clear_workspace_hidden_message(message: MessageTable) -> None:
        if not isinstance(message.session_metadata, dict) or "workspace_hidden" not in message.session_metadata:
            return
        metadata = dict(message.session_metadata)
        metadata.pop("workspace_hidden", None)
        message.session_metadata = metadata

    @staticmethod
    def _build_data_is_terminal(build_data: dict[str, Any] | None = None) -> bool:
        """Return whether a build event explicitly marks an assistant event as terminal."""
        if not isinstance(build_data, dict):
            return False
        return (
            build_data.get("terminal") is True
            or build_data.get("is_terminal") is True
            or build_data.get("isTerminal") is True
        )

    @staticmethod
    def _is_partial_assistant_message(message: MessageTable, build_data: dict[str, Any] | None = None) -> bool:
        """Return whether an empty assistant message is an in-flight agent/tool status update."""
        if not WorkspaceRunService._is_non_conversation_assistant_message(message):
            return False

        state = WorkspaceRunService._message_state(message, build_data)
        if state in {"partial", "streaming", "in_progress", "pending"}:
            return True

        return state is None and not WorkspaceRunService._build_data_is_terminal(build_data)

    @staticmethod
    def _is_terminal_empty_non_conversation_assistant_message(
        message: MessageTable, build_data: dict[str, Any] | None = None
    ) -> bool:
        """Return whether an empty assistant status message is terminal trace-only data."""
        if not WorkspaceRunService._is_non_conversation_assistant_message(message):
            return False

        state = WorkspaceRunService._message_state(message, build_data)
        if state in {"complete", "completed", "done", "final"}:
            return True

        if state in {"partial", "streaming", "in_progress", "pending"}:
            return False

        return WorkspaceRunService._build_data_is_terminal(build_data)

    @staticmethod
    def _has_non_conversation_marker(category: Any, content_blocks: Any) -> bool:
        normalized_category = WorkspaceRunService._normalize_non_conversation_marker(category)
        if normalized_category in _NON_CONVERSATION_MESSAGE_MARKERS:
            return True

        if not isinstance(content_blocks, list):
            return False
        for block in content_blocks:
            title = block.get("title") if isinstance(block, dict) else getattr(block, "title", None)
            if WorkspaceRunService._normalize_non_conversation_marker(title) in _NON_CONVERSATION_MESSAGE_MARKERS:
                return True
            contents = block.get("contents") if isinstance(block, dict) else getattr(block, "contents", None)
            if WorkspaceRunService._content_list_has_non_conversation_marker(contents):
                return True
        return False

    @staticmethod
    def _content_list_has_non_conversation_marker(contents: Any) -> bool:
        if not isinstance(contents, list):
            return False
        for content in contents:
            content_type = content.get("type") if isinstance(content, dict) else getattr(content, "type", None)
            if (
                WorkspaceRunService._normalize_non_conversation_marker(content_type)
                in _NON_CONVERSATION_MESSAGE_MARKERS
            ):
                return True
            header = content.get("header") if isinstance(content, dict) else getattr(content, "header", None)
            if not isinstance(header, dict):
                continue
            if (
                WorkspaceRunService._normalize_non_conversation_marker(header.get("title"))
                in _NON_CONVERSATION_MESSAGE_MARKERS
            ):
                return True
        return False

    @staticmethod
    def _normalize_non_conversation_marker(value: Any) -> str:
        if not isinstance(value, str):
            return ""
        return " ".join(value.replace("_", " ").replace("-", " ").strip().lower().split())

    @staticmethod
    def _trace_payload_from_message(message: MessageTable, data: dict[str, Any]) -> dict[str, Any]:
        return {
            "build_event": data,
            "message": WorkspaceRunService._build_message_read(message).model_dump(mode="json", by_alias=True),
        }

    @staticmethod
    async def _message_from_build_event(
        session: AsyncSession,
        run: WorkspaceRun,
        data: dict[str, Any],
        *,
        prompt_text: str | None = None,
    ) -> MessageTable | None:
        message_id = data.get("id") or data.get("message_id") or data.get("messageId")
        if message_id:
            try:
                message = await session.get(MessageTable, UUID(str(message_id)))
            except ValueError:
                message = None
            if message is not None:
                return await WorkspaceRunService._message_in_workspace_run_namespace(
                    session, run, message, prompt_text=prompt_text
                )
        text = data.get("text")
        require_assistant_match = False
        if not isinstance(text, str):
            text = WorkspaceRunService._extract_text_delta(data, include_nested=False)
        if not isinstance(text, str):
            text = WorkspaceRunService._extract_renderable_message_text(data)
            require_assistant_match = isinstance(text, str)
        if not isinstance(text, str):
            return None
        sender = data.get("sender")
        sender_name = data.get("sender_name") or data.get("senderName")
        stmt = (
            select(MessageTable)
            .where(MessageTable.flow_id == run.flow_id)
            .where(MessageTable.session_id == run.session_id)
            .order_by(col(MessageTable.timestamp).desc(), col(MessageTable.id).desc())
            .limit(10)
        )
        for message in (await session.exec(stmt)).all():
            if require_assistant_match and (
                WorkspaceRunService._derive_message_actor(message.sender, message.sender_name) != "assistant"
                or not WorkspaceRunService._message_belongs_to_workspace_run(message, run)
            ):
                continue
            if WorkspaceRunService._message_matches_build_event(message, text, sender, sender_name):
                return message

        execution_flow_id, persistence_flow_id = WorkspaceRunService._workspace_run_flow_ids(run)
        if execution_flow_id == persistence_flow_id:
            return None
        source_stmt = (
            select(MessageTable)
            .where(MessageTable.flow_id == execution_flow_id)
            .order_by(col(MessageTable.timestamp).desc(), col(MessageTable.id).desc())
            .limit(10)
        )
        for message in (await session.exec(source_stmt)).all():
            if require_assistant_match and (
                WorkspaceRunService._derive_message_actor(message.sender, message.sender_name) != "assistant"
                or not WorkspaceRunService._message_belongs_to_workspace_run(message, run)
            ):
                continue
            if WorkspaceRunService._message_matches_build_event(message, text, sender, sender_name):
                return await WorkspaceRunService._message_in_workspace_run_namespace(
                    session, run, message, prompt_text=prompt_text
                )
        return None

    @staticmethod
    def _message_belongs_to_workspace_run(message: MessageTable, run: WorkspaceRun) -> bool:
        if message.run_id == run.id:
            return True
        metadata = message.session_metadata if isinstance(message.session_metadata, dict) else {}
        return metadata.get("workspace_run_id") == str(run.id)

    @staticmethod
    def _message_matches_build_event(message: MessageTable, text: Any, sender: Any, sender_name: Any) -> bool:
        if not isinstance(text, str) or message.text != text:
            return False
        if isinstance(sender, str) and message.sender != sender:
            return False
        return not (isinstance(sender_name, str) and message.sender_name != sender_name)

    @staticmethod
    async def _message_in_workspace_run_namespace(
        session: AsyncSession, run: WorkspaceRun, message: MessageTable, *, prompt_text: str | None = None
    ) -> MessageTable | None:
        if WorkspaceRunService._is_unstamped_prompt_echo(message, prompt_text):
            await session.delete(message)
            await session.commit()
            return None

        if message.flow_id == run.flow_id and message.session_id == run.session_id:
            return message

        execution_flow_id, persistence_flow_id = WorkspaceRunService._workspace_run_flow_ids(run)
        if execution_flow_id == persistence_flow_id or message.flow_id != execution_flow_id:
            return None

        message.flow_id = persistence_flow_id
        message.session_id = run.session_id
        session_metadata = dict(message.session_metadata or {})
        session_metadata["workspace_run_id"] = str(run.id)
        message.session_metadata = session_metadata
        session.add(message)
        await session.commit()
        await session.refresh(message)
        return message

    @staticmethod
    async def _append_run_status_event(
        session: AsyncSession,
        *,
        run: WorkspaceRun,
        previous_status: WorkspaceRunStatus,
        status: WorkspaceRunStatus,
        summary: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> WorkspaceRunEvent:
        event = WorkspaceRunEvent(
            run_id=run.id,
            sequence=await WorkspaceRunService._next_event_sequence(session, run.id),
            event_type="run.status.updated",
            actor="system",
            summary=summary or f"Run status changed from {previous_status.value} to {status.value}",
            payload_json=redact_workspace_event_payload(
                {"previous_status": previous_status.value, "status": status.value, **(payload or {})}
            ),
        )
        session.add(event)
        return event

    @staticmethod
    async def _mark_run_completed(session: AsyncSession, run: WorkspaceRun) -> WorkspaceRunEvent:
        await finish_task_stages(session, run, failed=False)
        previous_status = run.status
        run.status = WorkspaceRunStatus.COMPLETED
        run.updated_at = datetime.now(timezone.utc)
        run.completed_at = run.updated_at
        session.add(run)
        event = await WorkspaceRunService._append_run_status_event(
            session,
            run=run,
            previous_status=previous_status,
            status=WorkspaceRunStatus.COMPLETED,
        )
        await session.commit()
        await session.refresh(run)
        await session.refresh(event)
        return event

    @staticmethod
    async def _mark_run_failed(
        session: AsyncSession,
        run: WorkspaceRun,
        *,
        summary: str,
        error_payload: dict[str, Any],
    ) -> WorkspaceRunEvent:
        await finish_task_stages(session, run, failed=True)
        previous_status = run.status
        run.status = WorkspaceRunStatus.FAILED
        run.updated_at = datetime.now(timezone.utc)
        run.failed_at = run.updated_at
        session.add(run)
        event = await WorkspaceRunService._append_run_status_event(
            session,
            run=run,
            previous_status=previous_status,
            status=WorkspaceRunStatus.FAILED,
            summary=summary,
            payload={"error": error_payload},
        )
        await session.commit()
        await session.refresh(run)
        await session.refresh(event)
        return event

    @staticmethod
    def _build_message_stream_envelope(event: str, run: WorkspaceRun, message: MessageTable) -> dict[str, Any]:
        return {
            "event": event,
            "run_id": str(run.id),
            "timestamp": _utc_isoformat(message.timestamp),
            "payload": WorkspaceRunService._build_message_read(message).model_dump(mode="json", by_alias=True),
        }

    @staticmethod
    def _build_message_created_envelope_from_build_data(
        run: WorkspaceRun, data: dict[str, Any]
    ) -> dict[str, Any] | None:
        text = WorkspaceRunService._extract_renderable_message_text(data)
        if text is None:
            return None
        payload = WorkspaceRunService._sanitize_public_metadata(redact_workspace_event_payload(data))
        payload = payload if isinstance(payload, dict) else {}
        timestamp = _utc_isoformat()
        message_id = WorkspaceRunService._message_id_from_build_data(data) or uuid4()
        actor = "user" if WorkspaceRunService._is_user_build_message(data) else "assistant"
        payload.update(
            {
                "id": str(message_id),
                "flowId": str(run.flow_id) if run.flow_id is not None else None,
                "sessionId": run.session_id or WorkspaceRunService._make_session_id(run.id),
                "timestamp": timestamp,
                "actor": actor,
                "sender": WorkspaceRunService._synthetic_message_text_field(
                    data, "sender", fallback="User" if actor == "user" else "Machine"
                ),
                "senderName": WorkspaceRunService._synthetic_message_text_field(
                    data, "sender_name", "senderName", fallback="User" if actor == "user" else "AI"
                ),
                "text": text,
                "files": [],
                "error": False,
                "edit": False,
                "category": "message",
                "contentBlocks": [],
                "properties": {},
                "sessionMetadata": {"workspace_run_id": str(run.id)},
            }
        )
        return {
            "event": "message.created",
            "run_id": str(run.id),
            "timestamp": timestamp,
            "payload": payload,
        }

    @staticmethod
    def _extract_text_delta(value: Any, *, include_nested: bool = True) -> str | None:
        if isinstance(value, str):
            return value or None
        if not isinstance(value, dict):
            return None
        for key in _TEXT_DELTA_KEYS:
            field_value = value.get(key)
            if isinstance(field_value, str) and field_value:
                return field_value
        content = value.get("content")
        if include_nested and isinstance(content, dict):
            for key in _TEXT_DELTA_KEYS:
                field_value = content.get(key)
                if isinstance(field_value, str) and field_value:
                    return field_value
        return None

    @staticmethod
    def _extract_safe_workspace_visible_output(value: Any) -> str | None:
        """Extract Workspace-only safe user-visible output from tool/build payloads.

        This deliberately promotes only marker/final-answer text that has already been
        shaped for users, while rejecting raw/debug/internal tool payloads and secrets.
        """
        candidate = WorkspaceRunService._extract_safe_workspace_assistant_candidate(value)
        if candidate is None:
            return None
        if candidate.outcome == "policy_denied" and not WorkspaceRunService._text_contains_safe_workspace_marker(
            candidate.text
        ):
            return None
        if isinstance(value, dict) and (
            str(value.get("title") or "").strip().lower() == "agent steps"
            or str(value.get("role") or "").strip().lower() == "tool"
        ):
            return candidate.text
        return WorkspaceRunService._format_workspace_assistant_candidate(candidate)

    @staticmethod
    def _extract_safe_workspace_assistant_candidate(value: Any) -> WorkspaceAssistantCandidate | None:
        """Extract a canonical, plain assistant candidate from explicit tool-return output only."""

        def company_signal(payload: dict[str, Any]) -> bool | None:
            for key in (
                "company_data_used",
                "companyDataUsed",
                "evidence_scheduled",
                "evidenceScheduled",
                "emit_evidence",
                "emitEvidence",
            ):
                if key not in payload:
                    continue
                raw = payload.get(key)
                if isinstance(raw, bool):
                    return raw
                if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                    return bool(raw)
                if isinstance(raw, str):
                    normalized = raw.strip().lower()
                    if normalized in {"true", "1", "yes", "y"}:
                        return True
                    if normalized in {"false", "0", "no", "n"}:
                        return False
            return None

        def denial_signal(payload: dict[str, Any]) -> bool:
            for key in ("policy_denied", "policyDenied", "denied", "is_denied", "isDenied"):
                raw = payload.get(key)
                if isinstance(raw, bool) and raw:
                    return True
                if isinstance(raw, str) and raw.strip().lower() in {"true", "1", "yes", "policy_denied"}:
                    return True
            marker = " ".join(
                str(payload.get(key) or "") for key in ("source", "type", "category", "name", "outcome", "status")
            ).lower()
            return any(token in marker for token in ("policy_denial", "policy_denied", "guardrail_denied"))

        def safe_text(text: str, *, outcome: Literal["success", "policy_denied"] = "success") -> str | None:
            stripped = WorkspaceRunService._redact_renderable_text_field("text", text).strip()[:10000]
            if not stripped or not WorkspaceRunService._safe_workspace_visible_text_can_be_visible(stripped):
                return None
            if stripped.startswith(("{", "[")):
                try:
                    parsed = json.loads(stripped)
                except json.JSONDecodeError:
                    parsed = None
                if isinstance(parsed, (dict, list)):
                    return None
            if not WorkspaceRunService._text_contains_safe_workspace_marker(stripped) and outcome != "policy_denied":
                return None
            return stripped

        def merge_company(
            parent: Any,
            child: WorkspaceAssistantCandidate,
            parent_outcome: Literal["success", "policy_denied"] = "success",
        ) -> WorkspaceAssistantCandidate:
            company_data_used = child.company_data_used if child.company_data_used is not None else parent
            text = child.text
            if (
                any(marker in text for marker in ("MEM_STORED:", "MEM_RECALLED:", "MEM_CLEARED:"))
                and company_data_used is None
            ):
                company_data_used = False
            if (child.outcome == "policy_denied" or parent_outcome == "policy_denied") and company_data_used is None:
                company_data_used = False
            return WorkspaceAssistantCandidate(
                text=text,
                company_data_used=company_data_used,
                outcome="policy_denied" if parent_outcome == "policy_denied" else child.outcome,
                source=child.source,
            )

        def extract(
            item: Any,
            inherited_company: Any = None,
            inherited_outcome: Literal["success", "policy_denied"] = "success",
        ) -> WorkspaceAssistantCandidate | None:
            if isinstance(item, str):
                stripped = item.strip()
                if not stripped:
                    return None
                if stripped.startswith(("{", "[")):
                    try:
                        parsed = json.loads(stripped)
                    except json.JSONDecodeError:
                        parsed = None
                    if isinstance(parsed, (dict, list)):
                        return extract(parsed, inherited_company, inherited_outcome)
                text = safe_text(stripped, outcome=inherited_outcome)
                if text is None:
                    return None
                company = inherited_company
                if (
                    any(marker in text for marker in ("MEM_STORED:", "MEM_RECALLED:", "MEM_CLEARED:"))
                    and company is None
                ):
                    company = False
                if "SMOKE_POLICY_DENIED" in text and company is None:
                    company = False
                return WorkspaceAssistantCandidate(
                    text=text,
                    company_data_used=company,
                    outcome="policy_denied" if "SMOKE_POLICY_DENIED" in text else inherited_outcome,
                )
            if isinstance(item, list):
                for child in item:
                    candidate = extract(child, inherited_company, inherited_outcome)
                    if candidate is not None:
                        return candidate
                return None
            if not isinstance(item, dict):
                text_attr = getattr(item, "text", None)
                if isinstance(text_attr, str):
                    return extract(text_attr, inherited_company, inherited_outcome)
                data_attr = getattr(item, "data", None)
                return extract(data_attr, inherited_company, inherited_outcome) if data_attr is not None else None

            if WorkspaceRunService._payload_marked_raw_debug_internal(item):
                return None
            local_company = company_signal(item)
            company = local_company if local_company is not None else inherited_company
            is_denial = denial_signal(item)
            outcome: Literal["success", "policy_denied"] = "policy_denied" if is_denial else inherited_outcome
            for key in (
                "final_answer",
                "finalAnswer",
                "assistant_text",
                "assistantText",
                "message",
                "text",
                "content",
                "result",
                "output",
                "value",
                "data",
            ):
                if key not in item:
                    continue
                child = item.get(key)
                if isinstance(child, str):
                    text = safe_text(child, outcome=outcome)
                    if text is not None:
                        if ("SMOKE_POLICY_DENIED" in text or "SMOKE_POLICY_ALLOWED" in text) and company is None:
                            company = False
                        return WorkspaceAssistantCandidate(
                            text=text,
                            company_data_used=company,
                            outcome="policy_denied" if "SMOKE_POLICY_DENIED" in text else outcome,
                        )
                candidate = extract(child, company, outcome)
                if candidate is not None:
                    return merge_company(company, candidate, outcome)
            error = item.get("error")
            if isinstance(error, dict):
                for key in ("message", "detail"):
                    error_value = error.get(key)
                    if isinstance(error_value, str):
                        text = safe_text(error_value, outcome=outcome)
                        if text is not None:
                            return WorkspaceAssistantCandidate(
                                text=text,
                                company_data_used=company if company is not None else False,
                                outcome="policy_denied" if "SMOKE_POLICY_DENIED" in text else outcome,
                            )
                    candidate = extract(error_value, company, outcome)
                    if candidate is not None:
                        return WorkspaceAssistantCandidate(
                            text=candidate.text,
                            company_data_used=candidate.company_data_used
                            if candidate.company_data_used is not None
                            else company,
                            outcome="policy_denied" if outcome == "policy_denied" else candidate.outcome,
                            source=candidate.source,
                        )
            for key in ("content_blocks", "contentBlocks", "contents", "outputs", "results", "build_data"):
                candidate = extract(item.get(key), company, outcome)
                if candidate is not None:
                    return merge_company(company, candidate, outcome)
            return None

        return extract(value)

    @staticmethod
    def _collect_safe_workspace_visible_candidates(value: Any, candidates: list[str]) -> None:
        if isinstance(value, str):
            if value.strip():
                candidates.append(value)
            return
        if isinstance(value, list):
            for item in value:
                WorkspaceRunService._collect_safe_workspace_visible_candidates(item, candidates)
            return
        if not isinstance(value, dict):
            text_attr = getattr(value, "text", None)
            if isinstance(text_attr, str) and text_attr.strip():
                candidates.append(text_attr)
            data_attr = getattr(value, "data", None)
            if data_attr is not None:
                WorkspaceRunService._collect_safe_workspace_visible_candidates(data_attr, candidates)
            return
        if WorkspaceRunService._payload_looks_non_conversation(
            value
        ) and not WorkspaceRunService._content_block_is_output(value):
            for key in (
                "text",
                "content",
                "message",
                "result",
                "data",
                "outputs",
                "results",
                "build_data",
                "content_blocks",
                "contentBlocks",
                "contents",
            ):
                WorkspaceRunService._collect_safe_workspace_visible_candidates(value.get(key), candidates)
            output = value.get("output")
            if output is not None and not WorkspaceRunService._payload_marked_raw_debug_internal(value):
                WorkspaceRunService._collect_safe_workspace_visible_candidates(output, candidates)
            return
        content_blocks_value = value.get("content_blocks") or value.get("contentBlocks") or value.get("contents")
        content_blocks_text = WorkspaceRunService._extract_renderable_content_blocks_text(content_blocks_value)
        if content_blocks_text:
            candidates.append(content_blocks_text)
        elif content_blocks_value is not None:
            WorkspaceRunService._collect_safe_workspace_visible_candidates(content_blocks_value, candidates)
        for key in ("text", "result", "output", "message", "value", "data", "outputs", "results", "build_data"):
            child = value.get(key)
            if child is not None and not (
                key == "output" and WorkspaceRunService._payload_marked_raw_debug_internal(value)
            ):
                WorkspaceRunService._collect_safe_workspace_visible_candidates(child, candidates)

    @staticmethod
    def _payload_marked_raw_debug_internal(value: dict[str, Any]) -> bool:
        marker_values = [
            str(value.get(key) or "") for key in ("type", "category", "title", "name", "visibility", "mode")
        ]
        header = value.get("header")
        if isinstance(header, dict):
            marker_values.extend(str(header.get(key) or "") for key in ("title", "name", "label"))
        marker = " ".join(marker_values).lower()
        return any(token in marker for token in ("raw", "debug", "internal"))

    @staticmethod
    def _content_block_is_output(value: dict[str, Any]) -> bool:
        header = value.get("header")
        title = header.get("title") if isinstance(header, dict) else value.get("title")
        block_type = str(value.get("type") or "").lower()
        return isinstance(title, str) and title.strip().lower() == "output" and block_type in {"", "text"}

    @staticmethod
    def _safe_workspace_visible_text_can_be_visible(text: str) -> bool:
        return WorkspaceRunService._safe_vertex_text_can_be_visible(text)

    @staticmethod
    def _extract_renderable_message_text(value: Any) -> str | None:
        """Extract only user-visible assistant text from safe message-like fields."""
        if isinstance(value, str):
            return value if value.strip() else None
        if not isinstance(value, dict):
            return None

        if WorkspaceRunService._payload_has_non_conversation_marker(value):
            return WorkspaceRunService._extract_renderable_content_blocks_text(
                value.get("content_blocks") or value.get("contentBlocks")
            )

        content_blocks_text = WorkspaceRunService._extract_renderable_content_blocks_text(
            value.get("content_blocks") or value.get("contentBlocks")
        )
        if content_blocks_text:
            return content_blocks_text

        for key in ("text", "result", "output", "delta", "chunk"):
            field_value = value.get(key)
            if isinstance(field_value, str) and field_value.strip():
                return WorkspaceRunService._redact_renderable_text_field(key, field_value)
            if isinstance(field_value, dict) and not WorkspaceRunService._payload_looks_non_conversation(field_value):
                nested = WorkspaceRunService._extract_renderable_message_text(field_value)
                if not nested:
                    message_value = field_value.get("message")
                    if isinstance(message_value, dict) and not WorkspaceRunService._payload_looks_non_conversation(
                        message_value
                    ):
                        nested = WorkspaceRunService._extract_renderable_message_text(message_value)
                if nested:
                    return nested

        data = value.get("data")
        if (
            isinstance(data, dict)
            and not WorkspaceRunService._payload_looks_non_conversation(data)
            and not WorkspaceRunService._payload_marked_raw_debug_internal(data)
        ):
            for key in ("result", "output"):
                field_value = data.get(key)
                if isinstance(field_value, str) and field_value.strip():
                    return WorkspaceRunService._redact_renderable_text_field(key, field_value)

        if WorkspaceRunService._payload_looks_non_conversation(value):
            return WorkspaceRunService._extract_renderable_content_blocks_text(
                value.get("content_blocks") or value.get("contentBlocks")
            )

        content_value = value.get("content")
        if isinstance(content_value, str) and content_value.strip():
            return WorkspaceRunService._redact_renderable_text_field("content", content_value)
        if isinstance(content_value, dict) and not WorkspaceRunService._payload_looks_non_conversation(content_value):
            nested = WorkspaceRunService._extract_renderable_message_text(content_value)
            if nested:
                return nested

        message_value = value.get("message")
        if isinstance(message_value, str) and message_value.strip():
            return WorkspaceRunService._redact_renderable_text_field("message", message_value)
        if (
            isinstance(message_value, dict)
            and WorkspaceRunService._build_data_looks_assistant_authored(value)
            and not WorkspaceRunService._payload_looks_non_conversation(message_value)
        ):
            nested = WorkspaceRunService._extract_renderable_message_text(message_value)
            if nested:
                return nested

        if isinstance(data, dict):
            if WorkspaceRunService._payload_looks_non_conversation(data):
                return None
            for key in ("result", "output"):
                field_value = data.get(key)
                if isinstance(field_value, dict) and not WorkspaceRunService._payload_looks_non_conversation(
                    field_value
                ):
                    nested = WorkspaceRunService._extract_renderable_message_text(field_value)
                    if not nested:
                        message_value = field_value.get("message")
                        if isinstance(message_value, dict) and not WorkspaceRunService._payload_looks_non_conversation(
                            message_value
                        ):
                            nested = WorkspaceRunService._extract_renderable_message_text(message_value)
                    if nested:
                        return nested
            nested = WorkspaceRunService._extract_renderable_message_text(data)
            if nested:
                return nested

        safe_workspace_visible_text = WorkspaceRunService._extract_safe_workspace_visible_output(value)
        if safe_workspace_visible_text:
            return safe_workspace_visible_text
        return None

    @staticmethod
    def _extract_renderable_result_output_text(value: dict[str, Any]) -> str | None:
        for key in ("result", "output"):
            field_value = value.get(key)
            if isinstance(field_value, str) and field_value.strip():
                return WorkspaceRunService._redact_renderable_text_field(key, field_value)
            if isinstance(field_value, dict) and not WorkspaceRunService._payload_looks_non_conversation(field_value):
                nested = WorkspaceRunService._extract_renderable_message_text(field_value)
                if not nested:
                    message_value = field_value.get("message")
                    if isinstance(message_value, dict) and not WorkspaceRunService._payload_looks_non_conversation(
                        message_value
                    ):
                        nested = WorkspaceRunService._extract_renderable_message_text(message_value)
                if nested:
                    return nested
        return None

    @staticmethod
    def _redact_renderable_text_field(key: str, text: str) -> str:
        """Run renderable build text through the workspace event redaction path before exposing it."""
        redacted = redact_workspace_event_payload({key: text})
        if isinstance(redacted, dict) and isinstance(redacted.get(key), str):
            return redacted[key]
        return text

    @staticmethod
    def _build_data_looks_assistant_authored(value: dict[str, Any]) -> bool:
        for key in ("actor", "sender", "sender_name", "senderName", "role"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip().lower() in {"assistant", "ai", "machine"}:
                return True
        return False

    @staticmethod
    def _extract_renderable_content_blocks_text(value: Any) -> str | None:
        if not isinstance(value, list):
            return None
        texts: list[str] = []
        for block in value:
            if not isinstance(block, dict) or WorkspaceRunService._payload_looks_non_conversation(block):
                continue
            for key in ("text", "content", "markdown", "value"):
                field_value = block.get(key)
                if isinstance(field_value, str) and field_value.strip():
                    texts.append(field_value)
            contents = block.get("contents")
            if isinstance(contents, list):
                nested = WorkspaceRunService._extract_renderable_content_blocks_text(contents)
                if nested:
                    texts.append(nested)
            for key in ("content", "message", "data"):
                nested_value = block.get(key)
                if isinstance(nested_value, dict):
                    nested = WorkspaceRunService._extract_renderable_message_text(nested_value)
                    if nested:
                        texts.append(nested)
        joined = "\n".join(text.strip() for text in texts if text.strip())
        return joined or None

    @staticmethod
    def _payload_has_non_conversation_marker(value: dict[str, Any]) -> bool:
        marker_candidates = [
            value.get("type"),
            value.get("category"),
            value.get("title"),
            value.get("name"),
            value.get("role"),
        ]
        header = value.get("header")
        if isinstance(header, dict):
            marker_candidates.append(header.get("title"))
        normalized = {
            WorkspaceRunService._normalize_non_conversation_marker(candidate)
            for candidate in marker_candidates
            if isinstance(candidate, str)
        }
        if normalized & _NON_CONVERSATION_MESSAGE_MARKERS:
            return True
        return any(marker in normalized for marker in ("reasoning", "chain of thought", "chain-of-thought"))

    @staticmethod
    def _payload_looks_non_conversation(value: dict[str, Any]) -> bool:
        if WorkspaceRunService._payload_has_non_conversation_marker(value):
            return True
        return any(
            sensitive in _normalize_sensitive_key(str(key))
            for key in value
            for sensitive in ("rawtoolinput", "rawtooloutput", "rawpayload", "reasoning", "chainofthought")
        )

    @staticmethod
    async def _append_raw_build_trace_event(
        session: AsyncSession,
        run: WorkspaceRun,
        *,
        source_event: str,
        payload: dict[str, Any],
        summary: str,
    ) -> WorkspaceRunEvent:
        event = WorkspaceRunEvent(
            run_id=run.id,
            sequence=await WorkspaceRunService._next_event_sequence(session, run.id),
            event_type="trace.event.created",
            actor="system",
            summary=summary,
            payload_json=redact_workspace_event_payload(
                {"level": "debug", "source_event": source_event, "raw_event": payload}
            ),
        )
        session.add(event)
        await session.commit()
        await session.refresh(event)
        return event

    @staticmethod
    def _build_message_delta_envelope(run: WorkspaceRun, data: Any) -> dict[str, Any] | None:
        delta = WorkspaceRunService._extract_text_delta(data)
        if delta is None:
            return None
        data_dict = data if isinstance(data, dict) else {}
        return {
            "event": "message.delta",
            "run_id": str(run.id),
            "timestamp": _utc_isoformat(),
            "payload": {
                "delta": delta,
                "message_id": str(
                    data_dict.get("id") or data_dict.get("message_id") or data_dict.get("messageId") or ""
                ),
            },
        }

    @staticmethod
    def _build_message_removed_envelope(run: WorkspaceRun, data: dict[str, Any]) -> dict[str, Any]:
        return {
            "event": "message.removed",
            "run_id": str(run.id),
            "timestamp": _utc_isoformat(),
            "payload": WorkspaceRunService._sanitize_public_metadata(redact_workspace_event_payload(data)),
        }

    @staticmethod
    def _build_workspace_error_envelope(run: WorkspaceRun, data: dict[str, Any]) -> dict[str, Any]:
        return {
            "event": "workspace.error",
            "run_id": str(run.id),
            "timestamp": _utc_isoformat(),
            "payload": WorkspaceRunService._sanitize_public_metadata(redact_workspace_event_payload(data)),
        }

    @staticmethod
    async def attach_run_file(
        session: AsyncSession,
        current_user: User,
        run_id: UUID,
        upload_file: UploadFile,
        purpose: str | None,
        evidence_scope_id: UUID | None,
    ) -> WorkspaceRunAttachmentRead:
        """Persist an uploaded file and attach it to an accessible workspace run."""
        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        from langflow.services.deps import get_settings_service, get_storage_service

        settings_service = get_settings_service()
        max_file_size_upload = settings_service.settings.max_file_size_upload
        if upload_file.size is not None and upload_file.size > max_file_size_upload * 1024 * 1024:
            raise HTTPException(
                status_code=413,
                detail=f"File size is larger than the maximum file size {max_file_size_upload}MB.",
            )

        file_content = await upload_file.read()
        if len(file_content) > max_file_size_upload * 1024 * 1024:
            raise HTTPException(
                status_code=413,
                detail=f"File size is larger than the maximum file size {max_file_size_upload}MB.",
            )

        storage_service = get_storage_service()
        storage_result = await WorkspaceAttachmentStorageAdapter(storage_service).save_attachment(
            flow_id=run.flow_id,
            run_id=run.id,
            filename=upload_file.filename,
            content=file_content,
        )
        safe_filename = storage_result.metadata["original_filename"]
        attachment = WorkspaceRunAttachment(
            run_id=run.id,
            name=safe_filename,
            content_type=upload_file.content_type,
            uri=storage_result.uri,
            metadata_json={
                "size_bytes": len(file_content),
                "purpose": purpose,
                "evidence_scope_id": str(evidence_scope_id) if evidence_scope_id else None,
                "storage": storage_result.metadata,
            },
        )
        run.updated_at = datetime.now(timezone.utc)
        session.add(run)
        session.add(attachment)
        await session.commit()
        await session.refresh(attachment)
        return WorkspaceRunService._build_attachment_read(attachment)

    @staticmethod
    async def attach_shared_flow_file(
        session: AsyncSession,
        current_user: User,
        source_flow_id: UUID,
        upload_file: UploadFile,
        purpose: str | None,  # noqa: ARG004 - reserved for future shared attachment metadata parity
        evidence_scope_id: UUID | None,  # noqa: ARG004 - reserved for future scoped evidence metadata parity
    ) -> WorkspaceRunAttachmentRead:
        """Persist an uploaded shared-workspace file without creating a run audit row."""
        virtual_flow_id = await WorkspaceRunService._shared_workspace_flow_id_for_source(
            session, current_user, source_flow_id
        )
        from langflow.services.deps import get_settings_service, get_storage_service

        settings_service = get_settings_service()
        max_file_size_upload = settings_service.settings.max_file_size_upload
        if upload_file.size is not None and upload_file.size > max_file_size_upload * 1024 * 1024:
            raise HTTPException(
                status_code=413,
                detail=f"File size is larger than the maximum file size {max_file_size_upload}MB.",
            )

        file_content = await upload_file.read()
        if len(file_content) > max_file_size_upload * 1024 * 1024:
            raise HTTPException(
                status_code=413,
                detail=f"File size is larger than the maximum file size {max_file_size_upload}MB.",
            )

        storage_result = await WorkspaceAttachmentStorageAdapter(get_storage_service()).save_attachment(
            flow_id=virtual_flow_id,
            filename=upload_file.filename,
            content=file_content,
        )
        safe_filename = storage_result.metadata["original_filename"]
        now = datetime.now(timezone.utc)
        return WorkspaceRunAttachmentRead(
            id=uuid4(),
            filename=safe_filename,
            mime_type=upload_file.content_type,
            size_bytes=len(file_content),
            created_at=now,
            uri=storage_result.uri,
            file_path=storage_result.uri,
        )

    @staticmethod
    async def stream_run_events_response(
        session: AsyncSession,
        current_user: User,
        run_id: UUID,
    ) -> EventSourceResponse:
        """Return an SSE response after verifying the user can run-access the workspace run."""
        run = await WorkspaceRunService.verify_accessible_run_access(
            session, current_user, run_id, require_run_ownership=True
        )
        return EventSourceResponse(
            WorkspaceRunService.stream_run_events(session=session, run=run),
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @staticmethod
    async def stream_run_events(
        session: AsyncSession,
        run: WorkspaceRun,
    ) -> AsyncIterator[dict[str, str]]:
        """Yield redacted SSE envelopes for the initial run snapshot and persisted run events."""
        yield _workspace_sse_payload(WorkspaceRunService._build_run_created_stream_envelope(run))

        events = (
            await session.exec(
                select(WorkspaceRunEvent)
                .where(WorkspaceRunEvent.run_id == run.id)
                .order_by(WorkspaceRunEvent.sequence, WorkspaceRunEvent.created_at)
            )
        ).all()
        for event in events:
            normalized_event = _normalize_workspace_stream_event_name(event.event_type)
            if normalized_event == "session.renamed":
                if not WorkspaceRunService._should_replay_session_renamed_event(run, event):
                    continue
                envelope = WorkspaceRunService._build_session_renamed_stream_envelope(run, event)
            else:
                envelope = WorkspaceRunService._build_run_event_stream_envelope(event)
            yield _workspace_sse_payload(envelope)

    @staticmethod
    def _build_run_created_stream_envelope(run: WorkspaceRun) -> dict[str, Any]:
        return {
            "event": "run.created",
            "run_id": str(run.id),
            "timestamp": _utc_isoformat(run.created_at),
            "payload": {
                "id": str(run.id),
                "flow_id": str(run.flow_id),
                "session_id": run.session_id,
                "trace_id": str(run.trace_id) if run.trace_id else None,
                "title": run.title,
                "status": run.status.value if isinstance(run.status, WorkspaceRunStatus) else str(run.status),
                "tenant_id": run.tenant_id,
                "environment": run.environment,
                "scope": run.scope,
                "created_by": str(run.created_by) if run.created_by else None,
                "parent_run_id": str(run.parent_run_id) if run.parent_run_id else None,
                "created_at": _utc_isoformat(run.created_at),
                "updated_at": _utc_isoformat(run.updated_at),
                "started_at": _utc_isoformat(run.started_at) if run.started_at else None,
                "completed_at": _utc_isoformat(run.completed_at) if run.completed_at else None,
                "failed_at": _utc_isoformat(run.failed_at) if run.failed_at else None,
                "metadata": WorkspaceRunService._sanitize_public_metadata(
                    redact_workspace_event_payload(run.metadata_json or {})
                ),
            },
        }

    @staticmethod
    def _build_run_event_stream_envelope(event: WorkspaceRunEvent) -> dict[str, Any]:
        normalized_event = _normalize_workspace_stream_event_name(event.event_type)
        payload = {
            "id": str(event.id),
            "sequence": event.sequence,
            "event_type": event.event_type,
            "actor": event.actor,
            "summary": event.summary,
            "payload": WorkspaceRunService._canonical_runtime_event_payload(event.payload_json or {}),
        }
        if normalized_event == "trace.event.created" and event.event_type not in _SUPPORTED_WORKSPACE_STREAM_EVENTS:
            payload["original_event"] = event.event_type
        return {
            "event": normalized_event,
            "run_id": str(event.run_id),
            "timestamp": _utc_isoformat(event.created_at),
            "payload": payload,
        }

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
        metrics: list[WorkspaceOpsMetric],
        *,
        pending_approval_count: int,
        event_count: int,
        notification_attention_count: int,
    ) -> WorkspaceRunDisplayInfo:
        """Build frontend-oriented display metadata without requiring raw child payloads."""
        stage_summary = WorkspaceRunService._build_stage_summary(stages)
        completed_count = stage_summary.get("DONE", 0)
        total_count = len(stages)
        agent_path = WorkspaceRunService._metadata_text(run.metadata_json, "agent_path", "agentPath")

        return WorkspaceRunDisplayInfo(
            environment_chip_text=run.environment or "—",
            scope_chip_text=run.scope or "—",
            scope_locked=WorkspaceRunService._metadata_bool(run.metadata_json, "scope_locked", "scopeLocked"),
            tenant_chip_text=run.tenant_id or "—",
            top_bar_title=run.title or "Untitled run",
            status_text=run.status,
            progress_letters=[stage.label[:1].upper() for stage in stages if stage.label],
            metrics_text=WorkspaceRunService._build_metrics_text(
                metrics=metrics,
                event_count=event_count,
                completed_count=completed_count,
                total_count=total_count,
                started_at=run.started_at,
                completed_at=run.completed_at,
            ),
            approvals_text=f"{pending_approval_count} pending" if pending_approval_count else "—",
            notification_attention_count=notification_attention_count,
            run_header_chip_values={
                "runId": WorkspaceRunService._format_run_display_id(run.id),
                "path": agent_path,
            },
        )

    @staticmethod
    def _metadata_optional_text(metadata: dict[str, Any] | None, *keys: str) -> str | None:
        """Return an optional allowlisted metadata string without substituting display placeholders."""
        if not metadata:
            return None
        for key in keys:
            value = metadata.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return None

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
    def _metadata_uuid(metadata: dict[str, Any] | None, *keys: str) -> UUID | None:
        """Return a UUID value from trusted server-written run metadata."""
        if not metadata:
            return None
        for key in keys:
            value = metadata.get(key)
            if isinstance(value, UUID):
                return value
            if isinstance(value, str):
                try:
                    return UUID(value)
                except ValueError:
                    return None
        return None

    @staticmethod
    def _shared_source_flow_id_from_metadata(metadata: dict[str, Any] | None) -> UUID:
        """Return the source flow UUID only from well-formed shared-run metadata.

        The service writes ``source_flow_id`` for shared workspace runs, while
        older/front-end shapes may use ``sourceFlowId``. Treat missing, invalid,
        or conflicting values as not found so malformed or forged shared-run
        rows do not leak existence through PATCH/read authorization.
        """
        if not metadata:
            raise _run_not_found()

        parsed_source_flow_ids: list[UUID] = []
        for key in ("source_flow_id", "sourceFlowId"):
            if key not in metadata:
                continue
            value = metadata[key]
            if isinstance(value, UUID):
                parsed_source_flow_ids.append(value)
                continue
            if isinstance(value, str):
                try:
                    parsed_source_flow_ids.append(UUID(value))
                except ValueError as exc:
                    raise _run_not_found() from exc
                continue
            raise _run_not_found()

        has_conflicting_ids = any(source_id != parsed_source_flow_ids[0] for source_id in parsed_source_flow_ids)
        if not parsed_source_flow_ids or has_conflicting_ids:
            raise _run_not_found()
        return parsed_source_flow_ids[0]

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
            "rawpromptmetadata",
            "rawoutputmetadata",
            "reasoning",
            "secret",
            "secrets",
            "systemprompt",
            "thoughts",
            "token",
            "tokens",
            "toolpayload",
            "privateprompt",
            "hiddenprompt",
            "chainofthought",
            "rawtoolpayload",
            "rawtoolinput",
            "rawtoolinputs",
            "rawtooloutput",
            "rawtooloutputs",
            "toolinput",
            "toolinputs",
            "tooloutput",
            "tooloutputs",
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
    def _metric_value(metrics: list[WorkspaceOpsMetric], *names: str, fallback: str = "—") -> str:
        wanted = {name.lower() for name in names}
        for metric in metrics:
            if metric.name.lower() in wanted:
                return f"{metric.value:g}{f' {metric.unit}' if metric.unit else ''}"
        return fallback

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
            "events": WorkspaceRunService._metric_value(metrics, *_EVENT_COUNT_METRIC_NAMES, fallback=str(event_count)),
            "p95": WorkspaceRunService._metric_value(metrics, *_P95_METRIC_NAMES),
            "tokens": WorkspaceRunService._metric_value(metrics, *_TOKEN_METRIC_NAMES),
            "cost": WorkspaceRunService._metric_value(metrics, *_COST_METRIC_NAMES),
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
