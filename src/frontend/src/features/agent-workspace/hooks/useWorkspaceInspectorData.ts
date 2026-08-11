import { useCallback, useEffect, useRef, useState } from "react";
import {
  useGetWorkspaceRunEvidence,
  useGetWorkspaceRunGuardrails,
  useGetWorkspaceRunMemory,
  useGetWorkspaceRunOps,
  useGetWorkspaceRunTrace,
  useGetWorkspaceRunTraceSummary,
  type WorkspaceTraceRawEvent,
  type WorkspaceTraceResponse,
  type WorkspaceTraceRetryGroup,
  type WorkspaceTraceSegment,
  type WorkspaceTraceSummaryResponse,
  type WorkspaceTraceSummaryTimelineItem,
} from "@/controllers/API/queries/workspace";
import type {
  AgentWorkspaceRun,
  ApprovalAction,
  InspectorQuerySection,
  InspectorSectionMap,
  InspectorSessionState,
  KeyValueItem,
  NormalizedInspectorConversation,
  NormalizedTraceDetail,
  NormalizedTraceRawEvent,
  NormalizedTraceSummary,
  TraceRetryGroup,
  TraceTimelineItem,
} from "@/features/agent-workspace/contracts/agentWorkspaceRun";
import type {
  WorkspaceSidebarSessionItem,
  WorkspaceTab,
} from "@/features/agent-workspace/contracts/workspaceUiTypes";
import type { InspectorActionState } from "@/features/agent-workspace/inspector/inspectorTabDots";
import { computeInspectorTabDots } from "@/features/agent-workspace/inspector/inspectorTabDots";
import { normalizeEvidenceSection } from "@/features/agent-workspace/normalizers/normalizeEvidenceSection";
import { normalizeGuardrailsSection } from "@/features/agent-workspace/normalizers/normalizeGuardrailsSection";
import { normalizeMemorySection } from "@/features/agent-workspace/normalizers/normalizeMemorySection";
import { normalizeOpsSection } from "@/features/agent-workspace/normalizers/normalizeOpsSection";
import { asDisplayableQueryError } from "@/features/agent-workspace/utils/requestErrors";
import { isLocalShellWorkspaceSession } from "@/features/agent-workspace/utils/workspaceSessionMappers";

const asNumber = (value: unknown, fallback = 0) =>
  typeof value === "number" && Number.isFinite(value) ? value : fallback;
const asString = (value: unknown, fallback = "—") =>
  typeof value === "string" && value.trim() ? value : fallback;
const asDisplayString = (value: unknown) =>
  typeof value === "string" && value.trim() ? value : undefined;
const hasDisplayString = (...values: unknown[]) =>
  values.some((value) => asDisplayString(value) !== undefined);
const isPresent = <T>(value: T | null | undefined): value is T =>
  value !== null && value !== undefined;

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

const asTraceTimelineTone = ({
  level,
  status,
  tone,
}: Pick<
  WorkspaceTraceSummaryTimelineItem,
  "level" | "status" | "tone"
>): TraceTimelineItem["tone"] => {
  const normalizedLevel = level?.toLowerCase();
  const normalizedStatus = status?.toLowerCase();

  if (normalizedLevel === "error" || normalizedLevel === "warning") {
    return "amber";
  }
  if (normalizedStatus === "success" || normalizedStatus === "completed") {
    return "green";
  }
  if (tone === "green" || tone === "blue" || tone === "amber") {
    return tone;
  }
  return "blue";
};

const formatTraceHandoffLabel = (key: string) =>
  key
    .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    .replace(/[_.-]+/g, " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());

const mapWorkspaceTraceSummaryTimelineItem = (
  item: WorkspaceTraceSummaryTimelineItem,
  index: number,
): TraceTimelineItem | null => {
  const time =
    asDisplayString(
      item.time ?? item.timestamp ?? item.createdAt ?? item.created_at,
    ) ?? "";
  const title =
    asDisplayString(
      item.title ?? item.eventType ?? item.event_type ?? item.actor,
    ) ?? "";
  const detail =
    asDisplayString(
      item.detail ?? item.message ?? item.summary ?? item.status,
    ) ?? "";

  if (!hasDisplayString(time, title, detail)) {
    return null;
  }

  return {
    id: asString(item.id, `trace-summary-${index}`),
    tone: asTraceTimelineTone(item),
    time,
    title,
    detail,
    eventType: asDisplayString(item.eventType ?? item.event_type),
    actor: asDisplayString(item.actor),
    status: asDisplayString(item.status),
    level: asDisplayString(item.level),
    sequence: typeof item.sequence === "number" ? item.sequence : undefined,
  };
};

const mapWorkspaceTraceHandoffRows = (
  handoff?: Record<string, unknown> | null,
): KeyValueItem[] =>
  Object.entries(handoff ?? {}).map(([key, value]) => ({
    id: `trace-handoff-${key}`,
    label: formatTraceHandoffLabel(key),
    value: asString(value, "—"),
    tone:
      value === true ||
      String(value).toLowerCase() === "verified" ||
      String(value).toLowerCase() === "pass"
        ? "success"
        : undefined,
  }));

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

const mapTraceEventToTimelineItem = (
  event: NormalizedTraceRawEvent,
  index: number,
): TraceTimelineItem => ({
  id: asString(event.id, `trace-raw-timeline-${index}`),
  tone: event.level === "error" || event.level === "warning" ? "amber" : "blue",
  time: asDisplayString(event.timestamp) ?? "",
  title: asDisplayString(event.laneId) ?? "",
  detail: asDisplayString(event.message) ?? "",
  eventType: asDisplayString(event.laneId),
  level: asDisplayString(event.level),
});

const normalizeTraceInspector = ({
  detail,
  fallbackLatencySamples,
  fallbackMetrics,
  fallbackTrace,
  summary,
}: {
  summary?: Partial<WorkspaceTraceSummaryResponse> | null;
  detail?: Partial<WorkspaceTraceResponse> | null;
  fallbackTrace: AgentWorkspaceRun["trace"];
  fallbackLatencySamples: AgentWorkspaceRun["latencySamples"];
  fallbackMetrics: AgentWorkspaceRun["metrics"];
}): {
  summary: NormalizedTraceSummary;
  detail: NormalizedTraceDetail;
  sectionData: {
    summary: NormalizedTraceSummary;
    detail: NormalizedTraceDetail;
    trace: AgentWorkspaceRun["trace"];
    traceEvents: NormalizedTraceRawEvent[];
    retryGroups: TraceRetryGroup[];
    latencySamples: AgentWorkspaceRun["latencySamples"];
    metrics: AgentWorkspaceRun["metrics"];
  };
} => {
  const summaryTimeline = (summary?.timeline ?? [])
    .map(mapWorkspaceTraceSummaryTimelineItem)
    .filter(isPresent);
  const detailRawEvents = (detail?.rawEvents ?? [])
    .map(mapWorkspaceTraceEvent)
    .filter(isPresent);
  const timeline = summaryTimeline.length
    ? summaryTimeline
    : detailRawEvents.map(mapTraceEventToTimelineItem);
  const retryGroups = mapWorkspaceTraceRetryGroups(detail?.retryGroups ?? []);
  const detailLanes = (detail?.lanes ?? []).map((lane, index) => ({
    id: asString(lane.id, `trace-lane-${index}`),
    label: asString(lane.label, "Trace"),
  }));
  const detailSegments = (detail?.segments ?? []).map(
    (segment: WorkspaceTraceSegment, index) => ({
      id: asString(segment.id, `trace-segment-${index}`),
      left: asNumber(segment.left),
      top: asNumber(segment.top),
      width: asNumber(segment.width),
      height: asNumber(segment.height),
      tone: asTraceSegmentTone(segment.tone),
    }),
  );
  const sectionRetryGroups = detail ? retryGroups : [];
  const normalizedSummary = {
    timeline,
    handoffRows: mapWorkspaceTraceHandoffRows(summary?.handoff),
    replayAvailable: summary?.replayAvailable,
  };
  const normalizedDetail = {
    rawEvents: detailRawEvents,
    warningEvents: detailRawEvents.filter((event) =>
      ["warning", "error"].includes(event.level),
    ),
    retryGroups,
    lanes: detailLanes,
    segments: detailSegments,
  };

  return {
    summary: normalizedSummary,
    detail: normalizedDetail,
    sectionData: {
      summary: normalizedSummary,
      detail: normalizedDetail,
      trace: detail
        ? {
            ...fallbackTrace,
            axisLabels: timeline.map((item) => item.time).filter(Boolean),
            lanes: detailLanes,
            segments: detailSegments,
            retryGroups: sectionRetryGroups,
          }
        : {
            ...fallbackTrace,
            axisLabels: timeline.map((item) => item.time).filter(Boolean),
            retryGroups: sectionRetryGroups,
          },
      traceEvents: detailRawEvents,
      retryGroups: sectionRetryGroups,
      latencySamples: fallbackLatencySamples,
      metrics: fallbackMetrics,
    },
  };
};

export type WorkspaceInspectorDataOptions = {
  selectedRunId?: string;
  selectedRunScopedQueryId?: string;
  selectedSession?: WorkspaceSidebarSessionItem;
  selectedWorkspaceRun?: AgentWorkspaceRun;
  workspaceRunForChrome: AgentWorkspaceRun;
  isWorkspaceRunDetailLoading: boolean;
  workspaceRunDetailError: unknown;
  refetchWorkspaceRunDetail: () => unknown;
  approvalActionError: Error | string | null;
  isResolvingApproval: boolean;
  resolvingApprovalAction: ApprovalAction | null;
  memoryActionError: Error | string | null;
  conversationSection?: InspectorQuerySection<NormalizedInspectorConversation>;
  isRollingBackMemory: boolean;
  rollingBackMemoryEntryId: string | null;
  isExportingMemory: boolean;
  onInspectorTabOpened?: () => void;
};

export const useWorkspaceInspectorData = ({
  approvalActionError,
  conversationSection,
  isExportingMemory,
  isResolvingApproval,
  isRollingBackMemory,
  isWorkspaceRunDetailLoading,
  memoryActionError,
  onInspectorTabOpened,
  refetchWorkspaceRunDetail,
  resolvingApprovalAction,
  rollingBackMemoryEntryId,
  selectedRunId,
  selectedRunScopedQueryId,
  selectedSession,
  selectedWorkspaceRun,
  workspaceRunDetailError,
  workspaceRunForChrome,
}: WorkspaceInspectorDataOptions) => {
  const [activeTab, setActiveTab] = useState<WorkspaceTab>("overview");
  const isPersistedRunSelected =
    Boolean(selectedRunId) && !isLocalShellWorkspaceSession(selectedSession);
  const inspectorSessionState: InspectorSessionState = !selectedSession
    ? "none"
    : isPersistedRunSelected
      ? "persisted-run"
      : "local-shell";
  const inspectorEvidenceEnabled =
    isPersistedRunSelected && activeTab === "evidence";
  const inspectorMemoryEnabled =
    isPersistedRunSelected && activeTab === "memory";
  const mainTraceEnabled = isPersistedRunSelected && activeTab === "trace";
  const mainGuardrailsEnabled =
    isPersistedRunSelected && activeTab === "guardrails";
  const runScopedOpsAvailable = isPersistedRunSelected;
  const mainOpsEnabled = runScopedOpsAvailable && activeTab === "ops";
  const lastInspectorTraceDataRef = useRef<{
    runId?: string;
    summary?: Partial<WorkspaceTraceSummaryResponse> | null;
    detail?: Partial<WorkspaceTraceResponse> | null;
  }>({});

  // Inspector owns its run-scoped query set separately from the bottom
  // TraceConsole so tab/collapse state in one surface cannot trigger the other.
  const guardrailsQuery = useGetWorkspaceRunGuardrails(
    { runId: selectedRunScopedQueryId },
    { enabled: mainGuardrailsEnabled, retry: false },
  );
  const evidenceQuery = useGetWorkspaceRunEvidence(
    { runId: selectedRunScopedQueryId },
    { enabled: inspectorEvidenceEnabled, retry: false },
  );
  const traceSummaryQuery = useGetWorkspaceRunTraceSummary(
    { runId: selectedRunScopedQueryId },
    { enabled: mainTraceEnabled, retry: false },
  );
  const traceQuery = useGetWorkspaceRunTrace(
    { runId: selectedRunScopedQueryId },
    { enabled: mainTraceEnabled, retry: false },
  );
  const memoryQuery = useGetWorkspaceRunMemory(
    { runId: selectedRunScopedQueryId },
    { enabled: inspectorMemoryEnabled, retry: false },
  );
  const opsQuery = useGetWorkspaceRunOps(
    { runId: selectedRunScopedQueryId },
    { enabled: mainOpsEnabled, retry: false },
  );

  useEffect(() => {
    if (!selectedRunId) {
      lastInspectorTraceDataRef.current = {};
      return;
    }
    if (traceSummaryQuery.data || traceQuery.data) {
      lastInspectorTraceDataRef.current = {
        runId: selectedRunId,
        summary:
          traceSummaryQuery.data ??
          (lastInspectorTraceDataRef.current.runId === selectedRunId
            ? lastInspectorTraceDataRef.current.summary
            : undefined),
        detail:
          traceQuery.data ??
          (lastInspectorTraceDataRef.current.runId === selectedRunId
            ? lastInspectorTraceDataRef.current.detail
            : undefined),
      };
    }
  }, [selectedRunId, traceQuery.data, traceSummaryQuery.data]);

  const normalizedGuardrailsSectionData = normalizeGuardrailsSection({
    apiData: guardrailsQuery.data,
    fallbackRun: workspaceRunForChrome,
  });
  const normalizedEvidenceSectionData = normalizeEvidenceSection(
    evidenceQuery.data,
  );
  const cachedInspectorTraceData =
    lastInspectorTraceDataRef.current.runId === selectedRunId
      ? lastInspectorTraceDataRef.current
      : {};
  const inspectorTraceSummaryData =
    traceSummaryQuery.data ?? cachedInspectorTraceData.summary;
  const inspectorTraceDetailData =
    traceQuery.data ?? cachedInspectorTraceData.detail;
  const hasInspectorTraceSummaryData =
    inspectorTraceSummaryData !== undefined &&
    inspectorTraceSummaryData !== null;
  const hasInspectorTraceDetailData =
    inspectorTraceDetailData !== undefined && inspectorTraceDetailData !== null;
  const normalizedTraceInspector = normalizeTraceInspector({
    summary: inspectorTraceSummaryData,
    detail: inspectorTraceDetailData,
    fallbackTrace: selectedWorkspaceRun?.trace ?? workspaceRunForChrome.trace,
    fallbackLatencySamples:
      selectedWorkspaceRun?.latencySamples ??
      workspaceRunForChrome.latencySamples,
    fallbackMetrics:
      selectedWorkspaceRun?.metrics ?? workspaceRunForChrome.metrics,
  });
  const normalizedMemorySectionData = normalizeMemorySection(memoryQuery.data);
  const normalizedOpsSectionData = opsQuery.data
    ? normalizeOpsSection(opsQuery.data)
    : undefined;

  const sections: InspectorSectionMap = {
    overview: {
      data: workspaceRunForChrome,
      isLoading:
        inspectorSessionState === "persisted-run" &&
        isWorkspaceRunDetailLoading,
      // Overview shows the run-detail failure, but a cancelled request on reload is
      // not a failure -- it is the previous page being torn down.
      error:
        typeof workspaceRunDetailError === "string"
          ? workspaceRunDetailError
          : asDisplayableQueryError(workspaceRunDetailError, {
              isFetching: isWorkspaceRunDetailLoading,
            }),
      onRetry: () => void refetchWorkspaceRunDetail(),
    },
    guardrails: {
      data: normalizedGuardrailsSectionData,
      isLoading: mainGuardrailsEnabled && guardrailsQuery.isLoading,
      isFetching: guardrailsQuery.isFetching,
      error: asDisplayableQueryError(guardrailsQuery.error, {
        isFetching: guardrailsQuery.isFetching,
      }),
      onRetry: () => void guardrailsQuery.refetch(),
    },
    evidence: {
      data: normalizedEvidenceSectionData,
      isLoading: inspectorEvidenceEnabled && evidenceQuery.isLoading,
      isFetching: evidenceQuery.isFetching,
      error: asDisplayableQueryError(evidenceQuery.error, {
        isFetching: evidenceQuery.isFetching,
      }),
      onRetry: () => void evidenceQuery.refetch(),
    },
    trace: {
      data:
        hasInspectorTraceSummaryData || hasInspectorTraceDetailData
          ? normalizedTraceInspector.sectionData
          : undefined,
      isLoading:
        mainTraceEnabled &&
        (traceQuery.isLoading || traceSummaryQuery.isLoading),
      isFetching: traceQuery.isFetching || traceSummaryQuery.isFetching,
      error: asDisplayableQueryError(
        traceQuery.error ?? traceSummaryQuery.error,
        {
          isFetching: traceQuery.isFetching || traceSummaryQuery.isFetching,
        },
      ),
      onRetry: () => {
        void traceSummaryQuery.refetch();
        void traceQuery.refetch();
      },
    },
    traceSummary: {
      data: hasInspectorTraceSummaryData
        ? normalizedTraceInspector.summary
        : undefined,
      isLoading: mainTraceEnabled && traceSummaryQuery.isLoading,
      isFetching: traceSummaryQuery.isFetching,
      error: asDisplayableQueryError(traceSummaryQuery.error, {
        isFetching: traceSummaryQuery.isFetching,
      }),
      onRetry: () => void traceSummaryQuery.refetch(),
    },
    traceDetail: {
      data: hasInspectorTraceDetailData
        ? normalizedTraceInspector.detail
        : undefined,
      isLoading: mainTraceEnabled && traceQuery.isLoading,
      isFetching: traceQuery.isFetching,
      error: asDisplayableQueryError(traceQuery.error, {
        isFetching: traceQuery.isFetching,
      }),
      onRetry: () => void traceQuery.refetch(),
    },
    conversation: conversationSection ?? {
      data: undefined,
      isLoading: false,
      error: null,
    },
    memory: {
      data: normalizedMemorySectionData,
      isLoading: inspectorMemoryEnabled && memoryQuery.isLoading,
      isFetching: memoryQuery.isFetching,
      error: asDisplayableQueryError(memoryQuery.error, {
        isFetching: memoryQuery.isFetching,
      }),
      onRetry: () => void memoryQuery.refetch(),
    },
    ops: {
      data: runScopedOpsAvailable ? normalizedOpsSectionData : undefined,
      isLoading: mainOpsEnabled ? opsQuery.isLoading : false,
      isFetching: mainOpsEnabled && opsQuery.isFetching,
      error: runScopedOpsAvailable
        ? asDisplayableQueryError(opsQuery.error, {
            isFetching: opsQuery.isFetching,
          })
        : null,
      onRetry: runScopedOpsAvailable
        ? () => void opsQuery.refetch()
        : undefined,
    },
  };

  const actionState: InspectorActionState = {
    sessionState: inspectorSessionState,
    approval: {
      ...(isResolvingApproval && resolvingApprovalAction
        ? { [resolvingApprovalAction]: true }
        : {}),
      error: approvalActionError,
    },
    memory: {
      isRollingBack: isRollingBackMemory,
      rollingBackMemoryEntryId,
      isExporting: isExportingMemory,
      error: memoryActionError,
    },
    trace: {
      sessionState: inspectorSessionState,
    },
  };

  const tabDots = computeInspectorTabDots(
    workspaceRunForChrome,
    sections,
    actionState,
  );

  const isActiveTabRefreshLoading = (() => {
    switch (activeTab) {
      case "trace":
        return (
          traceSummaryQuery.isLoading ||
          traceSummaryQuery.isFetching ||
          traceQuery.isLoading ||
          traceQuery.isFetching
        );
      case "guardrails":
        return guardrailsQuery.isLoading || guardrailsQuery.isFetching;
      case "evidence":
        return evidenceQuery.isLoading || evidenceQuery.isFetching;
      case "memory":
        return memoryQuery.isLoading || memoryQuery.isFetching;
      case "ops":
        return opsQuery.isLoading || opsQuery.isFetching;
      case "overview":
      default:
        return false;
    }
  })();

  const refetchActiveTab = useCallback(() => {
    switch (activeTab) {
      case "trace":
        void traceSummaryQuery.refetch();
        void traceQuery.refetch();
        break;
      case "guardrails":
        void guardrailsQuery.refetch();
        break;
      case "evidence":
        void evidenceQuery.refetch();
        break;
      case "memory":
        void memoryQuery.refetch();
        break;
      case "ops":
        void opsQuery.refetch();
        break;
      case "overview":
        break;
    }
  }, [
    activeTab,
    evidenceQuery.refetch,
    guardrailsQuery.refetch,
    memoryQuery.refetch,
    opsQuery.refetch,
    traceQuery.refetch,
    traceSummaryQuery.refetch,
  ]);

  const openInspectorTab = useCallback(
    (tab: WorkspaceTab) => {
      setActiveTab(tab);
      onInspectorTabOpened?.();
    },
    [onInspectorTabOpened],
  );

  return {
    activeTab,
    actionState,
    inspectorSessionState,
    isActiveTabRefreshLoading,
    isPersistedRunSelected,
    refetchActiveTab,
    sections,
    setActiveTab,
    openInspectorTab,
    tabDots,
    queries: {
      evidence: evidenceQuery,
      guardrails: guardrailsQuery,
      memory: memoryQuery,
      ops: opsQuery,
      trace: traceQuery,
      traceSummary: traceSummaryQuery,
    },
  };
};
