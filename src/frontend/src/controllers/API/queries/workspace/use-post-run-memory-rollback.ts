import type { UseMutationResult } from "@tanstack/react-query";
import type { useMutationFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import type { WorkspaceMemoryLedgerRow } from "./use-get-run-memory";

export interface WorkspaceRunMemoryRollbackRequest {
  runId: string;
  memoryEntryId: string;
  reason: string;
}

export interface WorkspaceRunMemoryRollbackResponse
  extends WorkspaceMemoryLedgerRow {
  rolledBack?: true;
}

export const usePostWorkspaceRunMemoryRollback: useMutationFunctionType<
  undefined,
  WorkspaceRunMemoryRollbackRequest,
  WorkspaceRunMemoryRollbackResponse
> = (options?) => {
  const { mutate, queryClient } = UseRequestProcessor();

  const postRunMemoryRollbackFn = async (
    payload: WorkspaceRunMemoryRollbackRequest,
  ): Promise<WorkspaceRunMemoryRollbackResponse> => {
    const { runId, memoryEntryId, reason } = payload;
    const response = await api.post<WorkspaceRunMemoryRollbackResponse>(
      `${getURL("WORKSPACE")}/runs/${runId}/memory/${memoryEntryId}/rollback`,
      { reason },
    );
    return response.data;
  };

  const mutation: UseMutationResult<
    WorkspaceRunMemoryRollbackResponse,
    Error,
    WorkspaceRunMemoryRollbackRequest
  > = mutate(["usePostWorkspaceRunMemoryRollback"], postRunMemoryRollbackFn, {
    onSettled: (_data, _error, variables) => {
      const rollbackVariables = variables as
        | WorkspaceRunMemoryRollbackRequest
        | undefined;

      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunMemory", rollbackVariables?.runId],
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunDetail", rollbackVariables?.runId],
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunEvents", rollbackVariables?.runId],
      });
    },
    retry: false,
    ...options,
  });

  return mutation;
};
