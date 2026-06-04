import type { UseQueryResult } from "@tanstack/react-query";
import type { WorkspaceTab } from "@/pages/AgentWorkspacePage/types";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";

export interface WorkspaceTraceResponse {
  traceId: string | null;
  lanes: Array<Record<string, unknown>>;
  segments: Array<Record<string, unknown>>;
  rawEvents: Array<Record<string, unknown>>;
  retryGroups: Array<Record<string, unknown>>;
}

interface WorkspaceRunTraceParams {
  runId?: string;
  activeTab?: WorkspaceTab;
}

export const useGetWorkspaceRunTrace: useQueryFunctionType<
  WorkspaceRunTraceParams,
  WorkspaceTraceResponse
> = (params, options?) => {
  const { query } = UseRequestProcessor();

  const getWorkspaceRunTraceFn = async (): Promise<WorkspaceTraceResponse> => {
    const response = await api.get<WorkspaceTraceResponse>(
      `${getURL("WORKSPACE")}/runs/${params.runId}/trace`,
    );
    return response.data;
  };

  const queryResult: UseQueryResult<WorkspaceTraceResponse, Error> = query(
    ["useGetWorkspaceRunTrace", params.runId],
    getWorkspaceRunTraceFn,
    {
      refetchOnWindowFocus: false,
      ...options,
      enabled:
        !!params.runId &&
        params.activeTab === "trace" &&
        (options?.enabled ?? true),
    },
  );

  return queryResult;
};
