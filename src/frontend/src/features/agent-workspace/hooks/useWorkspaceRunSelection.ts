import { useMemo } from "react";
import {
  useGetWorkspaceRunDetail,
  useGetWorkspaceRunEvents,
  useGetWorkspaceRunMessages,
  useGetWorkspaceRunTopBar,
} from "@/controllers/API/queries/workspace";
import type { AgentWorkspaceRun } from "@/pages/AgentWorkspacePage/types";
import type { WorkspaceSidebarSessionItem } from "../contracts/workspaceUiTypes";
import {
  getSelectedRunIdFromWorkspaceSession,
  isDefaultWorkspaceSession,
  isLocalShellWorkspaceSession,
} from "../utils/workspaceSessionMappers";

export type WorkspaceSelectedSessionKind =
  | "none"
  | "default-session"
  | "local-shell"
  | "persisted-run";

export type UseWorkspaceRunSelectionParams = {
  selectedSession?: WorkspaceSidebarSessionItem | null;
  fallbackSelectedRunId?: string;
  workspaceRunsById: Record<string, AgentWorkspaceRun>;
  consoleRawEventsEnabled?: boolean;
};

export const useWorkspaceRunSelection = ({
  selectedSession,
  fallbackSelectedRunId,
  workspaceRunsById,
  consoleRawEventsEnabled = false,
}: UseWorkspaceRunSelectionParams) => {
  const selectedRunId = getSelectedRunIdFromWorkspaceSession(
    selectedSession,
    fallbackSelectedRunId,
  );
  const isDefaultSession = selectedSession
    ? isDefaultWorkspaceSession(selectedSession)
    : false;
  const isLocalShell = isLocalShellWorkspaceSession(selectedSession);
  const isPersistedRunSelected = Boolean(selectedRunId) && !isLocalShell;
  const selectedRunScopedQueryId = isPersistedRunSelected
    ? selectedRunId
    : undefined;
  const selectedSessionKind: WorkspaceSelectedSessionKind = !selectedSession
    ? "none"
    : isPersistedRunSelected
      ? "persisted-run"
      : isDefaultSession
        ? "default-session"
        : "local-shell";

  const runDetailQuery = useGetWorkspaceRunDetail(
    { runId: selectedRunScopedQueryId },
    { enabled: isPersistedRunSelected, retry: false },
  );
  const runTopBarQuery = useGetWorkspaceRunTopBar(
    { runId: selectedRunScopedQueryId },
    { enabled: isPersistedRunSelected, retry: false },
  );
  const runMessagesQuery = useGetWorkspaceRunMessages(
    { runId: selectedRunScopedQueryId, limit: 50, order_by: "timestamp" },
    { enabled: isPersistedRunSelected, retry: false },
  );
  const runEventsQuery = useGetWorkspaceRunEvents(
    { runId: selectedRunScopedQueryId, limit: 100 },
    {
      enabled: isPersistedRunSelected && consoleRawEventsEnabled,
      retry: false,
    },
  );

  const selectedRun = selectedRunId
    ? workspaceRunsById[selectedRunId]
    : undefined;

  return useMemo(
    () => ({
      selectedRunId,
      selectedRunScopedQueryId,
      selectedSessionKind,
      isDefaultSession,
      isLocalShell,
      isPersistedRunSelected,
      selectedRun,
      selectedRunStatus:
        runTopBarQuery.data?.status ??
        runDetailQuery.data?.status ??
        selectedRun?.status,
      selectedRunTitle:
        runTopBarQuery.data?.title ??
        runDetailQuery.data?.title ??
        selectedRun?.title,
      messages: runMessagesQuery.data,
      topbar: runTopBarQuery.data,
      runDetailQuery,
      runTopBarQuery,
      runMessagesQuery,
      runEventsQuery,
      isRunSelectionLoading:
        runDetailQuery.isLoading ||
        runTopBarQuery.isLoading ||
        runMessagesQuery.isLoading ||
        runEventsQuery.isLoading,
      isRunSelectionFetching:
        runTopBarQuery.isFetching ||
        runMessagesQuery.isFetching ||
        runEventsQuery.isFetching,
      runSelectionError:
        runDetailQuery.error ?? runMessagesQuery.error ?? runEventsQuery.error,
    }),
    [
      selectedRunId,
      selectedRunScopedQueryId,
      selectedSessionKind,
      isDefaultSession,
      isLocalShell,
      isPersistedRunSelected,
      selectedRun,
      runDetailQuery,
      runTopBarQuery,
      runMessagesQuery,
      runEventsQuery,
    ],
  );
};
