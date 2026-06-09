import type { UseMutationResult } from "@tanstack/react-query";
import type { useMutationFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";

export interface WorkspaceApprovalRequestResolveRequest {
  approvalId: string;
  action: "review" | "approve" | "deny";
  comment?: string;
}

export interface WorkspaceApprovalRequestRead {
  id: string;
  runId: string;
  title: string;
  description?: string | null;
  status: string;
  recommendedAction?: string | null;
  createdAt: string;
  resolvedAt?: string | null;
  resolvedBy?: string | null;
  resolutionComment?: string | null;
}

export const usePostWorkspaceApprovalResolve: useMutationFunctionType<
  undefined,
  WorkspaceApprovalRequestResolveRequest,
  WorkspaceApprovalRequestRead
> = (options?) => {
  const { mutate, queryClient } = UseRequestProcessor();

  const postApprovalResolveFn = async (
    payload: WorkspaceApprovalRequestResolveRequest,
  ): Promise<WorkspaceApprovalRequestRead> => {
    const { approvalId, action, comment } = payload;

    // WorkspaceApprovalRequestResolve currently accepts only action and comment;
    // do not forward any payload data until the backend schema is expanded.
    const response = await api.post<WorkspaceApprovalRequestRead>(
      `${getURL("WORKSPACE")}/approvals/${approvalId}/resolve`,
      { action, comment },
    );
    return response.data;
  };

  const mutation: UseMutationResult<
    WorkspaceApprovalRequestRead,
    Error,
    WorkspaceApprovalRequestResolveRequest
  > = mutate(["usePostWorkspaceApprovalResolve"], postApprovalResolveFn, {
    onSettled: (data) => {
      const runId = data?.runId;

      if (!runId) {
        return;
      }

      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunDetail", runId],
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunTopBar", runId],
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunEvents", runId],
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetSharedWorkspaceSessions"],
      });
    },
    retry: false,
    ...options,
  });

  return mutation;
};
