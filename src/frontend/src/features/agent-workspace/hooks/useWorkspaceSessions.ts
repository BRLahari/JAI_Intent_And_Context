import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { v4 as uuid } from "uuid";
import type { WorkspaceRunStatus } from "@/controllers/API/queries/workspace";
import {
  useDeleteSharedWorkspaceSession,
  useGetSharedWorkspaceSessions,
  usePatchRenameSharedWorkspaceSession,
} from "@/controllers/API/queries/workspace";
import type {
  RunFilter,
  SharedPersistenceMode,
  StoredWorkspaceSelection,
  WorkspaceSessionGroup,
  WorkspaceSidebarSessionItem,
} from "@/features/agent-workspace/contracts/workspaceUiTypes";
import {
  buildInitialWorkspaceSessions,
  createDefaultWorkspaceSession,
  getDefaultWorkspaceSession,
  getFallbackWorkspaceSessionAfterDelete,
  isDefaultWorkspaceSession,
  mapRunFilterToWorkspaceStatuses,
  mapSharedWorkspaceSession,
  orderWorkspaceSessionsWithDefaultFirst,
} from "@/features/agent-workspace/utils/workspaceSessionMappers";
import { useConversationIdentity } from "@/features/conversation/hooks/useConversationIdentity";

const SHARED_PERSISTENCE_SIGN_IN_REQUIRED_MESSAGE =
  "Sign in required to persist Agent Workspace runs.";
const SHARED_WORKSPACE_SESSIONS_LIMIT = 50;

const buildWorkspaceSessionGroups = (
  sessions: WorkspaceSidebarSessionItem[],
): WorkspaceSessionGroup[] => [
  {
    label: "TODAY",
    sessions,
  },
];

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

export const isSharedWorkspaceIdentityGateError = (error: unknown) =>
  getErrorStatus(error) === 401 || getErrorStatus(error) === 403;

export const areWorkspaceSidebarSessionsShallowEqual = (
  previousSessions: WorkspaceSidebarSessionItem[],
  nextSessions: WorkspaceSidebarSessionItem[],
): boolean => {
  if (previousSessions === nextSessions) {
    return true;
  }

  if (previousSessions.length !== nextSessions.length) {
    return false;
  }

  return previousSessions.every((previousSession, index) => {
    const nextSession = nextSessions[index];

    return (
      previousSession.id === nextSession.id &&
      previousSession.runId === nextSession.runId &&
      previousSession.title === nextSession.title &&
      previousSession.agentName === nextSession.agentName &&
      previousSession.status === nextSession.status &&
      previousSession.timeLabel === nextSession.timeLabel &&
      previousSession.updatedAt === nextSession.updatedAt &&
      previousSession.isDefault === nextSession.isDefault &&
      previousSession.hasMessages === nextSession.hasMessages
    );
  });
};

const preserveWorkspaceSessionsReferenceIfEqual = (
  previousSessions: WorkspaceSidebarSessionItem[],
  nextSessions: WorkspaceSidebarSessionItem[],
): WorkspaceSidebarSessionItem[] =>
  areWorkspaceSidebarSessionsShallowEqual(previousSessions, nextSessions)
    ? previousSessions
    : nextSessions;

const reconcileWorkspaceSessionsWithSharedSessions = (
  currentSessions: WorkspaceSidebarSessionItem[],
  persistedSharedSessions: WorkspaceSidebarSessionItem[],
  agentName: string,
  pendingPromotionSessionIds: Set<string>,
  {
    includeDefaultSession = true,
    selectedSessionIdToPreserve,
    defaultSessionId,
  }: {
    includeDefaultSession?: boolean;
    selectedSessionIdToPreserve?: string;
    defaultSessionId?: string;
  } = {},
): WorkspaceSidebarSessionItem[] => {
  const persistedSessionIds = new Set(
    persistedSharedSessions.map((session) => session.id),
  );
  const persistedRunIds = new Set(
    persistedSharedSessions
      .map((session) => session.runId)
      .filter((runId): runId is string => Boolean(runId)),
  );
  const currentDefaultSession = currentSessions.find(isDefaultWorkspaceSession);
  const sourceOfTruthSessions = buildInitialWorkspaceSessions(
    persistedSharedSessions,
    agentName,
    { includeDefaultSession, defaultSessionId },
  ).map((session) => {
    if (
      currentDefaultSession &&
      isDefaultWorkspaceSession(session) &&
      currentDefaultSession.title !== "Default Session" &&
      session.title === "Default Session" &&
      !session.runId &&
      !session.hasMessages
    ) {
      return { ...session, title: currentDefaultSession.title };
    }

    return session;
  });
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
      (!session.runId || !persistedRunIds.has(session.runId)) &&
      !sourceOfTruthSessionIds.has(session.id),
  );

  return orderWorkspaceSessionsWithDefaultFirst([
    ...sourceOfTruthSessions,
    ...preservedLocalShells,
  ]);
};

export const normalizeClearedDefaultWorkspaceSession = (
  session: WorkspaceSidebarSessionItem,
): WorkspaceSidebarSessionItem => ({
  ...session,
  runId: undefined,
  status: "PENDING",
  timeLabel: "now",
  hasMessages: false,
  isLocalShell: true,
});

const getNextDefaultWorkspaceSessionTitle = (
  sessions: WorkspaceSidebarSessionItem[],
) => {
  const defaultTitlePattern = /^New run(?: (\d+))?$/;
  const highestDefaultRunNumber = sessions.reduce((highest, session) => {
    const match = defaultTitlePattern.exec(session.title);
    if (!match) {
      return highest;
    }

    const runNumber = match[1] ? Number(match[1]) : 1;
    return Number.isFinite(runNumber) ? Math.max(highest, runNumber) : highest;
  }, 0);

  const nextRunNumber = highestDefaultRunNumber + 1;
  return nextRunNumber === 1 ? "New run" : `New run ${nextRunNumber}`;
};

type UseWorkspaceSessionsParams = {
  sourceFlowId?: string;
  agentName: string;
  isInitializationLoading: boolean;
  initializationError?: unknown;
  isInvalidWorkspace: boolean;
  hasInitializedFlow: boolean;
  onInvalidWorkspace: () => void;
  onLoadingChange: (isLoading: boolean) => void;
  setErrorData: (data: { title: string; list: string[] }) => void;
  onSessionSelected?: () => void;
};

export function useWorkspaceSessions({
  sourceFlowId,
  agentName,
  isInitializationLoading,
  initializationError,
  isInvalidWorkspace,
  hasInitializedFlow,
  onInvalidWorkspace,
  onLoadingChange,
  setErrorData,
  onSessionSelected,
}: UseWorkspaceSessionsParams) {
  const conversationIdentity = useConversationIdentity(sourceFlowId ?? "");
  const defaultConversationSessionId = conversationIdentity.defaultSessionId;
  const [sidebarSearchQuery, setSidebarSearchQuery] = useState("");
  const [sidebarFilter, setSidebarFilter] = useState<RunFilter>("all");
  const [debouncedSidebarSearchQuery, setDebouncedSidebarSearchQuery] =
    useState("");
  const [selectedSessionId, setSelectedSessionId] = useState<string>();
  const [selectedRunId, setSelectedRunId] = useState<string>();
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
  const requestRef = useRef(0);
  const sharedSessionQueryKeyRef = useRef<string | undefined>(undefined);
  const refreshedSharedSessionQueryKeyRef = useRef<string | undefined>(
    undefined,
  );
  const pendingPromotionSessionIdsRef = useRef(new Set<string>());
  const selectedSessionIdRef = useRef<string | undefined>(undefined);
  const selectedRunIdRef = useRef<string | undefined>(undefined);
  const workspaceAgentNameRef = useRef("agent");

  const mappedStatusFilter = useMemo(
    () => mapRunFilterToWorkspaceStatuses(sidebarFilter),
    [sidebarFilter],
  );
  const sharedSessionsSourceFlowId = sourceFlowId ?? "";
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
  const { mutateAsync: renameSharedWorkspaceSession } =
    usePatchRenameSharedWorkspaceSession();
  const { mutateAsync: deleteSharedWorkspaceSession } =
    useDeleteSharedWorkspaceSession();

  const sharedSessionsErrorMessage =
    sharedPersistenceMode === "unavailable"
      ? null
      : sharedSessionsError instanceof Error
        ? sharedSessionsError.message
        : null;
  const selectedSession = workspaceSessions.find(
    (session) => session.id === selectedSessionId,
  );
  const sessionGroups = useMemo(
    () => buildWorkspaceSessionGroups(workspaceSessions),
    [workspaceSessions],
  );

  useEffect(() => {
    const debounceTimeoutId = window.setTimeout(() => {
      setDebouncedSidebarSearchQuery(sidebarSearchQuery);
    }, 250);

    return () => {
      window.clearTimeout(debounceTimeoutId);
    };
  }, [sidebarSearchQuery]);

  const syncWorkspaceSessions = useCallback(
    (
      updater: (
        sessions: WorkspaceSidebarSessionItem[],
      ) => WorkspaceSidebarSessionItem[],
    ) => {
      setWorkspaceSessions((currentSessions) =>
        preserveWorkspaceSessionsReferenceIfEqual(
          currentSessions,
          updater(currentSessions),
        ),
      );
    },
    [],
  );

  const selectWorkspaceSessionAndRun = useCallback(
    (sessionId: string | undefined, runId: string | undefined) => {
      selectedSessionIdRef.current = sessionId;
      selectedRunIdRef.current = runId;
      setSelectedSessionId(sessionId);
      setSelectedRunId(runId);

      if (sourceFlowId) {
        writeStoredWorkspaceSelection(sourceFlowId, sessionId, runId);
      }
    },
    [sourceFlowId],
  );

  const fallbackToDefaultWorkspaceSession = useCallback(
    (
      sessions: WorkspaceSidebarSessionItem[],
      { clearStorage = false } = {},
    ) => {
      if (sourceFlowId && clearStorage) {
        clearStoredWorkspaceSelection(sourceFlowId);
      }

      const defaultSession = getDefaultWorkspaceSession(sessions);
      selectWorkspaceSessionAndRun(
        defaultSession?.id ?? defaultConversationSessionId,
        defaultSession?.runId,
      );
    },
    [sourceFlowId, selectWorkspaceSessionAndRun, defaultConversationSessionId],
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
            defaultSessionId: defaultConversationSessionId,
          },
        );
        if (restoreStoredSelection && sourceFlowId) {
          const currentSelectedSession = currentSessions.find(
            (session) => session.id === selectedSessionIdRef.current,
          );
          if (
            currentSelectedSession &&
            !isDefaultWorkspaceSession(currentSelectedSession)
          ) {
            return preserveWorkspaceSessionsReferenceIfEqual(
              currentSessions,
              reconciledSessions,
            );
          }

          const storedWorkspaceSelection =
            readStoredWorkspaceSelection(sourceFlowId);
          if (storedWorkspaceSelection.selectedSessionId) {
            const storedSelection = resolveStoredWorkspaceSelection(
              sourceFlowId,
              reconciledSessions,
            );
            if (storedSelection.isStale) {
              clearStoredWorkspaceSelection(sourceFlowId);
            }
            selectWorkspaceSessionAndRun(
              storedSelection.session?.id,
              storedSelection.runId,
            );
            return preserveWorkspaceSessionsReferenceIfEqual(
              currentSessions,
              reconciledSessions,
            );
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
            return preserveWorkspaceSessionsReferenceIfEqual(
              currentSessions,
              reconciledSessions,
            );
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

          if (!selectedSessionStillExists) {
            const promotedPersistedSession = reconciledSessions.find(
              (session) =>
                session.runId &&
                (session.runId === selectedRunIdRef.current ||
                  session.runId === currentSelectedSession?.runId),
            );

            if (promotedPersistedSession) {
              selectWorkspaceSessionAndRun(
                promotedPersistedSession.id,
                promotedPersistedSession.runId,
              );
              return preserveWorkspaceSessionsReferenceIfEqual(
                currentSessions,
                reconciledSessions,
              );
            }
          }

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

        return preserveWorkspaceSessionsReferenceIfEqual(
          currentSessions,
          reconciledSessions,
        );
      });
    },
    [
      fallbackToDefaultWorkspaceSession,
      sourceFlowId,
      selectWorkspaceSessionAndRun,
      defaultConversationSessionId,
    ],
  );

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
  }, [
    activeSharedSessionsQueryKey,
    hasActiveSharedSessionSearchOrFilter,
    reconcilePersistedSharedSessions,
  ]);

  const refreshSharedWorkspaceSessionsFromStream = useCallback(() => {
    if (sharedPersistenceMode !== "available" || !sourceFlowId) {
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
    sourceFlowId,
    reconcilePersistedSharedSessions,
    sharedPersistenceMode,
  ]);

  useEffect(() => {
    let mounted = true;
    const requestId = requestRef.current + 1;
    requestRef.current = requestId;

    // A source flow owns its own session namespace. Reset local shells and
    // shared pagination before seeding this flow's Default Session.
    setPersistedWorkspaceSessions([]);
    setNextCursor(null);
    setIsLoadingMoreSessions(false);
    pendingPromotionSessionIdsRef.current.clear();
    setWorkspaceSessions([]);
    selectedSessionIdRef.current = undefined;
    selectedRunIdRef.current = undefined;
    setSelectedSessionId(undefined);
    setSelectedRunId(undefined);
    setSharedPersistenceMode("unknown");

    if (isInitializationLoading) {
      onLoadingChange(true);
      return () => {
        mounted = false;
      };
    }

    if (initializationError || isInvalidWorkspace || !hasInitializedFlow) {
      onLoadingChange(false);
      onInvalidWorkspace();
      return () => {
        mounted = false;
      };
    }

    workspaceAgentNameRef.current = agentName;
    const defaultSession = createDefaultWorkspaceSession(
      agentName,
      defaultConversationSessionId,
    );
    selectedSessionIdRef.current = defaultSession.id;
    selectedRunIdRef.current = defaultSession.runId;
    setSelectedSessionId(defaultSession.id);
    setSelectedRunId(defaultSession.runId);
    setWorkspaceSessions([defaultSession]);
    onLoadingChange(false);

    const loadSharedWorkspaceSessions = async () => {
      try {
        const sharedSessionsResult = await getSharedWorkspaceSessions();
        const persistedSharedSessions =
          sharedSessionsResult.data?.items.map(mapSharedWorkspaceSession) ?? [];

        if (mounted && requestRef.current === requestId) {
          setSharedPersistenceMode("available");
          setPersistedWorkspaceSessions(persistedSharedSessions);
          setNextCursor(sharedSessionsResult.data?.nextCursor ?? null);
          reconcilePersistedSharedSessions(persistedSharedSessions, {
            restoreStoredSelection: true,
          });
        }
      } catch (error) {
        // Public visitors without an authenticated identity keep local-only
        // shells instead of falling back to owner/private workspace APIs.
        if (mounted && requestRef.current === requestId) {
          setSharedPersistenceMode(
            isSharedWorkspaceIdentityGateError(error)
              ? "unavailable"
              : "available",
          );
        }
      }
    };

    void loadSharedWorkspaceSessions();

    return () => {
      mounted = false;
    };
  }, [
    agentName,
    hasInitializedFlow,
    initializationError,
    isInitializationLoading,
    isInvalidWorkspace,
    sourceFlowId,
    defaultConversationSessionId,
  ]);

  useEffect(() => {
    if (sharedPersistenceMode !== "available" || !sourceFlowId) {
      setIsRefreshingSharedWorkspaceSessionsForQuery(false);
      return;
    }

    let cancelled = false;
    const queryKey = activeSharedSessionsQueryKey;
    if (refreshedSharedSessionQueryKeyRef.current === undefined) {
      refreshedSharedSessionQueryKeyRef.current = queryKey;
      return;
    }
    if (refreshedSharedSessionQueryKeyRef.current === queryKey) {
      return;
    }
    refreshedSharedSessionQueryKeyRef.current = queryKey;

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
  }, [activeSharedSessionsQueryKey, sharedPersistenceMode, sourceFlowId]);

  const loadMoreSessions = useCallback(async () => {
    if (
      sharedPersistenceMode !== "available" ||
      !sourceFlowId ||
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
    isLoadingMoreSessions,
    nextCursor,
    persistedWorkspaceSessions,
    reconcilePersistedSharedSessions,
    setErrorData,
    sharedPersistenceMode,
    sourceFlowId,
  ]);

  const selectSession = useCallback(
    (sessionId: string) => {
      const session = workspaceSessions.find((item) => item.id === sessionId);
      selectWorkspaceSessionAndRun(sessionId, session?.runId);
      onSessionSelected?.();
    },
    [onSessionSelected, selectWorkspaceSessionAndRun, workspaceSessions],
  );

  const createLocalSession = useCallback(
    (title?: string) => {
      const sessionId = `local-workspace-session-${uuid()}`;
      const fallbackTitle =
        title ?? getNextDefaultWorkspaceSessionTitle(workspaceSessions);
      let createdSession: WorkspaceSidebarSessionItem = {
        id: sessionId,
        title: fallbackTitle,
        agentName: workspaceAgentNameRef.current,
        status: "PENDING",
        timeLabel: "now",
        isLocalShell: true,
      };

      syncWorkspaceSessions((currentSessions) => {
        createdSession = {
          ...createdSession,
          title: title ?? getNextDefaultWorkspaceSessionTitle(currentSessions),
        };
        const defaultSessionIndex = currentSessions.findIndex(
          isDefaultWorkspaceSession,
        );
        if (defaultSessionIndex === -1) {
          return [createdSession, ...currentSessions];
        }

        return [
          ...currentSessions.slice(0, defaultSessionIndex + 1),
          createdSession,
          ...currentSessions.slice(defaultSessionIndex + 1),
        ];
      });
      selectWorkspaceSessionAndRun(createdSession.id, undefined);
      return createdSession;
    },
    [selectWorkspaceSessionAndRun, syncWorkspaceSessions, workspaceSessions],
  );

  const renameSession = useCallback(
    async (sessionId: string, title: string) => {
      const nextTitle = title.trim();
      if (!nextTitle) return;

      const previousSession = workspaceSessions.find(
        (session) => session.id === sessionId,
      );
      if (!previousSession) return;

      const rollbackTitle = previousSession.title;

      syncWorkspaceSessions((currentSessions) =>
        currentSessions.map((session) =>
          session.id === sessionId ? { ...session, title: nextTitle } : session,
        ),
      );

      if (
        previousSession.isLocalShell ||
        (isDefaultWorkspaceSession(previousSession) &&
          !previousSession.runId &&
          !previousSession.hasMessages)
      ) {
        return;
      }

      try {
        if (!sourceFlowId) {
          throw new Error("Shared workspace session rename is unavailable.");
        }

        await renameSharedWorkspaceSession({
          sourceFlowId,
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
      renameSharedWorkspaceSession,
      setErrorData,
      sourceFlowId,
      syncWorkspaceSessions,
      workspaceSessions,
    ],
  );

  const deleteSession = useCallback(
    async (sessionId: string) => {
      const sessionToDelete = workspaceSessions.find(
        (session) => session.id === sessionId,
      );
      if (!sessionToDelete) return;

      const rollbackSessions = workspaceSessions;
      const rollbackPersistedWorkspaceSessions = persistedWorkspaceSessions;
      const rollbackSelectedSessionId = selectedSessionId;
      const rollbackSelectedRunId = selectedRunId;
      const isDefaultSession = isDefaultWorkspaceSession(sessionToDelete);

      const resetSelectedSession = () => {
        const fallbackSession = getFallbackWorkspaceSessionAfterDelete(
          workspaceSessions,
          sessionId,
          defaultConversationSessionId,
        );
        selectWorkspaceSessionAndRun(
          fallbackSession.sessionId,
          fallbackSession.runId,
        );
      };

      if (isDefaultSession) {
        syncWorkspaceSessions((currentSessions) =>
          currentSessions.map((session) =>
            isDefaultWorkspaceSession(session)
              ? normalizeClearedDefaultWorkspaceSession(session)
              : session,
          ),
        );
        setPersistedWorkspaceSessions((currentSessions) =>
          currentSessions.map((session) =>
            isDefaultWorkspaceSession(session)
              ? normalizeClearedDefaultWorkspaceSession(session)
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
        if (!sourceFlowId) {
          throw new Error("Shared workspace session delete is unavailable.");
        }

        await deleteSharedWorkspaceSession({
          sourceFlowId,
          sessionId,
        });
      } catch (error) {
        setWorkspaceSessions(rollbackSessions);
        setPersistedWorkspaceSessions(rollbackPersistedWorkspaceSessions);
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
      selectedRunId,
      persistedWorkspaceSessions,
      selectedSessionId,
      selectWorkspaceSessionAndRun,
      setErrorData,
      sourceFlowId,
      syncWorkspaceSessions,
      workspaceSessions,
    ],
  );

  return {
    activeSharedSessionsQueryKey,
    createLocalSession,
    deleteSession,
    fallbackToDefaultWorkspaceSession,
    getSharedWorkspaceSessions,
    hasActiveSharedSessionSearchOrFilter,
    isFetchingSharedWorkspaceSessions,
    isLoadingMoreSessions,
    isLocalOnly: sharedPersistenceMode === "unavailable",
    isRefreshingSharedWorkspaceSessionsForQuery,
    loadMoreSessions,
    nextCursor,
    pendingPromotionSessionIdsRef,
    persistedWorkspaceSessions,
    persistenceUnavailableMessage: SHARED_PERSISTENCE_SIGN_IN_REQUIRED_MESSAGE,
    reconcilePersistedSharedSessions,
    refreshSharedWorkspaceSessionsFromStream,
    renameSession,
    selectSession,
    selectedRunId,
    selectedRunIdRef,
    selectedSession,
    selectedSessionId,
    selectedSessionIdRef,
    selectWorkspaceSessionAndRun,
    sessionGroups,
    setIsRefreshingSharedWorkspaceSessionsForQuery,
    setNextCursor,
    setPersistedWorkspaceSessions,
    setSelectedRunId,
    setSelectedSessionId,
    setSharedPersistenceMode,
    setSidebarFilter,
    setSidebarSearchQuery,
    setWorkspaceSessions,
    sharedPersistenceMode,
    sharedSessionsErrorMessage,
    sidebarFilter,
    sidebarSearchQuery,
    syncWorkspaceSessions,
    workspaceAgentNameRef,
    workspaceSessions,
  };
}
