import type {
  AgentWorkspaceRun,
  ApprovalAction,
  InspectorSectionMap,
  InspectorSessionState,
  WorkspaceTab,
} from "../contracts/agentWorkspaceRun";

export type InspectorActionState = {
  sessionState?: InspectorSessionState;
  approval?: Partial<Record<ApprovalAction, boolean>> & {
    error?: Error | string | null;
  };
  memory?: {
    isRollingBack?: boolean;
    rollingBackMemoryEntryId?: string | null;
    isExporting?: boolean;
    error?: Error | string | null;
  };
  trace?: {
    enabled?: boolean;
    sessionState?: InspectorSessionState;
    error?: Error | string | null;
  };
  ops?: {
    error?: Error | string | null;
  };
};

const isWarningGuardrailStatus = (status: string): boolean =>
  status === "warn" || status === "warning" || status === "failed";

const isWarningEventLevel = (level: string): boolean =>
  level === "warning" || level === "error";

const isWarningOpsStatus = (status: string): boolean =>
  status === "warning" || status === "failed";

const STALE_FRESHNESS_STATUSES = new Set(["expired", "outdated", "stale"]);

const isStaleFreshnessStatus = (status?: string): boolean =>
  status !== undefined &&
  STALE_FRESHNESS_STATUSES.has(status.trim().toLowerCase());

const hasSectionError = (
  section: InspectorSectionMap[keyof InspectorSectionMap],
) => Boolean(section?.error);

const hasNonEmptyString = (value: unknown): boolean =>
  typeof value === "string" && value.trim().length > 0;

const isRestrictedOrRedactedValue = (value: unknown): boolean =>
  value === true ||
  (typeof value === "string" &&
    ["redacted", "restricted", "sensitive", "masked"].includes(
      value.trim().toLowerCase(),
    ));

const isRestrictedOrRedactedRecord = (value: unknown): boolean => {
  if (typeof value !== "object" || value === null) {
    return false;
  }

  const record = value as Record<string, unknown>;
  const metadata =
    typeof record.metadata === "object" && record.metadata !== null
      ? (record.metadata as Record<string, unknown>)
      : undefined;

  return [
    record.redacted,
    record.nameRedacted,
    record.isRedacted,
    record.restricted,
    record.isRestricted,
    record.sensitive,
    record.containsPii,
    record.access,
    record.visibility,
    record.classification,
    record.status,
    metadata?.redacted,
    metadata?.nameRedacted,
    metadata?.isRedacted,
    metadata?.restricted,
    metadata?.isRestricted,
    metadata?.sensitive,
    metadata?.containsPii,
    metadata?.access,
    metadata?.visibility,
    metadata?.classification,
    metadata?.status,
  ].some(isRestrictedOrRedactedValue);
};

const hasUnavailableMarker = (value: unknown): boolean => {
  if (typeof value !== "object" || value === null) {
    return false;
  }

  const record = value as Record<string, unknown>;
  const metadata =
    typeof record.metadata === "object" && record.metadata !== null
      ? (record.metadata as Record<string, unknown>)
      : undefined;
  const payload =
    typeof record.payload === "object" && record.payload !== null
      ? (record.payload as Record<string, unknown>)
      : undefined;

  return [
    record.unavailable,
    record.dataUnavailable,
    record.unexpectedUnavailable,
    metadata?.unavailable,
    metadata?.dataUnavailable,
    metadata?.unexpectedUnavailable,
    payload?.unavailable,
    payload?.dataUnavailable,
    payload?.unexpectedUnavailable,
  ].some((flag) => flag === true);
};

const getNormalizedTraceDetail = (sections: InspectorSectionMap) =>
  sections.traceDetail?.data ?? sections.trace.data?.detail;

const isPersistedInspectorSession = (state?: InspectorSessionState): boolean =>
  state === "persisted-run";

const getInspectorSessionState = (
  actionState: InspectorActionState,
): InspectorSessionState | undefined =>
  actionState.sessionState ?? actionState.trace?.sessionState;

const hasLatencySpike = (sections: InspectorSectionMap) =>
  (sections.ops.data?.summary.spikeCount ?? 0) > 0;

const hasExplicitEmptyEvidenceSources = (sections: InspectorSectionMap) =>
  sections.evidence.data !== undefined &&
  !sections.evidence.isLoading &&
  !sections.evidence.error &&
  sections.evidence.data.sourceRows.length === 0;

const hasStaleEvidenceFreshness = (sections: InspectorSectionMap) => {
  const evidenceData = sections.evidence.data;

  return (
    isStaleFreshnessStatus(evidenceData?.freshnessStatus) ||
    (evidenceData?.sourceRows ?? []).some((source) =>
      isStaleFreshnessStatus(source.freshnessStatus),
    ) ||
    (evidenceData?.freshnessItems ?? []).some((item) =>
      isStaleFreshnessStatus(item.freshnessStatus),
    )
  );
};

const hasTraceContent = (sections: InspectorSectionMap) => {
  const traceDetail = getNormalizedTraceDetail(sections);
  const traceSummary =
    sections.traceSummary?.data ?? sections.trace.data?.summary;

  return (
    (traceDetail?.rawEvents ?? []).length > 0 ||
    (traceDetail?.retryGroups ?? []).length > 0 ||
    (traceDetail?.lanes ?? []).length > 0 ||
    (traceDetail?.segments ?? []).length > 0 ||
    (traceSummary?.timeline ?? []).length > 0 ||
    (traceSummary?.handoffRows ?? []).length > 0
  );
};

const isCompletedRunMissingTrace = (
  run: AgentWorkspaceRun,
  sections: InspectorSectionMap,
) =>
  run.status === "COMPLETED" &&
  (sections.trace.data !== undefined ||
    sections.traceSummary?.data !== undefined ||
    sections.traceDetail?.data !== undefined) &&
  !sections.trace.isLoading &&
  !sections.traceSummary?.isLoading &&
  !sections.traceDetail?.isLoading &&
  !hasSectionError(sections.trace) &&
  !hasSectionError(sections.traceSummary) &&
  !hasSectionError(sections.traceDetail) &&
  !hasTraceContent(sections);

const hasAttentionWorthyMemoryRow = (row: unknown): boolean => {
  if (typeof row !== "object" || row === null) {
    return false;
  }

  const record = row as {
    redactedValue?: unknown;
    rollbackAllowed?: unknown;
    canRollback?: unknown;
  };

  return (
    record.canRollback === true ||
    record.rollbackAllowed === true ||
    hasNonEmptyString(record.redactedValue) ||
    isRestrictedOrRedactedRecord(row)
  );
};

// This must only use normalized server data and inspector action state; do not read DOM state or center-panel state.
export const computeInspectorTabDots = (
  run: AgentWorkspaceRun,
  sections: InspectorSectionMap,
  actionState: InspectorActionState = {},
): Partial<Record<WorkspaceTab, boolean>> => {
  const guardrailChecks = sections.guardrails.data?.checks ?? [];
  const guardrailEvents = sections.guardrails.data?.events ?? [];
  const evidenceData = sections.evidence.data;
  const traceDetail = getNormalizedTraceDetail(sections);
  const traceRawEvents = traceDetail?.rawEvents ?? [];
  const retryGroups = traceDetail?.retryGroups ?? [];
  const memoryLedger = sections.memory.data?.items ?? [];
  const opsEvalMetrics = sections.ops.data?.evalMetrics ?? [];
  const opsSignals = sections.ops.data?.signals ?? [];

  if (!isPersistedInspectorSession(getInspectorSessionState(actionState))) {
    return {
      guardrails: false,
      evidence: false,
      trace: false,
      memory: false,
      ops: false,
    };
  }

  return {
    ...(actionState.approval?.error ? { overview: true } : {}),
    guardrails:
      hasSectionError(sections.guardrails) ||
      guardrailChecks.some((check) => isWarningGuardrailStatus(check.status)) ||
      guardrailEvents.some((event) => isWarningGuardrailStatus(event.status)),
    evidence:
      hasSectionError(sections.evidence) ||
      hasExplicitEmptyEvidenceSources(sections) ||
      hasStaleEvidenceFreshness(sections) ||
      (evidenceData?.sourceRows ?? []).some(isRestrictedOrRedactedRecord),
    trace:
      hasSectionError(sections.trace) ||
      hasSectionError(sections.traceSummary) ||
      hasSectionError(sections.traceDetail) ||
      Boolean(actionState.trace?.error) ||
      traceRawEvents.some((event) => isWarningEventLevel(event.level)) ||
      retryGroups.length > 0 ||
      retryGroups.some(hasUnavailableMarker) ||
      traceRawEvents.some(hasUnavailableMarker) ||
      isCompletedRunMissingTrace(run, sections),
    memory:
      hasSectionError(sections.memory) ||
      memoryLedger.some(hasAttentionWorthyMemoryRow) ||
      Boolean(actionState.memory?.error),
    ops:
      hasSectionError(sections.ops) ||
      opsEvalMetrics.some((metric) => isWarningOpsStatus(metric.status)) ||
      opsSignals.some((signal) => signal.tone === "warning") ||
      Boolean(actionState.ops?.error) ||
      hasLatencySpike(sections) ||
      (sections.ops.data?.regressionWatch?.openCount ?? 0) > 0,
  };
};
