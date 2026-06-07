import type { UseMutationResult } from "@tanstack/react-query";
import type { useMutationFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import type { WorkspaceRunSummary } from "./use-get-run-detail";

export interface WorkspaceRunCancelRequest {
  runId: string;
  reason?: string | null;
}

export interface WorkspaceRunCancelResponse {
  cancelled: true;
  eventId: string;
  status: "FAILED";
  metadata: {
    cancelled: true;
    cancelled_at: string;
    cancel_reason?: string;
    cancelled_by: string;
  };
  run?: WorkspaceRunSummary | null;
}

export const usePostWorkspaceRunCancel: useMutationFunctionType<
  undefined,
  WorkspaceRunCancelRequest,
  WorkspaceRunCancelResponse
> = (options?) => {
  const { mutate, queryClient } = UseRequestProcessor();

  const postRunCancelFn = async (
    payload: WorkspaceRunCancelRequest,
  ): Promise<WorkspaceRunCancelResponse> => {
    const { runId, reason } = payload;
    const requestPayload: Pick<WorkspaceRunCancelRequest, "reason"> = {};

    if (reason !== undefined) {
      requestPayload.reason = reason;
    }

    const response = await api.post<WorkspaceRunCancelResponse>(
      `${getURL("WORKSPACE")}/runs/${runId}/cancel`,
      requestPayload,
    );
    return response.data;
  };

  const mutation: UseMutationResult<
    WorkspaceRunCancelResponse,
    Error,
    WorkspaceRunCancelRequest
  > = mutate(["usePostWorkspaceRunCancel"], postRunCancelFn, {
    onSettled: (_data, _error, variables) => {
      const cancelVariables = variables as
        | WorkspaceRunCancelRequest
        | undefined;

      // The cancel hook owns invalidating all run-scoped chrome/detail caches
      // so future callers stay consistent without page-local cache wiring.
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunDetail", cancelVariables?.runId],
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunTopBar", cancelVariables?.runId],
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetSharedWorkspaceSessions"],
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunMessages", cancelVariables?.runId],
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunTrace", cancelVariables?.runId],
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunTraceSummary", cancelVariables?.runId],
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunGuardrails", cancelVariables?.runId],
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunOps", cancelVariables?.runId],
      });
    },
    retry: false,
    ...options,
  });

  return mutation;
};
