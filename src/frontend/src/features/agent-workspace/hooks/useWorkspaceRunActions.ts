import {
  type Dispatch,
  type MutableRefObject,
  type SetStateAction,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  type WorkspaceSessionListResponse,
  useGetWorkspaceRunExport,
  useGetWorkspaceRunMemoryExport,
  usePatchWorkspaceRun,
  usePostWorkspaceApprovalResolve,
  usePostWorkspaceRunBranch,
  usePostWorkspaceRunMemoryRollback,
} from "@/controllers/API/queries/workspace";
import type { ApprovalAction, AgentWorkspaceRun } from "@/features/agent-workspace/contracts/agentWorkspaceRun";
import type { RunActionError, RunPatchAction, WorkspaceSidebarSessionItem } from "@/features/agent-workspace/contracts/workspaceUiTypes";
import {
  asRunStatus,
  formatWorkspaceRunTimeLabel,
  mapWorkspaceRunDetail,
} from "@/features/agent-workspace/normalizers/workspaceRunDetailMapper";
import { isLocalShellWorkspaceSession, mapSharedWorkspaceSession, orderWorkspaceSessionsWithDefaultFirst } from "@/features/agent-workspace/utils/workspaceSessionMappers";

type WorkspaceRunExportFormat = "json" | "markdown";

type UseWorkspaceRunActionsParams = {
  selectedRunId?: string;
  selectedSession?: WorkspaceSidebarSessionItem;
  selectedWorkspaceRun?: AgentWorkspaceRun;
  selectedPersistedRunSession?: WorkspaceSidebarSessionItem;
  inspectorSessionState: string;
  consoleRawEventsEnabled: boolean;
  workspaceRunsById: Record<string, AgentWorkspaceRun>;
  workspaceSessions: WorkspaceSidebarSessionItem[];
  persistedWorkspaceSessions: WorkspaceSidebarSessionItem[];
  selectedSessionId?: string;
  setWorkspaceRunsById: Dispatch<SetStateAction<Record<string, AgentWorkspaceRun>>>;
  setWorkspaceSessions: Dispatch<SetStateAction<WorkspaceSidebarSessionItem[]>>;
  setPersistedWorkspaceSessions: Dispatch<SetStateAction<WorkspaceSidebarSessionItem[]>>;
  syncWorkspaceSessions: (updater: (sessions: WorkspaceSidebarSessionItem[]) => WorkspaceSidebarSessionItem[]) => void;
  selectWorkspaceSessionAndRun: (sessionId: string | undefined, runId: string | undefined) => void;
  getSharedWorkspaceSessions: () => Promise<{ data?: WorkspaceSessionListResponse }>;
  setNextCursor: (cursor: string | null) => void;
  reconcilePersistedSharedSessions: (sessions: WorkspaceSidebarSessionItem[]) => void;
  refetchWorkspaceRunDetail: () => Promise<unknown>;
  refetchWorkspaceRunMessages: () => Promise<unknown>;
  refetchWorkspaceRunTopBar: () => Promise<unknown>;
  refetchConsoleWorkspaceRunEvents: () => Promise<unknown>;
  inspectorQueryRefetchRef: MutableRefObject<{ memory: () => void }>;
  setErrorData: (payload: { title: string; list?: string[] }) => void;
  setSuccessData: (payload: { title: string }) => void;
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

export function useWorkspaceRunActions({
  selectedRunId,
  selectedSession,
  selectedWorkspaceRun,
  selectedPersistedRunSession,
  inspectorSessionState,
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
}: UseWorkspaceRunActionsParams) {
  const queryClient = useQueryClient();
  const { mutateAsync: branchWorkspaceRun, isPending: isBranchingRun } = usePostWorkspaceRunBranch();
  const { mutateAsync: exportWorkspaceRun, isPending: isExportingRun } = useGetWorkspaceRunExport();
  const { mutateAsync: rollbackWorkspaceRunMemory, isPending: isRollingBackMemory } = usePostWorkspaceRunMemoryRollback();
  const { mutateAsync: resolveWorkspaceApproval, isPending: isResolvingApproval } = usePostWorkspaceApprovalResolve();
  const { mutateAsync: exportWorkspaceRunMemory, isPending: isExportingMemory } = useGetWorkspaceRunMemoryExport();
  const { mutateAsync: patchWorkspaceRun, isPending: isUpdatingRun } = usePatchWorkspaceRun();
  const [runActionError, setRunActionError] = useState<RunActionError | null>(null);
  const [isRunMenuOpen, setIsRunMenuOpen] = useState(false);
  const [draftTitle, setDraftTitle] = useState("");
  const runMenuTitleInputRef = useRef<HTMLInputElement | null>(null);
  const [draftPinned, setDraftPinned] = useState(false);
  const [draftScopeLocked, setDraftScopeLocked] = useState(false);
  const [memoryActionError, setMemoryActionError] = useState<Error | string | null>(null);
  const [rollingBackMemoryEntryId, setRollingBackMemoryEntryId] = useState<string | null>(null);
  const [approvalActionError, setApprovalActionError] = useState<Error | string | null>(null);
  const [resolvingApprovalAction, setResolvingApprovalAction] = useState<ApprovalAction | null>(null);
  const isUpdatingRunRef = useRef(isUpdatingRun);

  useEffect(() => {
    isUpdatingRunRef.current = isUpdatingRun;
  }, [isUpdatingRun]);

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
      if (isLocalShellWorkspaceSession(selectedSession) || !selectedRunId) {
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
          inspectorQueryRefetchRef.current.memory(),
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
      rollbackWorkspaceRunMemory,
      selectedRunId,
      selectedSession?.isLocalShell,
    ],
  );

  const handleExportMemoryLedger = useCallback(async () => {
    if (isLocalShellWorkspaceSession(selectedSession) || !selectedRunId) {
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
        isLocalShellWorkspaceSession(selectedSession) ||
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

  return {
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
  };
}
