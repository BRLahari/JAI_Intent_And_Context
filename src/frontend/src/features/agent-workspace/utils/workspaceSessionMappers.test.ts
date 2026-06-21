import type { WorkspaceSidebarSessionItem } from "@/features/agent-workspace/contracts/workspaceUiTypes";
import {
  DEFAULT_WORKSPACE_SESSION_ID,
  applyWorkspaceSessionSearchAndFilter,
  buildInitialWorkspaceSessions,
  createDefaultWorkspaceSession,
  getFallbackWorkspaceSessionAfterDelete,
  getSelectedRunIdFromWorkspaceSession,
  isLocalShellWorkspaceSession,
  mapRunFilterToWorkspaceStatuses,
  mapSharedWorkspaceSession,
} from "./workspaceSessionMappers";

const persistedSession = (
  overrides: Partial<WorkspaceSidebarSessionItem> = {},
): WorkspaceSidebarSessionItem => ({
  id: "session-1",
  title: "Revenue analysis",
  agentName: "Analyst",
  timeLabel: "10:30 AM",
  status: "RUNNING",
  runId: "run-1",
  isLocalShell: false,
  isDefault: false,
  ...overrides,
});

describe("workspaceSessionMappers", () => {
  it("maps shared workspace sessions to sidebar UI sessions", () => {
    expect(
      mapSharedWorkspaceSession({
        id: "session-1",
        title: "Backend title",
        agentName: "Agent",
        timeLabel: "11:00 AM",
        status: null,
        runId: null,
        hasMessages: false,
        isDefault: true,
      }),
    ).toEqual({
      id: "session-1",
      title: "Backend title",
      agentName: "Agent",
      timeLabel: "11:00 AM",
      status: "PENDING",
      runId: undefined,
      updatedAt: null,
      isLocalShell: false,
      isDefault: true,
      hasMessages: false,
    });
  });

  it("creates and detects local shell default sessions", () => {
    const session = createDefaultWorkspaceSession("Default Agent");

    expect(session).toMatchObject({
      id: DEFAULT_WORKSPACE_SESSION_ID,
      title: "Default Session",
      agentName: "Default Agent",
      status: "PENDING",
      isLocalShell: true,
      isDefault: true,
    });
    expect(isLocalShellWorkspaceSession(session)).toBe(true);
    expect(isLocalShellWorkspaceSession(undefined)).toBe(false);
  });

  it("builds initial sessions with a local default before persisted sessions", () => {
    expect(
      buildInitialWorkspaceSessions([persistedSession()], "Agent"),
    ).toEqual([createDefaultWorkspaceSession("Agent"), persistedSession()]);

    expect(buildInitialWorkspaceSessions([], "Agent")).toEqual([
      createDefaultWorkspaceSession("Agent"),
    ]);
  });

  it("derives selected run id from the selected session before fallback state", () => {
    expect(
      getSelectedRunIdFromWorkspaceSession(persistedSession(), "previous-run"),
    ).toBe("run-1");
    expect(
      getSelectedRunIdFromWorkspaceSession(undefined, "previous-run"),
    ).toBe("previous-run");
  });

  it("filters only persisted sessions for non-all run filters", () => {
    const sessions = [
      createDefaultWorkspaceSession("Agent"),
      persistedSession({ id: "run", status: "RUNNING" }),
      persistedSession({ id: "blocked", status: "BLOCKED", title: "Blocked" }),
      persistedSession({ id: "failed", status: "FAILED", title: "Failed" }),
      persistedSession({ id: "empty", runId: undefined, status: "RUNNING" }),
    ];

    expect(
      applyWorkspaceSessionSearchAndFilter(sessions, "", "active"),
    ).toEqual([persistedSession({ id: "run", status: "RUNNING" })]);
    expect(
      applyWorkspaceSessionSearchAndFilter(sessions, "blocked", "pending"),
    ).toEqual([
      persistedSession({ id: "blocked", status: "BLOCKED", title: "Blocked" }),
    ]);
    expect(
      applyWorkspaceSessionSearchAndFilter(sessions, "", "failed"),
    ).toEqual([
      persistedSession({ id: "failed", status: "FAILED", title: "Failed" }),
    ]);
  });

  it("maps sidebar filters to backend run statuses", () => {
    expect(mapRunFilterToWorkspaceStatuses("all")).toBeUndefined();
    expect(mapRunFilterToWorkspaceStatuses("active")).toEqual(["RUNNING"]);
    expect(mapRunFilterToWorkspaceStatuses("pending")).toEqual([
      "PENDING",
      "BLOCKED",
    ]);
    expect(mapRunFilterToWorkspaceStatuses("failed")).toEqual(["FAILED"]);
  });

  it("falls back safely to the default session after deletes", () => {
    const defaultSession = createDefaultWorkspaceSession("Agent");
    const sessions = [
      { ...defaultSession, runId: "default-run" },
      persistedSession({ id: "deleted" }),
    ];

    expect(getFallbackWorkspaceSessionAfterDelete(sessions, "deleted")).toEqual(
      {
        sessionId: DEFAULT_WORKSPACE_SESSION_ID,
        runId: "default-run",
      },
    );
    expect(
      getFallbackWorkspaceSessionAfterDelete(
        sessions,
        DEFAULT_WORKSPACE_SESSION_ID,
      ),
    ).toEqual({ sessionId: DEFAULT_WORKSPACE_SESSION_ID });
  });
});
