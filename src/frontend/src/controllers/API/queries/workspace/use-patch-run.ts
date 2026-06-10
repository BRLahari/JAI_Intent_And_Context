import type { UseMutationResult } from "@tanstack/react-query";
import type { useMutationFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import type { WorkspaceRunSummary } from "./use-get-run-detail";

export interface WorkspaceRunPatchMetadata {
  scopeLocked?: boolean;
  scope_locked?: boolean;
  pinned?: boolean;
}

interface WorkspaceRunPatchBody {
  title?: string;
  scopeLocked?: boolean;
  scope_locked?: boolean;
  pinned?: boolean;
  metadata?: WorkspaceRunPatchMetadata;
}

export interface WorkspaceRunPatchRequest extends WorkspaceRunPatchBody {
  runId: string;
}

export type WorkspaceRunPatchResponse = WorkspaceRunSummary;

const buildSafeWorkspaceRunPatchBody = (
  payload: WorkspaceRunPatchRequest,
): WorkspaceRunPatchBody => {
  const { title, scopeLocked, scope_locked, pinned, metadata } = payload;
  const requestPayload: WorkspaceRunPatchBody = {};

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
    const safeMetadata: WorkspaceRunPatchMetadata = {};
    if (metadata.scopeLocked !== undefined) {
      safeMetadata.scopeLocked = metadata.scopeLocked;
    }
    if (metadata.scope_locked !== undefined) {
      safeMetadata.scope_locked = metadata.scope_locked;
    }
    if (metadata.pinned !== undefined) {
      safeMetadata.pinned = metadata.pinned;
    }
    if (Object.keys(safeMetadata).length > 0) {
      requestPayload.metadata = safeMetadata;
    }
  }

  return requestPayload;
};

export const usePatchWorkspaceRun: useMutationFunctionType<
  undefined,
  WorkspaceRunPatchRequest,
  WorkspaceRunPatchResponse
> = (options?) => {
  const { mutate, queryClient } = UseRequestProcessor();

  const patchRunFn = async (
    payload: WorkspaceRunPatchRequest,
  ): Promise<WorkspaceRunPatchResponse> => {
    const response = await api.patch<WorkspaceRunPatchResponse>(
      `${getURL("WORKSPACE")}/runs/${payload.runId}`,
      buildSafeWorkspaceRunPatchBody(payload),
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
