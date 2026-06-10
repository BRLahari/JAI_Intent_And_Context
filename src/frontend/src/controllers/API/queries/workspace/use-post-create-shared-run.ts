import type { UseMutationResult } from "@tanstack/react-query";
import type { useMutationFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import type {
  WorkspaceCreateRunRequest,
  WorkspaceCreateRunResponse,
} from "./use-post-create-run";

export type SharedWorkspaceCreateRunRequest = Omit<
  WorkspaceCreateRunRequest,
  "flowId"
> & {
  sourceFlowId: string;
  signal?: AbortSignal;
};

export const usePostCreateSharedWorkspaceRun: useMutationFunctionType<
  undefined,
  SharedWorkspaceCreateRunRequest,
  WorkspaceCreateRunResponse
> = (options?) => {
  const { mutate, queryClient } = UseRequestProcessor();

  const postCreateSharedRunFn = async (
    payload: SharedWorkspaceCreateRunRequest,
  ): Promise<WorkspaceCreateRunResponse> => {
    const { sourceFlowId, signal, sessionId, title } = payload;
    const response = await api.post<WorkspaceCreateRunResponse>(
      `${getURL("WORKSPACE")}/shared/flows/${sourceFlowId}/runs`,
      { sessionId, title },
      { signal },
    );
    return response.data;
  };

  const mutation: UseMutationResult<
    WorkspaceCreateRunResponse,
    Error,
    SharedWorkspaceCreateRunRequest
  > = mutate(["usePostCreateSharedWorkspaceRun"], postCreateSharedRunFn, {
    onSettled: (_data, _error, variables) => {
      const sharedWorkspaceVariables = variables as
        | SharedWorkspaceCreateRunRequest
        | undefined;
      queryClient.invalidateQueries({
        queryKey: [
          "useGetSharedWorkspaceSessions",
          sharedWorkspaceVariables?.sourceFlowId,
        ],
      });
    },
    ...options,
  });

  return mutation;
};
