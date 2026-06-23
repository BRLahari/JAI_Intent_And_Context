import { useMemo } from "react";
import {
  useGetWorkspaceRunDetail,
  useGetWorkspaceRunMessages,
  useGetWorkspaceRunTopBar,
} from "@/controllers/API/queries/workspace";
import type { AgentWorkspaceRun } from "@/features/agent-workspace/contracts/agentWorkspaceRun";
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
};

export const useWorkspaceRunSelection = ({
  selectedSession,
  fallbackSelectedRunId,
  workspaceRunsById,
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
      isRunSelectionLoading:
        runDetailQuery.isLoading ||
        runTopBarQuery.isLoading ||
        runMessagesQuery.isLoading,
      isRunSelectionFetching:
        runTopBarQuery.isFetching || runMessagesQuery.isFetching,
      runSelectionError: runDetailQuery.error ?? runMessagesQuery.error,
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
    ],
  );
};
