import type {
  WorkspaceRunStatus,
  WorkspaceSessionListItem,
} from "@/controllers/API/queries/workspace";
import type {
  RunFilter,
  WorkspaceSidebarSessionItem,
} from "@/features/agent-workspace/contracts/workspaceUiTypes";
import { getWorkspaceSessionStatusLabel } from "./workspaceRunStatus";

export const DEFAULT_WORKSPACE_SESSION_ID = "default-session";

export const createDefaultWorkspaceSession = (
  agentName: string,
  sessionId = DEFAULT_WORKSPACE_SESSION_ID,
): WorkspaceSidebarSessionItem => ({
  id: sessionId,
  title: "Default Session",
  agentName,
  timeLabel: "now",
  status: "PENDING",
  isLocalShell: true,
  isDefault: true,
});

export const mapSharedWorkspaceSession = (
  session: WorkspaceSessionListItem,
): WorkspaceSidebarSessionItem => ({
  id: session.id,
  title: session.title,
  agentName: session.agentName,
  timeLabel: session.timeLabel,
  status: getWorkspaceSessionStatusLabel(session.status),
  runId: session.runId ?? undefined,
  runDisplayId:
    session.runDisplayId ?? session.displayId ?? session.runId ?? undefined,
  updatedAt: session.updatedAt ?? null,
  isLocalShell: false,
  isDefault: session.isDefault,
  hasMessages: session.hasMessages,
});

export const isDefaultWorkspaceSession = (
  session: WorkspaceSidebarSessionItem,
): boolean => session.isDefault || session.id === DEFAULT_WORKSPACE_SESSION_ID;

export const isLocalShellWorkspaceSession = (
  session?: WorkspaceSidebarSessionItem | null,
): boolean => session?.isLocalShell === true;

export const getSelectedRunIdFromWorkspaceSession = (
  session?: WorkspaceSidebarSessionItem | null,
  fallbackRunId?: string,
): string | undefined => session?.runId ?? fallbackRunId;

export const hasPersistedWorkspaceRunId = (
  session: WorkspaceSidebarSessionItem,
): boolean =>
  typeof session.runId === "string" && session.runId.trim().length > 0;

export const orderWorkspaceSessionsWithDefaultFirst = (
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

export const buildInitialWorkspaceSessions = (
  persistedSharedSessions: WorkspaceSidebarSessionItem[],
  agentName: string,
  {
    includeDefaultSession = true,
    defaultSessionId = DEFAULT_WORKSPACE_SESSION_ID,
  }: { includeDefaultSession?: boolean; defaultSessionId?: string } = {},
): WorkspaceSidebarSessionItem[] => {
  if (persistedSharedSessions.length === 0) {
    return includeDefaultSession
      ? [createDefaultWorkspaceSession(agentName, defaultSessionId)]
      : [];
  }

  const hasBackendDefaultSession = persistedSharedSessions.some(
    (session) => session.isDefault,
  );
  const sessions =
    includeDefaultSession && !hasBackendDefaultSession
      ? [
          createDefaultWorkspaceSession(agentName, defaultSessionId),
          ...persistedSharedSessions,
        ]
      : persistedSharedSessions;

  return orderWorkspaceSessionsWithDefaultFirst(sessions);
};

export const shouldIncludeWorkspaceSessionByFilter = (
  session: WorkspaceSidebarSessionItem,
  filter: RunFilter,
): boolean => {
  if (filter === "all") {
    return true;
  }

  if (
    isLocalShellWorkspaceSession(session) ||
    !hasPersistedWorkspaceRunId(session)
  ) {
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

export const applyWorkspaceSessionSearchAndFilter = (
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

export const getDefaultWorkspaceSession = (
  sessions: WorkspaceSidebarSessionItem[],
): WorkspaceSidebarSessionItem | undefined =>
  sessions.find(isDefaultWorkspaceSession);

export const getFallbackWorkspaceSessionAfterDelete = (
  sessions: WorkspaceSidebarSessionItem[],
  deletedSessionId: string,
  defaultSessionId = DEFAULT_WORKSPACE_SESSION_ID,
): { sessionId: string; runId?: string } => {
  const deletedSession = sessions.find(
    (session) => session.id === deletedSessionId,
  );
  if (deletedSession && isDefaultWorkspaceSession(deletedSession)) {
    return { sessionId: defaultSessionId };
  }

  const remainingSessions = sessions.filter(
    (session) => session.id !== deletedSessionId,
  );
  const defaultSession = getDefaultWorkspaceSession(remainingSessions);

  return {
    sessionId: defaultSession?.id ?? defaultSessionId,
    runId: defaultSession?.runId,
  };
};

export const mapRunFilterToWorkspaceStatuses = (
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
