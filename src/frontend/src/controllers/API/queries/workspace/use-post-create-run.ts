import type { UseMutationResult } from "@tanstack/react-query";
import type { useMutationFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";

export type WorkspaceRunStatus =
  | "RUNNING"
  | "PENDING"
  | "COMPLETED"
  | "FAILED"
  | "BLOCKED";

export interface WorkspaceCreateRunRequest {
  flowId: string;
  title: string;
  sessionId?: string;
  initialMessage?: string;
  files?: string[];
  evidenceScopeId?: string;
  agentName?: string;
  signal?: AbortSignal;
}

export interface WorkspaceCreateRunResponse {
  id: string;
  sessionId: string;
  status: WorkspaceRunStatus;
  title: string;
  createdAt?: string;
  updatedAt?: string;
  runDisplayId?: string;
  displayId?: string;
}

export const usePostCreateWorkspaceRun: useMutationFunctionType<
  undefined,
  WorkspaceCreateRunRequest,
  WorkspaceCreateRunResponse
> = (options?) => {
  const { mutate } = UseRequestProcessor();

  const postCreateRunFn = async (
    payload: WorkspaceCreateRunRequest,
  ): Promise<WorkspaceCreateRunResponse> => {
    const { flowId, signal, ...requestPayload } = payload;
    const response = await api.post<WorkspaceCreateRunResponse>(
      `${getURL("WORKSPACE")}/flows/${flowId}/runs`,
      requestPayload,
      { signal },
    );
    return response.data;
  };

  const mutation: UseMutationResult<
    WorkspaceCreateRunResponse,
    Error,
    WorkspaceCreateRunRequest
  > = mutate(["usePostCreateWorkspaceRun"], postCreateRunFn, {
    ...options,
  });

  return mutation;
};
