import type { UseQueryResult } from "@tanstack/react-query";
import type { WorkspaceTab } from "@/pages/AgentWorkspacePage/types";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";

export interface WorkspaceTraceLane {
  id: string;
  label: string;
  metadata?: Record<string, unknown>;
}

export interface WorkspaceTraceSegment {
  id: string;
  laneId?: string;
  left?: number;
  top?: number;
  width?: number;
  height?: number;
  tone?: "green" | "blue" | "orange" | "red" | string;
  metadata?: Record<string, unknown>;
}

export interface WorkspaceTraceRawEvent {
  id?: string;
  timestamp?: string;
  time?: string;
  laneId?: string;
  lane?: string;
  level?: "info" | "warning" | "error" | string;
  severity?: string;
  message?: string;
  summary?: string;
  title?: string;
  payload?: Record<string, unknown>;
}

export interface WorkspaceTraceRetryGroup {
  id: string;
  label?: string;
  reason?: string;
  count?: number;
  events?: WorkspaceTraceRawEvent[];
  metadata?: Record<string, unknown>;
}

export interface WorkspaceTraceResponse {
  traceId: string | null;
  lanes: WorkspaceTraceLane[];
  segments: WorkspaceTraceSegment[];
  rawEvents: WorkspaceTraceRawEvent[];
  retryGroups: WorkspaceTraceRetryGroup[];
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
