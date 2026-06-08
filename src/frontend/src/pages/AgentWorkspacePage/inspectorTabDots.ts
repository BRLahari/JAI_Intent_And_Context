import type {
  AgentWorkspaceRun,
  InspectorSectionMap,
  WorkspaceTab,
} from "./types";

type InspectorActionState = {
  memory?: {
    error?: Error | string | null;
  };
};

const WARNING_GUARDRAIL_STATUSES = new Set(["warn", "warning", "failed"]);
const WARNING_EVENT_LEVELS = new Set(["warning", "error"]);
const WARNING_OPS_STATUSES = new Set(["warning", "failed"]);
const LOW_CONFIDENCE_THRESHOLD = 0.8;
const STALE_FRESHNESS_SCORE_THRESHOLD = 80;

const hasSectionError = (
  section: InspectorSectionMap[keyof InspectorSectionMap],
) => Boolean(section.error);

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
    metadata?.redacted,
    metadata?.nameRedacted,
    metadata?.isRedacted,
    metadata?.restricted,
    metadata?.isRestricted,
    metadata?.access === "restricted",
    metadata?.visibility === "restricted",
  ].some((flag) => flag === true);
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

const hasRetryGroups = (
  run: AgentWorkspaceRun,
  sections: InspectorSectionMap,
) =>
  (sections.trace.data?.retryGroups ?? run.trace.retryGroups ?? []).length > 0;

const hasLatencySpike = (
  run: AgentWorkspaceRun,
  sections: InspectorSectionMap,
) => (sections.ops.data?.metrics ?? run.metrics).spikeCount > 0;

// This must only use normalized server data and inspector action state; do not read DOM state or center-panel state.
export const computeInspectorTabDots = (
  run: AgentWorkspaceRun,
  sections: InspectorSectionMap,
  actionState: InspectorActionState = {},
): Partial<Record<WorkspaceTab, boolean>> => {
  const guardrailChecks =
    sections.guardrails.data?.guardrailChecks ?? run.guardrailChecks;
  const guardrailEvents =
    sections.guardrails.data?.guardrailEvents ?? run.guardrailEvents;
  const evidenceSources =
    sections.evidence.data?.evidenceSources ?? run.evidenceSources;
  const traceEvents = sections.trace.data?.traceEvents ?? run.traceEvents;
  const retryGroups = sections.trace.data?.retryGroups ?? run.trace.retryGroups;
  const memoryLedger = sections.memory.data?.memoryLedger ?? run.memoryLedger;
  const opsEvalMetrics =
    sections.ops.data?.opsEvalMetrics ?? run.opsEvalMetrics;
  const opsSignals = sections.ops.data?.opsSignals ?? [];

  const hasEmptySources = evidenceSources.length === 0;
  const hasLowConfidence = evidenceSources.some(
    (source) => source.confidence < LOW_CONFIDENCE_THRESHOLD,
  );
  const hasStaleFreshness = evidenceSources.some(
    (source) => source.freshnessScore < STALE_FRESHNESS_SCORE_THRESHOLD,
  );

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
      hasEmptySources ||
      hasLowConfidence ||
      hasStaleFreshness ||
      evidenceSources.some(isRestrictedOrRedactedRecord),
    trace:
      hasSectionError(sections.trace) ||
      traceEvents.some((event) => WARNING_EVENT_LEVELS.has(event.level)) ||
      hasRetryGroups(run, sections) ||
      retryGroups?.some(hasUnavailableMarker) === true ||
      traceEvents.some(hasUnavailableMarker) ||
      (!sections.trace.isLoading && !sections.trace.data),
    memory:
      hasSectionError(sections.memory) ||
      memoryLedger.some(
        (row) =>
          row.rollbackAllowed === true || isRestrictedOrRedactedRecord(row),
      ) ||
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
