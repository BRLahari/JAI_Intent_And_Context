import type { UseQueryResult } from "@tanstack/react-query";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import {
  retryOnTransientNetworkError,
  transientNetworkRetryDelay,
} from "@/features/agent-workspace/utils/requestErrors";

export type WorkspaceRunEventLevel = "info" | "warning" | "error" | string;

export interface WorkspaceRunEventItem {
  id: string;
  runId?: string;
  sequence?: number;
  type?: string | null;
  eventType?: string | null;
  actor?: string | null;
  summary?: string | null;
  message?: string | null;
  timestamp?: string;
  createdAt?: string;
  level?: WorkspaceRunEventLevel | null;
  payload?: Record<string, unknown> | null;
}

export interface WorkspaceRunEventsResponse {
  events?: WorkspaceRunEventItem[];
  items?: WorkspaceRunEventItem[];
  nextCursor?: string | null;
}

export interface WorkspaceRunEventsParams {
  runId?: string;
  level?: "info" | "warning" | "error";
  eventType?: string;
  limit?: number;
  cursor?: string;
}

export const useGetWorkspaceRunEvents: useQueryFunctionType<
  WorkspaceRunEventsParams,
  WorkspaceRunEventsResponse
> = (params, options?) => {
  const { query } = UseRequestProcessor();

  const getWorkspaceRunEventsFn =
    async (): Promise<WorkspaceRunEventsResponse> => {
      const response = await api.get<WorkspaceRunEventsResponse>(
        `${getURL("WORKSPACE")}/runs/${params.runId}/events`,
        {
          params: {
            level: params.level,
            type: params.eventType,
            limit: params.limit,
            cursor: params.cursor,
          },
        },
      );
      return response.data;
    };

  const queryResult: UseQueryResult<WorkspaceRunEventsResponse, Error> = query(
    [
      "useGetWorkspaceRunEvents",
      params.runId,
      params.level,
      params.eventType,
      params.limit,
      params.cursor,
    ],
    getWorkspaceRunEventsFn,
    {
      ...options,
      refetchOnWindowFocus: false,
      retry: retryOnTransientNetworkError,
      retryDelay: transientNetworkRetryDelay,
      enabled: !!params.runId && (options?.enabled ?? true),
    },
  );

  return queryResult;
};
