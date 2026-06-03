import type { UseMutationResult } from "@tanstack/react-query";
import type { useMutationFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import type { WorkspaceSessionListItem } from "./use-get-shared-sessions";

export interface RenameSharedWorkspaceSessionRequest {
  sourceFlowId: string;
  sessionId: string;
  title: string;
}

export const usePatchRenameSharedWorkspaceSession: useMutationFunctionType<
  undefined,
  RenameSharedWorkspaceSessionRequest,
  WorkspaceSessionListItem
> = (options?) => {
  const { mutate, queryClient } = UseRequestProcessor();

  const patchRenameSharedWorkspaceSessionFn = async (
    payload: RenameSharedWorkspaceSessionRequest,
  ): Promise<WorkspaceSessionListItem> => {
    const { sourceFlowId, sessionId, title } = payload;
    const response = await api.patch<WorkspaceSessionListItem>(
      `${getURL("WORKSPACE")}/shared/flows/${sourceFlowId}/sessions/${sessionId}`,
      { title },
    );
    return response.data;
  };

  const mutation: UseMutationResult<
    WorkspaceSessionListItem,
    Error,
    RenameSharedWorkspaceSessionRequest
  > = mutate(
    ["usePatchRenameSharedWorkspaceSession"],
    patchRenameSharedWorkspaceSessionFn,
    {
      onSettled: (_data, _error, variables) => {
        const sharedWorkspaceVariables = variables as
          | RenameSharedWorkspaceSessionRequest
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
