import type { UseQueryResult } from "@tanstack/react-query";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import {
  retryOnTransientNetworkError,
  transientNetworkRetryDelay,
} from "@/features/agent-workspace/utils/requestErrors";

export interface WorkspaceTraceSummaryTimelineItem {
  id?: string;
  time?: string;
  timestamp?: string;
  created_at?: string;
  createdAt?: string;
  tone?: "green" | "blue" | "amber" | string;
  title?: string;
  event_type?: string;
  eventType?: string;
  actor?: string;
  detail?: string;
  message?: string;
  summary?: string;
  status?: string;
  level?: string;
  sequence?: number;
  metadata?: Record<string, unknown>;
}

export interface WorkspaceTraceSummaryResponse {
  timeline?: WorkspaceTraceSummaryTimelineItem[];
  handoff?: Record<string, unknown>;
  replayAvailable?: boolean;
}

interface WorkspaceRunTraceSummaryParams {
  runId?: string;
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
        retry: retryOnTransientNetworkError,
        retryDelay: transientNetworkRetryDelay,
        ...options,
        enabled: !!params.runId && (options?.enabled ?? true),
      },
    );

  return queryResult;
};
