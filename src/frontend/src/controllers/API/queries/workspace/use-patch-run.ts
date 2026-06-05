import type { UseMutationResult } from "@tanstack/react-query";
import type { useMutationFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import type { WorkspaceRunSummary } from "./use-get-run-detail";

export interface WorkspaceRunPatchRequest {
  runId: string;
  title?: string;
  scopeLocked?: boolean;
  scope_locked?: boolean;
  pinned?: boolean;
  metadata?: Record<string, unknown>;
}

export type WorkspaceRunPatchResponse = WorkspaceRunSummary;

export const usePatchWorkspaceRun: useMutationFunctionType<
  undefined,
  WorkspaceRunPatchRequest,
  WorkspaceRunPatchResponse
> = (options?) => {
  const { mutate, queryClient } = UseRequestProcessor();

  const patchRunFn = async (
    payload: WorkspaceRunPatchRequest,
  ): Promise<WorkspaceRunPatchResponse> => {
    const { runId, title, scopeLocked, scope_locked, pinned, metadata } =
      payload;
    const requestPayload: Omit<WorkspaceRunPatchRequest, "runId"> = {};

    if (title !== undefined) {
      requestPayload.title = title;
    }
    if (scopeLocked !== undefined) {
      requestPayload.scopeLocked = scopeLocked;
    }
    if (scope_locked !== undefined) {
      requestPayload.scope_locked = scope_locked;
    }
    if (pinned !== undefined) {
      requestPayload.pinned = pinned;
    }
    if (metadata !== undefined) {
      requestPayload.metadata = metadata;
    }

    const response = await api.patch<WorkspaceRunPatchResponse>(
      `${getURL("WORKSPACE")}/runs/${runId}`,
      requestPayload,
    );
    return response.data;
  };

  const mutation: UseMutationResult<
    WorkspaceRunPatchResponse,
    Error,
    WorkspaceRunPatchRequest
  > = mutate(["usePatchWorkspaceRun"], patchRunFn, {
    onSettled: (_data, _error, variables) => {
      const patchVariables = variables as WorkspaceRunPatchRequest | undefined;

      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunDetail", patchVariables?.runId],
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunMessages", patchVariables?.runId],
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
