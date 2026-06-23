import { useEffect, useRef } from "react";
import type { AgentWorkspaceRun } from "@/features/agent-workspace/contracts/agentWorkspaceRun";
import type { WorkspaceSidebarSessionItem } from "@/features/agent-workspace/contracts/workspaceUiTypes";

type UseWorkspaceRunCacheParams = {
  selectedSession?: WorkspaceSidebarSessionItem;
  workspaceRunsById: Record<string, AgentWorkspaceRun>;
};

export function useWorkspaceRunCache({
  selectedSession,
  workspaceRunsById,
}: UseWorkspaceRunCacheParams) {
  const selectedSessionRef = useRef<WorkspaceSidebarSessionItem | undefined>(
    undefined,
  );
  const workspaceRunsByIdRef = useRef<Record<string, AgentWorkspaceRun>>({});

  useEffect(() => {
    selectedSessionRef.current = selectedSession;
  }, [selectedSession]);

  useEffect(() => {
    workspaceRunsByIdRef.current = workspaceRunsById;
  }, [workspaceRunsById]);

  return {
    selectedSessionRef,
    workspaceRunsByIdRef,
  };
}
