import { act, renderHook } from "@testing-library/react";
import type { AgentWorkspaceRun } from "@/features/agent-workspace/contracts/agentWorkspaceRun";
import { clientConversationStore } from "@/features/conversation/storage/clientConversationStore";
import { useWorkspacePromptExecution } from "../useWorkspacePromptExecution";

const createSharedWorkspaceRun = jest.fn();
const streamWorkspaceRunMessage = jest.fn();
const cancelWorkspaceRun = jest.fn();

jest.mock("@/controllers/API/queries/workspace", () => ({
  usePostCreateSharedWorkspaceRun: () => ({
    mutateAsync: createSharedWorkspaceRun,
    isPending: false,
  }),
  usePostWorkspaceRunMessageStream: () => ({
    mutateAsync: streamWorkspaceRunMessage,
    isPending: false,
  }),
  usePostWorkspaceRunCancel: () => ({
    mutateAsync: cancelWorkspaceRun,
    isPending: false,
  }),
}));

const persistedSession = {
  id: "session-1",
  title: "Session",
  agentName: "agent",
  timeLabel: "now",
  status: "PENDING" as const,
  runId: "run-1",
};

const localSession = {
  ...persistedSession,
  id: "local-session",
  runId: undefined,
  isLocalShell: true,
};

const runningRun = {
  id: "run-1",
  title: "Run",
  status: "RUNNING" as const,
} as AgentWorkspaceRun;

const makeOptions = (overrides = {}) => ({
  sourceFlowId: "flow-1",
  selectedSession: persistedSession,
  selectedRunId: "run-1",
  selectedWorkspaceRun: runningRun,
  sharedPersistenceMode: "available" as const,
  mainTraceEnabled: false,
  consoleTraceEnabled: false,
  pendingPromotionSessionIdsRef: { current: new Set<string>() },
  onStreamEvent: jest.fn(),
  onMarkRunStreamingMessagesStopped: jest.fn(),
  onRefreshAbortedRunData: jest.fn().mockResolvedValue(undefined),
  onPromoteLocalSession: jest.fn(),
  onResetLocalSessionPromotion: jest.fn(),
  onSelectSessionRun: jest.fn(),
  onCancelRunSuccess: jest.fn(),
  onCancelRunError: jest.fn(),
  onError: jest.fn(),
  isRequestCancellationError: jest.fn(() => false),
  ...overrides,
});

describe("useWorkspacePromptExecution", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    createSharedWorkspaceRun.mockResolvedValue({
      id: "created-run",
      sessionId: "persisted-session",
      status: "PENDING",
      createdAt: "2026-06-16T00:00:00Z",
    });
    streamWorkspaceRunMessage.mockResolvedValue({ runId: "run-1" });
    cancelWorkspaceRun.mockResolvedValue({ status: "FAILED", run: null });
  });

  it("streams directly for a persisted run without creating a shared run", async () => {
    const options = makeOptions();
    const { result } = renderHook(() => useWorkspacePromptExecution(options));

    await act(async () => {
      await result.current.submitPrompt({
        text: " hello ",
        files: ["file-1"],
        evidenceScopeId: "scope-1",
        agentName: "agent",
      });
    });

    expect(createSharedWorkspaceRun).not.toHaveBeenCalled();
    expect(streamWorkspaceRunMessage).toHaveBeenCalledWith(
      expect.objectContaining({
        runId: "run-1",
        text: "hello",
        files: ["file-1"],
        evidenceScopeId: "scope-1",
        agentName: "agent",
        signal: expect.any(AbortSignal),
      }),
    );
    expect(options.onSelectSessionRun).toHaveBeenCalledWith(
      "session-1",
      "run-1",
    );
  });

  it("adds an optimistic persisted user message with display file refs before streaming", async () => {
    window.localStorage.clear();
    const options = makeOptions({
      selectedConversationSessionId: "session-1",
      selectedConversationVirtualFlowId: "virtual-flow-1",
    });
    const { result } = renderHook(() => useWorkspacePromptExecution(options));

    await act(async () => {
      await result.current.submitPrompt({
        text: " show file ",
        files: ["flow/generated-storage-name.txt"],
        fileRefs: [
          {
            filePath: "flow/generated-storage-name.txt",
            name: "Original Name.txt",
          },
        ],
        agentName: "agent",
      });
    });

    expect(
      clientConversationStore.getMessages("virtual-flow-1", "session-1"),
    ).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          role: "user",
          text: "show file",
          files: [
            expect.objectContaining({
              filePath: "flow/generated-storage-name.txt",
              name: "Original Name.txt",
            }),
          ],
        }),
      ]),
    );
  });

  it("calls the stream completion callback with the canonical session id and run id", async () => {
    const options = makeOptions({
      selectedSession: localSession,
      selectedRunId: undefined,
      selectedWorkspaceRun: undefined,
      onPromptStreamComplete: jest.fn().mockResolvedValue(undefined),
    });
    const { result } = renderHook(() => useWorkspacePromptExecution(options));

    await act(async () => {
      await result.current.submitPrompt({
        text: "run",
        files: [],
        agentName: "agent",
      });
    });

    expect(options.onPromptStreamComplete).toHaveBeenCalledWith({
      canonicalSessionId: "persisted-session",
      runId: "created-run",
    });
  });

  it("creates then streams for a local shell", async () => {
    const options = makeOptions({
      selectedSession: localSession,
      selectedRunId: undefined,
      selectedWorkspaceRun: undefined,
    });
    const { result } = renderHook(() => useWorkspacePromptExecution(options));

    await act(async () => {
      await result.current.submitPrompt({
        text: "run",
        files: [],
        agentName: "agent",
      });
    });

    expect(createSharedWorkspaceRun).toHaveBeenCalledWith(
      expect.objectContaining({
        sourceFlowId: "flow-1",
        sessionId: "local-session",
        title: "Session",
        signal: expect.any(AbortSignal),
      }),
    );
    expect(options.onPromoteLocalSession).toHaveBeenCalledWith({
      previousSession: localSession,
      previousSessionId: "local-session",
      canonicalSessionId: "persisted-session",
      run: expect.objectContaining({
        id: "created-run",
        sessionId: "persisted-session",
      }),
    });
    expect(options.onSelectSessionRun).toHaveBeenCalledWith(
      "persisted-session",
      "created-run",
    );
    expect(streamWorkspaceRunMessage).toHaveBeenCalledWith(
      expect.objectContaining({ runId: "created-run" }),
    );
  });

  it("stores no-run anonymous prompts and a completed unavailable assistant message locally without creating a shared run", async () => {
    window.localStorage.clear();
    const options = makeOptions({
      sourceFlowId: "source-flow-id",
      selectedSession: { ...localSession, id: "anonymous-session" },
      selectedConversationSessionId: "anonymous-session",
      selectedConversationVirtualFlowId: "anonymous-virtual-flow",
      selectedRunId: undefined,
      selectedWorkspaceRun: undefined,
      sharedPersistenceMode: "unavailable",
    });
    const { result } = renderHook(() => useWorkspacePromptExecution(options));

    let didSubmit = false;
    await act(async () => {
      didSubmit = await result.current.submitPrompt({
        text: "anonymous run",
        files: ["flow/uploaded.txt"],
        agentName: "agent",
      });
    });

    expect(didSubmit).toBe(true);
    expect(createSharedWorkspaceRun).not.toHaveBeenCalled();
    expect(streamWorkspaceRunMessage).not.toHaveBeenCalled();
    expect(
      clientConversationStore.getMessages(
        "anonymous-virtual-flow",
        "anonymous-session",
      ),
    ).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          role: "user",
          text: "anonymous run",
          files: [
            expect.objectContaining({
              filePath: "flow/uploaded.txt",
              name: "uploaded.txt",
            }),
          ],
        }),
        expect.objectContaining({
          role: "assistant",
          streaming: false,
          error: true,
          text: expect.stringContaining(
            "Public workspace execution is unavailable",
          ),
        }),
      ]),
    );
  });

  it("does not stream when create run fails", async () => {
    createSharedWorkspaceRun.mockRejectedValueOnce(new Error("create failed"));
    const options = makeOptions({
      selectedSession: localSession,
      selectedRunId: undefined,
      selectedWorkspaceRun: undefined,
    });
    const { result } = renderHook(() => useWorkspacePromptExecution(options));

    await act(async () => {
      await result.current.submitPrompt({
        text: "run",
        files: [],
        agentName: "agent",
      });
    });

    expect(streamWorkspaceRunMessage).not.toHaveBeenCalled();
    expect(options.onResetLocalSessionPromotion).toHaveBeenCalledWith(
      localSession,
    );
    expect(options.onError).toHaveBeenCalledWith(
      expect.objectContaining({ title: "Unable to start workspace run" }),
    );
  });

  it("returns success, forwards stream events, and clears the active request", async () => {
    const event = { event: "message.delta", data: { text: "ok" } };
    streamWorkspaceRunMessage.mockImplementationOnce(async ({ onEvent }) => {
      onEvent(event);
      return { runId: "run-1" };
    });
    const options = makeOptions();
    const { result } = renderHook(() => useWorkspacePromptExecution(options));

    let didSubmit = false;
    await act(async () => {
      didSubmit = await result.current.submitPrompt({
        text: "run",
        files: [],
        agentName: "agent",
      });
    });

    expect(didSubmit).toBe(true);
    expect(options.onStreamEvent).toHaveBeenCalledWith(event);
    expect(result.current.activePromptRequest).toBeNull();
    expect(result.current.isStopDisabled).toBe(false);
  });

  it("reports stream errors through the existing error path", async () => {
    streamWorkspaceRunMessage.mockRejectedValueOnce(new Error("stream failed"));
    const options = makeOptions();
    const { result } = renderHook(() => useWorkspacePromptExecution(options));

    await act(async () => {
      await result.current.submitPrompt({
        text: "run",
        files: [],
        agentName: "agent",
      });
    });

    expect(options.onError).toHaveBeenCalledWith({
      title: "Unable to send workspace message",
      list: ["stream failed"],
    });
  });

  it("aborts an active stream and refreshes stopped messages", async () => {
    let rejectStream!: (error: Error) => void;
    streamWorkspaceRunMessage.mockImplementationOnce(
      ({ signal }) =>
        new Promise((_resolve, reject) => {
          rejectStream = reject;
          signal.addEventListener("abort", () =>
            reject(new DOMException("Aborted", "AbortError")),
          );
        }),
    );
    const options = makeOptions({
      isRequestCancellationError: jest.fn(
        (error) => error instanceof DOMException,
      ),
    });
    const { result } = renderHook(() => useWorkspacePromptExecution(options));

    await act(async () => {
      const promise = result.current.submitPrompt({
        text: "run",
        files: [],
        agentName: "agent",
      });
      result.current.stopRun();
      rejectStream(new DOMException("Aborted", "AbortError"));
      await promise;
    });

    expect(options.onMarkRunStreamingMessagesStopped).toHaveBeenCalledWith(
      "run-1",
    );
    expect(options.onRefreshAbortedRunData).toHaveBeenCalledWith("run-1");
  });

  it("cancels a persisted cancellable run when no stream is active", async () => {
    const options = makeOptions();
    const { result } = renderHook(() => useWorkspacePromptExecution(options));

    await act(async () => {
      result.current.stopRun();
      await Promise.resolve();
    });

    expect(cancelWorkspaceRun).toHaveBeenCalledWith({ runId: "run-1" });
  });

  it("safely no-ops when no session is available", async () => {
    const options = makeOptions({ selectedSession: undefined });
    const { result } = renderHook(() => useWorkspacePromptExecution(options));

    await act(async () => {
      await result.current.submitPrompt({
        text: "run",
        files: [],
        agentName: "agent",
      });
    });

    expect(createSharedWorkspaceRun).not.toHaveBeenCalled();
    expect(streamWorkspaceRunMessage).not.toHaveBeenCalled();
  });
});
