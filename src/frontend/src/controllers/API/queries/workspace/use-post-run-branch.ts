import type { UseMutationResult } from "@tanstack/react-query";
import type { useMutationFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import type { WorkspaceRunSummary } from "./use-get-run-detail";

export interface WorkspaceRunBranchRequest {
  runId: string;
  title?: string;
  fromMessageId?: string;
  copyEvidenceScope?: boolean;
  copyMemoryScope?: boolean;
  copyToolChoices?: boolean;
  initialMessage?: string;
}

export type WorkspaceRunBranchResponse = WorkspaceRunSummary;

export const usePostWorkspaceRunBranch: useMutationFunctionType<
  undefined,
  WorkspaceRunBranchRequest,
  WorkspaceRunBranchResponse
> = (options?) => {
  const { mutate, queryClient } = UseRequestProcessor();

  const postRunBranchFn = async (
    payload: WorkspaceRunBranchRequest,
  ): Promise<WorkspaceRunBranchResponse> => {
    const {
      runId,
      title,
      fromMessageId,
      copyEvidenceScope,
      copyMemoryScope,
      copyToolChoices,
      initialMessage,
    } = payload;
    const requestPayload: Omit<WorkspaceRunBranchRequest, "runId"> = {};

    if (title !== undefined) {
      requestPayload.title = title;
    }
    if (fromMessageId !== undefined) {
      requestPayload.fromMessageId = fromMessageId;
    }
    if (copyEvidenceScope !== undefined) {
      requestPayload.copyEvidenceScope = copyEvidenceScope;
    }
    if (copyMemoryScope !== undefined) {
      requestPayload.copyMemoryScope = copyMemoryScope;
    }
    if (copyToolChoices !== undefined) {
      requestPayload.copyToolChoices = copyToolChoices;
    }
    if (initialMessage !== undefined) {
      requestPayload.initialMessage = initialMessage;
    }

    const response = await api.post<WorkspaceRunBranchResponse>(
      `${getURL("WORKSPACE")}/runs/${runId}/branch`,
      requestPayload,
    );
    return response.data;
  };

  const mutation: UseMutationResult<
    WorkspaceRunBranchResponse,
    Error,
    WorkspaceRunBranchRequest
  > = mutate(["usePostWorkspaceRunBranch"], postRunBranchFn, {
    onSettled: (data, _error, variables) => {
      const branchVariables = variables as
        | WorkspaceRunBranchRequest
        | undefined;
      const childRun = data as WorkspaceRunBranchResponse | undefined;

      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunDetail", branchVariables?.runId],
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunMessages", branchVariables?.runId],
      });

      if (childRun?.id) {
        queryClient.invalidateQueries({
          queryKey: ["useGetWorkspaceRunDetail", childRun.id],
        });
        queryClient.invalidateQueries({
          queryKey: ["useGetWorkspaceRunMessages", childRun.id],
        });
      }

      queryClient.invalidateQueries({
        queryKey: ["useGetSharedWorkspaceSessions"],
      });
    },
    retry: false,
    ...options,
  });

  return mutation;
};
