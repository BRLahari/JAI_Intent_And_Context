import type { UseQueryResult } from "@tanstack/react-query";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import {
  retryOnTransientNetworkError,
  transientNetworkRetryDelay,
} from "@/features/agent-workspace/utils/requestErrors";

export type WorkspaceUsageWindowScope = "global" | "flow" | "shared_flow";

export interface WorkspaceUserUsageWindowResponse {
  windowStart: string;
  windowEnd: string;
  windowHours: number;
  totalTokens: number;
  agentWorkingTimeMs: number;
  runCount: number;
  activeRunCount: number;
  scope: WorkspaceUsageWindowScope;
  sourceFlowId?: string | null;
  flowId?: string | null;
  computedAt: string;
}

export interface GetWorkspaceUserUsageWindowParams {
  sourceFlowId?: string;
  flowId?: string;
  windowHours?: number;
}

export const useGetWorkspaceUserUsageWindow: useQueryFunctionType<
  GetWorkspaceUserUsageWindowParams,
  WorkspaceUserUsageWindowResponse
> = (params, options?) => {
  const { query } = UseRequestProcessor();
  const windowHours = params.windowHours ?? 24;

  const getWorkspaceUserUsageWindowFn =
    async (): Promise<WorkspaceUserUsageWindowResponse> => {
      const response = await api.get<WorkspaceUserUsageWindowResponse>(
        params.sourceFlowId
          ? `${getURL("WORKSPACE")}/shared/flows/${params.sourceFlowId}/usage/window`
          : `${getURL("WORKSPACE")}/usage/window`,
        {
          params: {
            window_hours: windowHours,
            ...(params.sourceFlowId || !params.flowId
              ? {}
              : { flow_id: params.flowId }),
          },
        },
      );
      return response.data;
    };

  const queryResult: UseQueryResult<WorkspaceUserUsageWindowResponse, Error> =
    query(
      [
        "useGetWorkspaceUserUsageWindow",
        params.sourceFlowId ?? null,
        params.flowId ?? null,
        windowHours,
      ],
      getWorkspaceUserUsageWindowFn,
      {
        ...options,
        enabled: options?.enabled,
        refetchOnWindowFocus: options?.refetchOnWindowFocus ?? false,
        retry: options?.retry ?? retryOnTransientNetworkError,
        retryDelay: options?.retryDelay ?? transientNetworkRetryDelay,
      },
    );

  return queryResult;
};
