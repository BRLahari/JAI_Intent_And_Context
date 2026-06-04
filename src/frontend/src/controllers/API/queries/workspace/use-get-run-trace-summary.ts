import type { UseQueryResult } from "@tanstack/react-query";
import type { WorkspaceTab } from "@/pages/AgentWorkspacePage/types";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";

export interface WorkspaceTraceSummaryTimelineItem {
  id?: string;
  time?: string;
  timestamp?: string;
  tone?: "green" | "blue" | "amber" | string;
  title?: string;
  detail?: string;
  metadata?: Record<string, unknown>;
}

export interface WorkspaceTraceSummaryResponse {
  timeline: WorkspaceTraceSummaryTimelineItem[];
  handoff: Record<string, unknown>;
  replayAvailable: boolean;
}

interface WorkspaceRunTraceSummaryParams {
  runId?: string;
  activeTab?: WorkspaceTab;
}

export const useGetWorkspaceRunTraceSummary: useQueryFunctionType<
  WorkspaceRunTraceSummaryParams,
  WorkspaceTraceSummaryResponse
> = (params, options?) => {
  const { query } = UseRequestProcessor();

  const getWorkspaceRunTraceSummaryFn =
    async (): Promise<WorkspaceTraceSummaryResponse> => {
      const response = await api.get<WorkspaceTraceSummaryResponse>(
        `${getURL("WORKSPACE")}/runs/${params.runId}/trace/summary`,
      );
      return response.data;
    };

  const queryResult: UseQueryResult<WorkspaceTraceSummaryResponse, Error> =
    query(
      ["useGetWorkspaceRunTraceSummary", params.runId],
      getWorkspaceRunTraceSummaryFn,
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
