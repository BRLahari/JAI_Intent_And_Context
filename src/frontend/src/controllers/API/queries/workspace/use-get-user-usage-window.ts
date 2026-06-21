import type { UseQueryResult } from "@tanstack/react-query";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";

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
  windowHours?: number;
  flowId?: string | null;
  sourceFlowId?: string | null;
}

const getWorkspaceUsageWindowPath = ({
  flowId,
  sourceFlowId,
}: GetWorkspaceUserUsageWindowParams) => {
  if (sourceFlowId) {
    return `${getURL("WORKSPACE")}/shared/flows/${sourceFlowId}/usage`;
  }
  if (flowId) {
    return `${getURL("WORKSPACE")}/flows/${flowId}/usage`;
  }
  return `${getURL("WORKSPACE")}/usage`;
};

export const useGetWorkspaceUserUsageWindow: useQueryFunctionType<
  GetWorkspaceUserUsageWindowParams,
  WorkspaceUserUsageWindowResponse
> = (params, options?) => {
  const { query } = UseRequestProcessor();

  const getWorkspaceUserUsageWindowFn =
    async (): Promise<WorkspaceUserUsageWindowResponse> => {
      const { windowHours } = params;
      const response = await api.get<WorkspaceUserUsageWindowResponse>(
        getWorkspaceUsageWindowPath(params),
        { params: { window_hours: windowHours } },
      );
      return response.data;
    };

  const queryResult: UseQueryResult<WorkspaceUserUsageWindowResponse, Error> =
    query(
      [
        "useGetWorkspaceUserUsageWindow",
        params.flowId,
        params.sourceFlowId,
        params.windowHours,
      ],
      getWorkspaceUserUsageWindowFn,
      {
        refetchOnWindowFocus: false,
        ...options,
      },
    );

  return queryResult;
};
