import { type MutableRefObject, useCallback, useRef, useState } from "react";
import {
  usePostCreateSharedWorkspaceRun,
  usePostWorkspaceRunCancel,
  usePostWorkspaceRunMessageStream,
  type WorkspaceCreateRunResponse,
  type WorkspaceRunCancelResponse,
  WorkspaceRunMessageStreamError,
  type WorkspaceRunMessageStreamEvent,
} from "@/controllers/API/queries/workspace";
import type { AgentWorkspaceRun } from "@/features/agent-workspace/contracts/agentWorkspaceRun";
import type {
  SharedPersistenceMode,
  WorkspacePromptSubmitPayload,
  WorkspaceSidebarSessionItem,
} from "@/features/agent-workspace/contracts/workspaceUiTypes";
import { isWorkspaceRunCancellable } from "@/features/agent-workspace/utils/workspaceRunStatus";
import type { ConversationMessage } from "@/features/conversation/contracts/conversationTypes";
import { clientConversationStore } from "@/features/conversation/storage/clientConversationStore";
import { normalizeConversationFiles } from "@/features/conversation/utils/normalizeConversationFiles";

type MaybePromise<T> = T | Promise<T>;

type WorkspacePromptExecutionOptions = {
  sourceFlowId?: string;
  selectedSession?: WorkspaceSidebarSessionItem;
  selectedRunId?: string;
  selectedWorkspaceRun?: AgentWorkspaceRun;
  selectedConversationSessionId?: string;
  selectedConversationVirtualFlowId?: string;
  sharedPersistenceMode: SharedPersistenceMode;
  mainTraceEnabled: boolean;
  consoleTraceEnabled: boolean;
  pendingPromotionSessionIdsRef: MutableRefObject<Set<string>>;
  onStreamEvent: (event: WorkspaceRunMessageStreamEvent) => void;
  onMarkRunStreamingMessagesStopped: (runId: string) => void;
  onRefreshAbortedRunData: (runId: string) => Promise<void>;
  onPromptStreamComplete?: (completion: {
    canonicalSessionId: string;
    runId: string;
  }) => MaybePromise<void>;
  onOptimisticUserMessage?: (args: {
    virtualFlowId: string;
    sessionId: string;
    runId?: string;
    message: ConversationMessage;
  }) => void;
  onPromoteLocalSession: (promotion: {
    previousSession: WorkspaceSidebarSessionItem;
    previousSessionId: string;
    canonicalSessionId: string;
    run: WorkspaceCreateRunResponse;
  }) => void;
  onResetLocalSessionPromotion: (session: WorkspaceSidebarSessionItem) => void;
  onSelectSessionRun: (sessionId: string, runId?: string) => void;
  onCancelRunSuccess: (
    response: WorkspaceRunCancelResponse,
  ) => MaybePromise<void>;
  onCancelRunError: (error: unknown) => MaybePromise<void>;
  onError: (error: { title: string; list?: string[] }) => void;
  isRequestCancellationError: (error: unknown) => boolean;
};

export const useWorkspacePromptExecution = ({
  sourceFlowId,
  selectedSession,
  selectedRunId,
  selectedWorkspaceRun,
  selectedConversationSessionId,
  selectedConversationVirtualFlowId,
  sharedPersistenceMode,
  mainTraceEnabled,
  consoleTraceEnabled,
  pendingPromotionSessionIdsRef,
  onStreamEvent,
  onMarkRunStreamingMessagesStopped,
  onRefreshAbortedRunData,
  onPromptStreamComplete,
  onOptimisticUserMessage,
  onPromoteLocalSession,
  onResetLocalSessionPromotion,
  onSelectSessionRun,
  onCancelRunSuccess,
  onCancelRunError,
  onError,
  isRequestCancellationError,
}: WorkspacePromptExecutionOptions) => {
  const {
    mutateAsync: createSharedWorkspaceRun,
    isPending: isCreatingSharedWorkspaceRun = false,
  } = usePostCreateSharedWorkspaceRun();
  const {
    mutateAsync: streamWorkspaceRunMessage,
    isPending: isStreamingWorkspaceRunMessage = false,
  } = usePostWorkspaceRunMessageStream();
  const {
    mutateAsync: cancelWorkspaceRun,
    isPending: isCancelingWorkspaceRun = false,
  } = usePostWorkspaceRunCancel();
  const activePromptAbortControllerRef = useRef<AbortController | null>(null);
  const isStoppingPromptRef = useRef(false);
  const isStoppingRunRef = useRef(false);
  const [isPromptCancellable, setIsPromptCancellable] = useState(false);
  const [isStoppingPrompt, setIsStoppingPrompt] = useState(false);
  const [isStoppingRun, setIsStoppingRun] = useState(false);

  const isSending =
    isStreamingWorkspaceRunMessage || isCreatingSharedWorkspaceRun;
  const isCancelingRun = isStoppingRun || isCancelingWorkspaceRun;
  const isStopping = isStoppingPrompt || isCancelingRun;
  const canCancelPersistedRun =
    !!selectedRunId &&
    !!selectedWorkspaceRun &&
    isWorkspaceRunCancellable(selectedWorkspaceRun.status);
  const canStopPrompt =
    (isPromptCancellable || canCancelPersistedRun) && !isStopping;
  const getDisplayFiles = (payload: WorkspacePromptSubmitPayload) =>
    normalizeConversationFiles(payload.fileRefs ?? payload.files);

  const appendOptimisticUserMessage = (
    virtualFlowId: string,
    sessionId: string,
    runId: string | undefined,
    payload: WorkspacePromptSubmitPayload,
    timestamp = new Date().toISOString(),
  ) => {
    const message = {
      id: `client-user-${globalThis.crypto?.randomUUID?.() ?? Date.now()}`,
      sessionId,
      timestamp,
      role: "user" as const,
      senderName: "User",
      text: payload.text.trim(),
      files: getDisplayFiles(payload),
      contentBlocks: [],
      ...(runId ? { runId } : {}),
      clientOnly: true,
    } satisfies ConversationMessage & { clientOnly: true };

    clientConversationStore.appendOrUpdateMessage(virtualFlowId, message);
    onOptimisticUserMessage?.({ virtualFlowId, sessionId, runId, message });
  };

  const streamPromptForRun = useCallback(
    async (
      runId: string,
      payload: WorkspacePromptSubmitPayload,
      signal: AbortSignal,
    ) => {
      await streamWorkspaceRunMessage({
        runId,
        text: payload.text.trim(),
        files: payload.files,
        ...(payload.evidenceScopeId
          ? { evidenceScopeId: payload.evidenceScopeId }
          : {}),
        agentName: payload.agentName,
        ...(payload.sessionDisplayTitleGeneration
          ? {
              sessionDisplayTitleGeneration:
                payload.sessionDisplayTitleGeneration,
            }
          : {}),
        signal,
        onEvent: (event) => {
          if (signal.aborted || isStoppingPromptRef.current) return;
          onStreamEvent(event);
        },
        refetchTraceOnSuccess: mainTraceEnabled || consoleTraceEnabled,
      });
    },
    [
      consoleTraceEnabled,
      mainTraceEnabled,
      onStreamEvent,
      streamWorkspaceRunMessage,
    ],
  );

  const isRunMessageConflictError = (error: unknown) =>
    error instanceof Error &&
    "status" in error &&
    "reason" in error &&
    (error as WorkspaceRunMessageStreamError).status === 409 &&
    ((error as WorkspaceRunMessageStreamError).reason ===
      "workspace_run_active" ||
      (error as WorkspaceRunMessageStreamError).reason ===
        "workspace_run_terminal");

  const handlePromptStreamAbort = useCallback(
    async (runId: string) => {
      onMarkRunStreamingMessagesStopped(runId);
      await onRefreshAbortedRunData(runId);
    },
    [onMarkRunStreamingMessagesStopped, onRefreshAbortedRunData],
  );

  const submitPrompt = useCallback(
    async (payload: WorkspacePromptSubmitPayload) => {
      const trimmedPrompt = payload.text.trim();
      if (!trimmedPrompt || !sourceFlowId || !selectedSession) return false;

      const abortController = new AbortController();
      activePromptAbortControllerRef.current = abortController;
      isStoppingPromptRef.current = false;
      setIsStoppingPrompt(false);
      setIsPromptCancellable(true);
      const getSignal = () =>
        activePromptAbortControllerRef.current?.signal ??
        abortController.signal;
      const isIntentionalStop = (error: unknown) =>
        isStoppingPromptRef.current ||
        getSignal().aborted ||
        isRequestCancellationError(error);

      try {
        if (selectedSession.runId) {
          const signal = getSignal();
          try {
            await streamPromptForRun(selectedSession.runId, payload, signal);
            onSelectSessionRun(selectedSession.id, selectedSession.runId);
            await onPromptStreamComplete?.({
              canonicalSessionId:
                selectedConversationSessionId ?? selectedSession.id,
              runId: selectedSession.runId,
            });
            return true;
          } catch (error) {
            if (isIntentionalStop(error)) {
              await handlePromptStreamAbort(selectedSession.runId);
            } else {
              if (isRunMessageConflictError(error)) {
                await onRefreshAbortedRunData(selectedSession.runId);
              }
              onError({
                title: "Unable to send workspace message",
                list: [error instanceof Error ? error.message : "Try again."],
              });
            }
            return false;
          }
        }

        if (sharedPersistenceMode === "unavailable") {
          const sessionId = selectedConversationSessionId ?? selectedSession.id;
          const now = new Date().toISOString();
          const virtualFlowId = selectedConversationVirtualFlowId ?? sessionId;
          appendOptimisticUserMessage(
            virtualFlowId,
            sessionId,
            undefined,
            payload,
            now,
          );
          clientConversationStore.appendOrUpdateMessage(virtualFlowId, {
            id: `client-assistant-${globalThis.crypto?.randomUUID?.() ?? Date.now()}`,
            sessionId,
            timestamp: now,
            role: "assistant",
            text: "Public workspace execution is unavailable in this local session. Please sign in or use a shared workspace run to receive a live response.",
            files: [],
            streaming: false,
            error: true,
            clientOnly: true,
          });
          return true;
        }

        if (pendingPromotionSessionIdsRef.current.has(selectedSession.id))
          return false;

        // Local shells become persisted only after the first prompt, and the
        // create-run call intentionally carries no prompt/files/scope payload.
        pendingPromotionSessionIdsRef.current.add(selectedSession.id);
        try {
          const response = await createSharedWorkspaceRun({
            sourceFlowId,
            sessionId: selectedConversationSessionId ?? selectedSession.id,
            title: selectedSession.title,
            signal: getSignal(),
          });
          const canonicalSessionId = response.sessionId || selectedSession.id;
          onPromoteLocalSession({
            previousSession: selectedSession,
            previousSessionId: selectedSession.id,
            canonicalSessionId,
            run: response,
          });
          onSelectSessionRun(canonicalSessionId, response.id);

          try {
            await streamPromptForRun(response.id, payload, getSignal());
            await onPromptStreamComplete?.({
              canonicalSessionId,
              runId: response.id,
            });
          } catch (error) {
            if (isIntentionalStop(error)) {
              await handlePromptStreamAbort(response.id);
            } else {
              onError({
                title: "Unable to send workspace message",
                list: [error instanceof Error ? error.message : "Try again."],
              });
            }
            return false;
          }

          return true;
        } catch (error) {
          if (!isIntentionalStop(error)) {
            onResetLocalSessionPromotion(selectedSession);
            onSelectSessionRun(selectedSession.id, undefined);
            onError({
              title: "Unable to start workspace run",
              list: [error instanceof Error ? error.message : "Try again."],
            });
          }
          return false;
        } finally {
          pendingPromotionSessionIdsRef.current.delete(selectedSession.id);
        }
      } finally {
        if (activePromptAbortControllerRef.current === abortController) {
          pendingPromotionSessionIdsRef.current.delete(selectedSession.id);
          activePromptAbortControllerRef.current = null;
          isStoppingPromptRef.current = false;
          setIsStoppingPrompt(false);
          setIsPromptCancellable(false);
        }
      }
    },
    [
      createSharedWorkspaceRun,
      handlePromptStreamAbort,
      isRequestCancellationError,
      onError,
      onOptimisticUserMessage,
      onPromptStreamComplete,
      onPromoteLocalSession,
      onResetLocalSessionPromotion,
      onSelectSessionRun,
      pendingPromotionSessionIdsRef,
      selectedConversationSessionId,
      selectedConversationVirtualFlowId,
      selectedSession,
      sharedPersistenceMode,
      sourceFlowId,
      streamPromptForRun,
    ],
  );

  const stopRun = useCallback(() => {
    if (
      isStoppingPromptRef.current ||
      isStoppingRunRef.current ||
      isCancelingWorkspaceRun
    )
      return;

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
      !isWorkspaceRunCancellable(selectedWorkspaceRun.status)
    )
      return;

    // The backend currently records cancellation as a failed run with
    // cancellation metadata; keep this as a soft cancel until a CANCELLED
    // lifecycle status exists in the workspace API contract.
    isStoppingRunRef.current = true;
    setIsStoppingRun(true);
    void cancelWorkspaceRun({ runId: selectedRunId })
      .then((response) => onCancelRunSuccess(response))
      .catch((error) => void onCancelRunError(error))
      .finally(() => {
        isStoppingRunRef.current = false;
        setIsStoppingRun(false);
      });
  }, [
    cancelWorkspaceRun,
    isCancelingWorkspaceRun,
    onCancelRunError,
    onCancelRunSuccess,
    selectedRunId,
    selectedWorkspaceRun,
  ]);

  return {
    isSending,
    isStopping,
    activePromptRequest: activePromptAbortControllerRef.current,
    isPromptCancellable: canStopPrompt,
    isStopDisabled: !canStopPrompt,
    submitPrompt,
    stopRun,
  };
};
