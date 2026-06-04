import type { UseQueryResult } from "@tanstack/react-query";
import type { WorkspaceTab } from "@/pages/AgentWorkspacePage/types";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";

export interface WorkspaceRunOpsResponse {
  items: Array<Record<string, unknown>>;
  opsEvalMetrics: Array<Record<string, unknown>>;
  opsSignals: Array<Record<string, unknown>>;
  latencySamples: Array<Record<string, unknown>>;
  regressionWatch: Record<string, unknown>;
  computedAt: string | null;
}

interface WorkspaceRunOpsParams {
  runId?: string;
  activeTab?: WorkspaceTab;
}

export const useGetWorkspaceRunOps: useQueryFunctionType<
  WorkspaceRunOpsParams,
  WorkspaceRunOpsResponse
> = (params, options?) => {
  const { query } = UseRequestProcessor();

  const getWorkspaceRunOpsFn = async (): Promise<WorkspaceRunOpsResponse> => {
    const response = await api.get<WorkspaceRunOpsResponse>(
      `${getURL("WORKSPACE")}/runs/${params.runId}/ops`,
    );
    return response.data;
  };

  const queryResult: UseQueryResult<WorkspaceRunOpsResponse, Error> = query(
    ["useGetWorkspaceRunOps", params.runId],
    getWorkspaceRunOpsFn,
    {
      refetchOnWindowFocus: false,
      ...options,
      enabled:
        !!params.runId &&
        params.activeTab === "ops" &&
        (options?.enabled ?? true),
    },
  );

  return queryResult;
};
