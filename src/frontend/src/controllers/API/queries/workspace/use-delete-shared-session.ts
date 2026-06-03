import type { UseMutationResult } from "@tanstack/react-query";
import type { useMutationFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";

export interface DeleteSharedWorkspaceSessionRequest {
  sourceFlowId: string;
  sessionId: string;
}

export const useDeleteSharedWorkspaceSession: useMutationFunctionType<
  undefined,
  DeleteSharedWorkspaceSessionRequest,
  void
> = (options?) => {
  const { mutate, queryClient } = UseRequestProcessor();

  const deleteSharedWorkspaceSessionFn = async (
    payload: DeleteSharedWorkspaceSessionRequest,
  ): Promise<void> => {
    const { sourceFlowId, sessionId } = payload;
    await api.delete(
      `${getURL("WORKSPACE")}/shared/flows/${sourceFlowId}/sessions/${sessionId}`,
    );
  };

  const mutation: UseMutationResult<
    void,
    Error,
    DeleteSharedWorkspaceSessionRequest
  > = mutate(
    ["useDeleteSharedWorkspaceSession"],
    deleteSharedWorkspaceSessionFn,
    {
      onSettled: (_data, _error, variables) => {
        const sharedWorkspaceVariables = variables as
          | DeleteSharedWorkspaceSessionRequest
          | undefined;
        queryClient.invalidateQueries({
          queryKey: [
            "useGetSharedWorkspaceSessions",
            sharedWorkspaceVariables?.sourceFlowId,
          ],
        });
      },
      ...options,
    },
  );

  return mutation;
};
