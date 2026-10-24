import type {
  WorkspaceEvidenceSourceItem,
  WorkspaceRunDetail,
  WorkspaceRunSummary,
  WorkspaceToolChoiceRead,
  WorkspaceTraceRawEvent,
  WorkspaceTraceRetryGroup,
} from "@/controllers/API/queries/workspace";
import type {
  AgentWorkspaceRun,
  ToolChoice,
  TraceRetryGroup,
} from "@/features/agent-workspace/contracts/agentWorkspaceRun";
import type { WorkspaceSidebarSessionItem } from "@/features/agent-workspace/contracts/workspaceUiTypes";

const asRecord = (value: unknown): Record<string, unknown> =>
  typeof value === "object" && value !== null
    ? (value as Record<string, unknown>)
    : {};

const asOptionalRecord = (
  value: unknown,
): Record<string, unknown> | undefined => {
  const record = asRecord(value);
  return Object.keys(record).length > 0 ? record : undefined;
};

const asString = (value: unknown, fallback = "—") =>
  typeof value === "string" && value.trim() ? value : fallback;

const asDisplayString = (value: unknown) =>
  typeof value === "string" && value.trim() ? value : undefined;

const hasDisplayString = (...values: unknown[]) =>
  values.some((value) => asDisplayString(value) !== undefined);

const isPresent = <T>(value: T | null | undefined): value is T =>
  value !== null && value !== undefined;

const asNumber = (value: unknown, fallback = 0) =>
  typeof value === "number" && Number.isFinite(value) ? value : fallback;

export const asRunStatus = (value: unknown): AgentWorkspaceRun["status"] => {
  if (
    value === "RUNNING" ||
    value === "PENDING" ||
    value === "COMPLETED" ||
    value === "FAILED" ||
    value === "BLOCKED"
  ) {
    return value;
  }
  return "PENDING";
};

const asStepStatus = (value: unknown) => {
  if (
    value === "DONE" ||
    value === "ACTIVE" ||
    value === "PENDING" ||
    value === "BLOCKED"
  ) {
    return value;
  }
  return "PENDING";
};

const formatRunTimestamp = (timestamp?: string | null) => {
  if (!timestamp) return "—";
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) return timestamp;
  return date.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
};

export const formatWorkspaceRunTimeLabel = (timestamp?: string) => {
  if (!timestamp) return "now";
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) return timestamp;
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
};

const asEvidenceSourceType = (
  value: unknown,
): AgentWorkspaceRun["evidenceSources"][number]["type"] => {
  if (
    value === "query" ||
    value === "document" ||
    value === "api" ||
    value === "table"
  ) {
    return value;
  }
  return "unknown";
};

const asTraceEventLevel = (
  value: unknown,
): AgentWorkspaceRun["traceEvents"][number]["level"] => {
  if (value === "warning" || value === "error") {
    return value;
  }
  return "info";
};

const mapWorkspaceEvidenceSourceToRunSource = (
  source: WorkspaceEvidenceSourceItem,
  index: number,
): AgentWorkspaceRun["evidenceSources"][number] => {
  // Original names for redacted sources must not be surfaced in UI strings.
  const displayName = source.nameRedacted
    ? "Redacted source"
    : asString(source.name, "Evidence source");

  return {
    id: asString(source.id, `evidence-source-${index}`),
    name: displayName,
    type: asEvidenceSourceType(source.sourceType),
    freshness: asString(source.freshness, "—"),
    confidence: asNumber(source.confidence, 0),
    freshnessScore: asNumber(source.metadata?.freshnessScore, 0),
    metadata: source.metadata,
  };
};

const mapWorkspaceTraceEvent = (
  event: WorkspaceTraceRawEvent,
  index: number,
): AgentWorkspaceRun["traceEvents"][number] | null => {
  const laneId =
    asDisplayString(event.laneId ?? event.lane ?? event.title) ?? "";
  const message =
    asDisplayString(event.message ?? event.summary ?? event.title) ?? "";

  if (!hasDisplayString(laneId, message)) {
    return null;
  }

  return {
    id: asString(event.id, `trace-event-${index}`),
    timestamp: asDisplayString(event.timestamp ?? event.time) ?? "",
    laneId,
    level: asTraceEventLevel(event.level ?? event.severity),
    message,
    payload: event.payload,
  };
};

const mapWorkspaceToolChoice = (
  choice: WorkspaceToolChoiceRead,
  index: number,
): ToolChoice | null => {
  const name = asString(choice.name, "").trim();

  if (!name) {
    return null;
  }

  return {
    id: asString(choice.id, `tool-choice-${index}`),
    name,
    reason: asString(choice.reason, "No tool rationale provided."),
    score: asNumber(choice.score, 0),
    selected: choice.selected === true,
  };
};

// Backend may return either `count` or `events`; frontend normalizes these into a display count.
const mapWorkspaceTraceRetryGroups = (
  groups: WorkspaceTraceRetryGroup[] = [],
): TraceRetryGroup[] =>
  groups.map((group, index) => ({
    id: asString(group.id, `retry-group-${index}`),
    label: asString(group.label ?? group.reason, `Retry group ${index + 1}`),
    reason: group.reason ? asString(group.reason) : undefined,
    count: asNumber(group.count, group.events?.length ?? 0),
    eventCount: group.events?.length,
  }));

export const buildWorkspaceRunShell = (
  runId: string,
  selectedSession?: WorkspaceSidebarSessionItem,
): AgentWorkspaceRun => ({
  id: runId,
  title: selectedSession?.title ?? "Workspace run",
  runDisplayId: runId,
  agentName: selectedSession?.agentName ?? "agent",
  agentPath: selectedSession?.agentName ?? "agent",
  environment: "—",
  scope: "—",
  tenant: "—",
  startedAt: "—",
  initiatedBy: "—",
  status: selectedSession?.status ?? "PENDING",
  currentStep: 0,
  totalSteps: 0,
  stages: [],
  plan: [],
  toolChoices: [],
  metrics: {
    p95Ms: 0,
    tokenCount: 0,
    costUsd: 0,
    eventCount: 0,
    retryCount: 0,
    spikeCount: 0,
    budgetUsedLabel: "—",
  },
  approval: {
    id: "approval-none",
    pendingCount: 0,
    title: "No approvals pending",
    description: "This run has no approval requests.",
    recommendedAction: "review",
  },
  uncertainty: { level: "low", confidence: 0, reasons: [] },
  evidence: {
    warehouse: "—",
    source: "—",
    freshness: "—",
    rowsScanned: "—",
    queryHash: "—",
  },
  guardrails: { passed: 0, total: 0, status: "pass" },
  trace: {
    activeTab: "timeline",
    tabs: ["timeline", "raw", "guardrails", "retries"],
    axisLabels: [],
    lanes: [],
    segments: [],
  },
  events: [],
  guardrailChecks: [],
  guardrailEvents: [],
  evidenceSources: [],
  traceEvents: [],
  memoryLedger: [],
  opsEvalMetrics: [],
  latencySamples: [],
});

const PENDING_APPROVAL_STATUSES = new Set([
  "pending",
  "blocked",
  "awaiting_review",
  "awaiting review",
]);

const asPendingApprovalCount = (value: unknown) =>
  typeof value === "number" && Number.isFinite(value) && value >= 0
    ? value
    : undefined;

const isPendingApprovalRequest = (request: Record<string, unknown>) =>
  [request.status, request.state, request.decision].some((value) => {
    if (typeof value !== "string") {
      return false;
    }

    return PENDING_APPROVAL_STATUSES.has(value.trim().toLowerCase());
  });

const getApprovalPendingCount = (
  detail: Partial<WorkspaceRunDetail>,
  approvalRecord: Record<string, unknown>,
  fallbackCount: number,
) => {
  const explicitPendingCount = asPendingApprovalCount(
    approvalRecord.pendingCount,
  );
  if (explicitPendingCount !== undefined) {
    return explicitPendingCount;
  }

  if (Array.isArray(detail.approvalRequests)) {
    return detail.approvalRequests
      .map(asRecord)
      .filter(isPendingApprovalRequest).length;
  }

  const approvalsText = detail.display?.approvalsText;
  if (typeof approvalsText === "string") {
    const leadingCount = approvalsText.trim().match(/^(\d+)\b/);
    if (leadingCount?.[1]) {
      return Number(leadingCount[1]);
    }
  }

  return fallbackCount;
};

export const mapWorkspaceRunDetail = (
  detail: WorkspaceRunSummary | WorkspaceRunDetail,
  selectedSession?: WorkspaceSidebarSessionItem,
): AgentWorkspaceRun => {
  const richDetail = detail as Partial<WorkspaceRunDetail>;
  const shell = buildWorkspaceRunShell(detail.id, selectedSession);
  const approval = asRecord(richDetail.approval);
  const uncertainty = asRecord(richDetail.uncertainty);
  const evidence = asRecord(richDetail.evidence);
  const guardrails = asRecord(richDetail.guardrails);
  const trace = asRecord(richDetail.trace);
  const metricsByName = new Map(
    (richDetail.metrics ?? []).map((metric) => [metric.name, metric.value]),
  );
  const traceRetryGroups = Array.isArray(trace.retryGroups)
    ? mapWorkspaceTraceRetryGroups(
        trace.retryGroups as WorkspaceTraceRetryGroup[],
      )
    : shell.trace.retryGroups;

  const notificationAttentionCount =
    detail.display?.notificationAttentionCount ??
    detail.display?.unreadNotificationsCount;

  return {
    ...shell,
    title: detail.title ?? shell.title,
    runDisplayId: detail.runDisplayId ?? detail.id,
    agentName:
      detail.agentName ?? selectedSession?.agentName ?? shell.agentName,
    agentPath: detail.agentPath ?? detail.agentName ?? shell.agentPath,
    environment: detail.environment ?? shell.environment,
    scope: detail.scope ?? shell.scope,
    tenant: detail.tenant ?? detail.tenantId ?? shell.tenant,
    display: detail.display
      ? {
          ...detail.display,
          notificationAttentionCount,
          pinned:
            richDetail.metadataJson?.pinned === true ||
            richDetail.metadataJson?.pinned === "true",
          scopeLocked:
            detail.display.scopeLocked ??
            (richDetail.metadataJson?.scopeLocked === true ||
              richDetail.metadataJson?.scope_locked === true),
        }
      : undefined,
    startedAt: formatRunTimestamp(richDetail.startedAt ?? detail.createdAt),
    updatedAt:
      detail.updatedAt ?? richDetail.startedAt ?? detail.createdAt ?? undefined,
    initiatedBy:
      detail.initiatedBy ?? richDetail.createdBy ?? shell.initiatedBy,
    status: asRunStatus(detail.status),
    currentStep: richDetail.currentStep ?? shell.currentStep,
    totalSteps:
      richDetail.totalSteps ?? richDetail.stages?.length ?? shell.totalSteps,
    stages: (richDetail.stages ?? []).map((stage) => ({
      id: stage.id,
      label: stage.label,
      status: asStepStatus(stage.status),
      taskLabel: stage.taskLabel,
    })),
    plan: (richDetail.plan ?? []).map((step) => ({
      id: step.id,
      index: step.index,
      label: step.label,
      status: asStepStatus(step.status),
    })),
    toolChoices: (richDetail.toolChoices ?? [])
      .map(mapWorkspaceToolChoice)
      .filter((choice): choice is ToolChoice => choice !== null),
    metrics: {
      p95Ms: asNumber(
        metricsByName.get("p95_ms") ?? metricsByName.get("p95Ms"),
        shell.metrics.p95Ms,
      ),
      tokenCount: asNumber(
        metricsByName.get("token_count") ?? metricsByName.get("tokenCount"),
        shell.metrics.tokenCount,
      ),
      costUsd: asNumber(
        metricsByName.get("cost_usd") ?? metricsByName.get("costUsd"),
        shell.metrics.costUsd,
      ),
      eventCount: asNumber(
        metricsByName.get("event_count") ??
          metricsByName.get("eventCount") ??
          richDetail.events?.length,
        shell.metrics.eventCount,
      ),
      retryCount: asNumber(
        metricsByName.get("retry_count") ?? metricsByName.get("retryCount"),
        shell.metrics.retryCount,
      ),
      spikeCount: asNumber(
        metricsByName.get("spike_count") ?? metricsByName.get("spikeCount"),
        shell.metrics.spikeCount,
      ),
      budgetUsedLabel: asString(
        metricsByName.get("budget_used_label") ??
          metricsByName.get("budgetUsedLabel"),
        shell.metrics.budgetUsedLabel,
      ),
    },
    approval: {
      id: asString(approval.id, shell.approval.id),
      pendingCount: getApprovalPendingCount(
        richDetail,
        approval,
        shell.approval.pendingCount,
      ),
      title: asString(approval.title, shell.approval.title),
      description: asString(approval.description, shell.approval.description),
      recommendedAction:
        approval.recommendedAction === "approve" ||
        approval.recommendedAction === "deny"
          ? approval.recommendedAction
          : "review",
    },
    uncertainty: {
      level:
        uncertainty.level === "medium" || uncertainty.level === "high"
          ? uncertainty.level
          : "low",
      confidence: asNumber(
        uncertainty.confidence,
        shell.uncertainty.confidence,
      ),
      reasons: Array.isArray(uncertainty.reasons)
        ? uncertainty.reasons.map(String)
        : shell.uncertainty.reasons,
    },
    evidence: {
      warehouse: asString(evidence.warehouse, shell.evidence.warehouse),
      source: asString(evidence.source, shell.evidence.source),
      freshness: asString(evidence.freshness, shell.evidence.freshness),
      rowsScanned: asString(evidence.rowsScanned, shell.evidence.rowsScanned),
      queryHash: asString(evidence.queryHash, shell.evidence.queryHash),
    },
    guardrails: {
      passed: asNumber(guardrails.passed, shell.guardrails.passed),
      total: asNumber(guardrails.total, shell.guardrails.total),
      status:
        guardrails.status === "warning" || guardrails.status === "failed"
          ? guardrails.status
          : "pass",
    },
    trace: {
      ...shell.trace,
      ...trace,
      activeTab: "timeline",
      tabs: ["timeline", "raw", "guardrails", "retries"],
      retryGroups: traceRetryGroups,
    },
    events: (richDetail.events ?? []).map((event) => ({
      id: event.id,
      timestamp: formatWorkspaceRunTimeLabel(event.timestamp),
      actor:
        event.actor === "assistant" || event.actor === "tool"
          ? event.actor
          : "user",
      summary:
        event.summary ?? event.message ?? event.eventType ?? "Workspace event",
    })),
    guardrailChecks: (richDetail.guardrailChecks ?? []).map((check, index) => {
      const metadata = asOptionalRecord(check.metadata);

      return {
        id: asString(check.id, `guardrail-check-${index}`),
        name: asString(check.name, "Guardrail check"),
        status:
          check.status === "warn" ||
          check.status === "warning" ||
          check.status === "failed"
            ? check.status
            : "pass",
        detail: asString(check.detail, "—"),
        ...(metadata ? { metadata } : {}),
      };
    }),
    guardrailEvents: (richDetail.guardrailEvents ?? []).map((event, index) => ({
      id: asString(event.id, `guardrail-event-${index}`),
      timestamp: asString(event.createdAt ?? event.timestamp, "—"),
      checkId: asString(event.checkId, "—"),
      status:
        event.status === "warning" || event.status === "failed"
          ? event.status
          : "pass",
      message: asString(event.message, "Guardrail event"),
    })),
    evidenceSources: (richDetail.evidenceSources ?? []).map(
      mapWorkspaceEvidenceSourceToRunSource,
    ),
    traceEvents: (richDetail.traceEvents ?? [])
      .map(mapWorkspaceTraceEvent)
      .filter(isPresent),
    memoryLedger: (richDetail.memoryLedger ?? []).map((item, index) => ({
      id: asString(item.id, `memory-${index}`),
      scope:
        item.scope === "tenant" || item.scope === "session"
          ? item.scope
          : "user",
      key: asString(item.key, "—"),
      value: asString(item.value, "—"),
      redactedValue: item.redactedValue,
      metadata: asRecord(item).metadata as Record<string, unknown> | undefined,
      reason: asString(item.reason, "—"),
      expiry: asString(item.expiry ?? item.expiresAt, "—"),
      expiresAt: item.expiresAt,
      rollbackAllowed: item.rollbackAllowed,
      traceEventId: item.traceEventId,
    })),
    opsEvalMetrics: (richDetail.opsEvalMetrics ?? []).map((metric, index) => ({
      id: asString(metric.id, `ops-${index}`),
      name: asString(metric.name, "metric"),
      score: asNumber(metric.score, 0),
      threshold: asNumber(metric.threshold, 0),
      status:
        metric.status === "warning" || metric.status === "failed"
          ? metric.status
          : "pass",
    })),
    latencySamples: (richDetail.latencySamples ?? []).map((sample) => ({
      timestamp: asString(sample.timestamp, "—"),
      p50Ms: asNumber(sample.p50Ms, 0),
      p95Ms: asNumber(sample.p95Ms, 0),
    })),
  };
};

export const getWorkspaceRunDetailUiSignature = (run: AgentWorkspaceRun) =>
  JSON.stringify({
    title: run.title,
    status: run.status,
    agentName: run.agentName,
    agentPath: run.agentPath,
    runDisplayId: run.runDisplayId,
    environment: run.environment,
    scope: run.scope,
    tenant: run.tenant,
    startedAt: run.startedAt,
    updatedAt: run.updatedAt,
    initiatedBy: run.initiatedBy,
    currentStep: run.currentStep,
    totalSteps: run.totalSteps,
    display: {
      topBarTitle: run.display?.topBarTitle,
      statusText: run.display?.statusText,
      environmentChipText: run.display?.environmentChipText,
      scopeChipText: run.display?.scopeChipText,
      scopeLocked: run.display?.scopeLocked,
      tenantChipText: run.display?.tenantChipText,
      progressLetters: run.display?.progressLetters,
      metricsText: run.display?.metricsText,
      approvalsText: run.display?.approvalsText,
      notificationAttentionCount:
        run.display?.notificationAttentionCount ??
        run.display?.unreadNotificationsCount,
      runHeaderChipValues: run.display?.runHeaderChipValues,
    },
    stages: run.stages.map(({ id, label, status, taskLabel }) => ({
      id,
      label,
      status,
      taskLabel,
    })),
    metrics: run.metrics,
    approval: run.approval,
    uncertainty: run.uncertainty,
    evidence: run.evidence,
    guardrails: run.guardrails,
    toolChoices: run.toolChoices.map(
      ({ id, name, reason, score, selected }) => ({
        id,
        name,
        reason,
        score,
        selected,
      }),
    ),
    guardrailChecks: run.guardrailChecks,
    evidenceSources: run.evidenceSources,
    traceEvents: run.traceEvents,
    memoryLedger: run.memoryLedger,
    opsEvalMetrics: run.opsEvalMetrics,
  });
