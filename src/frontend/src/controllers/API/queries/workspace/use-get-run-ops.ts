import type { UseQueryResult } from "@tanstack/react-query";
import type { WorkspaceTab } from "@/pages/AgentWorkspacePage/types";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";

export interface WorkspaceOpsMetricRead {
  id: string;
  runId?: string;
  name: string;
  value: number;
  unit: string | null;
  status: string | null;
  recordedAt: string;
}

export interface WorkspaceOpsEvalMetric {
  id: string;
  name: string;
  score: number;
  threshold: number;
  status: "pass" | "warning" | "failed" | string;
}

export interface WorkspaceOpsSignal {
  id: string;
  label: string;
  value: string;
  tone?: "default" | "success" | "warning" | null;
}

export interface WorkspaceLatencySample {
  timestamp: string;
  p50Ms: number;
  p95Ms: number;
}

export interface WorkspaceRegressionWatch {
  openCount: number;
  label: string;
  trendPoints: number[];
}

export interface WorkspaceRunOpsResponse {
  items: WorkspaceOpsMetricRead[];
  opsEvalMetrics: WorkspaceOpsEvalMetric[];
  opsSignals: WorkspaceOpsSignal[];
  latencySamples: WorkspaceLatencySample[];
  regressionWatch: WorkspaceRegressionWatch;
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
