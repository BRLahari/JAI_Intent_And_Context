import type {
  AgentWorkspaceRun,
  ApprovalAction,
  InspectorSectionMap,
  InspectorSessionState,
  NormalizedEvidence,
  WorkspaceTab,
} from "./types";
import { normalizeFreshnessScore } from "./normalizeEvidenceSection";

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
  };
};

const WARNING_GUARDRAIL_STATUSES = new Set(["warn", "warning", "failed"]);
const WARNING_EVENT_LEVELS = new Set(["warning", "error"]);
const WARNING_OPS_STATUSES = new Set(["warning", "failed"]);
const LOW_CONFIDENCE_THRESHOLD = 0.5;
const STALE_FRESHNESS_SCORE_THRESHOLD = 80;
const STALE_FRESHNESS_STATUSES = new Set([
  "stale",
  "expired",
  "outdated",
  "old",
]);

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

const isNumericValue = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value);

const isLowConfidenceValue = (value: unknown): boolean =>
  isNumericValue(value) && value < LOW_CONFIDENCE_THRESHOLD;

const isStaleFreshnessScore = (value: unknown): boolean => {
  const freshnessScore = normalizeFreshnessScore(value);

  return (
    isNumericValue(freshnessScore) &&
    freshnessScore < STALE_FRESHNESS_SCORE_THRESHOLD
  );
};

const isStaleFreshnessStatus = (value: unknown): boolean =>
  typeof value === "string" &&
  STALE_FRESHNESS_STATUSES.has(value.trim().toLowerCase());

const hasNoNormalizedEvidenceSources = (
  evidenceData: NormalizedEvidence | undefined,
): boolean =>
  evidenceData !== undefined && evidenceData.sourceRows.length === 0;

const hasLowEvidenceConfidence = (
  evidenceData: NormalizedEvidence | undefined,
): boolean =>
  isLowConfidenceValue(evidenceData?.confidence) ||
  (evidenceData?.sourceRows ?? []).some((source) =>
    isLowConfidenceValue(source.confidence),
  );

const hasStaleEvidenceFreshness = (
  evidenceData: NormalizedEvidence | undefined,
): boolean =>
  isStaleFreshnessStatus(evidenceData?.freshnessStatus) ||
  (evidenceData?.sourceRows ?? []).some(
    (source) =>
      isStaleFreshnessStatus(source.freshnessStatus) ||
      isStaleFreshnessScore(source.freshnessScore),
  ) ||
  (evidenceData?.freshnessItems ?? []).some(
    (item) =>
      isStaleFreshnessStatus(item.freshnessStatus) ||
      isStaleFreshnessScore(item.freshnessScore),
  );

const hasRestrictedOrRedactedEvidenceSource = (
  evidenceData: NormalizedEvidence | undefined,
): boolean =>
  (evidenceData?.sourceRows ?? []).some(isRestrictedOrRedactedRecord);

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

const getNormalizedTraceSummary = (sections: InspectorSectionMap) =>
  sections.traceSummary?.data ?? sections.trace.data?.summary;

const getNormalizedTraceDetail = (sections: InspectorSectionMap) =>
  sections.traceDetail?.data ?? sections.trace.data?.detail;

const hasAggregateFallbackTraceEvents = (
  sections: InspectorSectionMap,
): boolean => (sections.trace.data?.traceEvents ?? []).length > 0;

const hasDetailTraceGeometry = (sections: InspectorSectionMap): boolean => {
  const traceDetail = getNormalizedTraceDetail(sections);

  return (
    (traceDetail?.lanes ?? sections.trace.data?.trace?.lanes ?? []).length >
      0 ||
    (traceDetail?.segments ?? sections.trace.data?.trace?.segments ?? [])
      .length > 0
  );
};

const hasCompletedPersistedRunWithoutTraceData = (
  run: AgentWorkspaceRun,
  sections: InspectorSectionMap,
): boolean => {
  if (run.status !== "COMPLETED") {
    return false;
  }

  const traceSummary = getNormalizedTraceSummary(sections);
  const traceDetail = getNormalizedTraceDetail(sections);

  return (
    (traceSummary?.timeline ?? []).length === 0 &&
    (traceDetail?.rawEvents ?? []).length === 0 &&
    !hasDetailTraceGeometry(sections) &&
    !hasAggregateFallbackTraceEvents(sections)
  );
};

const isPersistedInspectorSession = (state?: InspectorSessionState): boolean =>
  state === "persisted-run";

const getInspectorSessionState = (
  actionState: InspectorActionState,
): InspectorSessionState | undefined =>
  actionState.sessionState ?? actionState.trace?.sessionState;

const hasTraceAttempted = (sections: InspectorSectionMap): boolean =>
  sections.trace.data !== undefined ||
  sections.traceSummary?.data !== undefined ||
  sections.traceDetail?.data !== undefined ||
  Boolean(
    sections.trace.error ||
      sections.traceSummary?.error ||
      sections.traceDetail?.error,
  );

const hasLatencySpike = (
  run: AgentWorkspaceRun,
  sections: InspectorSectionMap,
) => (sections.ops.data?.summary.spikeCount ?? run.metrics.spikeCount) > 0;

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
  const guardrailChecks =
    sections.guardrails.data?.checks ?? run.guardrailChecks;
  const guardrailEvents =
    sections.guardrails.data?.events ?? run.guardrailEvents;
  const evidenceData = sections.evidence.data;
  const traceDetail = getNormalizedTraceDetail(sections);
  const traceRawEvents = traceDetail?.rawEvents ?? [];
  const retryGroups = traceDetail?.retryGroups ?? [];
  const memoryLedger = sections.memory.data?.items ?? run.memoryLedger;
  const opsEvalMetrics = sections.ops.data?.evalMetrics ?? run.opsEvalMetrics;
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

  const traceAttempted = hasTraceAttempted(sections);

  return {
    guardrails:
      hasSectionError(sections.guardrails) ||
      guardrailChecks.some((check) =>
        WARNING_GUARDRAIL_STATUSES.has(check.status),
      ) ||
      guardrailEvents.some((event) =>
        WARNING_GUARDRAIL_STATUSES.has(event.status),
      ),
    evidence:
      hasSectionError(sections.evidence) ||
      hasNoNormalizedEvidenceSources(evidenceData) ||
      hasLowEvidenceConfidence(evidenceData) ||
      hasStaleEvidenceFreshness(evidenceData) ||
      hasRestrictedOrRedactedEvidenceSource(evidenceData),
    trace:
      hasSectionError(sections.trace) ||
      hasSectionError(sections.traceSummary) ||
      hasSectionError(sections.traceDetail) ||
      traceRawEvents.some((event) => WARNING_EVENT_LEVELS.has(event.level)) ||
      retryGroups.length > 0 ||
      retryGroups.some(hasUnavailableMarker) ||
      traceRawEvents.some(hasUnavailableMarker) ||
      (traceAttempted &&
        hasCompletedPersistedRunWithoutTraceData(run, sections)),
    memory:
      hasSectionError(sections.memory) ||
      memoryLedger.some(hasAttentionWorthyMemoryRow) ||
      Boolean(actionState.memory?.error),
    ops:
      hasSectionError(sections.ops) ||
      opsEvalMetrics.some((metric) =>
        WARNING_OPS_STATUSES.has(metric.status),
      ) ||
      opsSignals.some((signal) => signal.tone === "warning") ||
      hasLatencySpike(run, sections) ||
      (sections.ops.data?.regressionWatch?.openCount ?? 0) > 0,
  };
};
