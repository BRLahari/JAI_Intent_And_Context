import { act, renderHook, waitFor } from "@testing-library/react";
import { useWorkspaceSessions } from "./useWorkspaceSessions";

const mockUseGetSharedWorkspaceSessions = jest.fn();
const mockRenameSharedWorkspaceSession = jest.fn();
const mockDeleteSharedWorkspaceSession = jest.fn();
const refetchQueue: jest.Mock[] = [];
const DEFAULT_VIRTUAL_SESSION_ID = "virtual-_flow-1";

jest.mock("uuid", () => {
  const v5 = Object.assign((value: string) => `virtual-${value}`, {
    DNS: "dns-namespace",
  });

  return {
    v4: () => "local-uuid",
    v5,
  };
});

jest.mock("@/controllers/API/queries/workspace", () => ({
  useGetSharedWorkspaceSessions: (...args: unknown[]) =>
    mockUseGetSharedWorkspaceSessions(...args),
  usePatchRenameSharedWorkspaceSession: () => ({
    mutateAsync: mockRenameSharedWorkspaceSession,
  }),
  useDeleteSharedWorkspaceSession: () => ({
    mutateAsync: mockDeleteSharedWorkspaceSession,
  }),
}));

const renderSessionsHook = (overrides = {}) => {
  const setErrorData = jest.fn();
  const onInvalidWorkspace = jest.fn();
  const onLoadingChange = jest.fn();
  const onSessionSelected = jest.fn();
  const hook = renderHook(() =>
    useWorkspaceSessions({
      sourceFlowId: "flow-1",
      agentName: "Agent",
      isInitializationLoading: false,
      initializationError: undefined,
      isInvalidWorkspace: false,
      hasInitializedFlow: true,
      onInvalidWorkspace,
      onLoadingChange,
      setErrorData,
      onSessionSelected,
      ...overrides,
    }),
  );

  return {
    hook,
    onInvalidWorkspace,
    onLoadingChange,
    onSessionSelected,
    setErrorData,
  };
};

const queueRefetch = (impl: jest.Mock) => {
  refetchQueue.push(impl);
};

const sharedSession = (id: string, title = "Shared Session") => ({
  id,
  title,
  hasMessages: true,
  runId: `run-${id}`,
  status: "COMPLETED",
  agentName: "Agent",
  updatedAt: null,
  timeLabel: "10:00 AM",
  isDefault: false,
});

const sharedSessionWithRunId = (
  id: string,
  runId: string,
  title = "Shared Session",
) => ({
  ...sharedSession(id, title),
  runId,
});

describe("useWorkspaceSessions", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    refetchQueue.length = 0;
    window.localStorage.clear();
    mockUseGetSharedWorkspaceSessions.mockImplementation(() => ({
      refetch:
        refetchQueue.shift() ??
        jest.fn().mockResolvedValue({ data: { items: [], nextCursor: null } }),
      isFetching: false,
      error: null,
    }));
    Object.defineProperty(globalThis, "crypto", {
      configurable: true,
      value: { randomUUID: jest.fn(() => "local-uuid") },
    });
  });

  it("seeds the initial Default Session", async () => {
    queueRefetch(
      jest.fn().mockResolvedValue({ data: { items: [], nextCursor: null } }),
    );

    const { hook, onLoadingChange } = renderSessionsHook();

    await waitFor(() =>
      expect(hook.result.current.selectedSessionId).toBe(
        DEFAULT_VIRTUAL_SESSION_ID,
      ),
    );
    expect(hook.result.current.workspaceSessions[0]).toMatchObject({
      id: DEFAULT_VIRTUAL_SESSION_ID,
      title: "Default Session",
      isLocalShell: true,
    });
    expect(onLoadingChange).toHaveBeenCalledWith(false);
  });

  it("loads shared sessions for the source flow", async () => {
    queueRefetch(
      jest.fn().mockResolvedValue({
        data: { items: [sharedSession("session-1")], nextCursor: "cursor-2" },
      }),
    );

    const { hook } = renderSessionsHook();

    await waitFor(() =>
      expect(
        hook.result.current.workspaceSessions.some(
          (session) => session.id === "session-1",
        ),
      ).toBe(true),
    );
    expect(hook.result.current.nextCursor).toBe("cursor-2");
    expect(hook.result.current.sharedPersistenceMode).toBe("available");
  });

  it("switches the selected session and persists the selected run", async () => {
    queueRefetch(
      jest.fn().mockResolvedValue({
        data: { items: [sharedSession("session-1")], nextCursor: null },
      }),
    );
    const { hook, onSessionSelected } = renderSessionsHook();
    await waitFor(() =>
      expect(
        hook.result.current.workspaceSessions.some((s) => s.id === "session-1"),
      ).toBe(true),
    );

    act(() => hook.result.current.selectSession("session-1"));

    expect(hook.result.current.selectedSessionId).toBe("session-1");
    expect(hook.result.current.selectedRunId).toBe("run-session-1");
    expect(onSessionSelected).toHaveBeenCalledTimes(1);
    expect(
      window.localStorage.getItem("agent-workspace:selected-session:flow-1"),
    ).toBe("session-1");
    expect(
      window.localStorage.getItem("agent-workspace:selected-run:flow-1"),
    ).toBe("run-session-1");
  });

  it("keeps an optimistic rename after a successful shared rename", async () => {
    queueRefetch(
      jest.fn().mockResolvedValue({
        data: { items: [sharedSession("session-1")], nextCursor: null },
      }),
    );
    mockRenameSharedWorkspaceSession.mockResolvedValue(undefined);
    const { hook } = renderSessionsHook();
    await waitFor(() =>
      expect(
        hook.result.current.workspaceSessions.some((s) => s.id === "session-1"),
      ).toBe(true),
    );

    await act(async () => {
      await hook.result.current.renameSession("session-1", "Renamed session");
    });

    expect(mockRenameSharedWorkspaceSession).toHaveBeenCalledWith({
      sourceFlowId: "flow-1",
      sessionId: "session-1",
      title: "Renamed session",
    });
    expect(
      hook.result.current.workspaceSessions.find((s) => s.id === "session-1")
        ?.title,
    ).toBe("Renamed session");
  });

  it("creates, selects, and orders a local shell immediately after the default session", async () => {
    queueRefetch(
      jest.fn().mockResolvedValue({
        data: {
          items: [
            sharedSession("session-1", "Existing persisted session"),
            sharedSession("session-2", "Another persisted session"),
          ],
          nextCursor: null,
        },
      }),
    );
    const { hook } = renderSessionsHook();
    await waitFor(() =>
      expect(hook.result.current.selectedSessionId).toBe(
        DEFAULT_VIRTUAL_SESSION_ID,
      ),
    );

    act(() => {
      hook.result.current.createLocalSession("New run");
    });

    expect(hook.result.current.selectedSessionId).toBe(
      "local-workspace-session-local-uuid",
    );
    expect(hook.result.current.selectedSession?.isLocalShell).toBe(true);
    expect(
      hook.result.current.workspaceSessions.map((session) => session.title),
    ).toEqual([
      "Default Session",
      "New run",
      "Existing persisted session",
      "Another persisted session",
    ]);
  });

  it("generates unique default local session titles without using titles as ids", async () => {
    queueRefetch(
      jest.fn().mockResolvedValue({ data: { items: [], nextCursor: null } }),
    );
    const { hook } = renderSessionsHook();
    await waitFor(() =>
      expect(hook.result.current.selectedSessionId).toBe(
        DEFAULT_VIRTUAL_SESSION_ID,
      ),
    );

    act(() => {
      hook.result.current.createLocalSession();
      hook.result.current.createLocalSession();
      hook.result.current.createLocalSession();
    });

    expect(
      hook.result.current.workspaceSessions.map((session) => session.title),
    ).toEqual(["Default Session", "New run 3", "New run 2", "New run"]);
    expect(
      hook.result.current.workspaceSessions
        .map((session) => session.title)
        .sort(),
    ).toEqual(["Default Session", "New run", "New run 2", "New run 3"].sort());
    expect(
      hook.result.current.workspaceSessions
        .filter((session) => session.isLocalShell && !session.isDefault)
        .every((session) =>
          session.id.startsWith("local-workspace-session-local-uuid"),
        ),
    ).toBe(true);
  });

  it("optimistically renames and rolls back after rename failure", async () => {
    queueRefetch(
      jest.fn().mockResolvedValue({
        data: { items: [sharedSession("session-1")], nextCursor: null },
      }),
    );
    mockRenameSharedWorkspaceSession.mockRejectedValue(new Error("nope"));
    const { hook, setErrorData } = renderSessionsHook();
    await waitFor(() =>
      expect(
        hook.result.current.workspaceSessions.some((s) => s.id === "session-1"),
      ).toBe(true),
    );

    await act(async () => {
      await hook.result.current.renameSession("session-1", "Renamed");
    });

    expect(
      hook.result.current.workspaceSessions.find((s) => s.id === "session-1")
        ?.title,
    ).toBe("Shared Session");
    expect(setErrorData).toHaveBeenCalledWith(
      expect.objectContaining({ title: "Unable to rename session" }),
    );
  });

  it("deletes the selected session and selects the default fallback", async () => {
    queueRefetch(
      jest.fn().mockResolvedValue({
        data: { items: [sharedSession("session-1")], nextCursor: null },
      }),
    );
    mockDeleteSharedWorkspaceSession.mockResolvedValue(undefined);
    const { hook } = renderSessionsHook();
    await waitFor(() =>
      expect(
        hook.result.current.workspaceSessions.some((s) => s.id === "session-1"),
      ).toBe(true),
    );

    act(() => hook.result.current.selectSession("session-1"));
    await act(async () => {
      await hook.result.current.deleteSession("session-1");
    });

    expect(hook.result.current.selectedSessionId).toBe(
      DEFAULT_VIRTUAL_SESSION_ID,
    );
    expect(
      hook.result.current.workspaceSessions.some((s) => s.id === "session-1"),
    ).toBe(false);
  });

  it("treats a cleared persisted default session as local when renaming", async () => {
    queueRefetch(
      jest.fn().mockResolvedValue({
        data: {
          items: [
            {
              ...sharedSession("default-session", "Default Session"),
              isDefault: true,
              hasMessages: true,
              isLocalShell: false,
            },
          ],
          nextCursor: null,
        },
      }),
    );
    mockDeleteSharedWorkspaceSession.mockResolvedValue(undefined);
    const { hook } = renderSessionsHook();

    await waitFor(() =>
      expect(
        hook.result.current.workspaceSessions.find(
          (session) => session.id === "default-session",
        )?.hasMessages,
      ).toBe(true),
    );

    await act(async () => {
      await hook.result.current.deleteSession("default-session");
    });

    const clearedDefault = hook.result.current.workspaceSessions.find(
      (session) => session.id === "default-session",
    );
    expect(clearedDefault).toMatchObject({
      title: "Default Session",
      runId: undefined,
      status: "PENDING",
      timeLabel: "now",
      hasMessages: false,
      isLocalShell: true,
    });

    mockRenameSharedWorkspaceSession.mockClear();

    await act(async () => {
      await hook.result.current.renameSession(
        "default-session",
        "Renamed default",
      );
    });

    expect(mockRenameSharedWorkspaceSession).not.toHaveBeenCalled();
    expect(
      hook.result.current.workspaceSessions.find(
        (session) => session.id === "default-session",
      )?.title,
    ).toBe("Renamed default");
  });

  it("loads additional shared session pages", async () => {
    const pagedRefetch = jest
      .fn()
      .mockResolvedValueOnce({
        data: { items: [sharedSession("session-1")], nextCursor: "next" },
      })
      .mockResolvedValue({
        data: {
          items: [sharedSession("session-2", "Second")],
          nextCursor: null,
        },
      });
    mockUseGetSharedWorkspaceSessions.mockImplementation(() => ({
      refetch: pagedRefetch,
      isFetching: false,
      error: null,
    }));
    const { hook } = renderSessionsHook();
    await waitFor(() => expect(hook.result.current.nextCursor).toBe("next"));

    await act(async () => {
      await hook.result.current.loadMoreSessions();
    });

    expect(pagedRefetch).toHaveBeenCalledTimes(2);
  });

  it("preserves the workspace sessions reference when sync computes identical sidebar data", async () => {
    queueRefetch(
      jest.fn().mockResolvedValue({
        data: { items: [sharedSession("session-1")], nextCursor: null },
      }),
    );
    const { hook } = renderSessionsHook();
    await waitFor(() =>
      expect(
        hook.result.current.workspaceSessions.some((s) => s.id === "session-1"),
      ).toBe(true),
    );
    const previousSessions = hook.result.current.workspaceSessions;

    act(() => {
      hook.result.current.syncWorkspaceSessions((currentSessions) =>
        currentSessions.map((session) => ({ ...session })),
      );
    });

    expect(hook.result.current.workspaceSessions).toBe(previousSessions);
  });

  it("updates the workspace sessions reference when sync computes changed sidebar data", async () => {
    queueRefetch(
      jest.fn().mockResolvedValue({
        data: { items: [sharedSession("session-1")], nextCursor: null },
      }),
    );
    const { hook } = renderSessionsHook();
    await waitFor(() =>
      expect(
        hook.result.current.workspaceSessions.some((s) => s.id === "session-1"),
      ).toBe(true),
    );
    const previousSessions = hook.result.current.workspaceSessions;

    act(() => {
      hook.result.current.syncWorkspaceSessions((currentSessions) =>
        currentSessions.map((session) =>
          session.id === "session-1"
            ? { ...session, title: "Changed session" }
            : session,
        ),
      );
    });

    expect(hook.result.current.workspaceSessions).not.toBe(previousSessions);
    expect(
      hook.result.current.workspaceSessions.find((s) => s.id === "session-1")
        ?.title,
    ).toBe("Changed session");
  });

  it("selects the persisted backend session when a promoted local shell receives a different id", async () => {
    queueRefetch(
      jest.fn().mockResolvedValue({ data: { items: [], nextCursor: null } }),
    );
    const { hook } = renderSessionsHook();
    await waitFor(() =>
      expect(hook.result.current.selectedSessionId).toBe(
        DEFAULT_VIRTUAL_SESSION_ID,
      ),
    );

    act(() => {
      hook.result.current.createLocalSession("New run");
    });
    const localSessionId = hook.result.current.selectedSessionId;

    act(() => {
      hook.result.current.syncWorkspaceSessions((currentSessions) =>
        currentSessions.map((session) =>
          session.id === localSessionId
            ? { ...session, runId: "run-promoted", isLocalShell: false }
            : session,
        ),
      );
      hook.result.current.selectWorkspaceSessionAndRun(
        localSessionId,
        "run-promoted",
      );
    });

    act(() => {
      hook.result.current.reconcilePersistedSharedSessions([
        {
          ...sharedSessionWithRunId(
            "backend-session",
            "run-promoted",
            "Persisted run",
          ),
          isLocalShell: false,
        },
      ]);
    });

    expect(hook.result.current.selectedSessionId).toBe("backend-session");
    expect(hook.result.current.selectedRunId).toBe("run-promoted");
    expect(
      hook.result.current.workspaceSessions.some(
        (session) => session.id === localSessionId,
      ),
    ).toBe(false);
  });

  it("uses the persisted session when a refetch returns the promoted run", async () => {
    const refetch = jest
      .fn()
      .mockResolvedValueOnce({ data: { items: [], nextCursor: null } })
      .mockResolvedValueOnce({
        data: {
          items: [
            sharedSessionWithRunId(
              "persisted-session",
              "run-refetched",
              "Refetched run",
            ),
          ],
          nextCursor: null,
        },
      });
    mockUseGetSharedWorkspaceSessions.mockImplementation(() => ({
      refetch,
      isFetching: false,
      error: null,
    }));
    const { hook } = renderSessionsHook();
    await waitFor(() =>
      expect(hook.result.current.sharedPersistenceMode).toBe("available"),
    );

    act(() => {
      hook.result.current.createLocalSession("New run");
    });
    const localSessionId = hook.result.current.selectedSessionId;
    act(() => {
      hook.result.current.syncWorkspaceSessions((currentSessions) =>
        currentSessions.map((session) =>
          session.id === localSessionId
            ? { ...session, runId: "run-refetched", isLocalShell: false }
            : session,
        ),
      );
      hook.result.current.selectWorkspaceSessionAndRun(
        localSessionId,
        "run-refetched",
      );
    });

    await act(async () => {
      hook.result.current.refreshSharedWorkspaceSessionsFromStream();
    });

    await waitFor(() =>
      expect(hook.result.current.selectedSessionId).toBe("persisted-session"),
    );
    expect(
      hook.result.current.workspaceSessions.some(
        (session) => session.id === localSessionId,
      ),
    ).toBe(false);
  });

  it("removes an old empty local shell once the backend persists the matching session id", async () => {
    queueRefetch(
      jest.fn().mockResolvedValue({ data: { items: [], nextCursor: null } }),
    );
    const { hook } = renderSessionsHook();
    await waitFor(() =>
      expect(hook.result.current.selectedSessionId).toBe(
        DEFAULT_VIRTUAL_SESSION_ID,
      ),
    );

    act(() => {
      hook.result.current.createLocalSession("New run");
    });
    const localSessionId = hook.result.current.selectedSessionId;
    act(() => {
      hook.result.current.pendingPromotionSessionIdsRef.current.add(
        localSessionId!,
      );
      hook.result.current.reconcilePersistedSharedSessions([
        {
          ...sharedSessionWithRunId(localSessionId!, "run-local", "New run"),
          isLocalShell: false,
        },
      ]);
    });

    expect(
      hook.result.current.workspaceSessions.filter(
        (session) => session.id === localSessionId,
      ),
    ).toHaveLength(1);
    expect(
      hook.result.current.workspaceSessions.find(
        (session) => session.id === localSessionId,
      )?.isLocalShell,
    ).toBe(false);
  });

  it("does not leave a duplicate New run row after a promoted shell is persisted by run id", async () => {
    queueRefetch(
      jest.fn().mockResolvedValue({ data: { items: [], nextCursor: null } }),
    );
    const { hook } = renderSessionsHook();
    await waitFor(() =>
      expect(hook.result.current.selectedSessionId).toBe(
        DEFAULT_VIRTUAL_SESSION_ID,
      ),
    );

    act(() => {
      hook.result.current.createLocalSession("New run");
    });
    const localSessionId = hook.result.current.selectedSessionId;
    act(() => {
      hook.result.current.pendingPromotionSessionIdsRef.current.add(
        localSessionId!,
      );
      hook.result.current.syncWorkspaceSessions((currentSessions) =>
        currentSessions.map((session) =>
          session.id === localSessionId
            ? { ...session, runId: "run-no-duplicate" }
            : session,
        ),
      );
      hook.result.current.reconcilePersistedSharedSessions([
        {
          ...sharedSessionWithRunId(
            "persisted-no-duplicate",
            "run-no-duplicate",
            "New run",
          ),
          isLocalShell: false,
        },
      ]);
    });

    expect(
      hook.result.current.workspaceSessions.filter(
        (session) => session.title === "New run",
      ),
    ).toHaveLength(1);
    expect(
      hook.result.current.workspaceSessions.some(
        (session) => session.id === localSessionId,
      ),
    ).toBe(false);
  });

  it("switches to local-only mode after an identity-gated session load", async () => {
    queueRefetch(jest.fn().mockRejectedValue({ response: { status: 401 } }));

    const { hook } = renderSessionsHook();

    await waitFor(() => expect(hook.result.current.isLocalOnly).toBe(true));
    expect(hook.result.current.sharedPersistenceMode).toBe("unavailable");
  });
});
