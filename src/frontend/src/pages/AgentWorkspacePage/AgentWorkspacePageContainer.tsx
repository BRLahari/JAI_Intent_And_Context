import { useDailyInteractionTime } from "@/features/agent-workspace/hooks/useDailyInteractionTime";
import { useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { v4 as uuid } from "uuid";
import AlertDisplayArea from "@/alerts/displayArea";
import { useGetConfig } from "@/controllers/API/queries/config/use-get-config";
import {
  useGetWorkspaceUserUsageWindow,
  type WorkspaceRunMessageListResponse,
  type WorkspaceRunMessageRead,
  type WorkspaceRunSummary,
} from "@/controllers/API/queries/workspace";
import type {
  WorkspaceSessionGroup,
  WorkspaceSidebarSessionItem,
} from "@/features/agent-workspace/contracts/workspaceUiTypes";
import { useAgentWorkspaceInitialization } from "@/features/agent-workspace/hooks/useAgentWorkspaceInitialization";
import { useWorkspaceInspectorData } from "@/features/agent-workspace/hooks/useWorkspaceInspectorData";
import { useWorkspacePanelLayout } from "@/features/agent-workspace/hooks/useWorkspacePanelLayout";
import { useWorkspacePromptExecution } from "@/features/agent-workspace/hooks/useWorkspacePromptExecution";
import { useWorkspaceRunActions } from "@/features/agent-workspace/hooks/useWorkspaceRunActions";
import { useWorkspaceRunCache } from "@/features/agent-workspace/hooks/useWorkspaceRunCache";
import { useWorkspaceRunSelection } from "@/features/agent-workspace/hooks/useWorkspaceRunSelection";
import { useWorkspaceSessions } from "@/features/agent-workspace/hooks/useWorkspaceSessions";
import { useWorkspaceTraceConsoleData } from "@/features/agent-workspace/hooks/useWorkspaceTraceConsoleData";
import { normalizeInspectorConversation } from "@/features/agent-workspace/normalizers/normalizeInspectorConversation";
import {
  asRunStatus,
  buildWorkspaceRunShell,
  getWorkspaceRunDetailUiSignature,
  mapWorkspaceRunDetail,
} from "@/features/agent-workspace/normalizers/workspaceRunDetailMapper";
import {
  applyWorkspaceSessionSearchAndFilter,
  DEFAULT_WORKSPACE_SESSION_ID,
  getSelectedRunIdFromWorkspaceSession,
  isDefaultWorkspaceSession,
  isLocalShellWorkspaceSession,
  mapSharedWorkspaceSession,
  orderWorkspaceSessionsWithDefaultFirst,
} from "@/features/agent-workspace/utils/workspaceSessionMappers";
import type { ConversationMessage as LegacyConversationMessage } from "@/features/conversation/contracts/conversationMessage";
import type { ConversationMessage } from "@/features/conversation/contracts/conversationTypes";
import { useConversationMessages } from "@/features/conversation/hooks/useConversationMessages";
import { clientConversationStore } from "@/features/conversation/storage/clientConversationStore";
import { summarizeConversationTokenUsage } from "@/features/conversation/utils/conversationTokenUsage";
import { normalizeConversationMessage } from "@/features/conversation/utils/normalizeConversationMessage";
import useAlertStore from "@/stores/alertStore";
import { useDarkStore } from "@/stores/darkStore";
import { useUtilityStore } from "@/stores/utilityStore";
import { isUuidEvidenceScopeId } from "@/utils/evidenceScope";
import { type CookieOptions, getCookie, setCookie } from "@/utils/utils";
import { ResizeHandle } from "./components/ResizeHandle";
import { RunInspectorPanel } from "./components/RunInspectorPanel";
import { RunMainPanel } from "./components/RunMainPanel";
import { RunSidebar } from "./components/RunSidebar";
import { WorkspaceRunMenuDialog } from "./components/WorkspaceRunMenuDialog";
import { WorkspaceTopBar } from "./components/WorkspaceTopBar";
import {
  DEFAULT_TRACE_HEIGHT,
  MAX_TRACE_HEIGHT,
  MIN_TRACE_HEIGHT,
  STORAGE_KEYS,
} from "./constants";
import { useResizablePanel } from "./hooks/useResizablePanel";
import { useWorkspacePromptComposer } from "./hooks/useWorkspacePromptComposer";
import { useWorkspaceRunEventsStream } from "./hooks/useWorkspaceRunEventsStream";
import {
  normalizeWorkspaceStreamEnvelope,
  reconcileClientOnlyUserPromptMessages,
  reduceWorkspaceConversationStreamEvent,
} from "./hooks/workspaceConversationStreamReducer";
import {
  applyWorkspaceRunEventReduction,
  reduceWorkspaceRunEvent,
} from "./hooks/workspaceRunEventsReducer";
import { workspaceDarkTheme, workspaceLightTheme } from "./theme";
import type { AgentWorkspaceRun } from "./types";
import { upsertConversationMessage } from "./utils/workspaceConversationCache";
import { mergeWorkspaceRunTopBarSummary } from "./workspaceRunTopBarSummary";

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

const getErrorStringProperty = (error: unknown, property: "code" | "name") =>
  typeof error === "object" &&
  error !== null &&
  property in error &&
  typeof error[property] === "string"
    ? error[property]
    : undefined;

const asError = (error: unknown) => (error instanceof Error ? error : null);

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

const getInvalidWorkspaceMessage = (status?: number) =>
  status === 404
    ? "This public workspace was not found. Check the link or ask the owner to share it again."
    : "This workspace is unavailable or is not configured for Agent Workspace.";

const buildWorkspaceSessionGroups = (
  sessions: WorkspaceSidebarSessionItem[],
): WorkspaceSessionGroup[] => [
  {
    label: "TODAY",
    sessions,
  },
];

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

const normalizeStreamConversationMessage = (
  message: WorkspaceRunMessageRead | Record<string, unknown>,
): ConversationMessage => normalizeConversationMessage({ ...message });

const toLegacyConversationMessage = (
  message: ConversationMessage,
): LegacyConversationMessage => ({
  ...message,
  sender: message.senderName,
  contentBlocks: message.contentBlocks.filter(
    (block): block is Record<string, unknown> =>
      typeof block === "object" && block !== null && !Array.isArray(block),
  ),
});

const toLegacyConversationMessages = (
  messages: ConversationMessage[],
): LegacyConversationMessage[] => messages.map(toLegacyConversationMessage);

const applyConversationDelta = (
  messages: ConversationMessage[] | undefined,
  message: ConversationMessage,
  delta: string,
) => {
  if (messages !== undefined && !Array.isArray(messages)) {
    return messages;
  }

  const currentMessages = messages ?? [];
  const existingIndex = currentMessages.findIndex(
    (item) => item.id === message.id,
  );

  if (existingIndex === -1) {
    return [...currentMessages, message];
  }

  return currentMessages.map((item, index) =>
    index === existingIndex
      ? { ...item, text: `${item.text}${delta}`, streaming: true }
      : item,
  );
};

export function AgentWorkspacePageContainer() {
  useGetConfig({});
  const { id } = useParams();
  const queryClient = useQueryClient();
  const {
    flow: initializedFlow,
    agentName: initializedAgentName,
    sourceFlowId,
    isInitializationLoading,
    initializationError,
    isInvalidWorkspace,
  } = useAgentWorkspaceInitialization(id);
  const setClientId = useUtilityStore((state) => state.setClientId);
  const setErrorData = useAlertStore((state) => state.setErrorData);
  const setSuccessData = useAlertStore((state) => state.setSuccessData);
  const [isLoading, setIsLoading] = useState(true);
  const isDark = useDarkStore((state) => state.dark);
  const theme = isDark ? workspaceDarkTheme : workspaceLightTheme;
  const [isCreatingLocalRun, setIsCreatingLocalRun] = useState(false);
  const [isAttachmentUploadInFlight, setIsAttachmentUploadInFlight] =
    useState(false);
  const [workspaceRunsById, setWorkspaceRunsById] = useState<
    Record<string, AgentWorkspaceRun>
  >({});
  const {
    closeInspectorDrawer,
    closeSidebarDrawer,
    inspectorDrawerPanelProps,
    inspectorPanelProps,
    inspectorResizeHandleProps,
    isInspectorDrawerOpen,
    isSidebarDrawerOpen,
    mainColumnProps,
    openInspectorDrawer,
    openSidebarDrawer,
    sidebarDrawerPanelProps,
    sidebarPanelProps,
    sidebarResizeHandleProps,
  } = useWorkspacePanelLayout();
  const handleInvalidWorkspace = useCallback(() => {
    setErrorData({
      title: "Workspace unavailable",
      list: [getInvalidWorkspaceMessage(getErrorStatus(initializationError))],
    });
  }, [initializationError, setErrorData]);
  const { value: traceHeight, setValue: setTraceHeight } = useResizablePanel({
    defaultValue: DEFAULT_TRACE_HEIGHT,
    min: MIN_TRACE_HEIGHT,
    max: MAX_TRACE_HEIGHT,
    storageKey: STORAGE_KEYS.traceHeight,
  });
  const {
    createLocalSession,
    fallbackToDefaultWorkspaceSession,
    getSharedWorkspaceSessions,
    hasActiveSharedSessionSearchOrFilter,
    isFetchingSharedWorkspaceSessions,
    isRefreshingSharedWorkspaceSessionsForQuery,
    isLoadingMoreSessions,
    nextCursor,
    pendingPromotionSessionIdsRef,
    persistedWorkspaceSessions,
    reconcilePersistedSharedSessions,
    refreshSharedWorkspaceSessionsFromStream,
    selectedRunId,
    selectedRunIdRef,
    selectedSession,
    selectedSessionId,
    selectedSessionIdRef,
    selectSession: handleSelectSession,
    selectWorkspaceSessionAndRun,
    setNextCursor,
    setPersistedWorkspaceSessions,
    setSidebarFilter,
    setSidebarSearchQuery,
    setWorkspaceSessions,
    sharedPersistenceMode,
    sharedSessionsErrorMessage,
    sidebarFilter,
    sidebarSearchQuery,
    syncWorkspaceSessions,
    workspaceSessions,
    loadMoreSessions: handleLoadMoreSessions,
    renameSession: handleRenameSession,
    deleteSession: handleDeleteSession,
  } = useWorkspaceSessions({
    sourceFlowId,
    agentName: initializedAgentName,
    isInitializationLoading,
    initializationError,
    isInvalidWorkspace,
    hasInitializedFlow: Boolean(initializedFlow),
    onInvalidWorkspace: handleInvalidWorkspace,
    onLoadingChange: setIsLoading,
    setErrorData,
    onSessionSelected: closeSidebarDrawer,
  });
  const searchInputRef = useRef<HTMLInputElement>(null);
  const createRunGuardRef = useRef(false);
  const createRunGuardTimeoutRef = useRef<number | undefined>(undefined);
  const consoleEventsRefetchRef = useRef(() => undefined);
  const usageWindowQueryKey = useMemo(
    () => ["useGetWorkspaceUserUsageWindow", null, null, 24],
    [],
  );
  const invalidateUsageWindowQuery = useCallback(() => {
    queryClient.invalidateQueries({ queryKey: usageWindowQueryKey });
  }, [queryClient, usageWindowQueryKey]);
  const inspectorQueryRefetchRef = useRef({
    guardrails: () => undefined,
    evidence: () => undefined,
    trace: () => undefined,
    traceSummary: () => undefined,
    memory: () => undefined,
    ops: () => undefined,
  });
  const {
    selectedRunScopedQueryId,
    runDetailQuery: {
      data: workspaceRunDetail,
      isLoading: isWorkspaceRunDetailLoading,
      error: workspaceRunDetailError,
      refetch: refetchWorkspaceRunDetail,
    },
    runTopBarQuery: {
      data: workspaceRunTopBarSummary,
      isLoading: isWorkspaceRunTopBarLoading,
      isFetching: isWorkspaceRunTopBarFetching,
      refetch: refetchWorkspaceRunTopBar,
    },
    runMessagesQuery: {
      data: workspaceRunMessages,
      isLoading: isWorkspaceRunMessagesLoading,
      isFetching: isWorkspaceRunMessagesFetching,
      refetch: refetchWorkspaceRunMessages,
    },
  } = useWorkspaceRunSelection({
    selectedSession,
    fallbackSelectedRunId: selectedRunId,
    workspaceRunsById,
  });
  const selectedConversationSessionId = selectedSessionId;
  const selectedWorkspaceRunId = selectedRunId;
  const conversationMessagesQuery = useConversationMessages({
    sourceFlowId: sourceFlowId ?? "",
    selectedSessionId: selectedConversationSessionId,
    enabled: Boolean(sourceFlowId),
  });

  const getConversationQueryKey = useCallback(
    (sessionId?: string) =>
      sessionId
        ? ["useConversationMessages", sourceFlowId, sessionId]
        : ["useConversationMessages", sourceFlowId],
    [sourceFlowId],
  );
  const selectedSessionTokenUsage = useMemo(
    () =>
      summarizeConversationTokenUsage(
        conversationMessagesQuery.messages,
        selectedConversationSessionId,
      ),
    [conversationMessagesQuery.messages, selectedConversationSessionId],
  );
  const inspectorConversationData = useMemo(
    () =>
      normalizeInspectorConversation({
        activeSourceFlowId: sourceFlowId,
        activeSessionId: selectedConversationSessionId,
        resolvedSourceFlowId: conversationMessagesQuery.identity.sourceFlowId,
        resolvedSessionId: conversationMessagesQuery.selectedSessionId,
        // Persisted messages are stamped with the per-user virtual flow id, not the
        // source flow id in the URL, so both have to be accepted.
        virtualFlowId: conversationMessagesQuery.identity.virtualFlowId,
        messages: conversationMessagesQuery.messages,
      }),
    [
      conversationMessagesQuery.identity.sourceFlowId,
      conversationMessagesQuery.identity.virtualFlowId,
      conversationMessagesQuery.messages,
      conversationMessagesQuery.selectedSessionId,
      selectedConversationSessionId,
      sourceFlowId,
    ],
  );
  const inspectorConversationSection = useMemo(
    () => ({
      data: inspectorConversationData,
      isLoading:
        Boolean(selectedConversationSessionId) &&
        conversationMessagesQuery.isLoading,
      isFetching: conversationMessagesQuery.isFetching,
      error:
        conversationMessagesQuery.error instanceof Error ||
        typeof conversationMessagesQuery.error === "string"
          ? conversationMessagesQuery.error
          : null,
      onRetry: () => void conversationMessagesQuery.refetch(),
    }),
    [
      conversationMessagesQuery.error,
      conversationMessagesQuery.isFetching,
      conversationMessagesQuery.isLoading,
      conversationMessagesQuery.refetch,
      inspectorConversationData,
      selectedConversationSessionId,
    ],
  );

  const usageWindowQuery = useGetWorkspaceUserUsageWindow(
    {
      windowHours: 24,
    },
    {
      enabled: conversationMessagesQuery.identity.isAuthenticatedUser,
      refetchOnWindowFocus: false,
      retry: false,
      refetchInterval: 60_000,
    },
  );

  const tenMinuteUsageQuery = useGetWorkspaceUserUsageWindow(
    { windowMinutes: 10 },
    {
      enabled: conversationMessagesQuery.identity.isAuthenticatedUser,
      refetchOnWindowFocus: false,
      retry: false,
      refetchInterval: 10 * 60_000,
      refetchIntervalInBackground: true,
      staleTime: 10 * 60_000,
    },
  );

  const { selectedSessionRef, workspaceRunsByIdRef } = useWorkspaceRunCache({
    selectedSession,
    workspaceRunsById,
  });
  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      const isMacPlatform = isMacLikePlatform();
      const hasPreferredModifier = isMacPlatform
        ? event.metaKey
        : event.ctrlKey;

      if (
        (event.key.toLowerCase() !== "k" && event.code !== "KeyK") ||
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
      event.stopPropagation();
      searchInputRef.current?.focus();
    };

    document.addEventListener("keydown", handleKeyDown, { capture: true });

    return () => {
      document.removeEventListener("keydown", handleKeyDown, { capture: true });
    };
  }, []);

  const applyWorkspaceConversationStreamEventToCache = useCallback(
    (runId: string, event: Parameters<typeof reduceWorkspaceRunEvent>[0]) => {
      const normalizedEvent = normalizeWorkspaceStreamEnvelope(event);
      const metadataReduction = reduceWorkspaceConversationStreamEvent(
        undefined,
        event,
      );
      let streamStatus = metadataReduction.status;
      let streamError = metadataReduction.error;
      const identity = conversationMessagesQuery.identity;

      if (
        normalizedEvent.kind === "message.created" ||
        normalizedEvent.kind === "message.completed"
      ) {
        const message = normalizeStreamConversationMessage(
          normalizedEvent.message,
        );
        const previousSelectedSessionId = selectedSessionIdRef.current;
        const selectedSessionSnapshot = selectedSessionRef.current;
        const shouldMigrateSelectedSessionId =
          !!message.sessionId &&
          !!previousSelectedSessionId &&
          message.sessionId !== previousSelectedSessionId &&
          (isLocalShellWorkspaceSession(selectedSessionSnapshot) ||
            (selectedSessionSnapshot?.runId === runId &&
              selectedRunIdRef.current === runId));

        if (shouldMigrateSelectedSessionId) {
          const previousConversationQueryKey = getConversationQueryKey(
            previousSelectedSessionId,
          );
          const canonicalConversationQueryKey = getConversationQueryKey(
            message.sessionId,
          );
          const previousMessages = queryClient.getQueryData<
            ConversationMessage[]
          >(previousConversationQueryKey);

          if (previousMessages) {
            queryClient.setQueryData<ConversationMessage[]>(
              canonicalConversationQueryKey,
              (currentMessages) => {
                const migratedMessages = previousMessages.map((item) => ({
                  ...item,
                  sessionId: message.sessionId,
                }));
                return migratedMessages.reduce(
                  (messages, migratedMessage) =>
                    upsertConversationMessage(messages, migratedMessage) ??
                    messages,
                  currentMessages ?? [],
                );
              },
            );
          }

          queryClient.invalidateQueries({
            queryKey: previousConversationQueryKey,
          });
          syncWorkspaceSessions((currentSessions) =>
            currentSessions.map((session) =>
              session.id === previousSelectedSessionId
                ? {
                    ...session,
                    id: message.sessionId,
                    runId: session.runId ?? runId,
                    isLocalShell: false,
                  }
                : session,
            ),
          );
          selectWorkspaceSessionAndRun(message.sessionId, runId);
        }

        queryClient.setQueriesData<ConversationMessage[]>(
          { queryKey: getConversationQueryKey(message.sessionId) },
          (currentMessages) =>
            upsertConversationMessage(currentMessages, message),
        );

        if (!identity.isAuthenticatedUser) {
          clientConversationStore.appendOrUpdateMessage(
            identity.virtualFlowId,
            toLegacyConversationMessage(message),
          );
        }
      } else if (normalizedEvent.kind === "message.delta") {
        const partialMessage = normalizeStreamConversationMessage({
          id: normalizedEvent.messageId,
          sessionId:
            typeof normalizedEvent.payload.sessionId === "string"
              ? normalizedEvent.payload.sessionId
              : typeof normalizedEvent.payload.session_id === "string"
                ? normalizedEvent.payload.session_id
                : (selectedSessionIdRef.current ?? runId),
          timestamp:
            typeof normalizedEvent.payload.timestamp === "string"
              ? normalizedEvent.payload.timestamp
              : new Date().toISOString(),
          actor: "assistant",
          sender: "assistant",
          senderName: "assistant",
          text: normalizedEvent.delta,
          files: [],
          contentBlocks: [],
          streaming: true,
          clientOnly: true,
        });

        queryClient.setQueriesData<ConversationMessage[]>(
          { queryKey: getConversationQueryKey(partialMessage.sessionId) },
          (currentMessages) =>
            applyConversationDelta(
              currentMessages,
              partialMessage,
              normalizedEvent.delta,
            ),
        );

        if (!identity.isAuthenticatedUser) {
          const existingMessages = clientConversationStore.getMessages(
            identity.virtualFlowId,
            partialMessage.sessionId,
          ) as ConversationMessage[];
          clientConversationStore.setMessages(
            identity.virtualFlowId,
            toLegacyConversationMessages(
              applyConversationDelta(
                existingMessages,
                partialMessage,
                normalizedEvent.delta,
              ),
            ),
          );
        }
      } else if (normalizedEvent.kind === "message.removed") {
        const removedSessionId =
          typeof normalizedEvent.payload.sessionId === "string"
            ? normalizedEvent.payload.sessionId
            : typeof normalizedEvent.payload.session_id === "string"
              ? normalizedEvent.payload.session_id
              : undefined;

        if (removedSessionId) {
          queryClient.setQueriesData<ConversationMessage[]>(
            { queryKey: getConversationQueryKey(removedSessionId) },
            (currentMessages) =>
              currentMessages?.filter(
                (message) => message.id !== normalizedEvent.messageId,
              ) ?? currentMessages,
          );
        } else {
          void queryClient.invalidateQueries({
            queryKey: getConversationQueryKey(),
          });
        }

        if (!identity.isAuthenticatedUser) {
          clientConversationStore.removeMessage(
            identity.virtualFlowId,
            normalizedEvent.messageId,
          );
        }
      } else if (normalizedEvent.kind === "workspace.error") {
        streamError = normalizedEvent.error;
      } else if (normalizedEvent.kind === "ignored") {
        streamStatus = metadataReduction.status;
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
    [
      conversationMessagesQuery.identity,
      queryClient,
      selectWorkspaceSessionAndRun,
      selectedRunIdRef,
      selectedSessionIdRef,
      selectedSessionRef,
      getConversationQueryKey,
      syncWorkspaceSessions,
    ],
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
    (
      session: WorkspaceSidebarSessionItem,
      mode: "upsert" | "remove",
      { preserveExistingStatus = false } = {},
    ) => {
      const reconcile = (sessions: WorkspaceSidebarSessionItem[]) => {
        if (mode === "remove") {
          return sessions.filter((item) => item.id !== session.id);
        }

        const existingSession = sessions.find((item) => item.id === session.id);
        if (!existingSession) {
          return orderWorkspaceSessionsWithDefaultFirst([...sessions, session]);
        }

        return sessions.map((item) =>
          item.id === session.id
            ? {
                ...session,
                ...item,
                title: session.title,
                runId: session.runId ?? item.runId,
                status: preserveExistingStatus ? item.status : session.status,
                isDefault: session.isDefault ?? item.isDefault,
                isLocalShell: false,
              }
            : item,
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
    [
      closeSidebarDrawer,
      selectWorkspaceSessionAndRun,
      selectedSessionIdRef,
      workspaceSessions,
    ],
  );

  const handleWorkspaceRunStreamEvent = useCallback(
    (event: Parameters<typeof reduceWorkspaceRunEvent>[0]) => {
      const currentSelectedRunId = selectedRunIdRef.current;
      const reduction = reduceWorkspaceRunEvent(event, currentSelectedRunId);
      const eventRunId = reduction.runId;
      const isSessionLifecycleEvent = reduction.type?.startsWith("session.");
      const isStaleRunEvent =
        !isSessionLifecycleEvent &&
        !!eventRunId &&
        !!currentSelectedRunId &&
        eventRunId !== currentSelectedRunId;

      if (!reduction.known || reduction.malformed || isStaleRunEvent) {
        return;
      }

      if (
        eventRunId &&
        (reduction.status ||
          reduction.traceEvent ||
          reduction.session?.title ||
          reduction.stages)
      ) {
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
          {
            preserveExistingStatus:
              reduction.type === "session.renamed" &&
              reduction.sessionHasStatus !== true,
          },
        );
      }

      if (reduction.shouldRefetchSharedSessions) {
        queryClient.invalidateQueries({
          queryKey: ["useGetSharedWorkspaceSessions"],
        });

        if (!reduction.session || hasActiveSharedSessionSearchOrFilter) {
          refreshSharedWorkspaceSessionsFromStream();
        }
      }

      if (
        reduction.type &&
        [
          "message.created",
          "message.completed",
          "ops.metric.updated",
          "run.status.updated",
          "run.completed",
          "run.failed",
          "trace.event.created",
        ].includes(reduction.type)
      ) {
        invalidateUsageWindowQuery();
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
          queryClient.invalidateQueries({
            queryKey: getConversationQueryKey(
              reduction.session?.id ?? selectedSessionIdRef.current,
            ),
          });
          queryClient.invalidateQueries({
            queryKey: getConversationQueryKey(),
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
            void consoleEventsRefetchRef.current();
          }
        }

        if (reduction.shouldRefetchTrace) {
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunTrace", eventRunId],
          });
          if (eventRunId === currentSelectedRunId) {
            void inspectorQueryRefetchRef.current.trace();
          }
        }

        if (reduction.shouldRefetchTraceSummary) {
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunTraceSummary", eventRunId],
          });
          if (eventRunId === currentSelectedRunId) {
            void inspectorQueryRefetchRef.current.traceSummary();
          }
        }

        if (reduction.shouldRefetchGuardrails) {
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunGuardrails", eventRunId],
          });
          if (eventRunId === currentSelectedRunId) {
            void inspectorQueryRefetchRef.current.guardrails();
          }
        }

        if (reduction.shouldRefetchEvidence) {
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunEvidence", eventRunId],
          });
          if (eventRunId === currentSelectedRunId) {
            void inspectorQueryRefetchRef.current.evidence();
          }
        }

        if (reduction.shouldRefetchMemory) {
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunMemory", eventRunId],
          });
          if (eventRunId === currentSelectedRunId) {
            void inspectorQueryRefetchRef.current.memory();
          }
        }

        if (reduction.shouldRefetchOps) {
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunOps", eventRunId],
          });
          if (eventRunId === currentSelectedRunId) {
            void inspectorQueryRefetchRef.current.ops();
          }
        }
      }
    },
    [
      applyWorkspaceConversationStreamEventToCache,
      queryClient,
      hasActiveSharedSessionSearchOrFilter,
      invalidateUsageWindowQuery,
      getConversationQueryKey,
      reconcileWorkspaceSessionFromStream,
      refetchWorkspaceRunDetail,
      refetchWorkspaceRunTopBar,
      refetchWorkspaceRunMessages,
      refreshSharedWorkspaceSessionsFromStream,
      selectedSession,
      syncWorkspaceSessions,
    ],
  );

  // Keep accepting canonical and legacy run-event names because deployed SSE
  // producers may lag the frontend reducer's session lifecycle event coverage.
  const workspaceRunStreamState = useWorkspaceRunEventsStream(
    selectedRunScopedQueryId,
    { onCanonicalEvent: handleWorkspaceRunStreamEvent },
    { streamUrl: "events" },
  );

  const selectedWorkspaceRun: AgentWorkspaceRun | undefined =
    selectedWorkspaceRunId
      ? workspaceRunsById[selectedWorkspaceRunId]
      : undefined;
  const workspaceRunShell = buildWorkspaceRunShell(
    selectedRunId ?? "workspace-run-shell",
    selectedSession,
  );
  const workspaceRunForChrome = selectedWorkspaceRun ?? workspaceRunShell;
  const {
    traceConsoleRun,
    traceConsoleTab,
    setTraceConsoleTab,
    traceCollapsed,
    setTraceCollapsed,
    runEventsQuery: {
      isLoading: isConsoleWorkspaceRunEventsLoading,
      isFetching: isConsoleWorkspaceRunEventsFetching,
      error: consoleWorkspaceRunEventsError,
      refetch: refetchConsoleWorkspaceRunEvents,
    },
    consoleTraceEnabled,
    consoleRawEventsEnabled,
    guardrailsQuery: {
      isLoading: isConsoleWorkspaceRunGuardrailsLoading,
      isFetching: isConsoleWorkspaceRunGuardrailsFetching,
      error: consoleWorkspaceRunGuardrailsError,
      refetch: refetchConsoleWorkspaceRunGuardrails,
    },
  } = useWorkspaceTraceConsoleData({
    selectedRunId,
    selectedRunScopedQueryId,
    selectedSession,
    selectedWorkspaceRun,
    workspaceRunForChrome,
  });

  const selectedPersistedRunSession = selectedRunId
    ? workspaceSessions.find(
        (session) => session.runId === selectedRunId && !session.isLocalShell,
      )
    : undefined;
  const actionInspectorSessionState = !selectedSession
    ? "none"
    : selectedRunId && !isLocalShellWorkspaceSession(selectedSession)
      ? "persisted-run"
      : "local-shell";
  const {
    approvalActionError,
    draftPinned,
    draftScopeLocked,
    draftTitle,
    handleBranchRun,
    handleExportMemoryLedger,
    handleExportRun,
    handleOpenRunMenu,
    handleResolveApproval,
    handleRollbackMemoryRow,
    handleSaveRunMenu,
    handleTogglePinnedRun,
    handleToggleScopeLockRun,
    isBranchingRun,
    isExportingMemory,
    isExportingRun,
    isResolvingApproval,
    isRollingBackMemory,
    isRunMenuOpen,
    isUpdatingRun,
    isUpdatingRunRef,
    memoryActionError,
    patchSelectedRun,
    resolvingApprovalAction,
    rollingBackMemoryEntryId,
    runActionError,
    runMenuTitleInputRef,
    setDraftTitle,
    setIsRunMenuOpen,
    setRunActionError,
  } = useWorkspaceRunActions({
    selectedRunId,
    selectedSession,
    selectedWorkspaceRun,
    selectedPersistedRunSession,
    inspectorSessionState: actionInspectorSessionState,
    consoleRawEventsEnabled,
    workspaceRunsById,
    workspaceSessions,
    persistedWorkspaceSessions,
    selectedSessionId,
    setWorkspaceRunsById,
    setWorkspaceSessions,
    setPersistedWorkspaceSessions,
    syncWorkspaceSessions,
    selectWorkspaceSessionAndRun,
    getSharedWorkspaceSessions,
    setNextCursor,
    reconcilePersistedSharedSessions,
    refetchWorkspaceRunDetail,
    refetchWorkspaceRunMessages,
    refetchWorkspaceRunTopBar,
    refetchConsoleWorkspaceRunEvents,
    inspectorQueryRefetchRef,
    setErrorData,
    setSuccessData,
  });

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

  const {
    activeTab,
    actionState: inspectorActionState,
    inspectorSessionState,
    isActiveTabRefreshLoading: isInspectorActiveTabRefreshLoading,
    openInspectorTab: handleInspectorTabChange,
    refetchActiveTab: refetchActiveInspectorTab,
    sections: inspectorSections,
    setActiveTab,
    tabDots: inspectorTabDots,
    queries: inspectorQueries,
  } = useWorkspaceInspectorData({
    selectedRunId,
    selectedRunScopedQueryId,
    selectedSession,
    selectedWorkspaceRun,
    workspaceRunForChrome,
    isWorkspaceRunDetailLoading,
    workspaceRunDetailError,
    refetchWorkspaceRunDetail,
    conversationSection: inspectorConversationSection,
    approvalActionError,
    isResolvingApproval,
    resolvingApprovalAction,
    memoryActionError,
    isRollingBackMemory,
    rollingBackMemoryEntryId,
    isExportingMemory,
    onInspectorTabOpened: openInspectorDrawer,
  });
  useEffect(() => {
    inspectorQueryRefetchRef.current = {
      guardrails: () => void inspectorQueries.guardrails.refetch(),
      evidence: () => void inspectorQueries.evidence.refetch(),
      trace: () => void inspectorQueries.trace.refetch(),
      traceSummary: () => void inspectorQueries.traceSummary.refetch(),
      memory: () => void inspectorQueries.memory.refetch(),
      ops: () => void inspectorQueries.ops.refetch(),
    };
  }, [inspectorQueries]);
  const mainTraceEnabled =
    Boolean(selectedRunId) &&
    !isLocalShellWorkspaceSession(selectedSession) &&
    activeTab === "trace";

  useEffect(() => {
    consoleEventsRefetchRef.current = () =>
      void refetchConsoleWorkspaceRunEvents();
  }, [refetchConsoleWorkspaceRunEvents]);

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
      data: conversationMessagesQuery.messages,
      loading: conversationMessagesQuery.isLoading,
      error: isRequestCancellationError(conversationMessagesQuery.error)
        ? null
        : asError(conversationMessagesQuery.error),
      retry: () => void conversationMessagesQuery.refetch(),
    },
  };

  useEffect(
    () => () => {
      if (createRunGuardTimeoutRef.current !== undefined) {
        window.clearTimeout(createRunGuardTimeoutRef.current);
      }
    },
    [],
  );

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

  const handleSelectRun = useCallback(
    (runId: string) => {
      const runSession = workspaceSessions.find(
        (session) => session.runId === runId,
      );
      selectWorkspaceSessionAndRun(
        runSession?.id ?? selectedSessionIdRef.current,
        runId,
      );
      closeSidebarDrawer();
    },
    [
      closeSidebarDrawer,
      selectWorkspaceSessionAndRun,
      selectedSessionIdRef,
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

  const selectedRunIdForPrompt = getSelectedRunIdFromWorkspaceSession(
    selectedSession,
    selectedRunId,
  );
  const selectedAgentNameForPrompt =
    selectedWorkspaceRun?.agentName ?? selectedSession?.agentName;
  const selectedEvidenceScopeIdForPrompt = useMemo(() => {
    const runEvidenceScope = selectedWorkspaceRun?.evidence.warehouse;
    return isUuidEvidenceScopeId(runEvidenceScope) ? runEvidenceScope : "";
  }, [selectedWorkspaceRun?.evidence.warehouse]);
  const selectedEvidenceScopeLabelForPrompt = selectedEvidenceScopeIdForPrompt;

  const refreshAbortedPromptRunData = useCallback(
    async (runId: string) => {
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunMessages", runId],
      });
      queryClient.invalidateQueries({
        queryKey: getConversationQueryKey(selectedConversationSessionId),
      });
      queryClient.invalidateQueries({
        queryKey: getConversationQueryKey(),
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
      queryClient.invalidateQueries({ queryKey: usageWindowQueryKey });

      if (runId !== selectedRunIdRef.current) {
        return;
      }

      await Promise.allSettled([
        refetchWorkspaceRunMessages(),
        refetchWorkspaceRunDetail(),
        refetchWorkspaceRunTopBar(),
        refetchConsoleWorkspaceRunEvents(),
        usageWindowQuery.refetch(),
      ]);
    },
    [
      consoleRawEventsEnabled,
      getConversationQueryKey,
      queryClient,
      refetchConsoleWorkspaceRunEvents,
      refetchWorkspaceRunDetail,
      refetchWorkspaceRunMessages,
      refetchWorkspaceRunTopBar,
      usageWindowQuery,
      usageWindowQueryKey,
    ],
  );
  const refreshSharedWorkspaceSessions = useCallback(
    async (options?: { preserveRunIdIfMissing?: string }) => {
      const sharedSessionsResult = await getSharedWorkspaceSessions();
      const refreshedSessions =
        sharedSessionsResult.data?.items.map(mapSharedWorkspaceSession) ?? [];

      if (
        options?.preserveRunIdIfMissing &&
        !refreshedSessions.some(
          (session) => session.runId === options.preserveRunIdIfMissing,
        )
      ) {
        return;
      }

      setPersistedWorkspaceSessions(refreshedSessions);
      setNextCursor(sharedSessionsResult.data?.nextCursor ?? null);
      reconcilePersistedSharedSessions(refreshedSessions);
    },
    [
      getSharedWorkspaceSessions,
      reconcilePersistedSharedSessions,
      setNextCursor,
      setPersistedWorkspaceSessions,
    ],
  );

  const refreshSelectedRunAndSharedSessions = useCallback(async () => {
    await Promise.allSettled([
      selectedRunId ? refetchWorkspaceRunDetail() : Promise.resolve(),
      refreshSharedWorkspaceSessions(),
    ]);
  }, [
    refetchWorkspaceRunDetail,
    refreshSharedWorkspaceSessions,
    selectedRunId,
  ]);

  const refreshCompletedPromptStreamData = useCallback(
    async ({
      canonicalSessionId,
      runId,
    }: {
      canonicalSessionId: string;
      runId: string;
    }) => {
      queryClient.invalidateQueries({
        queryKey: getConversationQueryKey(canonicalSessionId),
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunDetail", runId],
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunTopBar", runId],
      });
      queryClient.invalidateQueries({ queryKey: usageWindowQueryKey });

      await Promise.allSettled([
        refreshSharedWorkspaceSessions({ preserveRunIdIfMissing: runId }),
        runId === selectedRunIdRef.current
          ? refetchWorkspaceRunDetail()
          : Promise.resolve(),
        runId === selectedRunIdRef.current
          ? refetchWorkspaceRunTopBar()
          : Promise.resolve(),
        usageWindowQuery.refetch(),
      ]);
    },
    [
      getConversationQueryKey,
      queryClient,
      refetchWorkspaceRunDetail,
      refetchWorkspaceRunTopBar,
      refreshSharedWorkspaceSessions,
      selectedRunIdRef,
      usageWindowQuery,
      usageWindowQueryKey,
    ],
  );

  const handlePromoteLocalSessionForPrompt = useCallback(
    ({
      previousSessionId,
      canonicalSessionId,
      run: response,
    }: {
      previousSession: WorkspaceSidebarSessionItem;
      previousSessionId: string;
      canonicalSessionId: string;
      run: {
        id: string;
        sessionId?: string;
        status: AgentWorkspaceRun["status"];
        updatedAt?: string;
        createdAt?: string;
        runDisplayId?: string;
        displayId?: string;
      };
    }) => {
      // Local UI shells are intentionally ephemeral: they become persisted
      // workspace_run sessions only on the first execution/message promotion.
      syncWorkspaceSessions((currentSessions) =>
        currentSessions.map((session) =>
          session.id === previousSessionId
            ? {
                ...session,
                id: canonicalSessionId,
                runId: response.id,
                runDisplayId:
                  response.runDisplayId ?? response.displayId ?? response.id,
                status: response.status,
                isLocalShell: false,
                timeLabel: formatWorkspaceRunTimeLabel(
                  response.updatedAt ?? response.createdAt,
                ),
              }
            : session,
        ),
      );
    },
    [syncWorkspaceSessions],
  );

  const handleResetLocalSessionPromptPromotion = useCallback(
    (promotingSession: WorkspaceSidebarSessionItem) => {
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
    },
    [syncWorkspaceSessions],
  );

  const handleCancelPromptRunSuccess = useCallback(
    async (response: { status: string; run?: WorkspaceRunSummary | null }) => {
      const responseRun = response.run;
      const nextStatus = asRunStatus(responseRun?.status ?? response.status);
      const selectedRunStatus =
        response.status === "FAILED" ? "FAILED" : nextStatus;

      if (responseRun) {
        const mappedResponseRun = mapWorkspaceRunDetail(
          {
            ...responseRun,
            status:
              responseRun.id === selectedRunId ? selectedRunStatus : nextStatus,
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

      if (response.status === "FAILED" && selectedRunId) {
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
    },
    [
      refreshSelectedRunAndSharedSessions,
      selectedRunId,
      selectedWorkspaceRun,
      setPersistedWorkspaceSessions,
      setWorkspaceSessions,
    ],
  );

  const handleCancelPromptRunError = useCallback(
    async (error: unknown) => {
      await refreshSelectedRunAndSharedSessions();
      if (getErrorStatus(error) === 409) {
        setErrorData({ title: "Run already finished." });
        return;
      }

      setErrorData({
        title: "Unable to stop run",
        list: [error instanceof Error ? error.message : "Try again."],
      });
    },
    [refreshSelectedRunAndSharedSessions, setErrorData],
  );

  const promptExecution = useWorkspacePromptExecution({
    sourceFlowId,
    selectedSession,
    selectedRunId,
    selectedWorkspaceRun,
    selectedConversationSessionId,
    selectedConversationVirtualFlowId:
      conversationMessagesQuery.identity.virtualFlowId,
    sharedPersistenceMode,
    mainTraceEnabled,
    consoleTraceEnabled,
    pendingPromotionSessionIdsRef,
    onStreamEvent: handleWorkspaceRunStreamEvent,
    onMarkRunStreamingMessagesStopped: markWorkspaceRunStreamingMessagesStopped,
    onRefreshAbortedRunData: refreshAbortedPromptRunData,
    onPromptStreamComplete: refreshCompletedPromptStreamData,
    onOptimisticUserMessage: ({ message, sessionId }) => {
      queryClient.setQueriesData<ConversationMessage[]>(
        { queryKey: getConversationQueryKey(sessionId) },
        (currentMessages) =>
          upsertConversationMessage(currentMessages, message),
      );
    },
    onPromoteLocalSession: handlePromoteLocalSessionForPrompt,
    onResetLocalSessionPromotion: handleResetLocalSessionPromptPromotion,
    onSelectSessionRun: selectWorkspaceSessionAndRun,
    onCancelRunSuccess: handleCancelPromptRunSuccess,
    onCancelRunError: handleCancelPromptRunError,
    onError: setErrorData,
    isRequestCancellationError,
  });
  const isSubmittingWorkspacePrompt = promptExecution.isSending;
  const dailyInteractionTimeMs = useDailyInteractionTime(
    conversationMessagesQuery.identity.identityKey,
    isSubmittingWorkspacePrompt,
  );
  const canStopPrompt = promptExecution.isPromptCancellable;
  const isStopDisabled = promptExecution.isStopDisabled;
  const isStopLoading = promptExecution.isStopping;
  const stopPrompt = promptExecution.stopRun;
  const handleSubmitPrompt = promptExecution.submitPrompt;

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
      Boolean(sourceFlowId) &&
      Boolean(selectedSession) &&
      !isWorkspaceRunDetailLoading,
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
    createLocalSession();

    createRunGuardTimeoutRef.current = window.setTimeout(() => {
      createRunGuardRef.current = false;
      setIsCreatingLocalRun(false);
      createRunGuardTimeoutRef.current = undefined;
    }, 0);
  }, [createLocalSession]);

  const hasPatchableSelectedRun =
    !isLocalShellWorkspaceSession(selectedSession) &&
    !!selectedSession?.runId &&
    !!selectedRunId &&
    !!selectedWorkspaceRun &&
    !isUpdatingRun;

  const isTopBarRefreshLoading =
    isWorkspaceRunTopBarLoading ||
    isWorkspaceRunTopBarFetching ||
    isWorkspaceRunMessagesLoading ||
    isWorkspaceRunMessagesFetching ||
    isInspectorActiveTabRefreshLoading;
  const isTopBarRefreshDisabled = !selectedRunId || isTopBarRefreshLoading;

  const handleTopBarRefresh = useCallback(() => {
    if (!selectedRunId || isTopBarRefreshLoading) {
      return;
    }

    void refetchWorkspaceRunTopBar();
    void refetchWorkspaceRunMessages();
    void usageWindowQuery.refetch();
    refetchActiveInspectorTab();
  }, [
    isTopBarRefreshLoading,
    refetchActiveInspectorTab,
    refetchWorkspaceRunMessages,
    refetchWorkspaceRunTopBar,
    selectedRunId,
    usageWindowQuery,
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

    // Notifications currently surface through Inspector Trace because there is
    // no separate per-user notifications drawer/read-state contract yet.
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
    isLocalShellWorkspaceSession(selectedSession) || !selectedRunId;
  const isTopBarNotificationsDisabled =
    isLocalShellWorkspaceSession(selectedSession) || !selectedRunId;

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
  const invalidWorkspaceMessage = getInvalidWorkspaceMessage(
    getErrorStatus(initializationError),
  );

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
        <div
          className="agent-workspace-sidebar-desktop min-h-0 shrink-0"
          data-testid={
            isInvalidWorkspace ? "invalid-workspace-sidebar" : undefined
          }
        >
          {isInvalidWorkspace ? (
            <div
              className="flex h-full flex-col items-center justify-center gap-2 border-r px-6 text-center"
              style={{
                backgroundColor: theme.panelBg,
                borderColor: theme.panelBorder,
                color: theme.textSecondary,
                width: sidebarPanelProps.width,
              }}
            >
              <div className="text-sm font-semibold">Workspace not found</div>
              <div className="text-xs">{invalidWorkspaceMessage}</div>
            </div>
          ) : (
            <RunSidebar
              run={workspaceRunForChrome}
              theme={theme}
              width={sidebarPanelProps.width}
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
          )}
        </div>
        <ResizeHandle
          ariaLabel="Resize left sidebar"
          className="agent-workspace-sidebar-resize"
          onResizeStart={sidebarResizeHandleProps.onResizeStart}
          orientation="vertical"
          theme={theme}
        />
        <div {...mainColumnProps}>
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
              onClick={openSidebarDrawer}
            >
              Open runs
            </button>
            <button
              className="rounded-md border px-3 py-1.5 text-xs font-medium xl:hidden"
              data-testid="workspace-inspector-toggle"
              style={{ borderColor: theme.panelBorder }}
              type="button"
              onClick={openInspectorDrawer}
            >
              Open inspector
            </button>
          </div>
          {isInvalidWorkspace ? null : (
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
              sessionTokenUsage={selectedSessionTokenUsage}
              usageWindowOnly
              usageWindowSummary={usageWindowQuery.data}
              dailyInteractionTimeMs={dailyInteractionTimeMs}
              tenMinuteTokens={tenMinuteUsageQuery.data?.totalTokens}
            />
          )}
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
            {isInvalidWorkspace ? (
              <div
                className="flex min-h-0 min-w-0 flex-1 items-center justify-center px-6"
                data-testid="invalid-workspace-main"
                role="status"
              >
                <div className="max-w-md text-center">
                  <h1 className="text-xl font-semibold">Workspace not found</h1>
                  <p
                    className="mt-2 text-sm"
                    style={{ color: theme.textSecondary }}
                  >
                    {invalidWorkspaceMessage}
                  </p>
                </div>
              </div>
            ) : (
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
                onCreateRun={handleCreateRun}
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
            )}
            <ResizeHandle
              ariaLabel="Resize inspector panel"
              className="agent-workspace-inspector-resize"
              onResizeStart={inspectorResizeHandleProps.onResizeStart}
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
                width={inspectorPanelProps.width}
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
              closeSidebarDrawer();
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
                onClick={closeSidebarDrawer}
              >
                Close
              </button>
            </div>
            <RunSidebar
              run={workspaceRunForChrome}
              theme={theme}
              width={sidebarDrawerPanelProps.width}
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
              closeInspectorDrawer();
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
                onClick={closeInspectorDrawer}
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
              width={inspectorDrawerPanelProps.width}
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
        <WorkspaceRunMenuDialog
          theme={theme}
          titleInputRef={runMenuTitleInputRef}
          draftTitle={draftTitle}
          draftPinned={draftPinned}
          draftScopeLocked={draftScopeLocked}
          isUpdatingRun={isUpdatingRun}
          onDraftTitleChange={setDraftTitle}
          onClose={() => setIsRunMenuOpen(false)}
          onSave={() => void handleSaveRunMenu()}
          onTogglePinned={() => void handleTogglePinnedRun()}
          onToggleScopeLock={() => void handleToggleScopeLockRun()}
        />
      ) : null}
      <div className="fixed bottom-4 left-4 z-[999]">
        <AlertDisplayArea />
      </div>
    </div>
  );
}
