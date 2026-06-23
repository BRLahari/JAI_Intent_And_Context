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

export const getWorkspaceSessionStatusLabel = (
  status?: WorkspaceRunStatus | null,
): WorkspaceRunStatus => status ?? "PENDING";
