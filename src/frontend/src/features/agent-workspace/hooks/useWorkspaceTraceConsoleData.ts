import { useMemo, useRef, useState } from "react";
import {
  useGetWorkspaceRunEvents,
  useGetWorkspaceRunGuardrails,
  useGetWorkspaceRunOps,
  useGetWorkspaceRunTrace,
  useGetWorkspaceRunTraceSummary,
  type WorkspaceRunEventItem,
  type WorkspaceTraceRawEvent,
  type WorkspaceTraceRetryGroup,
  type WorkspaceTraceSegment,
} from "@/controllers/API/queries/workspace";
import type {
  AgentWorkspaceRun,
  TraceRetryGroup,
} from "@/features/agent-workspace/contracts/agentWorkspaceRun";
import type {
  TraceTab,
  WorkspaceSidebarSessionItem,
} from "../contracts/workspaceUiTypes";
import { isLocalShellWorkspaceSession } from "../utils/workspaceSessionMappers";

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

const asGuardrailsStatus = (
  value: unknown,
): AgentWorkspaceRun["guardrails"]["status"] => {
  if (value === "warning" || value === "failed") {
    return value;
  }
  return "pass";
};

const asTraceSegmentTone = (
  value: unknown,
): AgentWorkspaceRun["trace"]["segments"][number]["tone"] => {
  if (
    value === "blue" ||
    value === "orange" ||
    value === "red" ||
    value === "green"
  ) {
    return value;
  }
  return "blue";
};

const asTraceEventLevel = (
  value: unknown,
): AgentWorkspaceRun["traceEvents"][number]["level"] => {
  if (value === "warning" || value === "error") {
    return value;
  }
  return "info";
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

const mapWorkspaceRunEventToTraceEvent = (
  event: WorkspaceRunEventItem,
): AgentWorkspaceRun["traceEvents"][number] => ({
  id: event.id,
  timestamp: event.timestamp ?? event.createdAt ?? "—",
  laneId: event.type ?? event.eventType ?? event.actor ?? "event",
  level: asTraceEventLevel(event.level),
  message: event.summary ?? event.message ?? event.type ?? "Workspace event",
});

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

const sumTraceRetryGroupDisplayCounts = (retryGroups?: TraceRetryGroup[]) => {
  if (!retryGroups?.length) {
    return undefined;
  }

  return retryGroups.reduce((sum, group) => sum + asNumber(group.count), 0);
};

const getOpsSummaryMetricValue = (
  summary: Record<string, unknown>,
  snakeName: string,
  camelName: string,
) => {
  const value = summary[snakeName] ?? summary[camelName];
  return value === undefined || value === null ? undefined : value;
};

const getOpsItemsMetricValue = (
  items: Array<{ name?: string; value?: unknown }> | undefined,
  snakeName: string,
  camelName: string,
) =>
  items?.find((item) => item.name === snakeName || item.name === camelName)
    ?.value;

const getOpsMetricValue = (
  opsResponse:
    | {
        summary?: Record<string, unknown> | null;
        items?: Array<{ name?: string; value?: unknown }>;
      }
    | null
    | undefined,
  snakeName: string,
  camelName: string,
) => {
  const summary = asRecord(opsResponse?.summary);
  const summaryValue = getOpsSummaryMetricValue(summary, snakeName, camelName);
  if (summaryValue !== undefined) {
    return summaryValue;
  }

  return getOpsItemsMetricValue(opsResponse?.items, snakeName, camelName);
};

const mergeWorkspaceRunMetrics = ({
  fallbackMetrics,
  normalizedEventCount,
  opsResponse,
  retryGroups,
}: {
  fallbackMetrics: AgentWorkspaceRun["metrics"];
  normalizedEventCount?: number;
  opsResponse?: {
    summary?: Record<string, unknown> | null;
    items?: Array<{ name?: string; value?: unknown }>;
  } | null;
  retryGroups?: TraceRetryGroup[];
}): AgentWorkspaceRun["metrics"] => {
  const opsEventCount = getOpsMetricValue(
    opsResponse,
    "event_count",
    "eventCount",
  );
  const opsRetryCount = getOpsMetricValue(
    opsResponse,
    "retry_count",
    "retryCount",
  );
  const opsSpikeCount = getOpsMetricValue(
    opsResponse,
    "spike_count",
    "spikeCount",
  );
  const opsBudgetUsedLabel = getOpsMetricValue(
    opsResponse,
    "budget_used_label",
    "budgetUsedLabel",
  );
  const retryGroupCount = sumTraceRetryGroupDisplayCounts(retryGroups);

  return {
    ...fallbackMetrics,
    eventCount: asNumber(
      normalizedEventCount ?? opsEventCount,
      fallbackMetrics.eventCount,
    ),
    retryCount: asNumber(
      opsRetryCount ?? retryGroupCount,
      fallbackMetrics.retryCount,
    ),
    spikeCount: asNumber(opsSpikeCount, fallbackMetrics.spikeCount),
    budgetUsedLabel: asString(
      opsBudgetUsedLabel,
      fallbackMetrics.budgetUsedLabel,
    ),
  };
};

type UseWorkspaceTraceConsoleDataParams = {
  selectedRunId?: string;
  selectedRunScopedQueryId?: string;
  selectedSession?: WorkspaceSidebarSessionItem | null;
  selectedWorkspaceRun?: AgentWorkspaceRun;
  workspaceRunForChrome: AgentWorkspaceRun;
};

export const useWorkspaceTraceConsoleData = ({
  selectedRunId,
  selectedRunScopedQueryId,
  selectedSession,
  selectedWorkspaceRun,
  workspaceRunForChrome,
}: UseWorkspaceTraceConsoleDataParams) => {
  const [traceConsoleTab, setTraceConsoleTab] = useState<TraceTab>("timeline");
  const [traceCollapsed, setTraceCollapsed] = useState(false);
  const isPersistedRunSelected =
    Boolean(selectedRunId) && !isLocalShellWorkspaceSession(selectedSession);
  const consoleTraceEnabled =
    isPersistedRunSelected &&
    !traceCollapsed &&
    ["timeline", "raw", "retries"].includes(traceConsoleTab);
  const consoleRawEventsEnabled =
    isPersistedRunSelected && !traceCollapsed && traceConsoleTab === "raw";
  const consoleGuardrailsEnabled =
    isPersistedRunSelected &&
    !traceCollapsed &&
    traceConsoleTab === "guardrails";
  const consoleOpsEnabled =
    isPersistedRunSelected && !traceCollapsed && traceConsoleTab === "retries";

  const runEventsQuery = useGetWorkspaceRunEvents(
    { runId: selectedRunScopedQueryId, limit: 100 },
    { enabled: consoleRawEventsEnabled, retry: false },
  );
  const traceSummaryQuery = useGetWorkspaceRunTraceSummary(
    { runId: selectedRunScopedQueryId },
    { enabled: consoleTraceEnabled, retry: false },
  );
  const traceQuery = useGetWorkspaceRunTrace(
    { runId: selectedRunScopedQueryId },
    { enabled: consoleTraceEnabled, retry: false },
  );
  const lastConsoleWorkspaceRunTraceRef = useRef<{
    runId?: string;
    trace?: typeof traceQuery.data;
  }>({});

  if (selectedRunId !== lastConsoleWorkspaceRunTraceRef.current.runId) {
    lastConsoleWorkspaceRunTraceRef.current = { runId: selectedRunId };
  }

  if (traceQuery.data) {
    lastConsoleWorkspaceRunTraceRef.current = {
      runId: selectedRunId,
      trace: traceQuery.data,
    };
  }

  const guardrailsQuery = useGetWorkspaceRunGuardrails(
    { runId: selectedRunScopedQueryId },
    { enabled: consoleGuardrailsEnabled, retry: false },
  );
  const opsQuery = useGetWorkspaceRunOps(
    { runId: selectedRunScopedQueryId },
    { enabled: consoleOpsEnabled, retry: false },
  );

  const traceConsoleRun = useMemo<AgentWorkspaceRun>(() => {
    const baseTraceConsoleRun = selectedWorkspaceRun ?? workspaceRunForChrome;
    const consoleWorkspaceRunEventRows =
      runEventsQuery.data?.events ?? runEventsQuery.data?.items ?? [];
    const fallbackConsoleWorkspaceRunTrace =
      lastConsoleWorkspaceRunTraceRef.current.runId === selectedRunId
        ? lastConsoleWorkspaceRunTraceRef.current.trace
        : undefined;
    const consoleRawTraceEvents =
      (traceQuery.data ?? fallbackConsoleWorkspaceRunTrace)?.rawEvents ?? [];
    const selectedTraceEvents = selectedWorkspaceRun?.traceEvents ?? [];
    const traceEvents = consoleWorkspaceRunEventRows.length
      ? consoleWorkspaceRunEventRows.map(mapWorkspaceRunEventToTraceEvent)
      : consoleRawTraceEvents.length
        ? consoleRawTraceEvents.map(mapWorkspaceTraceEvent).filter(isPresent)
        : selectedTraceEvents.length
          ? selectedTraceEvents
          : workspaceRunForChrome.traceEvents;
    const normalizedTraceEventCount =
      consoleWorkspaceRunEventRows.length > 0 ||
      consoleRawTraceEvents.length > 0 ||
      selectedTraceEvents.length > 0
        ? traceEvents.length
        : undefined;
    const consoleTraceForRetryGroups =
      traceQuery.data ?? fallbackConsoleWorkspaceRunTrace;
    const traceRetryGroups = consoleTraceForRetryGroups
      ? mapWorkspaceTraceRetryGroups(
          consoleTraceForRetryGroups.retryGroups ?? [],
        )
      : [];
    const metrics = mergeWorkspaceRunMetrics({
      fallbackMetrics: baseTraceConsoleRun.metrics,
      normalizedEventCount: normalizedTraceEventCount,
      opsResponse: opsQuery.data,
      retryGroups: traceRetryGroups,
    });
    const consoleGuardrailsSummary = asRecord(guardrailsQuery.data?.summary);
    const consoleGuardrailChecks = guardrailsQuery.data?.checks ?? [];
    const consoleGuardrailEvents = guardrailsQuery.data?.events ?? [];
    const hasMeaningfulConsoleGuardrailsSummary =
      asNumber(consoleGuardrailsSummary.passed) > 0 ||
      asNumber(consoleGuardrailsSummary.total) > 0 ||
      consoleGuardrailsSummary.status === "warning" ||
      consoleGuardrailsSummary.status === "failed";
    const hasConsoleGuardrailsData = Boolean(
      guardrailsQuery.data &&
        (hasMeaningfulConsoleGuardrailsSummary ||
          consoleGuardrailChecks.length > 0 ||
          consoleGuardrailEvents.length > 0),
    );

    // Bottom console diagnostics are intentionally modeled independently from
    // inspector trace sections so tab/collapse state cannot couple the panels.
    return {
      ...baseTraceConsoleRun,
      trace: consoleTraceForRetryGroups
        ? {
            ...baseTraceConsoleRun.trace,
            axisLabels: (traceSummaryQuery.data?.timeline ?? [])
              .map((item) => asString(item.time ?? item.timestamp, ""))
              .filter(Boolean),
            lanes: (consoleTraceForRetryGroups.lanes ?? []).map(
              (lane, index) => ({
                id: asString(lane.id, `trace-lane-${index}`),
                label: asString(lane.label, "Trace"),
              }),
            ),
            segments: (consoleTraceForRetryGroups.segments ?? []).map(
              (segment: WorkspaceTraceSegment, index) => ({
                id: asString(segment.id, `trace-segment-${index}`),
                left: asNumber(segment.left),
                top: asNumber(segment.top),
                width: asNumber(segment.width),
                height: asNumber(segment.height),
                tone: asTraceSegmentTone(segment.tone),
              }),
            ),
            retryGroups: traceRetryGroups,
          }
        : { ...baseTraceConsoleRun.trace, retryGroups: [] },
      traceEvents,
      metrics,
      guardrails: hasConsoleGuardrailsData
        ? {
            passed: asNumber(consoleGuardrailsSummary.passed),
            total: asNumber(
              consoleGuardrailsSummary.total,
              consoleGuardrailChecks.length,
            ),
            status: asGuardrailsStatus(consoleGuardrailsSummary.status),
          }
        : baseTraceConsoleRun.guardrails,
      guardrailChecks: hasConsoleGuardrailsData
        ? consoleGuardrailChecks.map((check, index) => {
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
          })
        : baseTraceConsoleRun.guardrailChecks,
      guardrailEvents: hasConsoleGuardrailsData
        ? consoleGuardrailEvents.map((event, index) => ({
            id: asString(event.id, `guardrail-event-${index}`),
            timestamp: asString(event.createdAt ?? event.timestamp, "—"),
            checkId: asString(event.checkId, "—"),
            status: asGuardrailsStatus(event.status),
            message: asString(event.message, "Guardrail event"),
          }))
        : baseTraceConsoleRun.guardrailEvents,
      latencySamples: opsQuery.data
        ? opsQuery.data.latencySamples.map((sample, index) => ({
            timestamp: asString(sample.timestamp, `sample-${index}`),
            p50Ms: asNumber(sample.p50Ms),
            p95Ms: asNumber(sample.p95Ms),
          }))
        : baseTraceConsoleRun.latencySamples,
    };
  }, [
    guardrailsQuery.data,
    opsQuery.data,
    runEventsQuery.data,
    selectedRunId,
    selectedWorkspaceRun,
    traceQuery.data,
    traceSummaryQuery.data,
    workspaceRunForChrome,
  ]);

  return {
    traceConsoleRun,
    traceConsoleTab,
    setTraceConsoleTab,
    traceCollapsed,
    setTraceCollapsed,
    runEventsQuery,
    guardrailsQuery,
    consoleTraceEnabled,
    consoleRawEventsEnabled,
  };
};
