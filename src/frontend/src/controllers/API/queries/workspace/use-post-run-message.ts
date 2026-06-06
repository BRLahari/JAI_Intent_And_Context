import type { UseMutationResult } from "@tanstack/react-query";
import type { useMutationFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import type { WorkspaceRunStatus } from "./use-post-create-run";

export interface WorkspaceRunMessageRequest {
  runId: string;
  text: string;
  files?: string[];
  evidenceScopeId?: string;
  agentName?: string;
  signal?: AbortSignal;
}

export interface WorkspaceRunMessageResponse {
  id: string;
  flowId?: string | null;
  sessionId: string;
  timestamp: string;
  actor?: "user" | "assistant" | "tool" | string | null;
  sender: string;
  senderName: string;
  text: string;
  files: string[];
  error: boolean;
  edit: boolean;
  category: string;
  contentBlocks: Array<Record<string, unknown>>;
  sessionMetadata?: Record<string, unknown> | null;
  executionMetadata?: {
    runId?: string;
    runStatus?: WorkspaceRunStatus;
    previousRunStatus?: WorkspaceRunStatus;
    eventId?: string;
    eventSequence?: number;
    continuationRequested?: boolean;
    executionContinued?: boolean;
  };
}

export const usePostWorkspaceRunMessage: useMutationFunctionType<
  undefined,
  WorkspaceRunMessageRequest,
  WorkspaceRunMessageResponse
> = (options?) => {
  const { mutate, queryClient } = UseRequestProcessor();

  const postRunMessageFn = async (
    payload: WorkspaceRunMessageRequest,
  ): Promise<WorkspaceRunMessageResponse> => {
    const { runId, text, files, evidenceScopeId, agentName, signal } = payload;
    const requestPayload: Pick<WorkspaceRunMessageRequest, "text"> & {
      files?: string[];
      evidenceScopeId?: string;
      agentName?: string;
    } = { text };

    if (files && files.length > 0) {
      requestPayload.files = files;
    }

    if (evidenceScopeId) {
      requestPayload.evidenceScopeId = evidenceScopeId;
    }

    if (agentName) {
      requestPayload.agentName = agentName;
    }

    const response = await api.post<WorkspaceRunMessageResponse>(
      `${getURL("WORKSPACE")}/runs/${runId}/messages`,
      requestPayload,
      { signal },
    );
    return response.data;
  };

  const mutation: UseMutationResult<
    WorkspaceRunMessageResponse,
    Error,
    WorkspaceRunMessageRequest
  > = mutate(["usePostWorkspaceRunMessage"], postRunMessageFn, {
    onSettled: (_data, _error, variables) => {
      const messageVariables = variables as
        | WorkspaceRunMessageRequest
        | undefined;
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunMessages", messageVariables?.runId],
      });
    },
    ...options,
  });

  return mutation;
};
