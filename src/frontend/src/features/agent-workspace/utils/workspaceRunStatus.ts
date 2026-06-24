import type { WorkspaceRunStatus } from "@/controllers/API/queries/workspace";

export const CANCELLABLE_WORKSPACE_RUN_STATUSES: WorkspaceRunStatus[] = [
  "PENDING",
  "RUNNING",
  "BLOCKED",
];

export const isWorkspaceRunCancellable = (
  status?: WorkspaceRunStatus | null,
): boolean =>
  status !== undefined &&
  status !== null &&
  CANCELLABLE_WORKSPACE_RUN_STATUSES.includes(status);

export const isWorkspaceRunActive = (
  status?: WorkspaceRunStatus | null,
): boolean => isWorkspaceRunCancellable(status);

export const isWorkspaceRunTerminal = (
  status?: WorkspaceRunStatus | null,
): boolean => status === "COMPLETED" || status === "FAILED";

export const getWorkspaceSessionStatusLabel = (
  status?: WorkspaceRunStatus | null,
): WorkspaceRunStatus => status ?? "PENDING";
