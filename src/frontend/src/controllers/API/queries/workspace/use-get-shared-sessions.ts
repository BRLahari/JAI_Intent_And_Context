import type { UseQueryResult } from "@tanstack/react-query";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import type { WorkspaceRunStatus } from "./use-post-create-run";
import {
  retryOnTransientNetworkError,
  transientNetworkRetryDelay,
} from "@/features/agent-workspace/utils/requestErrors";

export interface WorkspaceSessionListItem {
  id: string;
  title: string;
  hasMessages: boolean;
  runId?: string | null;
  runDisplayId?: string | null;
  displayId?: string | null;
  status?: WorkspaceRunStatus | null;
  agentName: string;
  updatedAt?: string | null;
  timeLabel: string;
  isDefault: boolean;
}

export interface WorkspaceSessionListResponse {
  items: WorkspaceSessionListItem[];
  nextCursor?: string | null;
}

export interface GetSharedWorkspaceSessionsParams {
  sourceFlowId: string;
  q?: string;
  status?: WorkspaceRunStatus[];
  limit?: number;
  cursor?: string;
}

export const useGetSharedWorkspaceSessions: useQueryFunctionType<
  GetSharedWorkspaceSessionsParams,
  WorkspaceSessionListResponse
> = (params, options?) => {
  const { query } = UseRequestProcessor();

  const getSharedWorkspaceSessionsFn =
    async (): Promise<WorkspaceSessionListResponse> => {
      const { sourceFlowId, ...queryParams } = params;
      const response = await api.get<WorkspaceSessionListResponse>(
        `${getURL("WORKSPACE")}/shared/flows/${sourceFlowId}/sessions`,
        { params: queryParams },
      );
      return response.data;
    };

  const queryResult: UseQueryResult<WorkspaceSessionListResponse, Error> =
    query(
      ["useGetSharedWorkspaceSessions", params.sourceFlowId, params],
      getSharedWorkspaceSessionsFn,
      {
        enabled: !!params.sourceFlowId && (options?.enabled ?? true),
        refetchOnWindowFocus: false,
        retry: retryOnTransientNetworkError,
        retryDelay: transientNetworkRetryDelay,
        ...options,
      },
    );

  return queryResult;
};
