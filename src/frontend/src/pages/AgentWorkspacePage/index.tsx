import { useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import {
  type PointerEvent as ReactPointerEvent,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useParams } from "react-router-dom";
import { v4 as uuid } from "uuid";
import AlertDisplayArea from "@/alerts/displayArea";
import { useGetConfig } from "@/controllers/API/queries/config/use-get-config";
import { useGetFlow } from "@/controllers/API/queries/flows/use-get-flow";
import {
  useDeleteSharedWorkspaceSession,
  useGetSharedWorkspaceSessions,
  useGetWorkspaceRunDetail,
  useGetWorkspaceRunEvents,
  useGetWorkspaceRunEvidence,
  useGetWorkspaceRunExport,
  useGetWorkspaceRunGuardrails,
  useGetWorkspaceRunMemory,
  useGetWorkspaceRunMemoryExport,
  useGetWorkspaceRunMessages,
  useGetWorkspaceRunOps,
  useGetWorkspaceRunTopBar,
  useGetWorkspaceRunTrace,
  useGetWorkspaceRunTraceSummary,
  usePatchRenameSharedWorkspaceSession,
  usePatchWorkspaceRun,
  usePostCreateSharedWorkspaceRun,
  usePostWorkspaceApprovalResolve,
  usePostWorkspaceRunBranch,
  usePostWorkspaceRunCancel,
  usePostWorkspaceRunMemoryRollback,
  usePostWorkspaceRunMessageStream,
  type WorkspaceEvidenceSourceItem,
  type WorkspaceRunDetail,
  type WorkspaceRunEventItem,
  type WorkspaceRunMessageListResponse,
  type WorkspaceRunStatus,
  type WorkspaceRunSummary,
  type WorkspaceSessionListItem,
  type WorkspaceToolChoiceRead,
  type WorkspaceTraceRawEvent,
  type WorkspaceTraceResponse,
  type WorkspaceTraceRetryGroup,
  type WorkspaceTraceSegment,
  type WorkspaceTraceSummaryResponse,
  type WorkspaceTraceSummaryTimelineItem,
} from "@/controllers/API/queries/workspace";
import { useCustomNavigate } from "@/customization/hooks/use-custom-navigate";
import useAlertStore from "@/stores/alertStore";
import { useDarkStore } from "@/stores/darkStore";
import useFlowsManagerStore from "@/stores/flowsManagerStore";
import { useUtilityStore } from "@/stores/utilityStore";
import { isUuidEvidenceScopeId } from "@/utils/evidenceScope";
import { getInputsAndOutputs } from "@/utils/storeUtils";
import { type CookieOptions, getCookie, setCookie } from "@/utils/utils";
import { ResizeHandle } from "./components/ResizeHandle";
import type { WorkspaceRunExportFormat } from "./components/RunHeader";
import { RunInspectorPanel } from "./components/RunInspectorPanel";
import { RunMainPanel } from "./components/RunMainPanel";
import { RunSidebar } from "./components/RunSidebar";
import type { WorkspacePromptSubmitPayload } from "./components/WorkspacePromptInput";
import { WorkspaceTopBar } from "./components/WorkspaceTopBar";
import {
  DEFAULT_INSPECTOR_WIDTH,
  DEFAULT_SIDEBAR_WIDTH,
  DEFAULT_TRACE_HEIGHT,
  MAX_INSPECTOR_WIDTH,
  MAX_SIDEBAR_WIDTH,
  MAX_TRACE_HEIGHT,
  MIN_INSPECTOR_WIDTH,
  MIN_SIDEBAR_WIDTH,
  MIN_TRACE_HEIGHT,
  STORAGE_KEYS,
} from "./constants";
import {
  clampResizableValue,
  useResizablePanel,
} from "./hooks/useResizablePanel";
import { useWorkspacePromptComposer } from "./hooks/useWorkspacePromptComposer";
import { useWorkspaceRunEventsStream } from "./hooks/useWorkspaceRunEventsStream";
import {
  reconcileClientOnlyUserPromptMessages,
  reduceWorkspaceConversationStreamEvent,
} from "./hooks/workspaceConversationStreamReducer";
import {
  applyWorkspaceRunEventReduction,
  reduceWorkspaceRunEvent,
} from "./hooks/workspaceRunEventsReducer";
import type { InspectorActionState } from "./inspectorTabDots";
import { computeInspectorTabDots } from "./inspectorTabDots";
import { normalizeEvidenceSection } from "./normalizeEvidenceSection";
import { normalizeGuardrailsSection } from "./normalizeGuardrailsSection";
import { normalizeMemorySection } from "./normalizeMemorySection";
import { normalizeOpsSection } from "./normalizeOpsSection";
import { workspaceDarkTheme, workspaceLightTheme } from "./theme";
import type {
  AgentWorkspaceRun,
  ApprovalAction,
  InspectorSectionMap,
  InspectorSessionState,
  KeyValueItem,
  NormalizedTraceDetail,
  NormalizedTraceRawEvent,
  NormalizedTraceSummary,
  RunFilter,
  ToolChoice,
  TraceRetryGroup,
  TraceTab,
  TraceTimelineItem,
  WorkspaceSessionGroup,
  WorkspaceSidebarSessionItem,
  WorkspaceTab,
} from "./types";
import { mergeWorkspaceRunTopBarSummary } from "./workspaceRunTopBarSummary";

const DEFAULT_WORKSPACE_SESSION_ID = "default-session";
const SHARED_PERSISTENCE_SIGN_IN_REQUIRED_MESSAGE =
  "Sign in required to persist Agent Workspace runs.";
const SHARED_WORKSPACE_SESSIONS_LIMIT = 50;

type SharedPersistenceMode = "unknown" | "available" | "unavailable";
type WorkspacePromptSubmitSource = "composer" | "topbar";
type RunPatchAction = "save" | "pin" | "scope-lock";
type RunActionError = { title: string; message: string };
type StoredWorkspaceSelection = {
  selectedSessionId?: string;
  selectedRunId?: string;
};

const CANCELLABLE_WORKSPACE_RUN_STATUSES: WorkspaceRunStatus[] = [
  "PENDING",
  "RUNNING",
  "BLOCKED",
];

const isMacLikePlatform = () =>
  typeof navigator !== "undefined" &&
  /Mac|iPhone|iPad|iPod/i.test(navigator.platform);

const isUnsafeShortcutTarget = (target: EventTarget | null) => {
  if (!(target instanceof Element)) {
    return false;
  }

  const tagName = target.tagName.toLowerCase();
  if (tagName === "input" || tagName === "textarea" || tagName === "select") {
    return true;
  }

  let element: Element | null = target;
  while (element) {
    if (element instanceof HTMLElement && element.isContentEditable) {
      return true;
    }
    element = element.parentElement;
  }

  return false;
};

const isDefaultWorkspaceSession = (session: WorkspaceSidebarSessionItem) =>
  session.isDefault || session.id === DEFAULT_WORKSPACE_SESSION_ID;

const getErrorStatus = (error: unknown) =>
  typeof error === "object" &&
  error !== null &&
  "response" in error &&
  typeof error.response === "object" &&
  error.response !== null &&
  "status" in error.response &&
  typeof error.response.status === "number"
    ? error.response.status
    : undefined;

const isSharedWorkspaceIdentityGateError = (error: unknown) =>
  getErrorStatus(error) === 401 || getErrorStatus(error) === 403;

const getErrorStringProperty = (error: unknown, property: "code" | "name") =>
  typeof error === "object" &&
  error !== null &&
  property in error &&
  typeof error[property] === "string"
    ? error[property]
    : undefined;

const isRequestCancellationError = (error: unknown) => {
  if (axios.isCancel(error)) {
    return true;
  }

  const errorName = getErrorStringProperty(error, "name");
  const errorCode = getErrorStringProperty(error, "code");
  const errorMessage =
    error instanceof Error ? error.message.toLowerCase() : undefined;

  return (
    errorName === "CanceledError" ||
    errorName === "AbortError" ||
    errorCode === "ERR_CANCELED" ||
    errorMessage === "canceled" ||
    errorMessage === "cancelled" ||
    errorMessage === "fetch aborted" ||
    errorMessage === "request aborted" ||
    errorMessage?.includes("aborted") === true
  );
};

const buildWorkspaceSessionGroups = (
  sessions: WorkspaceSidebarSessionItem[],
): WorkspaceSessionGroup[] => [
  {
    label: "TODAY",
    sessions,
  },
];

const mapRunFilterToWorkspaceStatuses = (
  filter: RunFilter,
): WorkspaceRunStatus[] | undefined => {
  switch (filter) {
    case "active":
      return ["RUNNING"];
    case "pending":
      return ["PENDING", "BLOCKED"];
    case "failed":
      return ["FAILED"];
    case "all":
    default:
      return undefined;
  }
};

const getSharedWorkspaceSessionsQueryKey = ({
  sourceFlowId,
  q,
  status,
}: {
  sourceFlowId: string;
  q?: string;
  status?: WorkspaceRunStatus[];
}) => JSON.stringify([sourceFlowId, q ?? "", status ?? []]);

const getSelectedWorkspaceSessionStorageKey = (sourceFlowId: string) =>
  `agent-workspace:selected-session:${sourceFlowId}`;

const getSelectedWorkspaceRunStorageKey = (sourceFlowId: string) =>
  `agent-workspace:selected-run:${sourceFlowId}`;

const getSafeLocalStorage = () => {
  if (typeof window === "undefined") {
    return undefined;
  }

  try {
    return window.localStorage;
  } catch {
    return undefined;
  }
};

const readStoredWorkspaceSelection = (
  sourceFlowId: string,
): StoredWorkspaceSelection => {
  const storage = getSafeLocalStorage();
  const selectedSessionId = storage
    ?.getItem(getSelectedWorkspaceSessionStorageKey(sourceFlowId))
    ?.trim();
  const selectedRunId = storage
    ?.getItem(getSelectedWorkspaceRunStorageKey(sourceFlowId))
    ?.trim();

  return {
    selectedSessionId: selectedSessionId || undefined,
    selectedRunId: selectedRunId || undefined,
  };
};

const writeStoredWorkspaceSelection = (
  sourceFlowId: string,
  selectedSessionId?: string,
  selectedRunId?: string,
) => {
  const storage = getSafeLocalStorage();
  if (!storage) {
    return;
  }

  const selectedSessionStorageKey =
    getSelectedWorkspaceSessionStorageKey(sourceFlowId);
  const selectedRunStorageKey = getSelectedWorkspaceRunStorageKey(sourceFlowId);

  if (selectedSessionId) {
    storage.setItem(selectedSessionStorageKey, selectedSessionId);
  } else {
    storage.removeItem(selectedSessionStorageKey);
  }

  if (selectedRunId) {
    storage.setItem(selectedRunStorageKey, selectedRunId);
  } else {
    storage.removeItem(selectedRunStorageKey);
  }
};

const clearStoredWorkspaceSelection = (sourceFlowId: string) => {
  const storage = getSafeLocalStorage();
  if (!storage) {
    return;
  }

  storage.removeItem(getSelectedWorkspaceSessionStorageKey(sourceFlowId));
  storage.removeItem(getSelectedWorkspaceRunStorageKey(sourceFlowId));
};

const getDefaultWorkspaceSession = (sessions: WorkspaceSidebarSessionItem[]) =>
  sessions.find(isDefaultWorkspaceSession);

const resolveStoredWorkspaceSelection = (
  sourceFlowId: string,
  sessions: WorkspaceSidebarSessionItem[],
): {
  session?: WorkspaceSidebarSessionItem;
  runId?: string;
  isStale: boolean;
} => {
  const defaultSession = getDefaultWorkspaceSession(sessions);
  const storedSelection = readStoredWorkspaceSelection(sourceFlowId);

  if (!storedSelection.selectedSessionId) {
    return {
      session: defaultSession,
      runId: defaultSession?.runId,
      isStale: false,
    };
  }

  const storedSession = sessions.find(
    (session) => session.id === storedSelection.selectedSessionId,
  );
  if (!storedSession) {
    return {
      session: defaultSession,
      runId: defaultSession?.runId,
      isStale: true,
    };
  }

  if (!storedSelection.selectedRunId) {
    return {
      session: storedSession,
      runId: storedSession.runId,
      isStale: false,
    };
  }

  if (storedSession.runId === storedSelection.selectedRunId) {
    return {
      session: storedSession,
      runId: storedSelection.selectedRunId,
      isStale: false,
    };
  }

  const runBackedSession = sessions.find(
    (session) => session.runId === storedSelection.selectedRunId,
  );

  if (runBackedSession) {
    return {
      session: runBackedSession,
      runId: storedSelection.selectedRunId,
      isStale: false,
    };
  }

  return {
    session: defaultSession,
    runId: defaultSession?.runId,
    isStale: true,
  };
};

const formatWorkspaceRunTimeLabel = (timestamp?: string) => {
  if (!timestamp) {
    return "now";
  }

  const timestampDate = new Date(timestamp);
  if (Number.isNaN(timestampDate.getTime())) {
    return "now";
  }

  return timestampDate.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });
};

const getWorkspaceRunContentDispositionFilename = (header?: string) => {
  if (!header) {
    return undefined;
  }

  const utf8FilenameMatch = header.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf8FilenameMatch?.[1]) {
    return decodeURIComponent(utf8FilenameMatch[1].replaceAll('"', ""));
  }

  const filenameMatch = header.match(/filename="?([^";]+)"?/i);
  return filenameMatch?.[1];
};

const getWorkspaceRunExportFilename = (
  runId: string,
  format: "json" | "markdown",
  headers: Record<string, unknown>,
) => {
  const contentDisposition =
    typeof headers["content-disposition"] === "string"
      ? headers["content-disposition"]
      : typeof headers["Content-Disposition"] === "string"
        ? headers["Content-Disposition"]
        : undefined;
  const headerFilename =
    getWorkspaceRunContentDispositionFilename(contentDisposition);

  if (headerFilename) {
    return headerFilename;
  }

  const contentType =
    typeof headers["content-type"] === "string"
      ? headers["content-type"]
      : typeof headers["Content-Type"] === "string"
        ? headers["Content-Type"]
        : "";
  const extension =
    format === "markdown" || contentType.includes("markdown") ? "md" : "json";

  return `workspace-run-${runId}.${extension}`;
};

const RESTRICTED_EXPORT_PREVIEW_PATTERN =
  /(secret|password|token|api[_-]?key|credential|private\s+prompt|hidden\s+reasoning|raw(?:[_-]?|\s+)tool(?:[_-]?|\s+)(?:input|output))/i;

const getSafeWorkspaceRunExportErrorMessage = (error: unknown) => {
  const message = error instanceof Error ? error.message : "Try again.";

  return RESTRICTED_EXPORT_PREVIEW_PATTERN.test(message)
    ? "The export request failed. Sensitive error details were hidden."
    : message;
};

const readWorkspaceRunExportPreviewText = async (blob: Blob) => {
  try {
    return await blob.text();
  } catch {
    return "";
  }
};

const buildWorkspaceRunExportPreviewSummary = async (
  blob: Blob,
  format: WorkspaceRunExportFormat,
  rawText?: string,
) => {
  const text = rawText ?? (await readWorkspaceRunExportPreviewText(blob));
  const sizeLabel = `${blob.size} bytes`;
  const restrictedMarkerDetected = RESTRICTED_EXPORT_PREVIEW_PATTERN.test(text);
  const parts = [`${format.toUpperCase()} download prepared`, sizeLabel];

  if (format === "json" && text) {
    try {
      const parsed = JSON.parse(text) as Record<string, unknown>;
      const safeSectionCount = Object.keys(parsed).filter(
        (key) => !RESTRICTED_EXPORT_PREVIEW_PATTERN.test(key),
      ).length;
      parts.push(`${safeSectionCount} safe sections`);
    } catch {
      parts.push("response received");
    }
  } else if (format === "markdown") {
    parts.push("response received");
  }

  parts.push(
    restrictedMarkerDetected
      ? "restricted preview content hidden"
      : "restricted preview markers not shown",
  );

  return parts.join(" · ");
};

const createDefaultSession = (
  agentName: string,
): WorkspaceSidebarSessionItem => ({
  id: DEFAULT_WORKSPACE_SESSION_ID,
  title: "Default Session",
  agentName,
  timeLabel: "now",
  status: "PENDING",
  isLocalShell: true,
  isDefault: true,
});

const mapSharedWorkspaceSession = (
  session: WorkspaceSessionListItem,
): WorkspaceSidebarSessionItem => ({
  id: session.id,
  title: session.title,
  agentName: session.agentName,
  timeLabel: session.timeLabel,
  status: session.status ?? "PENDING",
  runId: session.runId ?? undefined,
  isLocalShell: false,
  isDefault: session.isDefault,
});

const orderWorkspaceSessionsWithDefaultFirst = (
  sessions: WorkspaceSidebarSessionItem[],
): WorkspaceSidebarSessionItem[] => {
  const defaultSession = sessions.find(isDefaultWorkspaceSession);
  if (!defaultSession) {
    return sessions;
  }

  return [
    defaultSession,
    ...sessions.filter((session) => session.id !== defaultSession.id),
  ];
};

const buildInitialWorkspaceSessions = (
  persistedSharedSessions: WorkspaceSidebarSessionItem[],
  agentName: string,
  { includeDefaultSession = true }: { includeDefaultSession?: boolean } = {},
): WorkspaceSidebarSessionItem[] => {
  if (persistedSharedSessions.length === 0) {
    return includeDefaultSession ? [createDefaultSession(agentName)] : [];
  }

  const hasBackendDefaultSession = persistedSharedSessions.some(
    (session) => session.isDefault,
  );
  const sessions =
    includeDefaultSession && !hasBackendDefaultSession
      ? [createDefaultSession(agentName), ...persistedSharedSessions]
      : persistedSharedSessions;

  return orderWorkspaceSessionsWithDefaultFirst(sessions);
};

const hasPersistedWorkspaceRunId = (session: WorkspaceSidebarSessionItem) =>
  typeof session.runId === "string" && session.runId.trim().length > 0;

const shouldIncludeWorkspaceSessionByFilter = (
  session: WorkspaceSidebarSessionItem,
  filter: RunFilter,
) => {
  if (filter === "all") {
    return true;
  }

  if (session.isLocalShell || !hasPersistedWorkspaceRunId(session)) {
    return false;
  }

  switch (filter) {
    case "active":
      return session.status === "RUNNING";
    case "pending":
      return session.status === "PENDING" || session.status === "BLOCKED";
    case "failed":
      return session.status === "FAILED";
    default:
      return false;
  }
};

const applyWorkspaceSessionSearchAndFilter = (
  sessions: WorkspaceSidebarSessionItem[],
  searchQuery: string,
  filter: RunFilter,
): WorkspaceSidebarSessionItem[] => {
  const normalizedQuery = searchQuery.trim().toLowerCase();
  const hasQuery = normalizedQuery.length > 0;

  return orderWorkspaceSessionsWithDefaultFirst(
    sessions.filter((session) => {
      const queryMatch =
        !hasQuery ||
        session.title.toLowerCase().includes(normalizedQuery) ||
        session.agentName.toLowerCase().includes(normalizedQuery);

      return (
        queryMatch && shouldIncludeWorkspaceSessionByFilter(session, filter)
      );
    }),
  );
};

const reconcileWorkspaceSessionsWithSharedSessions = (
  currentSessions: WorkspaceSidebarSessionItem[],
  persistedSharedSessions: WorkspaceSidebarSessionItem[],
  agentName: string,
  pendingPromotionSessionIds: Set<string>,
  {
    includeDefaultSession = true,
    selectedSessionIdToPreserve,
  }: {
    includeDefaultSession?: boolean;
    selectedSessionIdToPreserve?: string;
  } = {},
): WorkspaceSidebarSessionItem[] => {
  const persistedSessionIds = new Set(
    persistedSharedSessions.map((session) => session.id),
  );
  const sourceOfTruthSessions = buildInitialWorkspaceSessions(
    persistedSharedSessions,
    agentName,
    { includeDefaultSession },
  );
  const sourceOfTruthSessionIds = new Set(
    sourceOfTruthSessions.map((session) => session.id),
  );
  const preservedLocalShells = currentSessions.filter(
    (session) =>
      (includeDefaultSession || !isDefaultWorkspaceSession(session)) &&
      (session.isLocalShell ||
        pendingPromotionSessionIds.has(session.id) ||
        (includeDefaultSession &&
          session.id === selectedSessionIdToPreserve)) &&
      !persistedSessionIds.has(session.id) &&
      !sourceOfTruthSessionIds.has(session.id),
  );

  return orderWorkspaceSessionsWithDefaultFirst([
    ...sourceOfTruthSessions,
    ...preservedLocalShells,
  ]);
};

const asRecord = (value: unknown): Record<string, unknown> =>
  typeof value === "object" && value !== null
    ? (value as Record<string, unknown>)
    : {};

const asString = (value: unknown, fallback = "—") =>
  typeof value === "string" && value.trim() ? value : fallback;

const asDisplayString = (value: unknown) =>
  typeof value === "string" && value.trim() ? value : undefined;

const hasDisplayString = (...values: unknown[]) =>
  values.some((value) => asDisplayString(value) !== undefined);

const isPresent = <T,>(value: T | null | undefined): value is T =>
  value !== null && value !== undefined;

const asNumber = (value: unknown, fallback = 0) =>
  typeof value === "number" && Number.isFinite(value) ? value : fallback;

const asRunStatus = (value: unknown): AgentWorkspaceRun["status"] => {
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

const asError = (error: unknown) => (error instanceof Error ? error : null);

const asGuardrailsStatus = (
  value: unknown,
): AgentWorkspaceRun["guardrails"]["status"] => {
  if (value === "warning" || value === "failed") {
    return value;
  }
  return "pass";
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

// Support both events[]/items[] and type/eventType because the API docs and
// implementation may differ in naming while the workspace endpoint stabilizes.
const mapWorkspaceRunEventToTraceEvent = (
  event: WorkspaceRunEventItem,
): AgentWorkspaceRun["traceEvents"][number] => ({
  id: event.id,
  timestamp: event.timestamp ?? event.createdAt ?? "—",
  laneId: event.type ?? event.eventType ?? event.actor ?? "event",
  level: asTraceEventLevel(event.level),
  message: event.summary ?? event.message ?? event.type ?? "Workspace event",
});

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

const sumTraceRetryGroupDisplayCounts = (retryGroups?: TraceRetryGroup[]) => {
  if (!retryGroups?.length) {
    return undefined;
  }

  return retryGroups.reduce((sum, group) => sum + asNumber(group.count), 0);
};

const mapTraceEventToTimelineItem = (
  event: NormalizedTraceRawEvent,
  index: number,
): TraceTimelineItem => ({
  id: asString(event.id, `trace-raw-timeline-${index}`),
  tone: event.level === "error" || event.level === "warning" ? "amber" : "blue",
  time: asDisplayString(event.timestamp) ?? "",
  title: asDisplayString(event.laneId) ?? "",
  detail: asDisplayString(event.message) ?? "",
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
  const traceEvents = detailRawEvents;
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
      traceEvents,
      retryGroups: sectionRetryGroups,
      latencySamples: fallbackLatencySamples,
      metrics: fallbackMetrics,
    },
  };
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

const buildWorkspaceRunShell = (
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

const mapWorkspaceRunDetail = (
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
    guardrailChecks: (richDetail.guardrailChecks ?? []).map((check, index) => ({
      id: asString(check.id, `guardrail-check-${index}`),
      name: asString(check.name, "Guardrail check"),
      status:
        check.status === "warn" ||
        check.status === "warning" ||
        check.status === "failed"
          ? check.status
          : "pass",
      detail: asString(check.detail, "—"),
    })),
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
    memoryLedger: (richDetail.memoryLedger ?? []).map((item) => ({
      id: asString(item.id, `memory-${uuid()}`),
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
    opsEvalMetrics: (richDetail.opsEvalMetrics ?? []).map((metric) => ({
      id: asString(metric.id, `ops-${uuid()}`),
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

const getWorkspaceRunDetailUiSignature = (run: AgentWorkspaceRun) =>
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
    stages: run.stages.map(({ id, label, status }) => ({ id, label, status })),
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

export default function AgentWorkspacePage() {
  useGetConfig({});
  const { id } = useParams();
  const navigate = useCustomNavigate();
  const queryClient = useQueryClient();
  const { mutateAsync: getFlow } = useGetFlow();
  const {
    mutateAsync: createSharedWorkspaceRun,
    isPending: isCreatingSharedWorkspaceRun = false,
  } = usePostCreateSharedWorkspaceRun();
  const {
    mutateAsync: streamWorkspaceRunMessage,
    isPending: isStreamingWorkspaceRunMessage = false,
  } = usePostWorkspaceRunMessageStream();
  const { mutateAsync: branchWorkspaceRun, isPending: isBranchingRun } =
    usePostWorkspaceRunBranch();
  const {
    mutateAsync: cancelWorkspaceRun,
    isPending: isCancelingWorkspaceRun = false,
  } = usePostWorkspaceRunCancel();
  const { mutateAsync: exportWorkspaceRun, isPending: isExportingRun } =
    useGetWorkspaceRunExport();
  const {
    mutateAsync: rollbackWorkspaceRunMemory,
    isPending: isRollingBackMemory,
  } = usePostWorkspaceRunMemoryRollback();
  const {
    mutateAsync: resolveWorkspaceApproval,
    isPending: isResolvingApproval,
  } = usePostWorkspaceApprovalResolve();
  const {
    mutateAsync: exportWorkspaceRunMemory,
    isPending: isExportingMemory,
  } = useGetWorkspaceRunMemoryExport();
  const { mutateAsync: patchWorkspaceRun, isPending: isUpdatingRun } =
    usePatchWorkspaceRun();
  const { mutateAsync: renameSharedWorkspaceSession } =
    usePatchRenameSharedWorkspaceSession();
  const { mutateAsync: deleteSharedWorkspaceSession } =
    useDeleteSharedWorkspaceSession();
  const [sidebarSearchQuery, setSidebarSearchQuery] = useState("");
  const [sidebarFilter, setSidebarFilter] = useState<RunFilter>("all");
  const [debouncedSidebarSearchQuery, setDebouncedSidebarSearchQuery] =
    useState("");
  const mappedStatusFilter = useMemo(
    () => mapRunFilterToWorkspaceStatuses(sidebarFilter),
    [sidebarFilter],
  );
  const sharedSessionsSourceFlowId = id ?? "";
  const sharedSessionsSearchQuery = debouncedSidebarSearchQuery.trim();
  const activeSharedSessionsQueryKey = useMemo(
    () =>
      getSharedWorkspaceSessionsQueryKey({
        sourceFlowId: sharedSessionsSourceFlowId,
        q: sharedSessionsSearchQuery || undefined,
        status: mappedStatusFilter,
      }),
    [mappedStatusFilter, sharedSessionsSearchQuery, sharedSessionsSourceFlowId],
  );
  const hasActiveSharedSessionSearchOrFilter =
    sidebarSearchQuery.trim().length > 0 || sidebarFilter !== "all";
  const hasActiveSharedSessionSearchOrFilterRef = useRef(false);
  hasActiveSharedSessionSearchOrFilterRef.current =
    hasActiveSharedSessionSearchOrFilter;
  const limit = SHARED_WORKSPACE_SESSIONS_LIMIT;
  const {
    refetch: getSharedWorkspaceSessions,
    isFetching: isFetchingSharedWorkspaceSessions,
    error: sharedSessionsError,
  } = useGetSharedWorkspaceSessions(
    {
      sourceFlowId: sharedSessionsSourceFlowId,
      q: sharedSessionsSearchQuery || undefined,
      status: mappedStatusFilter,
      limit,
    },
    { enabled: false, retry: false },
  );
  const setCurrentFlow = useFlowsManagerStore((state) => state.setCurrentFlow);
  const setClientId = useUtilityStore((state) => state.setClientId);
  const setErrorData = useAlertStore((state) => state.setErrorData);
  const setSuccessData = useAlertStore((state) => state.setSuccessData);
  const [isLoading, setIsLoading] = useState(true);
  const isDark = useDarkStore((state) => state.dark);
  const theme = isDark ? workspaceDarkTheme : workspaceLightTheme;
  const [activeTab, setActiveTab] = useState<WorkspaceTab>("overview");
  const [traceConsoleTab, setTraceConsoleTab] = useState<TraceTab>("timeline");
  const [traceCollapsed, setTraceCollapsed] = useState(false);
  const [selectedSessionId, setSelectedSessionId] = useState<string>();
  const [selectedRunId, setSelectedRunId] = useState<string>();
  const [isRunMenuOpen, setIsRunMenuOpen] = useState(false);
  const [draftTitle, setDraftTitle] = useState("");
  const runMenuTitleInputRef = useRef<HTMLInputElement | null>(null);
  const [draftPinned, setDraftPinned] = useState(false);
  const [draftScopeLocked, setDraftScopeLocked] = useState(false);
  const [runActionError, setRunActionError] = useState<RunActionError | null>(
    null,
  );
  const [isCreatingLocalRun, setIsCreatingLocalRun] = useState(false);
  const [isAttachmentUploadInFlight, setIsAttachmentUploadInFlight] =
    useState(false);
  const [sharedPersistenceMode, setSharedPersistenceMode] =
    useState<SharedPersistenceMode>("unknown");
  const [workspaceSessions, setWorkspaceSessions] = useState<
    WorkspaceSidebarSessionItem[]
  >([]);
  const [persistedWorkspaceSessions, setPersistedWorkspaceSessions] = useState<
    WorkspaceSidebarSessionItem[]
  >([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [isLoadingMoreSessions, setIsLoadingMoreSessions] = useState(false);
  const [
    isRefreshingSharedWorkspaceSessionsForQuery,
    setIsRefreshingSharedWorkspaceSessionsForQuery,
  ] = useState(false);
  const { refetch: getMoreSharedWorkspaceSessions } =
    useGetSharedWorkspaceSessions(
      {
        sourceFlowId: sharedSessionsSourceFlowId,
        q: sharedSessionsSearchQuery || undefined,
        status: mappedStatusFilter,
        limit,
        cursor: nextCursor ?? undefined,
      },
      { enabled: false, retry: false },
    );
  const [workspaceRunsById, setWorkspaceRunsById] = useState<
    Record<string, AgentWorkspaceRun>
  >({});
  const [memoryActionError, setMemoryActionError] = useState<
    Error | string | null
  >(null);
  const [rollingBackMemoryEntryId, setRollingBackMemoryEntryId] = useState<
    string | null
  >(null);
  const [approvalActionError, setApprovalActionError] = useState<
    Error | string | null
  >(null);
  const [resolvingApprovalAction, setResolvingApprovalAction] =
    useState<ApprovalAction | null>(null);
  const workspaceRunsByIdRef = useRef(workspaceRunsById);
  const { value: sidebarWidth, setValue: setSidebarWidth } = useResizablePanel({
    defaultValue: DEFAULT_SIDEBAR_WIDTH,
    min: MIN_SIDEBAR_WIDTH,
    max: MAX_SIDEBAR_WIDTH,
    storageKey: STORAGE_KEYS.sidebarWidth,
  });
  const { value: inspectorWidth, setValue: setInspectorWidth } =
    useResizablePanel({
      defaultValue: DEFAULT_INSPECTOR_WIDTH,
      min: MIN_INSPECTOR_WIDTH,
      max: MAX_INSPECTOR_WIDTH,
      storageKey: STORAGE_KEYS.inspectorWidth,
    });
  const { value: traceHeight, setValue: setTraceHeight } = useResizablePanel({
    defaultValue: DEFAULT_TRACE_HEIGHT,
    min: MIN_TRACE_HEIGHT,
    max: MAX_TRACE_HEIGHT,
    storageKey: STORAGE_KEYS.traceHeight,
  });
  const [isSidebarDrawerOpen, setIsSidebarDrawerOpen] = useState(false);
  const [isInspectorDrawerOpen, setIsInspectorDrawerOpen] = useState(false);
  const sharedSessionsErrorMessage =
    sharedPersistenceMode === "unavailable"
      ? null
      : sharedSessionsError instanceof Error
        ? sharedSessionsError.message
        : null;
  const selectedSession = workspaceSessions.find(
    (session) => session.id === selectedSessionId,
  );
  const isSelectedRunScopedQueryEnabled =
    Boolean(selectedRunId) && selectedSession?.isLocalShell !== true;
  const selectedRunScopedQueryId = isSelectedRunScopedQueryEnabled
    ? selectedRunId
    : undefined;
  const inspectorSessionState: InspectorSessionState = !selectedSession
    ? "none"
    : isSelectedRunScopedQueryEnabled
      ? "persisted-run"
      : "local-shell";
  const isPersistedRunSelected = isSelectedRunScopedQueryEnabled;
  const inspectorEvidenceEnabled =
    isPersistedRunSelected && activeTab === "evidence";
  const inspectorMemoryEnabled =
    isPersistedRunSelected && activeTab === "memory";
  const searchInputRef = useRef<HTMLInputElement>(null);
  const dragCleanupRef = useRef<(() => void) | null>(null);
  const createRunGuardRef = useRef(false);
  const createRunGuardTimeoutRef = useRef<number | undefined>(undefined);
  const pendingPromotionSessionIdsRef = useRef(new Set<string>());
  const selectedSessionIdRef = useRef<string | undefined>(undefined);
  const selectedRunIdRef = useRef<string | undefined>(undefined);
  const isUpdatingRunRef = useRef(isUpdatingRun);
  const lastInspectorTraceDataRef = useRef<{
    runId?: string;
    summary?: Partial<WorkspaceTraceSummaryResponse> | null;
    detail?: Partial<WorkspaceTraceResponse> | null;
  }>({});
  const workspaceAgentNameRef = useRef("agent");
  const {
    data: workspaceRunDetail,
    isLoading: isWorkspaceRunDetailLoading,
    error: workspaceRunDetailError,
    refetch: refetchWorkspaceRunDetail,
  } = useGetWorkspaceRunDetail(
    { runId: selectedRunScopedQueryId },
    { enabled: isPersistedRunSelected, retry: false },
  );
  const {
    data: workspaceRunTopBarSummary,
    isLoading: isWorkspaceRunTopBarLoading,
    isFetching: isWorkspaceRunTopBarFetching,
    refetch: refetchWorkspaceRunTopBar,
  } = useGetWorkspaceRunTopBar(
    { runId: selectedRunScopedQueryId },
    { enabled: isPersistedRunSelected, retry: false },
  );
  const {
    data: workspaceRunMessages,
    isLoading: isWorkspaceRunMessagesLoading,
    isFetching: isWorkspaceRunMessagesFetching,
    error: workspaceRunMessagesError,
    refetch: refetchWorkspaceRunMessages,
  } = useGetWorkspaceRunMessages(
    { runId: selectedRunScopedQueryId, limit: 50, order_by: "timestamp" },
    { enabled: isPersistedRunSelected, retry: false },
  );
  const mainTraceEnabled = isPersistedRunSelected && activeTab === "trace";
  const mainGuardrailsEnabled =
    isPersistedRunSelected && activeTab === "guardrails";
  const runScopedOpsAvailable = isPersistedRunSelected;
  const mainOpsEnabled = runScopedOpsAvailable && activeTab === "ops";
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
  const {
    data: workspaceRunGuardrails,
    isLoading: isWorkspaceRunGuardrailsLoading,
    isFetching: isWorkspaceRunGuardrailsFetching,
    error: workspaceRunGuardrailsError,
    refetch: refetchWorkspaceRunGuardrails,
  } = useGetWorkspaceRunGuardrails(
    { runId: selectedRunScopedQueryId },
    { enabled: mainGuardrailsEnabled, retry: false },
  );
  const {
    data: workspaceRunEvidence,
    isLoading: isWorkspaceRunEvidenceLoading,
    isFetching: isWorkspaceRunEvidenceFetching,
    error: workspaceRunEvidenceError,
    refetch: refetchWorkspaceRunEvidence,
  } = useGetWorkspaceRunEvidence(
    { runId: selectedRunScopedQueryId },
    { enabled: inspectorEvidenceEnabled, retry: false },
  );
  const {
    data: workspaceRunTraceSummary,
    isLoading: isWorkspaceRunTraceSummaryLoading,
    isFetching: isWorkspaceRunTraceSummaryFetching,
    error: workspaceRunTraceSummaryError,
    refetch: refetchWorkspaceRunTraceSummary,
  } = useGetWorkspaceRunTraceSummary(
    { runId: selectedRunScopedQueryId },
    { enabled: mainTraceEnabled, retry: false },
  );
  const {
    data: workspaceRunTrace,
    isLoading: isWorkspaceRunTraceLoading,
    isFetching: isWorkspaceRunTraceFetching,
    error: workspaceRunTraceError,
    refetch: refetchWorkspaceRunTrace,
  } = useGetWorkspaceRunTrace(
    { runId: selectedRunScopedQueryId },
    { enabled: mainTraceEnabled, retry: false },
  );
  const {
    data: workspaceRunMemory,
    isLoading: isWorkspaceRunMemoryLoading,
    isFetching: isWorkspaceRunMemoryFetching,
    error: workspaceRunMemoryError,
    refetch: refetchWorkspaceRunMemory,
  } = useGetWorkspaceRunMemory(
    { runId: selectedRunScopedQueryId },
    { enabled: inspectorMemoryEnabled, retry: false },
  );
  const {
    data: workspaceRunOps,
    isLoading: isWorkspaceRunOpsLoading,
    isFetching: isWorkspaceRunOpsFetching,
    error: workspaceRunOpsError,
    refetch: refetchWorkspaceRunOps,
  } = useGetWorkspaceRunOps(
    { runId: selectedRunScopedQueryId },
    { enabled: mainOpsEnabled, retry: false },
  );
  const { data: consoleWorkspaceRunTraceSummary } =
    useGetWorkspaceRunTraceSummary(
      { runId: selectedRunScopedQueryId },
      { enabled: consoleTraceEnabled, retry: false },
    );
  const { data: consoleWorkspaceRunTrace } = useGetWorkspaceRunTrace(
    { runId: selectedRunScopedQueryId },
    { enabled: consoleTraceEnabled, retry: false },
  );
  useEffect(() => {
    if (!selectedRunId) {
      lastInspectorTraceDataRef.current = {};
      return;
    }

    if (workspaceRunTraceSummary || workspaceRunTrace) {
      lastInspectorTraceDataRef.current = {
        runId: selectedRunId,
        summary:
          workspaceRunTraceSummary ??
          (lastInspectorTraceDataRef.current.runId === selectedRunId
            ? lastInspectorTraceDataRef.current.summary
            : undefined),
        detail:
          workspaceRunTrace ??
          (lastInspectorTraceDataRef.current.runId === selectedRunId
            ? lastInspectorTraceDataRef.current.detail
            : undefined),
      };
    }
  }, [selectedRunId, workspaceRunTrace, workspaceRunTraceSummary]);
  const {
    data: consoleWorkspaceRunEvents,
    isLoading: isConsoleWorkspaceRunEventsLoading,
    isFetching: isConsoleWorkspaceRunEventsFetching,
    error: consoleWorkspaceRunEventsError,
    refetch: refetchConsoleWorkspaceRunEvents,
  } = useGetWorkspaceRunEvents(
    { runId: selectedRunScopedQueryId, limit: 100 },
    { enabled: consoleRawEventsEnabled, retry: false },
  );
  const lastConsoleWorkspaceRunTraceRef = useRef<{
    runId?: string;
    trace?: typeof consoleWorkspaceRunTrace;
  }>({});

  if (selectedRunId !== lastConsoleWorkspaceRunTraceRef.current.runId) {
    lastConsoleWorkspaceRunTraceRef.current = { runId: selectedRunId };
  }

  if (consoleWorkspaceRunTrace) {
    lastConsoleWorkspaceRunTraceRef.current = {
      runId: selectedRunId,
      trace: consoleWorkspaceRunTrace,
    };
  }

  const {
    data: consoleWorkspaceRunGuardrails,
    isLoading: isConsoleWorkspaceRunGuardrailsLoading,
    isFetching: isConsoleWorkspaceRunGuardrailsFetching,
    error: consoleWorkspaceRunGuardrailsError,
    refetch: refetchConsoleWorkspaceRunGuardrails,
  } = useGetWorkspaceRunGuardrails(
    { runId: selectedRunScopedQueryId },
    { enabled: consoleGuardrailsEnabled, retry: false },
  );
  const { data: consoleWorkspaceRunOps } = useGetWorkspaceRunOps(
    { runId: selectedRunScopedQueryId },
    { enabled: consoleOpsEnabled, retry: false },
  );
  const requestRef = useRef(0);
  const sharedSessionQueryKeyRef = useRef<string | undefined>(undefined);

  useEffect(() => {
    const debounceTimeoutId = window.setTimeout(() => {
      setDebouncedSidebarSearchQuery(sidebarSearchQuery);
    }, 250);

    return () => {
      window.clearTimeout(debounceTimeoutId);
    };
  }, [sidebarSearchQuery]);

  useEffect(() => {
    isUpdatingRunRef.current = isUpdatingRun;
  }, [isUpdatingRun]);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      const isMacPlatform = isMacLikePlatform();
      const hasPreferredModifier = isMacPlatform
        ? event.metaKey
        : event.ctrlKey;

      if (
        event.key.toLowerCase() !== "k" ||
        !hasPreferredModifier ||
        event.altKey ||
        event.shiftKey ||
        isUnsafeShortcutTarget(event.target)
      ) {
        return;
      }

      // Keep the parent-owned sidebar shortcut local to safe page chrome
      // so text-editing controls keep their native browser and typing behavior.
      event.preventDefault();
      searchInputRef.current?.focus();
    };

    window.addEventListener("keydown", handleKeyDown);

    return () => {
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  const syncWorkspaceSessions = useCallback(
    (
      updater: (
        sessions: WorkspaceSidebarSessionItem[],
      ) => WorkspaceSidebarSessionItem[],
    ) => {
      setWorkspaceSessions((currentSessions) => updater(currentSessions));
    },
    [],
  );

  const selectWorkspaceSessionAndRun = useCallback(
    (sessionId: string | undefined, runId: string | undefined) => {
      selectedSessionIdRef.current = sessionId;
      selectedRunIdRef.current = runId;
      setSelectedSessionId(sessionId);
      setSelectedRunId(runId);

      if (id) {
        writeStoredWorkspaceSelection(id, sessionId, runId);
      }
    },
    [id],
  );

  const fallbackToDefaultWorkspaceSession = useCallback(
    (
      sessions: WorkspaceSidebarSessionItem[],
      { clearStorage = false } = {},
    ) => {
      if (id && clearStorage) {
        clearStoredWorkspaceSelection(id);
      }

      const defaultSession = getDefaultWorkspaceSession(sessions);
      selectWorkspaceSessionAndRun(defaultSession?.id, defaultSession?.runId);
    },
    [id, selectWorkspaceSessionAndRun],
  );

  const reconcilePersistedSharedSessions = useCallback(
    (
      persistedSharedSessions: WorkspaceSidebarSessionItem[],
      {
        includeDefaultSession = !hasActiveSharedSessionSearchOrFilterRef.current,
        restoreStoredSelection = false,
      }: {
        includeDefaultSession?: boolean;
        restoreStoredSelection?: boolean;
      } = {},
    ) => {
      setWorkspaceSessions((currentSessions) => {
        const reconciledSessions = reconcileWorkspaceSessionsWithSharedSessions(
          currentSessions,
          persistedSharedSessions,
          workspaceAgentNameRef.current,
          pendingPromotionSessionIdsRef.current,
          {
            includeDefaultSession,
            selectedSessionIdToPreserve: selectedSessionIdRef.current,
          },
        );
        if (restoreStoredSelection && id) {
          const currentSelectedSession = currentSessions.find(
            (session) => session.id === selectedSessionIdRef.current,
          );
          if (
            currentSelectedSession &&
            !isDefaultWorkspaceSession(currentSelectedSession)
          ) {
            return reconciledSessions;
          }

          const storedWorkspaceSelection = readStoredWorkspaceSelection(id);
          if (storedWorkspaceSelection.selectedSessionId) {
            const storedSelection = resolveStoredWorkspaceSelection(
              id,
              reconciledSessions,
            );
            if (storedSelection.isStale) {
              clearStoredWorkspaceSelection(id);
            }
            selectWorkspaceSessionAndRun(
              storedSelection.session?.id,
              storedSelection.runId,
            );
            return reconciledSessions;
          }

          const defaultSession = getDefaultWorkspaceSession(reconciledSessions);
          if (
            defaultSession &&
            defaultSession.id !== selectedSessionIdRef.current
          ) {
            selectWorkspaceSessionAndRun(
              defaultSession.id,
              defaultSession.runId,
            );
            return reconciledSessions;
          }
        }

        const selectedId = selectedSessionIdRef.current;

        if (selectedId) {
          const selectedSessionStillExists = reconciledSessions.some(
            (session) => session.id === selectedId,
          );
          const currentSelectedSession = currentSessions.find(
            (session) => session.id === selectedId,
          );
          const shouldResetSelectedSession =
            !selectedSessionStillExists &&
            !selectedId.startsWith("local-workspace-session-") &&
            !currentSelectedSession?.isLocalShell &&
            !pendingPromotionSessionIdsRef.current.has(selectedId);

          if (shouldResetSelectedSession) {
            fallbackToDefaultWorkspaceSession(reconciledSessions);
          }
        } else {
          const defaultSession = getDefaultWorkspaceSession(reconciledSessions);
          if (defaultSession) {
            selectWorkspaceSessionAndRun(
              defaultSession.id,
              defaultSession.runId,
            );
          }
        }

        return reconciledSessions;
      });
    },
    [fallbackToDefaultWorkspaceSession, id, selectWorkspaceSessionAndRun],
  );

  const selectedSessionRef = useRef<WorkspaceSidebarSessionItem | undefined>(
    undefined,
  );

  useEffect(() => {
    selectedSessionRef.current = selectedSession;
  }, [selectedSession]);

  useEffect(() => {
    if (sharedSessionQueryKeyRef.current === undefined) {
      sharedSessionQueryKeyRef.current = activeSharedSessionsQueryKey;
      return;
    }

    if (sharedSessionQueryKeyRef.current === activeSharedSessionsQueryKey) {
      return;
    }

    sharedSessionQueryKeyRef.current = activeSharedSessionsQueryKey;
    setPersistedWorkspaceSessions([]);
    setNextCursor(null);
    setIsLoadingMoreSessions(false);
    reconcilePersistedSharedSessions([], {
      includeDefaultSession: !hasActiveSharedSessionSearchOrFilter,
    });
  }, [activeSharedSessionsQueryKey, reconcilePersistedSharedSessions]);

  const refreshSharedWorkspaceSessionsFromStream = useCallback(() => {
    if (sharedPersistenceMode !== "available" || !id) {
      return;
    }

    const queryKey = activeSharedSessionsQueryKey;

    void getSharedWorkspaceSessions()
      .then((sharedSessionsResult) => {
        if (sharedSessionQueryKeyRef.current !== queryKey) {
          return;
        }

        const refreshedSessions =
          sharedSessionsResult.data?.items.map(mapSharedWorkspaceSession) ?? [];
        setPersistedWorkspaceSessions(refreshedSessions);
        setNextCursor(sharedSessionsResult.data?.nextCursor ?? null);
        reconcilePersistedSharedSessions(refreshedSessions);
      })
      .catch(() => {
        // Streaming is advisory; static query retry controls own user-visible errors.
      });
  }, [
    activeSharedSessionsQueryKey,
    getSharedWorkspaceSessions,
    id,
    reconcilePersistedSharedSessions,
    sharedPersistenceMode,
  ]);

  const applyWorkspaceConversationStreamEventToCache = useCallback(
    (runId: string, event: Parameters<typeof reduceWorkspaceRunEvent>[0]) => {
      const metadataReduction = reduceWorkspaceConversationStreamEvent(
        undefined,
        event,
      );
      let streamStatus = metadataReduction.status;
      let streamError = metadataReduction.error;

      if (
        metadataReduction.type !== "message.created" &&
        metadataReduction.type !== "message.delta" &&
        metadataReduction.type !== "message.completed" &&
        metadataReduction.type !== "workspace.error"
      ) {
        return { status: streamStatus, error: streamError };
      }

      queryClient.setQueriesData<WorkspaceRunMessageListResponse>(
        { queryKey: ["useGetWorkspaceRunMessages", runId] },
        (currentMessages) => {
          const reduction = reduceWorkspaceConversationStreamEvent(
            currentMessages,
            event,
          );
          streamStatus = reduction.status;
          streamError = reduction.error;
          return reduction.messages ?? currentMessages;
        },
      );

      return { status: streamStatus, error: streamError };
    },
    [queryClient],
  );

  const markWorkspaceRunStreamingMessagesStopped = useCallback(
    (runId: string) => {
      queryClient.setQueriesData<WorkspaceRunMessageListResponse>(
        { queryKey: ["useGetWorkspaceRunMessages", runId] },
        (currentMessages) => {
          if (!currentMessages) {
            return currentMessages;
          }

          return {
            ...currentMessages,
            items: currentMessages.items.map((message) =>
              message.streaming
                ? {
                    ...message,
                    streaming: false,
                    streamStopped: true,
                    clientOnly: true,
                  }
                : message,
            ),
          };
        },
      );
    },
    [queryClient],
  );

  const reconcileWorkspaceSessionFromStream = useCallback(
    (session: WorkspaceSidebarSessionItem, mode: "upsert" | "remove") => {
      const reconcile = (sessions: WorkspaceSidebarSessionItem[]) => {
        if (mode === "remove") {
          return sessions.filter((item) => item.id !== session.id);
        }

        const existingSession = sessions.find((item) => item.id === session.id);
        if (!existingSession) {
          return orderWorkspaceSessionsWithDefaultFirst([...sessions, session]);
        }

        return sessions.map((item) =>
          item.id === session.id ? { ...item, ...session } : item,
        );
      };

      setWorkspaceSessions(reconcile);
      setPersistedWorkspaceSessions(reconcile);

      if (mode === "remove" && selectedSessionIdRef.current === session.id) {
        const defaultSession = workspaceSessions.find(
          isDefaultWorkspaceSession,
        );
        selectWorkspaceSessionAndRun(
          defaultSession?.id ?? DEFAULT_WORKSPACE_SESSION_ID,
          defaultSession?.runId,
        );
      }
    },
    [selectWorkspaceSessionAndRun, workspaceSessions],
  );

  const handleWorkspaceRunStreamEvent = useCallback(
    (event: Parameters<typeof reduceWorkspaceRunEvent>[0]) => {
      const currentSelectedRunId = selectedRunIdRef.current;
      const reduction = reduceWorkspaceRunEvent(event, currentSelectedRunId);
      const eventRunId = reduction.runId;
      const isStaleRunEvent =
        !!eventRunId &&
        !!currentSelectedRunId &&
        eventRunId !== currentSelectedRunId;

      if (!reduction.known || reduction.malformed || isStaleRunEvent) {
        return;
      }

      if (eventRunId && (reduction.status || reduction.traceEvent)) {
        setWorkspaceRunsById((currentRuns) =>
          applyWorkspaceRunEventReduction(currentRuns, reduction, (runId) =>
            buildWorkspaceRunShell(runId, selectedSession),
          ),
        );
      }

      if (
        eventRunId &&
        reduction.status &&
        eventRunId === currentSelectedRunId
      ) {
        syncWorkspaceSessions((currentSessions) =>
          currentSessions.map((session) =>
            session.runId === eventRunId
              ? { ...session, status: reduction.status ?? session.status }
              : session,
          ),
        );
      }

      if (eventRunId) {
        const conversationReduction =
          applyWorkspaceConversationStreamEventToCache(eventRunId, event);

        if (conversationReduction.status && !reduction.status) {
          setWorkspaceRunsById((currentRuns) =>
            applyWorkspaceRunEventReduction(
              currentRuns,
              {
                ...reduction,
                status: conversationReduction.status,
              },
              (runId) => buildWorkspaceRunShell(runId, selectedSession),
            ),
          );
        }

        if (conversationReduction.error) {
          setErrorData({
            title: "Workspace run stream error",
            list: [conversationReduction.error],
          });
        }
      }

      if (reduction.session) {
        reconcileWorkspaceSessionFromStream(
          reduction.session,
          reduction.shouldRemoveSession || reduction.shouldArchiveSession
            ? "remove"
            : "upsert",
        );
      } else if (reduction.shouldRefetchSharedSessions) {
        refreshSharedWorkspaceSessionsFromStream();
      }

      if (eventRunId) {
        if (reduction.shouldRefetchRunDetail) {
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunDetail", eventRunId],
          });
          if (eventRunId === currentSelectedRunId) {
            void refetchWorkspaceRunDetail();
          }
        }

        if (reduction.shouldRefetchTopBar) {
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunTopBar", eventRunId],
          });
          if (eventRunId === currentSelectedRunId) {
            void refetchWorkspaceRunTopBar();
          }
        }

        if (reduction.shouldRefetchMessages) {
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunMessages", eventRunId],
          });
          if (eventRunId === currentSelectedRunId) {
            void refetchWorkspaceRunMessages();
          }
        }

        if (reduction.shouldRefetchEvents) {
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunEvents", eventRunId],
          });
          if (eventRunId === currentSelectedRunId) {
            void refetchConsoleWorkspaceRunEvents();
          }
        }

        if (reduction.shouldRefetchTrace) {
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunTrace", eventRunId],
          });
          if (eventRunId === currentSelectedRunId) {
            void refetchWorkspaceRunTrace();
          }
        }

        if (reduction.shouldRefetchTraceSummary) {
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunTraceSummary", eventRunId],
          });
          if (eventRunId === currentSelectedRunId) {
            void refetchWorkspaceRunTraceSummary();
          }
        }

        if (reduction.shouldRefetchGuardrails) {
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunGuardrails", eventRunId],
          });
          if (eventRunId === currentSelectedRunId) {
            void refetchWorkspaceRunGuardrails();
          }
        }

        if (reduction.shouldRefetchMemory) {
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunMemory", eventRunId],
          });
          if (eventRunId === currentSelectedRunId) {
            void refetchWorkspaceRunMemory();
          }
        }

        if (reduction.shouldRefetchOps) {
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunOps", eventRunId],
          });
          if (eventRunId === currentSelectedRunId) {
            void refetchWorkspaceRunOps();
          }
        }
      }
    },
    [
      applyWorkspaceConversationStreamEventToCache,
      queryClient,
      reconcileWorkspaceSessionFromStream,
      refetchConsoleWorkspaceRunEvents,
      refetchWorkspaceRunDetail,
      refetchWorkspaceRunTopBar,
      refetchWorkspaceRunGuardrails,
      refetchWorkspaceRunMemory,
      refetchWorkspaceRunMessages,
      refetchWorkspaceRunOps,
      refetchWorkspaceRunTrace,
      refetchWorkspaceRunTraceSummary,
      refreshSharedWorkspaceSessionsFromStream,
      selectedSession,
      syncWorkspaceSessions,
    ],
  );

  // TODO: resolve the run event stream schema drift before treating the docs
  // as the final stream contract: docs/jai/agent-workspace-ui-layout.md lists
  // session lifecycle reducer events but its SSE envelope omits session.renamed,
  // session.deleted, and session.archived from the supported event names.
  const workspaceRunStreamState = useWorkspaceRunEventsStream(
    selectedRunScopedQueryId,
    { onCanonicalEvent: handleWorkspaceRunStreamEvent },
    { streamUrl: "events" },
  );

  useEffect(() => {
    if (sharedPersistenceMode !== "available" || !id) {
      setIsRefreshingSharedWorkspaceSessionsForQuery(false);
      return;
    }

    let cancelled = false;

    const queryKey = activeSharedSessionsQueryKey;

    const refetchSharedWorkspaceSessions = async () => {
      setIsRefreshingSharedWorkspaceSessionsForQuery(true);
      try {
        const sharedSessionsResult = await getSharedWorkspaceSessions();
        if (cancelled || sharedSessionQueryKeyRef.current !== queryKey) {
          return;
        }

        const persistedSharedSessions =
          sharedSessionsResult.data?.items.map(mapSharedWorkspaceSession) ?? [];
        setPersistedWorkspaceSessions(persistedSharedSessions);
        setNextCursor(sharedSessionsResult.data?.nextCursor ?? null);
        reconcilePersistedSharedSessions(persistedSharedSessions);
      } catch (error) {
        if (cancelled || sharedSessionQueryKeyRef.current !== queryKey) {
          return;
        }

        if (isSharedWorkspaceIdentityGateError(error)) {
          setSharedPersistenceMode("unavailable");
        } else {
          setErrorData({
            title: "Unable to refresh workspace sessions",
            list: [error instanceof Error ? error.message : "Try again."],
          });
        }
      } finally {
        if (!cancelled && sharedSessionQueryKeyRef.current === queryKey) {
          setIsRefreshingSharedWorkspaceSessionsForQuery(false);
        }
      }
    };

    void refetchSharedWorkspaceSessions();

    return () => {
      cancelled = true;
    };
  }, [
    activeSharedSessionsQueryKey,
    sharedPersistenceMode,
    id,
    getSharedWorkspaceSessions,
    reconcilePersistedSharedSessions,
    setErrorData,
  ]);

  useEffect(() => {
    workspaceRunsByIdRef.current = workspaceRunsById;
  }, [workspaceRunsById]);

  useEffect(() => {
    if (!selectedRunId || !workspaceRunDetailError) {
      return;
    }

    const status = getErrorStatus(workspaceRunDetailError);
    if (status !== 401 && status !== 403 && status !== 404) {
      return;
    }

    fallbackToDefaultWorkspaceSession(workspaceSessions, {
      clearStorage: true,
    });
  }, [
    fallbackToDefaultWorkspaceSession,
    selectedRunId,
    workspaceRunDetailError,
    workspaceSessions,
  ]);

  useEffect(() => {
    if (!workspaceRunDetail || isUpdatingRunRef.current) return;

    const mappedRun = mapWorkspaceRunDetail(
      workspaceRunDetail,
      selectedSessionRef.current,
    );
    const currentRun = workspaceRunsByIdRef.current[workspaceRunDetail.id];
    const hasChanged =
      !currentRun ||
      getWorkspaceRunDetailUiSignature(currentRun) !==
        getWorkspaceRunDetailUiSignature(mappedRun);

    if (!hasChanged) return;

    setWorkspaceRunsById((currentRuns) => ({
      ...currentRuns,
      [workspaceRunDetail.id]: mappedRun,
    }));

    if (!currentRun) return;

    syncWorkspaceSessions((currentSessions) => {
      let changed = false;
      const nextSessions = currentSessions.map((session) => {
        if (session.runId !== workspaceRunDetail.id) {
          return session;
        }

        const nextSession = {
          ...session,
          title: mappedRun.title,
          agentName: mappedRun.agentName,
          status: mappedRun.status,
          timeLabel: formatWorkspaceRunTimeLabel(
            workspaceRunDetail.updatedAt ??
              workspaceRunDetail.startedAt ??
              undefined,
          ),
        };

        changed =
          changed ||
          session.title !== nextSession.title ||
          session.agentName !== nextSession.agentName ||
          session.status !== nextSession.status ||
          session.timeLabel !== nextSession.timeLabel;

        return nextSession;
      });

      return changed ? nextSessions : currentSessions;
    });
  }, [syncWorkspaceSessions, workspaceRunDetail]);

  useEffect(() => {
    if (!workspaceRunTopBarSummary) return;

    const selectedRunId = selectedRunIdRef.current;
    if (workspaceRunTopBarSummary.id !== selectedRunId) return;

    const currentRun =
      workspaceRunsByIdRef.current[workspaceRunTopBarSummary.id];
    if (!currentRun) return;

    const mergedRun = mergeWorkspaceRunTopBarSummary(
      currentRun,
      workspaceRunTopBarSummary,
    );
    if (
      getWorkspaceRunDetailUiSignature(currentRun) ===
      getWorkspaceRunDetailUiSignature(mergedRun)
    ) {
      return;
    }

    setWorkspaceRunsById((currentRuns) => {
      if (workspaceRunTopBarSummary.id !== selectedRunIdRef.current) {
        return currentRuns;
      }

      const existingRun = currentRuns[workspaceRunTopBarSummary.id];
      if (!existingRun) {
        return currentRuns;
      }

      const nextRun = mergeWorkspaceRunTopBarSummary(
        existingRun,
        workspaceRunTopBarSummary,
      );
      if (
        getWorkspaceRunDetailUiSignature(existingRun) ===
        getWorkspaceRunDetailUiSignature(nextRun)
      ) {
        return currentRuns;
      }

      return {
        ...currentRuns,
        [workspaceRunTopBarSummary.id]: nextRun,
      };
    });

    syncWorkspaceSessions((currentSessions) => {
      let changed = false;
      const nextSessions = currentSessions.map((session) => {
        if (session.runId !== workspaceRunTopBarSummary.id) {
          return session;
        }

        const nextSession = {
          ...session,
          title: workspaceRunTopBarSummary.title,
          status: asRunStatus(workspaceRunTopBarSummary.status),
        };

        changed =
          changed ||
          session.title !== nextSession.title ||
          session.status !== nextSession.status;

        return nextSession;
      });

      return changed ? nextSessions : currentSessions;
    });
  }, [syncWorkspaceSessions, workspaceRunTopBarSummary]);

  const selectedWorkspaceRun: AgentWorkspaceRun | undefined = selectedRunId
    ? workspaceRunsById[selectedRunId]
    : undefined;
  const workspaceRunShell = buildWorkspaceRunShell(
    selectedRunId ?? "workspace-run-shell",
    selectedSession,
  );
  const workspaceRunForChrome = selectedWorkspaceRun ?? workspaceRunShell;
  const traceConsoleRun = useMemo<AgentWorkspaceRun>(() => {
    const baseTraceConsoleRun = selectedWorkspaceRun ?? workspaceRunForChrome;
    const consoleWorkspaceRunEventRows =
      consoleWorkspaceRunEvents?.events ??
      consoleWorkspaceRunEvents?.items ??
      [];
    const fallbackConsoleWorkspaceRunTrace =
      lastConsoleWorkspaceRunTraceRef.current.runId === selectedRunId
        ? lastConsoleWorkspaceRunTraceRef.current.trace
        : undefined;
    const consoleRawTraceEvents =
      (consoleWorkspaceRunTrace ?? fallbackConsoleWorkspaceRunTrace)
        ?.rawEvents ?? [];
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
      consoleWorkspaceRunTrace ?? fallbackConsoleWorkspaceRunTrace;
    const traceRetryGroups = consoleTraceForRetryGroups
      ? mapWorkspaceTraceRetryGroups(
          consoleTraceForRetryGroups.retryGroups ?? [],
        )
      : [];
    const metrics = mergeWorkspaceRunMetrics({
      fallbackMetrics: baseTraceConsoleRun.metrics,
      normalizedEventCount: normalizedTraceEventCount,
      opsResponse: consoleWorkspaceRunOps,
      retryGroups: traceRetryGroups,
    });
    const consoleGuardrailsSummary = asRecord(
      consoleWorkspaceRunGuardrails?.summary,
    );
    const consoleGuardrailChecks = consoleWorkspaceRunGuardrails?.checks ?? [];
    const consoleGuardrailEvents = consoleWorkspaceRunGuardrails?.events ?? [];
    const hasMeaningfulConsoleGuardrailsSummary =
      asNumber(consoleGuardrailsSummary.passed) > 0 ||
      asNumber(consoleGuardrailsSummary.total) > 0 ||
      consoleGuardrailsSummary.status === "warning" ||
      consoleGuardrailsSummary.status === "failed";
    const hasConsoleGuardrailsData = Boolean(
      consoleWorkspaceRunGuardrails &&
        (hasMeaningfulConsoleGuardrailsSummary ||
          consoleGuardrailChecks.length > 0 ||
          consoleGuardrailEvents.length > 0),
    );

    // Keep center main-tab data separate from the bottom debug drawer display model.
    return {
      ...baseTraceConsoleRun,
      trace: consoleTraceForRetryGroups
        ? {
            ...baseTraceConsoleRun.trace,
            axisLabels: (consoleWorkspaceRunTraceSummary?.timeline ?? [])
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
        ? consoleGuardrailChecks.map((check, index) => ({
            id: asString(check.id, `guardrail-check-${index}`),
            name: asString(check.name, "Guardrail check"),
            status:
              check.status === "warn" ||
              check.status === "warning" ||
              check.status === "failed"
                ? check.status
                : "pass",
            detail: asString(check.detail, "—"),
          }))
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
      latencySamples: consoleWorkspaceRunOps
        ? consoleWorkspaceRunOps.latencySamples.map((sample, index) => ({
            timestamp: asString(sample.timestamp, `sample-${index}`),
            p50Ms: asNumber(sample.p50Ms),
            p95Ms: asNumber(sample.p95Ms),
          }))
        : baseTraceConsoleRun.latencySamples,
    };
  }, [
    consoleWorkspaceRunEvents,
    consoleWorkspaceRunGuardrails,
    consoleWorkspaceRunOps,
    consoleWorkspaceRunTrace,
    consoleWorkspaceRunTraceSummary,
    selectedRunId,
    selectedWorkspaceRun,
    workspaceRunForChrome,
  ]);

  // Guardrails keeps an explicit run-detail fallback while the dedicated
  // /guardrails response is absent so persisted legacy runs remain inspectable
  // without letting section components own query or fallback decisions.
  const normalizedGuardrailsSectionData = normalizeGuardrailsSection({
    apiData: workspaceRunGuardrails,
    fallbackRun: workspaceRunForChrome,
  });
  const normalizedEvidenceSectionData =
    normalizeEvidenceSection(workspaceRunEvidence);
  const cachedInspectorTraceData =
    lastInspectorTraceDataRef.current.runId === selectedRunId
      ? lastInspectorTraceDataRef.current
      : {};
  const inspectorTraceSummaryData =
    workspaceRunTraceSummary ?? cachedInspectorTraceData.summary;
  const inspectorTraceDetailData =
    workspaceRunTrace ?? cachedInspectorTraceData.detail;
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
  const normalizedTraceSummarySectionData = hasInspectorTraceSummaryData
    ? normalizedTraceInspector.summary
    : undefined;
  const normalizedTraceDetailSectionData = hasInspectorTraceDetailData
    ? normalizedTraceInspector.detail
    : undefined;
  const normalizedTraceSectionData =
    hasInspectorTraceSummaryData || hasInspectorTraceDetailData
      ? normalizedTraceInspector.sectionData
      : undefined;
  const normalizedMemorySectionData =
    normalizeMemorySection(workspaceRunMemory);
  const normalizedOpsSectionData = workspaceRunOps
    ? normalizeOpsSection(workspaceRunOps)
    : undefined;
  const reconciledWorkspaceRunMessages = useMemo(
    () =>
      workspaceRunMessages
        ? reconcileClientOnlyUserPromptMessages(workspaceRunMessages, {
            runId: selectedRunId,
          })
        : workspaceRunMessages,
    [selectedRunId, workspaceRunMessages],
  );

  useEffect(() => {
    if (
      !selectedRunId ||
      !workspaceRunMessages ||
      reconciledWorkspaceRunMessages === workspaceRunMessages
    ) {
      return;
    }

    queryClient.setQueriesData<WorkspaceRunMessageListResponse>(
      { queryKey: ["useGetWorkspaceRunMessages", selectedRunId] },
      (currentMessages) =>
        currentMessages
          ? reconcileClientOnlyUserPromptMessages(currentMessages, {
              runId: selectedRunId,
            })
          : currentMessages,
    );
  }, [
    queryClient,
    reconciledWorkspaceRunMessages,
    selectedRunId,
    workspaceRunMessages,
  ]);

  const mainPanelData = {
    messages: {
      data: reconciledWorkspaceRunMessages?.items ?? [],
      loading: !!selectedRunId && isWorkspaceRunMessagesLoading,
      error: isRequestCancellationError(workspaceRunMessagesError)
        ? null
        : asError(workspaceRunMessagesError),
      retry: () => void refetchWorkspaceRunMessages(),
    },
  };

  useEffect(
    () => () => {
      dragCleanupRef.current?.();
      if (createRunGuardTimeoutRef.current !== undefined) {
        window.clearTimeout(createRunGuardTimeoutRef.current);
      }
    },
    [],
  );

  const startSidebarResize = useCallback(
    (event: ReactPointerEvent<HTMLDivElement>) => {
      dragCleanupRef.current?.();
      event.preventDefault();

      const startX = event.clientX;
      const startWidth = sidebarWidth;
      const previousCursor = document.body.style.cursor;
      const previousUserSelect = document.body.style.userSelect;

      document.body.style.cursor = "col-resize";
      document.body.style.userSelect = "none";

      const handlePointerMove = (moveEvent: PointerEvent) => {
        setSidebarWidth(
          clampResizableValue(
            startWidth + moveEvent.clientX - startX,
            MIN_SIDEBAR_WIDTH,
            MAX_SIDEBAR_WIDTH,
          ),
        );
      };

      const stopResize = () => {
        document.removeEventListener("pointermove", handlePointerMove);
        document.removeEventListener("pointerup", stopResize);
        document.removeEventListener("pointercancel", stopResize);
        document.body.style.cursor = previousCursor;
        document.body.style.userSelect = previousUserSelect;
        dragCleanupRef.current = null;
      };

      document.addEventListener("pointermove", handlePointerMove);
      document.addEventListener("pointerup", stopResize);
      document.addEventListener("pointercancel", stopResize);
      dragCleanupRef.current = stopResize;
    },
    [setSidebarWidth, sidebarWidth],
  );

  const startInspectorResize = useCallback(
    (event: ReactPointerEvent<HTMLDivElement>) => {
      dragCleanupRef.current?.();
      event.preventDefault();

      const startX = event.clientX;
      const startWidth = inspectorWidth;
      const previousCursor = document.body.style.cursor;
      const previousUserSelect = document.body.style.userSelect;

      document.body.style.cursor = "col-resize";
      document.body.style.userSelect = "none";

      const handlePointerMove = (moveEvent: PointerEvent) => {
        setInspectorWidth(
          clampResizableValue(
            startWidth - (moveEvent.clientX - startX),
            MIN_INSPECTOR_WIDTH,
            MAX_INSPECTOR_WIDTH,
          ),
        );
      };

      const stopResize = () => {
        document.removeEventListener("pointermove", handlePointerMove);
        document.removeEventListener("pointerup", stopResize);
        document.removeEventListener("pointercancel", stopResize);
        document.body.style.cursor = previousCursor;
        document.body.style.userSelect = previousUserSelect;
        dragCleanupRef.current = null;
      };

      document.addEventListener("pointermove", handlePointerMove);
      document.addEventListener("pointerup", stopResize);
      document.addEventListener("pointercancel", stopResize);
      dragCleanupRef.current = stopResize;
    },
    [inspectorWidth, setInspectorWidth],
  );

  useEffect(() => {
    let mounted = true;
    const requestId = requestRef.current + 1;
    requestRef.current = requestId;

    // A new source flow owns a distinct session namespace. Clear the previous
    // persisted cursor pages and local shells before seeding this flow's Default
    // Session so pagination never leaks sessions between shared workspace URLs.
    setPersistedWorkspaceSessions([]);
    setNextCursor(null);
    setIsLoadingMoreSessions(false);
    pendingPromotionSessionIdsRef.current.clear();
    setWorkspaceRunsById({});
    setWorkspaceSessions([]);
    selectedSessionIdRef.current = undefined;
    selectedRunIdRef.current = undefined;
    setSelectedSessionId(undefined);
    setSelectedRunId(undefined);

    const initializeWorkspace = async () => {
      setIsLoading(true);
      setSharedPersistenceMode("unknown");
      try {
        if (!id) return navigate("/");
        // AgentWorkspacePage is intentionally scoped to public/shared flow URLs.
        // Owner/private workspace routes exist in the backend, but this page does
        // not use their session list/create/rename/delete hooks.
        const flow = await getFlow({ id, public: true });
        if (!flow) return navigate("/");
        const { inputs, outputs } = getInputsAndOutputs(flow.data?.nodes || []);
        if (
          flow.access_type !== "PUBLIC" ||
          (inputs.length === 0 && outputs.length === 0)
        )
          return navigate("/");
        if (mounted && requestRef.current === requestId) {
          setCurrentFlow(flow);
          workspaceAgentNameRef.current = flow.name;
          document.title = `${flow.name} · Agent Workspace`;

          syncWorkspaceSessions((currentSessions) => {
            if (currentSessions.length > 0) {
              return currentSessions;
            }

            const defaultSession = createDefaultSession(flow.name);
            selectedSessionIdRef.current = defaultSession.id;
            selectedRunIdRef.current = defaultSession.runId;
            setSelectedSessionId(defaultSession.id);
            setSelectedRunId(defaultSession.runId);
            return [defaultSession];
          });
          setIsLoading(false);

          try {
            const sharedSessionsResult = await getSharedWorkspaceSessions();
            const persistedSharedSessions =
              sharedSessionsResult.data?.items.map(mapSharedWorkspaceSession) ??
              [];

            if (mounted && requestRef.current === requestId) {
              setSharedPersistenceMode("available");
              setPersistedWorkspaceSessions(persistedSharedSessions);
              setNextCursor(sharedSessionsResult.data?.nextCursor ?? null);
              reconcilePersistedSharedSessions(persistedSharedSessions, {
                restoreStoredSelection: true,
              });
            }
          } catch (error) {
            // Shared session persistence requires a real authenticated identity.
            // Public visitors gated by unauthenticated/AUTO_LOGIN fallback keep
            // this workspace on local ephemeral shells instead of falling back
            // to owner/private workspace APIs for a public shared source flow.
            if (mounted && requestRef.current === requestId) {
              setSharedPersistenceMode(
                isSharedWorkspaceIdentityGateError(error)
                  ? "unavailable"
                  : "available",
              );
            }
          }
        }
      } catch {
        navigate("/");
      } finally {
        if (mounted && requestRef.current === requestId) setIsLoading(false);
      }
    };
    initializeWorkspace();
    return () => {
      mounted = false;
    };
    // We intentionally key initialization by URL id...
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  useEffect(() => {
    const clientId = getCookie("client_id");
    if (!clientId) {
      const newClientId = uuid();
      const cookieOptions: CookieOptions = {
        secure: window.location.protocol === "https:",
        sameSite: "strict",
      };
      setCookie("client_id", newClientId, cookieOptions);
      setClientId(newClientId);
    } else setClientId(clientId);
  }, [setClientId]);

  const handleLoadMoreSessions = useCallback(async () => {
    if (
      sharedPersistenceMode !== "available" ||
      !id ||
      !nextCursor ||
      isLoadingMoreSessions
    ) {
      return;
    }

    const queryKey = activeSharedSessionsQueryKey;

    setIsLoadingMoreSessions(true);
    try {
      const sharedSessionsResult = await getMoreSharedWorkspaceSessions();
      if (sharedSessionQueryKeyRef.current !== queryKey) {
        return;
      }

      const loadedPersistedSessions =
        sharedSessionsResult.data?.items.map(mapSharedWorkspaceSession) ?? [];
      const persistedSessionIds = new Set(
        persistedWorkspaceSessions.map((session) => session.id),
      );
      const appendedPersistedSessions = [
        ...persistedWorkspaceSessions,
        ...loadedPersistedSessions.filter(
          (session) => !persistedSessionIds.has(session.id),
        ),
      ];

      setPersistedWorkspaceSessions(appendedPersistedSessions);
      setNextCursor(sharedSessionsResult.data?.nextCursor ?? null);
      reconcilePersistedSharedSessions(appendedPersistedSessions);
    } catch (error) {
      if (sharedSessionQueryKeyRef.current !== queryKey) {
        return;
      }

      if (isSharedWorkspaceIdentityGateError(error)) {
        setSharedPersistenceMode("unavailable");
      } else {
        setErrorData({
          title: "Unable to load more workspace sessions",
          list: [error instanceof Error ? error.message : "Try again."],
        });
      }
    } finally {
      if (sharedSessionQueryKeyRef.current === queryKey) {
        setIsLoadingMoreSessions(false);
      }
    }
  }, [
    activeSharedSessionsQueryKey,
    getMoreSharedWorkspaceSessions,
    id,
    isLoadingMoreSessions,
    nextCursor,
    persistedWorkspaceSessions,
    reconcilePersistedSharedSessions,
    setErrorData,
    sharedPersistenceMode,
  ]);

  const handleSelectSession = useCallback(
    (sessionId: string) => {
      const session = workspaceSessions.find((item) => item.id === sessionId);
      selectWorkspaceSessionAndRun(sessionId, session?.runId);
      setIsSidebarDrawerOpen(false);
    },
    [selectWorkspaceSessionAndRun, workspaceSessions],
  );

  const handleSelectRun = useCallback(
    (runId: string) => {
      const runSession = workspaceSessions.find(
        (session) => session.runId === runId,
      );
      selectWorkspaceSessionAndRun(
        runSession?.id ?? selectedSessionIdRef.current,
        runId,
      );
      setIsSidebarDrawerOpen(false);
    },
    [selectWorkspaceSessionAndRun, workspaceSessions],
  );

  const handleRenameSession = useCallback(
    async (sessionId: string, title: string) => {
      const nextTitle = title.trim();
      if (!nextTitle) return;

      const previousSession = workspaceSessions.find(
        (session) => session.id === sessionId,
      );
      if (!previousSession || isDefaultWorkspaceSession(previousSession))
        return;

      const rollbackTitle = previousSession.title;

      // Persisted session renames belong here so RunSidebar stays mutation-state agnostic.
      // Capture rollback data before the optimistic local update.
      syncWorkspaceSessions((currentSessions) =>
        currentSessions.map((session) =>
          session.id === sessionId ? { ...session, title: nextTitle } : session,
        ),
      );

      if (previousSession.isLocalShell) {
        return;
      }

      try {
        if (!id) {
          throw new Error("Shared workspace session rename is unavailable.");
        }

        await renameSharedWorkspaceSession({
          sourceFlowId: id,
          sessionId,
          title: nextTitle,
        });
      } catch (error) {
        syncWorkspaceSessions((currentSessions) =>
          currentSessions.map((session) =>
            session.id === sessionId
              ? { ...session, title: rollbackTitle }
              : session,
          ),
        );
        setErrorData({
          title: "Unable to rename session",
          list: [error instanceof Error ? error.message : "Try again."],
        });
      }
    },
    [
      id,
      renameSharedWorkspaceSession,
      setErrorData,
      syncWorkspaceSessions,
      workspaceSessions,
    ],
  );

  const handleDeleteSession = useCallback(
    async (sessionId: string) => {
      const sessionToDelete = workspaceSessions.find(
        (session) => session.id === sessionId,
      );
      if (!sessionToDelete) return;

      const rollbackSessions = workspaceSessions;
      const rollbackSelectedSessionId = selectedSessionId;
      const rollbackSelectedRunId = selectedRunId;
      const isDefaultSession = isDefaultWorkspaceSession(sessionToDelete);

      const resetSelectedSession = () => {
        selectWorkspaceSessionAndRun(DEFAULT_WORKSPACE_SESSION_ID, undefined);
      };

      if (isDefaultSession) {
        // Deleting Default Session means clearing/resetting it, not removing the stable UI entry.
        syncWorkspaceSessions((currentSessions) =>
          currentSessions.map((session) =>
            isDefaultWorkspaceSession(session)
              ? {
                  ...session,
                  runId: undefined,
                  status: "PENDING",
                  timeLabel: "now",
                }
              : session,
          ),
        );
        resetSelectedSession();
      } else {
        syncWorkspaceSessions((currentSessions) =>
          currentSessions.filter((session) => session.id !== sessionId),
        );

        if (selectedSessionId === sessionId) {
          resetSelectedSession();
        }
      }

      if (sessionToDelete.isLocalShell) {
        return;
      }

      try {
        if (!id) {
          throw new Error("Shared workspace session delete is unavailable.");
        }

        await deleteSharedWorkspaceSession({
          sourceFlowId: id,
          sessionId,
        });
      } catch (error) {
        setWorkspaceSessions(rollbackSessions);
        selectWorkspaceSessionAndRun(
          rollbackSelectedSessionId,
          rollbackSelectedRunId,
        );
        setErrorData({
          title: "Unable to delete session",
          list: [error instanceof Error ? error.message : "Try again."],
        });
      }
    },
    [
      deleteSharedWorkspaceSession,
      id,
      selectWorkspaceSessionAndRun,
      selectedRunId,
      selectedSessionId,
      setErrorData,
      syncWorkspaceSessions,
      workspaceSessions,
    ],
  );

  const availableAgentNames = useMemo(
    () =>
      Array.from(
        new Set(
          [
            ...workspaceSessions.map((session) => session.agentName),
            selectedWorkspaceRun?.agentName,
          ]
            .map((agentName) => agentName?.trim())
            .filter((agentName): agentName is string => Boolean(agentName)),
        ),
      ),
    [selectedWorkspaceRun?.agentName, workspaceSessions],
  );

  const selectedRunIdForPrompt = selectedSession?.runId ?? selectedRunId;
  const selectedAgentNameForPrompt =
    selectedWorkspaceRun?.agentName ?? selectedSession?.agentName;
  const selectedEvidenceScopeIdForPrompt = useMemo(() => {
    const runEvidenceScope = selectedWorkspaceRun?.evidence.warehouse;
    return isUuidEvidenceScopeId(runEvidenceScope) ? runEvidenceScope : "";
  }, [selectedWorkspaceRun?.evidence.warehouse]);
  const selectedEvidenceScopeLabelForPrompt = selectedEvidenceScopeIdForPrompt;
  const isSubmittingWorkspacePrompt =
    isStreamingWorkspaceRunMessage || isCreatingSharedWorkspaceRun;
  const canCancelPersistedRunYet =
    !!selectedRunId &&
    !!selectedWorkspaceRun &&
    CANCELLABLE_WORKSPACE_RUN_STATUSES.includes(selectedWorkspaceRun.status);
  const activePromptAbortControllerRef = useRef<AbortController | null>(null);
  const isStoppingPromptRef = useRef(false);
  const isStoppingRunRef = useRef(false);
  const [isPromptCancellable, setIsPromptCancellable] = useState(false);
  const [isStoppingPrompt, setIsStoppingPrompt] = useState(false);
  const [isStoppingRun, setIsStoppingRun] = useState(false);
  const isCancelingRun = isStoppingRun || isCancelingWorkspaceRun;
  const isStopLoading = isStoppingPrompt || isCancelingRun;
  const canStopPrompt =
    (isPromptCancellable || canCancelPersistedRunYet) && !isStopLoading;
  const isStopDisabled = !canStopPrompt;

  const refreshAbortedPromptRunData = useCallback(
    async (runId: string) => {
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunMessages", runId],
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunDetail", runId],
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunTopBar", runId],
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunEvents", runId],
      });

      if (runId !== selectedRunIdRef.current) {
        return;
      }

      await Promise.allSettled([
        refetchWorkspaceRunMessages(),
        refetchWorkspaceRunDetail(),
        refetchWorkspaceRunTopBar(),
        refetchConsoleWorkspaceRunEvents(),
      ]);
    },
    [
      queryClient,
      refetchConsoleWorkspaceRunEvents,
      refetchWorkspaceRunDetail,
      refetchWorkspaceRunMessages,
      refetchWorkspaceRunTopBar,
    ],
  );

  const executeSharedPromptExecution = useCallback(
    async (
      payload: WorkspacePromptSubmitPayload,
      abortController: AbortController,
    ) => {
      const trimmedPrompt = payload.text.trim();
      if (!trimmedPrompt || !id || !selectedSession) {
        return false;
      }

      const getActivePromptSignal = () =>
        activePromptAbortControllerRef.current?.signal ??
        abortController.signal;
      const buildGuardedStreamEventHandler =
        (signal: AbortSignal) =>
        (event: Parameters<typeof handleWorkspaceRunStreamEvent>[0]) => {
          if (signal.aborted || isStoppingPromptRef.current) {
            return;
          }

          handleWorkspaceRunStreamEvent(event);
        };
      const handlePromptStreamAbort = async (runId: string) => {
        markWorkspaceRunStreamingMessagesStopped(runId);
        await refreshAbortedPromptRunData(runId);
      };
      const isIntentionalPromptStop = (error: unknown) =>
        isStoppingPromptRef.current ||
        getActivePromptSignal().aborted ||
        isRequestCancellationError(error);

      if (selectedSession.runId) {
        const promptSignal = getActivePromptSignal();
        try {
          await streamWorkspaceRunMessage({
            runId: selectedSession.runId,
            text: trimmedPrompt,
            files: payload.files,
            ...(payload.evidenceScopeId
              ? { evidenceScopeId: payload.evidenceScopeId }
              : {}),
            agentName: payload.agentName,
            signal: promptSignal,
            onEvent: buildGuardedStreamEventHandler(promptSignal),
            refetchTraceOnSuccess: mainTraceEnabled || consoleTraceEnabled,
          });
          selectWorkspaceSessionAndRun(
            selectedSession.id,
            selectedSession.runId,
          );
          return true;
        } catch (error) {
          if (isIntentionalPromptStop(error)) {
            await handlePromptStreamAbort(selectedSession.runId);
          } else {
            setErrorData({
              title: "Unable to send workspace message",
              list: [error instanceof Error ? error.message : "Try again."],
            });
          }
          return false;
        }
      }

      const promotingSession = selectedSession;
      if (sharedPersistenceMode === "unavailable") {
        setErrorData({
          title: "Unable to start workspace run",
          list: [SHARED_PERSISTENCE_SIGN_IN_REQUIRED_MESSAGE],
        });
        return false;
      }

      if (pendingPromotionSessionIdsRef.current.has(promotingSession.id)) {
        return false;
      }

      pendingPromotionSessionIdsRef.current.add(promotingSession.id);
      try {
        const response = await createSharedWorkspaceRun({
          sourceFlowId: id,
          sessionId: promotingSession.id,
          title: promotingSession.title,
          signal: getActivePromptSignal(),
        });

        // Local UI shells are intentionally ephemeral: they become persisted
        // workspace_run sessions only on the first execution/message promotion.
        syncWorkspaceSessions((currentSessions) =>
          currentSessions.map((session) =>
            session.id === promotingSession.id
              ? {
                  ...session,
                  runId: response.id,
                  status: response.status,
                  isLocalShell: false,
                  timeLabel: formatWorkspaceRunTimeLabel(
                    response.updatedAt ?? response.createdAt,
                  ),
                }
              : session,
          ),
        );
        selectWorkspaceSessionAndRun(promotingSession.id, response.id);

        try {
          const promptSignal = getActivePromptSignal();
          await streamWorkspaceRunMessage({
            runId: response.id,
            text: trimmedPrompt,
            files: payload.files,
            ...(payload.evidenceScopeId
              ? { evidenceScopeId: payload.evidenceScopeId }
              : {}),
            agentName: payload.agentName,
            signal: promptSignal,
            onEvent: buildGuardedStreamEventHandler(promptSignal),
            refetchTraceOnSuccess: mainTraceEnabled || consoleTraceEnabled,
          });
        } catch (error) {
          if (isIntentionalPromptStop(error)) {
            await handlePromptStreamAbort(response.id);
          } else {
            setErrorData({
              title: "Unable to send workspace message",
              list: [error instanceof Error ? error.message : "Try again."],
            });
          }
          return false;
        }

        return true;
      } catch (error) {
        if (isIntentionalPromptStop(error)) {
          return false;
        }

        syncWorkspaceSessions((currentSessions) =>
          currentSessions.map((session) =>
            session.id === promotingSession.id
              ? {
                  ...session,
                  runId: undefined,
                  isLocalShell: true,
                }
              : session,
          ),
        );
        selectWorkspaceSessionAndRun(promotingSession.id, undefined);
        setErrorData({
          title: "Unable to start workspace run",
          list: [error instanceof Error ? error.message : "Try again."],
        });
        return false;
      } finally {
        pendingPromotionSessionIdsRef.current.delete(promotingSession.id);
      }
    },
    [
      createSharedWorkspaceRun,
      streamWorkspaceRunMessage,
      handleWorkspaceRunStreamEvent,
      mainTraceEnabled,
      consoleTraceEnabled,
      id,
      markWorkspaceRunStreamingMessagesStopped,
      refreshAbortedPromptRunData,
      selectWorkspaceSessionAndRun,
      selectedSession,
      setErrorData,
      sharedPersistenceMode,
      syncWorkspaceSessions,
    ],
  );

  const handleSubmitPrompt = useCallback(
    async (
      payload: WorkspacePromptSubmitPayload,
      _source: WorkspacePromptSubmitSource,
    ) => {
      const abortController = new AbortController();
      const promptSessionId = selectedSession?.id;
      activePromptAbortControllerRef.current = abortController;
      isStoppingPromptRef.current = false;
      setIsStoppingPrompt(false);
      setIsPromptCancellable(true);

      try {
        return await executeSharedPromptExecution(payload, abortController);
      } finally {
        if (activePromptAbortControllerRef.current === abortController) {
          if (promptSessionId) {
            pendingPromotionSessionIdsRef.current.delete(promptSessionId);
          }
          activePromptAbortControllerRef.current = null;
          isStoppingPromptRef.current = false;
          setIsStoppingPrompt(false);
          setIsPromptCancellable(false);
        }
      }
    },
    [executeSharedPromptExecution, selectedSession?.id],
  );

  const refreshSelectedRunAndSharedSessions = useCallback(async () => {
    await Promise.allSettled([
      selectedRunId ? refetchWorkspaceRunDetail() : Promise.resolve(),
      getSharedWorkspaceSessions().then((sharedSessionsResult) => {
        const refreshedSessions =
          sharedSessionsResult.data?.items.map(mapSharedWorkspaceSession) ?? [];
        setPersistedWorkspaceSessions(refreshedSessions);
        setNextCursor(sharedSessionsResult.data?.nextCursor ?? null);
        reconcilePersistedSharedSessions(refreshedSessions);
      }),
    ]);
  }, [
    getSharedWorkspaceSessions,
    reconcilePersistedSharedSessions,
    refetchWorkspaceRunDetail,
    selectedRunId,
  ]);

  // Stop first aborts an active create/message HTTP request with AbortSignal. If
  // none is in flight, a selected persisted PENDING/RUNNING/BLOCKED run receives
  // POST /workspace/runs/{runId}/cancel. This soft cancel stores FAILED with
  // cancellation metadata because the workspace status enum has no CANCELLED;
  // the cancel mutation then refreshes run/sidebar state and run-scoped caches.
  const stopPrompt = useCallback(() => {
    if (
      isStoppingPromptRef.current ||
      isStoppingRunRef.current ||
      isCancelingWorkspaceRun
    ) {
      return;
    }

    const activePromptAbortController = activePromptAbortControllerRef.current;
    if (
      activePromptAbortController &&
      !activePromptAbortController.signal.aborted
    ) {
      isStoppingPromptRef.current = true;
      setIsStoppingPrompt(true);
      activePromptAbortController.abort();
      return;
    }

    if (
      !selectedRunId ||
      !selectedWorkspaceRun ||
      !CANCELLABLE_WORKSPACE_RUN_STATUSES.includes(
        selectedWorkspaceRun.status,
      ) ||
      isCancelingWorkspaceRun
    ) {
      return;
    }

    isStoppingRunRef.current = true;
    setIsStoppingRun(true);

    void cancelWorkspaceRun({ runId: selectedRunId })
      .then(async (response) => {
        const responseRun = response.run;
        const nextStatus = asRunStatus(responseRun?.status ?? response.status);
        const selectedRunStatus =
          response.status === "FAILED" ? "FAILED" : nextStatus;

        if (responseRun) {
          const mappedResponseRun = mapWorkspaceRunDetail(
            {
              ...responseRun,
              status:
                responseRun.id === selectedRunId
                  ? selectedRunStatus
                  : nextStatus,
            },
            selectedSessionRef.current,
          );

          setWorkspaceRunsById((currentRuns) => ({
            ...currentRuns,
            [responseRun.id]: {
              ...(currentRuns[responseRun.id] ?? selectedWorkspaceRun),
              ...mappedResponseRun,
            },
          }));
        }

        if (response.status === "FAILED") {
          setWorkspaceRunsById((currentRuns) => {
            const previousRun =
              currentRuns[selectedRunId] ?? selectedWorkspaceRun;
            return {
              ...currentRuns,
              [selectedRunId]: {
                ...previousRun,
                status: "FAILED",
              },
            };
          });
        }

        const markSelectedRunSessionFailed = (
          session: WorkspaceSidebarSessionItem,
        ): WorkspaceSidebarSessionItem =>
          session.runId === selectedRunId
            ? {
                ...session,
                status: "FAILED",
                timeLabel: formatWorkspaceRunTimeLabel(
                  responseRun?.updatedAt ?? undefined,
                ),
              }
            : session;

        setWorkspaceSessions((currentSessions) =>
          currentSessions.map(markSelectedRunSessionFailed),
        );
        setPersistedWorkspaceSessions((currentSessions) =>
          currentSessions.map(markSelectedRunSessionFailed),
        );

        await refreshSelectedRunAndSharedSessions();
      })
      .catch((error) => {
        void refreshSelectedRunAndSharedSessions().finally(() => {
          if (getErrorStatus(error) === 409) {
            setErrorData({
              title: "Run already finished.",
            });
            return;
          }

          setErrorData({
            title: "Unable to stop run",
            list: [error instanceof Error ? error.message : "Try again."],
          });
        });
      })
      .finally(() => {
        isStoppingRunRef.current = false;
        setIsStoppingRun(false);
      });
  }, [
    cancelWorkspaceRun,
    isCancelingWorkspaceRun,
    refreshSelectedRunAndSharedSessions,
    selectedRunId,
    selectedWorkspaceRun,
    setErrorData,
  ]);

  const shouldBlockSharedPromptSubmit = useCallback(() => {
    if (!selectedSession?.isLocalShell) {
      return false;
    }

    return pendingPromotionSessionIdsRef.current.has(selectedSession.id);
  }, [selectedSession]);

  // TopBar Run and composer Send intentionally call the same prompt execution path.
  const promptComposer = useWorkspacePromptComposer({
    defaults: {
      evidenceScopeId: selectedEvidenceScopeIdForPrompt,
      evidenceScopeLabel: selectedEvidenceScopeLabelForPrompt,
      agentName: selectedAgentNameForPrompt ?? "agent",
    },
    isSubmittingPrompt: isSubmittingWorkspacePrompt,
    canSubmitPrompt:
      Boolean(id) && Boolean(selectedSession) && !isWorkspaceRunDetailLoading,
    isAttachmentUploadInFlight,
    shouldBlockSubmit: shouldBlockSharedPromptSubmit,
    onSubmitPrompt: handleSubmitPrompt,
  });
  const { canSubmitPrompt, submitPrompt } = promptComposer;

  const handleCreateRun = useCallback(() => {
    if (createRunGuardRef.current) {
      return;
    }

    createRunGuardRef.current = true;
    setIsCreatingLocalRun(true);

    const session: WorkspaceSidebarSessionItem = {
      id: `local-workspace-session-${uuid()}`,
      title: "New run",
      agentName: selectedSession?.agentName ?? "agent",
      timeLabel: "now",
      status: "PENDING",
      isLocalShell: true,
    };

    selectWorkspaceSessionAndRun(session.id, undefined);
    // Workspace sessions are created locally first and bound to workspace_run on first execution.
    syncWorkspaceSessions((currentSessions) => {
      const defaultIndex = currentSessions.findIndex(isDefaultWorkspaceSession);
      if (defaultIndex === -1) {
        return [session, ...currentSessions];
      }

      return [
        ...currentSessions.slice(0, defaultIndex + 1),
        session,
        ...currentSessions.slice(defaultIndex + 1),
      ];
    });

    createRunGuardTimeoutRef.current = window.setTimeout(() => {
      createRunGuardRef.current = false;
      setIsCreatingLocalRun(false);
      createRunGuardTimeoutRef.current = undefined;
    }, 0);
  }, [
    selectWorkspaceSessionAndRun,
    selectedSession?.agentName,
    syncWorkspaceSessions,
  ]);

  const selectedPersistedRunSession = selectedRunId
    ? workspaceSessions.find(
        (session) => session.runId === selectedRunId && !session.isLocalShell,
      )
    : undefined;
  const hasPatchableSelectedRun =
    selectedSession?.isLocalShell !== true &&
    !!selectedSession?.runId &&
    !!selectedRunId &&
    !!selectedWorkspaceRun &&
    !isUpdatingRun;

  const handleBranchRun = useCallback(async () => {
    if (!selectedRunId || !selectedPersistedRunSession) {
      return;
    }

    try {
      const childRun = await branchWorkspaceRun({
        runId: selectedRunId,
        title: `Branch of ${selectedPersistedRunSession.title}`,
        copyEvidenceScope: true,
        copyMemoryScope: true,
        copyToolChoices: true,
      });
      const childSession: WorkspaceSidebarSessionItem = {
        id: childRun.sessionId ?? childRun.id,
        title: childRun.title,
        agentName:
          childRun.agentName ??
          selectedWorkspaceRun?.agentName ??
          selectedPersistedRunSession.agentName,
        timeLabel: formatWorkspaceRunTimeLabel(
          childRun.updatedAt ?? childRun.createdAt ?? undefined,
        ),
        status: asRunStatus(childRun.status),
        runId: childRun.id,
        isLocalShell: false,
        isDefault: false,
      };

      const upsertChildSession = (
        sessions: WorkspaceSidebarSessionItem[],
      ): WorkspaceSidebarSessionItem[] => {
        const existingIndex = sessions.findIndex(
          (session) => session.id === childSession.id,
        );
        if (existingIndex === -1) {
          return orderWorkspaceSessionsWithDefaultFirst([
            childSession,
            ...sessions,
          ]);
        }

        return sessions.map((session, index) =>
          index === existingIndex ? { ...session, ...childSession } : session,
        );
      };

      syncWorkspaceSessions(upsertChildSession);
      setPersistedWorkspaceSessions(upsertChildSession);
      setWorkspaceRunsById((currentRuns) => ({
        ...currentRuns,
        [childRun.id]: mapWorkspaceRunDetail(childRun, childSession),
      }));
      selectWorkspaceSessionAndRun(childSession.id, childRun.id);

      void getSharedWorkspaceSessions()
        .then((sharedSessionsResult) => {
          const refreshedSessions =
            sharedSessionsResult.data?.items.map(mapSharedWorkspaceSession) ??
            [];
          setPersistedWorkspaceSessions(refreshedSessions);
          setNextCursor(sharedSessionsResult.data?.nextCursor ?? null);
          reconcilePersistedSharedSessions(refreshedSessions);
        })
        .catch(() => undefined);
      void refetchWorkspaceRunDetail();
      void refetchWorkspaceRunMessages();
    } catch (error) {
      setErrorData({
        title: "Unable to branch run",
        list: [error instanceof Error ? error.message : "Try again."],
      });
    }
  }, [
    branchWorkspaceRun,
    getSharedWorkspaceSessions,
    reconcilePersistedSharedSessions,
    refetchWorkspaceRunDetail,
    refetchWorkspaceRunMessages,
    selectWorkspaceSessionAndRun,
    selectedPersistedRunSession,
    selectedRunId,
    selectedWorkspaceRun?.agentName,
    setErrorData,
    syncWorkspaceSessions,
  ]);

  const handleExportRun = useCallback(
    async (format: WorkspaceRunExportFormat = "json") => {
      if (!selectedRunId || !selectedPersistedRunSession) {
        throw new Error(
          "Export is available after this session has a persisted workspace run.",
        );
      }

      try {
        const response = await exportWorkspaceRun({
          runId: selectedRunId,
          format,
        });
        const headers = response.headers as Record<string, unknown>;
        const filename = getWorkspaceRunExportFilename(
          selectedRunId,
          format,
          headers,
        );
        const blob =
          response.data instanceof Blob
            ? response.data
            : new Blob([response.data], {
                type:
                  format === "markdown" ? "text/markdown" : "application/json",
              });
        const previewSummary = await buildWorkspaceRunExportPreviewSummary(
          blob,
          format,
          typeof response.data === "string" ? response.data : undefined,
        );
        const objectUrl = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = objectUrl;
        link.download = filename;
        link.style.display = "none";
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(objectUrl);
        setSuccessData({ title: "Export completed" });
        return { previewSummary };
      } catch (error) {
        const safeMessage = getSafeWorkspaceRunExportErrorMessage(error);
        setErrorData({
          title: "Export failed",
          list: [safeMessage],
        });
        throw new Error(safeMessage);
      }
    },
    [
      exportWorkspaceRun,
      selectedPersistedRunSession,
      selectedRunId,
      setErrorData,
      setSuccessData,
    ],
  );

  const handleResolveApproval = useCallback(
    async (approvalId: string, action: ApprovalAction) => {
      if (inspectorSessionState !== "persisted-run" || !selectedRunId) {
        return;
      }

      setApprovalActionError(null);
      setResolvingApprovalAction(action);

      try {
        await resolveWorkspaceApproval({ approvalId, action });

        await Promise.allSettled([
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunDetail", selectedRunId],
          }),
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunTopBar", selectedRunId],
          }),
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunEvents", selectedRunId],
          }),
          queryClient.refetchQueries({
            queryKey: ["useGetWorkspaceRunEvents", selectedRunId],
          }),
          queryClient.invalidateQueries({
            queryKey: ["useGetSharedWorkspaceSessions"],
          }),
          refetchWorkspaceRunDetail(),
          refetchWorkspaceRunTopBar(),
          consoleRawEventsEnabled
            ? refetchConsoleWorkspaceRunEvents()
            : Promise.resolve(),
          getSharedWorkspaceSessions().then((sharedSessionsResult) => {
            const refreshedSessions =
              sharedSessionsResult.data?.items.map(mapSharedWorkspaceSession) ??
              [];
            setPersistedWorkspaceSessions(refreshedSessions);
            setNextCursor(sharedSessionsResult.data?.nextCursor ?? null);
            reconcilePersistedSharedSessions(refreshedSessions);
          }),
        ]);
      } catch (error) {
        setApprovalActionError(
          error instanceof Error ? error : "Unable to resolve approval.",
        );
      } finally {
        setResolvingApprovalAction(null);
      }
    },
    [
      consoleRawEventsEnabled,
      getSharedWorkspaceSessions,
      inspectorSessionState,
      queryClient,
      reconcilePersistedSharedSessions,
      refetchConsoleWorkspaceRunEvents,
      refetchWorkspaceRunDetail,
      refetchWorkspaceRunTopBar,
      resolveWorkspaceApproval,
      selectedRunId,
    ],
  );

  const handleRollbackMemoryRow = useCallback(
    async (
      rowId: string,
      reason = "User requested rollback from inspector",
    ) => {
      if (selectedSession?.isLocalShell === true || !selectedRunId) {
        return;
      }

      setMemoryActionError(null);
      setRollingBackMemoryEntryId(rowId);

      try {
        await rollbackWorkspaceRunMemory({
          runId: selectedRunId,
          memoryEntryId: rowId,
          reason,
        });

        await Promise.all([
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunMemory", selectedRunId],
          }),
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunDetail", selectedRunId],
          }),
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunEvents", selectedRunId],
          }),
          refetchWorkspaceRunMemory(),
          refetchWorkspaceRunDetail(),
          consoleRawEventsEnabled
            ? refetchConsoleWorkspaceRunEvents()
            : Promise.resolve(),
        ]);
      } catch (error) {
        setMemoryActionError(
          error instanceof Error ? error : "Unable to rollback memory row.",
        );
      } finally {
        setRollingBackMemoryEntryId(null);
      }
    },
    [
      consoleRawEventsEnabled,
      queryClient,
      refetchConsoleWorkspaceRunEvents,
      refetchWorkspaceRunDetail,
      refetchWorkspaceRunMemory,
      rollbackWorkspaceRunMemory,
      selectedRunId,
      selectedSession?.isLocalShell,
    ],
  );

  const handleExportMemoryLedger = useCallback(async () => {
    if (selectedSession?.isLocalShell === true || !selectedRunId) {
      return;
    }

    setMemoryActionError(null);

    try {
      const response = await exportWorkspaceRunMemory({
        runId: selectedRunId,
        format: "json",
      });
      const blob =
        response.data instanceof Blob
          ? response.data
          : new Blob([response.data], { type: "application/json" });
      const objectUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = `workspace-run-${selectedRunId}-memory.json`;
      link.style.display = "none";
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(objectUrl);
    } catch (error) {
      setMemoryActionError(
        error instanceof Error ? error : "Unable to export memory ledger.",
      );
    }
  }, [exportWorkspaceRunMemory, selectedRunId, selectedSession?.isLocalShell]);

  useEffect(() => {
    if (!isRunMenuOpen) {
      return;
    }

    const animationFrameId = requestAnimationFrame(() => {
      const titleInput = runMenuTitleInputRef.current;

      if (!titleInput) {
        return;
      }

      titleInput.focus();
      titleInput.select();
    });

    return () => cancelAnimationFrame(animationFrameId);
  }, [isRunMenuOpen]);

  const handleOpenRunMenu = useCallback(() => {
    if (!selectedRunId || !selectedWorkspaceRun) {
      return;
    }

    if (!selectedPersistedRunSession) {
      return;
    }

    setDraftTitle(selectedWorkspaceRun.title);
    setDraftPinned(selectedWorkspaceRun.display?.pinned === true);
    setDraftScopeLocked(selectedWorkspaceRun.display?.scopeLocked === true);
    setIsRunMenuOpen(true);
  }, [selectedPersistedRunSession, selectedRunId, selectedWorkspaceRun]);

  const patchSelectedRun = useCallback(
    async (payload: {
      title: string;
      pinned: boolean;
      scopeLocked: boolean;
      action?: RunPatchAction;
    }) => {
      if (
        selectedSession?.isLocalShell === true ||
        !selectedSession?.runId ||
        !selectedRunId ||
        !selectedWorkspaceRun ||
        !selectedPersistedRunSession ||
        isUpdatingRun ||
        isUpdatingRunRef.current
      ) {
        return false;
      }

      const previousWorkspaceRunsById = workspaceRunsById;
      const previousWorkspaceSessions = workspaceSessions;
      const previousPersistedWorkspaceSessions = persistedWorkspaceSessions;
      const previousSelectedSessionId = selectedSessionId;
      const previousSelectedRunId = selectedRunId;
      const previousDraftTitle = draftTitle;
      const previousDraftPinned = draftPinned;
      const previousDraftScopeLocked = draftScopeLocked;
      const optimisticTitle = payload.title.trim();
      const optimisticStatus = selectedWorkspaceRun.status;

      if (!optimisticTitle) {
        return false;
      }

      setRunActionError(null);

      const updateRunSession = (
        session: WorkspaceSidebarSessionItem,
      ): WorkspaceSidebarSessionItem =>
        session.runId === selectedRunId
          ? {
              ...session,
              title: optimisticTitle,
              status: optimisticStatus,
            }
          : session;

      setWorkspaceRunsById((currentRuns) => {
        const previousRun = currentRuns[selectedRunId] ?? selectedWorkspaceRun;

        return {
          ...currentRuns,
          [selectedRunId]: {
            ...previousRun,
            title: optimisticTitle,
            display: {
              ...previousRun.display,
              pinned: payload.pinned,
              scopeLocked: payload.scopeLocked,
            },
          },
        };
      });
      setWorkspaceSessions((currentSessions) =>
        currentSessions.map(updateRunSession),
      );
      setPersistedWorkspaceSessions((currentSessions) =>
        currentSessions.map(updateRunSession),
      );
      setDraftTitle(optimisticTitle);
      setDraftPinned(payload.pinned);
      setDraftScopeLocked(payload.scopeLocked);

      isUpdatingRunRef.current = true;

      try {
        const response = await patchWorkspaceRun({
          runId: selectedRunId,
          title: optimisticTitle,
          pinned: payload.pinned,
          scopeLocked: payload.scopeLocked,
        });
        const responseSession: WorkspaceSidebarSessionItem = {
          ...selectedPersistedRunSession,
          title: response.title ?? optimisticTitle,
          status: asRunStatus(response.status ?? optimisticStatus),
          timeLabel: formatWorkspaceRunTimeLabel(
            response.updatedAt ?? response.createdAt ?? undefined,
          ),
        };
        const mappedResponseRun = mapWorkspaceRunDetail(
          response,
          responseSession,
        );
        const mergedResponseRun: AgentWorkspaceRun = {
          ...mappedResponseRun,
          title: responseSession.title,
          display: {
            ...mappedResponseRun.display,
            pinned: mappedResponseRun.display?.pinned ?? payload.pinned,
            scopeLocked:
              mappedResponseRun.display?.scopeLocked ?? payload.scopeLocked,
          },
        };

        setWorkspaceRunsById((currentRuns) => ({
          ...currentRuns,
          [response.id]: {
            ...(currentRuns[response.id] ?? selectedWorkspaceRun),
            ...mergedResponseRun,
          },
        }));
        const mergeResponseSession = (
          session: WorkspaceSidebarSessionItem,
        ): WorkspaceSidebarSessionItem =>
          session.runId === response.id
            ? { ...session, ...responseSession }
            : session;
        setWorkspaceSessions((currentSessions) =>
          currentSessions.map(mergeResponseSession),
        );
        setPersistedWorkspaceSessions((currentSessions) =>
          currentSessions.map(mergeResponseSession),
        );
        setDraftTitle(responseSession.title);
        setDraftPinned(mergedResponseRun.display?.pinned === true);
        setDraftScopeLocked(mergedResponseRun.display?.scopeLocked === true);

        await Promise.allSettled([
          refetchWorkspaceRunDetail(),
          getSharedWorkspaceSessions().then((sharedSessionsResult) => {
            const refreshedSessions =
              sharedSessionsResult.data?.items.map(mapSharedWorkspaceSession) ??
              [];
            setPersistedWorkspaceSessions(refreshedSessions);
            setNextCursor(sharedSessionsResult.data?.nextCursor ?? null);
            reconcilePersistedSharedSessions(refreshedSessions);
          }),
        ]);

        return true;
      } catch (error) {
        setWorkspaceRunsById(previousWorkspaceRunsById);
        setWorkspaceSessions(previousWorkspaceSessions);
        setPersistedWorkspaceSessions(previousPersistedWorkspaceSessions);
        selectWorkspaceSessionAndRun(
          previousSelectedSessionId,
          previousSelectedRunId,
        );
        setDraftTitle(previousDraftTitle);
        setDraftPinned(previousDraftPinned);
        setDraftScopeLocked(previousDraftScopeLocked);

        const title =
          payload.action === "scope-lock"
            ? "Scope lock update failed"
            : "Unable to update run";
        const message = error instanceof Error ? error.message : "Try again.";
        setRunActionError({ title, message });
        setErrorData({
          title,
          list: [message],
        });
        return false;
      } finally {
        isUpdatingRunRef.current = false;
      }
    },
    [
      getSharedWorkspaceSessions,
      isUpdatingRun,
      patchWorkspaceRun,
      reconcilePersistedSharedSessions,
      refetchWorkspaceRunDetail,
      selectWorkspaceSessionAndRun,
      selectedPersistedRunSession,
      selectedRunId,
      draftPinned,
      draftScopeLocked,
      draftTitle,
      selectedSession?.isLocalShell,
      selectedSession?.runId,
      selectedSessionId,
      selectedWorkspaceRun,
      setErrorData,
      persistedWorkspaceSessions,
      workspaceRunsById,
      workspaceSessions,
    ],
  );

  const handleSaveRunMenu = useCallback(async () => {
    const didUpdate = await patchSelectedRun({
      title: draftTitle.trim(),
      pinned: draftPinned,
      scopeLocked: draftScopeLocked,
      action: "save",
    });

    if (didUpdate) {
      setIsRunMenuOpen(false);
    }
  }, [draftPinned, draftScopeLocked, draftTitle, patchSelectedRun]);

  const handleTogglePinnedRun = useCallback(async () => {
    const nextPinned = !draftPinned;
    setDraftPinned(nextPinned);
    const didUpdate = await patchSelectedRun({
      title: draftTitle,
      pinned: nextPinned,
      scopeLocked: draftScopeLocked,
      action: "pin",
    });

    if (!didUpdate) {
      setDraftPinned(!nextPinned);
    }
  }, [draftPinned, draftScopeLocked, draftTitle, patchSelectedRun]);

  const handleToggleScopeLockRun = useCallback(async () => {
    const nextScopeLocked = !draftScopeLocked;
    setDraftScopeLocked(nextScopeLocked);
    const didUpdate = await patchSelectedRun({
      title: draftTitle,
      pinned: draftPinned,
      scopeLocked: nextScopeLocked,
      action: "scope-lock",
    });

    if (!didUpdate) {
      setDraftScopeLocked(!nextScopeLocked);
    }
  }, [draftPinned, draftScopeLocked, draftTitle, patchSelectedRun]);

  const isTopBarRefreshLoading = useMemo(() => {
    const isBaseRefreshLoading =
      isWorkspaceRunTopBarLoading ||
      isWorkspaceRunTopBarFetching ||
      isWorkspaceRunMessagesLoading ||
      isWorkspaceRunMessagesFetching;

    switch (activeTab) {
      case "trace":
        return (
          isBaseRefreshLoading ||
          isWorkspaceRunTraceSummaryLoading ||
          isWorkspaceRunTraceSummaryFetching ||
          isWorkspaceRunTraceLoading ||
          isWorkspaceRunTraceFetching
        );
      case "guardrails":
        return (
          isBaseRefreshLoading ||
          isWorkspaceRunGuardrailsLoading ||
          isWorkspaceRunGuardrailsFetching
        );
      case "evidence":
        return (
          isBaseRefreshLoading ||
          isWorkspaceRunEvidenceLoading ||
          isWorkspaceRunEvidenceFetching
        );
      case "memory":
        return (
          isBaseRefreshLoading ||
          isWorkspaceRunMemoryLoading ||
          isWorkspaceRunMemoryFetching
        );
      case "ops":
        return (
          isBaseRefreshLoading ||
          isWorkspaceRunOpsLoading ||
          isWorkspaceRunOpsFetching
        );
      case "overview":
      default:
        return isBaseRefreshLoading;
    }
  }, [
    activeTab,
    isWorkspaceRunTopBarFetching,
    isWorkspaceRunTopBarLoading,
    isWorkspaceRunEvidenceFetching,
    isWorkspaceRunEvidenceLoading,
    isWorkspaceRunGuardrailsFetching,
    isWorkspaceRunGuardrailsLoading,
    isWorkspaceRunMemoryFetching,
    isWorkspaceRunMemoryLoading,
    isWorkspaceRunMessagesFetching,
    isWorkspaceRunMessagesLoading,
    isWorkspaceRunOpsFetching,
    isWorkspaceRunOpsLoading,
    isWorkspaceRunTraceFetching,
    isWorkspaceRunTraceLoading,
    isWorkspaceRunTraceSummaryFetching,
    isWorkspaceRunTraceSummaryLoading,
  ]);
  const isTopBarRefreshDisabled = !selectedRunId || isTopBarRefreshLoading;

  const handleTopBarRefresh = useCallback(() => {
    if (!selectedRunId || isTopBarRefreshLoading) {
      return;
    }

    void refetchWorkspaceRunTopBar();
    void refetchWorkspaceRunMessages();

    switch (activeTab) {
      case "trace":
        void refetchWorkspaceRunTraceSummary();
        void refetchWorkspaceRunTrace();
        break;
      case "guardrails":
        void refetchWorkspaceRunGuardrails();
        break;
      case "evidence":
        void refetchWorkspaceRunEvidence();
        break;
      case "memory":
        void refetchWorkspaceRunMemory();
        break;
      case "ops":
        void refetchWorkspaceRunOps();
        break;
      case "overview":
        break;
    }
  }, [
    activeTab,
    isTopBarRefreshLoading,
    refetchWorkspaceRunTopBar,
    refetchWorkspaceRunEvidence,
    refetchWorkspaceRunGuardrails,
    refetchWorkspaceRunMemory,
    refetchWorkspaceRunMessages,
    refetchWorkspaceRunOps,
    refetchWorkspaceRunTrace,
    refetchWorkspaceRunTraceSummary,
    selectedRunId,
  ]);

  const handleTopBarOpenApprovals = useCallback(() => {
    if (!selectedRunId) {
      return;
    }

    // Approval actions are owned by BlockedSection in Overview; route users
    // there until a dedicated approvals UI contract exists.
    setActiveTab("overview");
  }, [selectedRunId]);

  const handleTopBarOpenNotifications = useCallback(() => {
    if (!selectedRunId) {
      return;
    }

    // TODO(workspace-notifications): replace the trace fallback with a
    // dedicated notifications/events drawer once that UI contract exists.
    setActiveTab("trace");
  }, [selectedRunId]);

  const handleRunPromptFromTopBar = useCallback(() => {
    void submitPrompt("topbar");
  }, [submitPrompt]);

  const handleTopBarToggleScopeLock = useCallback(() => {
    if (!hasPatchableSelectedRun || !selectedPersistedRunSession) {
      return;
    }

    const nextScopeLocked = !(
      selectedWorkspaceRun.display?.scopeLocked === true
    );

    void patchSelectedRun({
      title: selectedWorkspaceRun.title,
      pinned: selectedWorkspaceRun.display?.pinned === true,
      scopeLocked: nextScopeLocked,
      action: "scope-lock",
    }).catch((error) => {
      const message = error instanceof Error ? error.message : "Try again.";
      setRunActionError({
        title: "Scope lock update failed",
        message,
      });
      setErrorData({
        title: "Scope lock update failed",
        list: [message],
      });
    });
  }, [
    hasPatchableSelectedRun,
    patchSelectedRun,
    selectedPersistedRunSession,
    selectedWorkspaceRun,
    setErrorData,
  ]);

  const isTopBarScopeLockDisabled =
    !hasPatchableSelectedRun || !selectedPersistedRunSession;
  const isTopBarApprovalsDisabled =
    selectedSession?.isLocalShell === true || !selectedRunId;
  const isTopBarNotificationsDisabled =
    selectedSession?.isLocalShell === true || !selectedRunId;

  const inspectorSections: InspectorSectionMap = {
    overview: {
      data: workspaceRunForChrome,
      isLoading:
        inspectorSessionState === "persisted-run" &&
        isWorkspaceRunDetailLoading,
      error: workspaceRunDetailError,
      onRetry: () => void refetchWorkspaceRunDetail(),
    },
    guardrails: {
      data: normalizedGuardrailsSectionData,
      isLoading: mainGuardrailsEnabled && isWorkspaceRunGuardrailsLoading,
      isFetching: isWorkspaceRunGuardrailsFetching,
      error: asError(workspaceRunGuardrailsError),
      onRetry: () => void refetchWorkspaceRunGuardrails(),
    },
    evidence: {
      data: normalizedEvidenceSectionData,
      isLoading: inspectorEvidenceEnabled && isWorkspaceRunEvidenceLoading,
      isFetching: isWorkspaceRunEvidenceFetching,
      error: asError(workspaceRunEvidenceError),
      onRetry: () => void refetchWorkspaceRunEvidence(),
    },
    trace: {
      data: normalizedTraceSectionData,
      isLoading:
        mainTraceEnabled &&
        (isWorkspaceRunTraceLoading || isWorkspaceRunTraceSummaryLoading),
      isFetching:
        isWorkspaceRunTraceFetching || isWorkspaceRunTraceSummaryFetching,
      error: asError(workspaceRunTraceError ?? workspaceRunTraceSummaryError),
      onRetry: () => {
        void refetchWorkspaceRunTraceSummary();
        void refetchWorkspaceRunTrace();
      },
    },
    traceSummary: {
      data: normalizedTraceSummarySectionData,
      isLoading: mainTraceEnabled && isWorkspaceRunTraceSummaryLoading,
      isFetching: isWorkspaceRunTraceSummaryFetching,
      error: asError(workspaceRunTraceSummaryError),
      onRetry: () => void refetchWorkspaceRunTraceSummary(),
    },
    traceDetail: {
      data: normalizedTraceDetailSectionData,
      isLoading: mainTraceEnabled && isWorkspaceRunTraceLoading,
      isFetching: isWorkspaceRunTraceFetching,
      error: asError(workspaceRunTraceError),
      onRetry: () => void refetchWorkspaceRunTrace(),
    },
    memory: {
      data: normalizedMemorySectionData,
      isLoading: inspectorMemoryEnabled && isWorkspaceRunMemoryLoading,
      isFetching: isWorkspaceRunMemoryFetching,
      error: asError(workspaceRunMemoryError),
      onRetry: () => void refetchWorkspaceRunMemory(),
    },
    ops: {
      data: runScopedOpsAvailable ? normalizedOpsSectionData : undefined,
      isLoading: mainOpsEnabled ? isWorkspaceRunOpsLoading : false,
      isFetching: mainOpsEnabled && isWorkspaceRunOpsFetching,
      error: runScopedOpsAvailable ? asError(workspaceRunOpsError) : null,
      onRetry: runScopedOpsAvailable
        ? () => void refetchWorkspaceRunOps()
        : undefined,
    },
  };

  const inspectorActionState: InspectorActionState = {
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

  const inspectorTabDots = computeInspectorTabDots(
    workspaceRunForChrome,
    inspectorSections,
    inspectorActionState,
  );
  const handleInspectorTabChange = useCallback((tab: WorkspaceTab) => {
    setActiveTab(tab);
    setIsInspectorDrawerOpen(true);
  }, []);
  const sidebarWorkspaceSessions = useMemo(
    () =>
      sharedPersistenceMode === "available"
        ? applyWorkspaceSessionSearchAndFilter(
            workspaceSessions,
            sidebarSearchQuery,
            sidebarFilter,
          )
        : workspaceSessions,
    [
      sharedPersistenceMode,
      sidebarFilter,
      sidebarSearchQuery,
      workspaceSessions,
    ],
  );
  const workspaceSessionGroups = useMemo(
    () => buildWorkspaceSessionGroups(sidebarWorkspaceSessions),
    [sidebarWorkspaceSessions],
  );
  const isSidebarSessionsLoading =
    sharedPersistenceMode === "unknown" ||
    isFetchingSharedWorkspaceSessions ||
    isRefreshingSharedWorkspaceSessionsForQuery;
  const renderedWorkspaceSessionGroups = isSidebarSessionsLoading
    ? []
    : workspaceSessionGroups;
  const hasVisibleSharedSessionSearchResult = sidebarWorkspaceSessions.some(
    (session) => !isDefaultWorkspaceSession(session),
  );
  const hasVisibleLocalSearchShell = sidebarWorkspaceSessions.some(
    (session) =>
      session.isLocalShell === true && !isDefaultWorkspaceSession(session),
  );
  const shouldShowEmptySharedSessionSearchState =
    sharedPersistenceMode === "available" &&
    hasActiveSharedSessionSearchOrFilter &&
    !isFetchingSharedWorkspaceSessions &&
    !isRefreshingSharedWorkspaceSessionsForQuery &&
    !sharedSessionsErrorMessage &&
    !hasVisibleSharedSessionSearchResult &&
    !hasVisibleLocalSearchShell;

  if (isLoading) {
    return (
      <div
        className="flex h-screen min-h-0 w-screen min-w-0 items-center justify-center overflow-hidden"
        style={{ backgroundColor: theme.pageBg, color: theme.textMuted }}
      >
        Loading workspace...
      </div>
    );
  }

  return (
    <div
      className="h-screen min-h-0 w-screen min-w-0 overflow-hidden"
      data-workspace-run-stream-error={workspaceRunStreamState.errorMessage}
      data-workspace-run-stream-status={workspaceRunStreamState.status}
      style={{ backgroundColor: theme.pageBg, color: theme.textPrimary }}
    >
      <div
        className="flex h-full min-h-0 w-full min-w-0"
        data-testid="agent-workspace-layout-row"
      >
        <div className="agent-workspace-sidebar-desktop min-h-0 shrink-0">
          <RunSidebar
            run={workspaceRunForChrome}
            theme={theme}
            width={sidebarWidth}
            sessionGroups={renderedWorkspaceSessionGroups}
            isLoadingSessions={isSidebarSessionsLoading}
            sessionsError={sharedSessionsErrorMessage}
            onRetrySessions={() => void getSharedWorkspaceSessions()}
            isLocalOnly={sharedPersistenceMode === "unavailable"}
            hasMoreSessions={!!nextCursor}
            isLoadingMoreSessions={isLoadingMoreSessions}
            onLoadMoreSessions={handleLoadMoreSessions}
            selectedSessionId={selectedSessionId}
            selectedRunId={selectedRunId}
            onSelectSession={handleSelectSession}
            onSelectRun={handleSelectRun}
            onRenameSession={handleRenameSession}
            onDeleteSession={handleDeleteSession}
            onCreateRun={handleCreateRun}
            isCreatingRun={isCreatingLocalRun}
            forceNoMatchingSessions={shouldShowEmptySharedSessionSearchState}
            useExternalSessionFiltering={sharedPersistenceMode === "available"}
            onSearchChange={setSidebarSearchQuery}
            onFilterChange={setSidebarFilter}
            searchInputRef={searchInputRef}
          />
        </div>
        <ResizeHandle
          ariaLabel="Resize left sidebar"
          className="agent-workspace-sidebar-resize"
          onResizeStart={startSidebarResize}
          orientation="vertical"
          theme={theme}
        />
        <div
          className="flex min-h-0 min-w-0 flex-1 flex-col"
          data-testid="agent-workspace-right-column"
        >
          <div
            className="flex min-w-0 shrink-0 items-center gap-2 overflow-x-auto border-b px-3 py-2 lg:flex xl:hidden"
            data-testid="workspace-responsive-access-row"
            style={{
              backgroundColor: theme.panelBg,
              borderColor: theme.panelBorder,
              color: theme.textSecondary,
            }}
          >
            <button
              className="rounded-md border px-3 py-1.5 text-xs font-medium lg:hidden"
              data-testid="workspace-sidebar-toggle"
              style={{ borderColor: theme.panelBorder }}
              type="button"
              onClick={() => setIsSidebarDrawerOpen(true)}
            >
              Open runs
            </button>
            <button
              className="rounded-md border px-3 py-1.5 text-xs font-medium xl:hidden"
              data-testid="workspace-inspector-toggle"
              style={{ borderColor: theme.panelBorder }}
              type="button"
              onClick={() => setIsInspectorDrawerOpen(true)}
            >
              Open inspector
            </button>
          </div>
          <WorkspaceTopBar
            run={workspaceRunForChrome}
            theme={theme}
            onRun={handleRunPromptFromTopBar}
            onStop={stopPrompt}
            onRefresh={handleTopBarRefresh}
            isRefreshDisabled={isTopBarRefreshDisabled}
            isRefreshing={isTopBarRefreshLoading}
            onToggleLock={handleTopBarToggleScopeLock}
            isScopeLockDisabled={isTopBarScopeLockDisabled}
            isScopeLockUpdating={isUpdatingRun}
            onOpenApprovals={handleTopBarOpenApprovals}
            isApprovalsDisabled={isTopBarApprovalsDisabled}
            onOpenNotifications={handleTopBarOpenNotifications}
            isNotificationsDisabled={isTopBarNotificationsDisabled}
            approvalPendingCount={workspaceRunForChrome.approval.pendingCount}
            notificationAttentionCount={
              workspaceRunForChrome.display?.notificationAttentionCount
            }
            isRunningPrompt={isSubmittingWorkspacePrompt}
            isRunDisabled={!canSubmitPrompt}
            isStopDisabled={isStopDisabled}
            isStopLoading={isStopLoading}
          />
          {runActionError ? (
            <div
              role="alert"
              className="border-b px-4 py-2 text-sm"
              style={{
                backgroundColor: theme.surfaceError,
                borderColor: theme.surfaceErrorBorder,
                color: theme.error,
              }}
            >
              <span className="font-semibold">{runActionError.title}</span>
              <span className="ml-2">{runActionError.message}</span>
            </div>
          ) : null}
          <div
            className="flex min-h-0 min-w-0 flex-1"
            data-testid="agent-workspace-content-row"
          >
            <RunMainPanel
              run={selectedWorkspaceRun}
              traceConsoleRun={traceConsoleRun}
              flowId={id}
              runId={selectedRunIdForPrompt}
              agentName={selectedAgentNameForPrompt}
              availableAgents={availableAgentNames}
              isLoadingRun={!!selectedRunId && isWorkspaceRunDetailLoading}
              messages={mainPanelData.messages.data}
              isLoadingMessages={mainPanelData.messages.loading}
              messagesError={mainPanelData.messages.error}
              onRetryMessages={mainPanelData.messages.retry}
              bottomRawEventsLoading={
                isConsoleWorkspaceRunEventsLoading ||
                isConsoleWorkspaceRunEventsFetching
              }
              bottomRawEventsError={asError(consoleWorkspaceRunEventsError)}
              onRetryBottomRawEvents={() =>
                void refetchConsoleWorkspaceRunEvents()
              }
              bottomGuardrailsLoading={
                isConsoleWorkspaceRunGuardrailsLoading ||
                isConsoleWorkspaceRunGuardrailsFetching
              }
              bottomGuardrailsError={asError(
                consoleWorkspaceRunGuardrailsError,
              )}
              onRetryBottomGuardrails={() =>
                void refetchConsoleWorkspaceRunGuardrails()
              }
              theme={theme}
              emptySessionTitle={selectedSession?.title}
              emptySessionAgentName={selectedSession?.agentName}
              traceConsoleTab={traceConsoleTab}
              onTraceConsoleTabChange={setTraceConsoleTab}
              traceCollapsed={traceCollapsed}
              onTraceCollapsedChange={setTraceCollapsed}
              traceHeight={traceHeight}
              onTraceHeightChange={setTraceHeight}
              isSubmittingPrompt={isSubmittingWorkspacePrompt}
              isPromptCancellable={canStopPrompt}
              isStopLoading={isStopLoading}
              onSubmitPrompt={() => submitPrompt("composer")}
              onStopPrompt={stopPrompt}
              onAttachmentUploadInFlightChange={setIsAttachmentUploadInFlight}
              promptComposer={promptComposer}
              onBranchRun={handleBranchRun}
              onExportRun={handleExportRun}
              onOpenRunMenu={handleOpenRunMenu}
              isBranchingRun={isBranchingRun}
              isExportingRun={isExportingRun}
              isUpdatingRun={isUpdatingRun}
              actionsDisabled={isWorkspaceRunDetailLoading}
            />
            <ResizeHandle
              ariaLabel="Resize inspector panel"
              className="agent-workspace-inspector-resize"
              onResizeStart={startInspectorResize}
              orientation="vertical"
              theme={theme}
            />
            <div className="agent-workspace-inspector-desktop min-h-0 shrink-0">
              <RunInspectorPanel
                run={workspaceRunForChrome}
                sessionState={inspectorSessionState}
                sections={inspectorSections}
                tabDots={inspectorTabDots}
                theme={theme}
                activeTab={activeTab}
                onTabChange={setActiveTab}
                width={inspectorWidth}
                actions={{
                  approval: {
                    onResolve: handleResolveApproval,
                  },
                  memory: {
                    onRollback: handleRollbackMemoryRow,
                    onExport: handleExportMemoryLedger,
                  },
                }}
                actionState={inspectorActionState}
              />
            </div>
          </div>
        </div>
      </div>
      {isSidebarDrawerOpen ? (
        <div
          className="fixed inset-0 z-[990] flex min-h-0 min-w-0 bg-black/40 lg:hidden"
          data-testid="workspace-sidebar-drawer"
          role="dialog"
          aria-modal="true"
          aria-label="Workspace runs drawer"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              setIsSidebarDrawerOpen(false);
            }
          }}
        >
          <div className="flex h-full min-h-0 w-[min(88vw,360px)] min-w-0 flex-col shadow-2xl">
            <div
              className="flex shrink-0 items-center justify-between border-b px-3 py-2 text-xs"
              style={{
                backgroundColor: theme.panelBg,
                borderColor: theme.panelBorder,
                color: theme.textSecondary,
              }}
            >
              <span className="font-semibold">Runs</span>
              <button
                className="rounded-md border px-2 py-1"
                style={{ borderColor: theme.panelBorder }}
                type="button"
                onClick={() => setIsSidebarDrawerOpen(false)}
              >
                Close
              </button>
            </div>
            <RunSidebar
              run={workspaceRunForChrome}
              theme={theme}
              width={Math.min(sidebarWidth, 360)}
              sessionGroups={renderedWorkspaceSessionGroups}
              isLoadingSessions={isSidebarSessionsLoading}
              sessionsError={sharedSessionsErrorMessage}
              onRetrySessions={() => void getSharedWorkspaceSessions()}
              isLocalOnly={sharedPersistenceMode === "unavailable"}
              hasMoreSessions={!!nextCursor}
              isLoadingMoreSessions={isLoadingMoreSessions}
              onLoadMoreSessions={handleLoadMoreSessions}
              selectedSessionId={selectedSessionId}
              selectedRunId={selectedRunId}
              onSelectSession={handleSelectSession}
              onSelectRun={handleSelectRun}
              onRenameSession={handleRenameSession}
              onDeleteSession={handleDeleteSession}
              onCreateRun={handleCreateRun}
              isCreatingRun={isCreatingLocalRun}
              forceNoMatchingSessions={shouldShowEmptySharedSessionSearchState}
              useExternalSessionFiltering={
                sharedPersistenceMode === "available"
              }
              onSearchChange={setSidebarSearchQuery}
              onFilterChange={setSidebarFilter}
              searchInputRef={searchInputRef}
            />
          </div>
        </div>
      ) : null}
      {isInspectorDrawerOpen ? (
        <div
          className="fixed inset-0 z-[991] flex min-h-0 min-w-0 justify-end bg-black/40 xl:hidden"
          data-testid="workspace-inspector-drawer"
          role="dialog"
          aria-modal="true"
          aria-label="Workspace inspector drawer"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              setIsInspectorDrawerOpen(false);
            }
          }}
        >
          <div className="flex h-full min-h-0 w-[min(92vw,420px)] min-w-0 flex-col shadow-2xl">
            <div
              className="flex shrink-0 items-center justify-between border-b px-3 py-2 text-xs"
              style={{
                backgroundColor: theme.panelBg,
                borderColor: theme.panelBorder,
                color: theme.textSecondary,
              }}
            >
              <span className="font-semibold">Inspector</span>
              <button
                className="rounded-md border px-2 py-1"
                style={{ borderColor: theme.panelBorder }}
                type="button"
                onClick={() => setIsInspectorDrawerOpen(false)}
              >
                Close
              </button>
            </div>
            <RunInspectorPanel
              run={workspaceRunForChrome}
              sessionState={inspectorSessionState}
              sections={inspectorSections}
              tabDots={inspectorTabDots}
              theme={theme}
              activeTab={activeTab}
              onTabChange={handleInspectorTabChange}
              width={Math.min(inspectorWidth, 420)}
              actions={{
                approval: {
                  onResolve: handleResolveApproval,
                },
                memory: {
                  onRollback: handleRollbackMemoryRow,
                  onExport: handleExportMemoryLedger,
                },
              }}
              actionState={inspectorActionState}
            />
          </div>
        </div>
      ) : null}
      {isRunMenuOpen && selectedRunId && selectedPersistedRunSession ? (
        <div
          className="fixed inset-0 z-[998] flex items-center justify-center bg-black/40 px-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="workspace-run-menu-title"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              setIsRunMenuOpen(false);
            }
          }}
        >
          <div
            className="w-full max-w-[360px] rounded-xl border p-4 shadow-xl"
            style={{
              backgroundColor: theme.surface,
              borderColor: theme.panelBorder,
              color: theme.textPrimary,
            }}
          >
            <div className="flex items-center justify-between gap-3">
              <h2
                id="workspace-run-menu-title"
                className="text-sm font-semibold"
              >
                Run actions
              </h2>
              <button
                className="rounded-md px-2 py-1 text-xs"
                style={{ color: theme.textSecondary }}
                type="button"
                onClick={() => setIsRunMenuOpen(false)}
              >
                Close
              </button>
            </div>
            <label
              className="mt-4 block text-xs font-medium"
              style={{ color: theme.textSecondary }}
              htmlFor="workspace-run-menu-title-input"
            >
              Rename run
            </label>
            <div className="mt-2 flex gap-2">
              <input
                id="workspace-run-menu-title-input"
                data-testid="workspace-run-menu-title-input"
                ref={runMenuTitleInputRef}
                className="min-w-0 flex-1 rounded-md border px-3 py-2 text-sm outline-none"
                style={{
                  backgroundColor: theme.pageBg,
                  borderColor: theme.panelBorder,
                  color: theme.textPrimary,
                }}
                value={draftTitle}
                onChange={(event) => setDraftTitle(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    event.preventDefault();
                    void handleSaveRunMenu();
                    return;
                  }

                  if (event.key === "Escape") {
                    event.preventDefault();
                    setIsRunMenuOpen(false);
                  }
                }}
              />
              <button
                data-testid="workspace-run-menu-save"
                className="rounded-md border px-3 py-2 text-xs font-medium"
                style={{
                  borderColor: theme.panelBorder,
                  color: theme.textSecondary,
                  backgroundColor: theme.surfaceMuted,
                }}
                type="button"
                disabled={isUpdatingRun || !draftTitle.trim()}
                onClick={() => void handleSaveRunMenu()}
              >
                Save
              </button>
            </div>
            <div className="mt-4 grid gap-2">
              <button
                className="rounded-md border px-3 py-2 text-left text-sm"
                style={{
                  borderColor: theme.panelBorder,
                  color: theme.textSecondary,
                  backgroundColor: theme.pageBg,
                }}
                type="button"
                disabled={isUpdatingRun}
                onClick={() => void handleTogglePinnedRun()}
              >
                {draftPinned ? "Unpin run" : "Pin run"}
              </button>
              <button
                className="rounded-md border px-3 py-2 text-left text-sm"
                style={{
                  borderColor: theme.panelBorder,
                  color: theme.textSecondary,
                  backgroundColor: theme.pageBg,
                }}
                type="button"
                disabled={isUpdatingRun}
                onClick={() => void handleToggleScopeLockRun()}
              >
                {draftScopeLocked ? "Unlock scope" : "Lock scope"}
              </button>
            </div>
          </div>
        </div>
      ) : null}
      <div className="fixed bottom-4 left-4 z-[999]">
        <AlertDisplayArea />
      </div>
    </div>
  );
}
