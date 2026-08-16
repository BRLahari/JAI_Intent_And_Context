import type { UseQueryResult } from "@tanstack/react-query";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import {
  retryOnTransientNetworkError,
  transientNetworkRetryDelay,
} from "@/features/agent-workspace/utils/requestErrors";

export interface WorkspaceOpsMetricRead {
  id: string;
  runId?: string;
  name: string;
  value: number | string;
  unit: string | null;
  status: string | null;
  recordedAt: string;
}

export interface WorkspaceRunOpsSummary {
  retry_count?: number;
  retryCount?: number;
  spike_count?: number;
  spikeCount?: number;
  event_count?: number;
  eventCount?: number;
  budget_used_label?: string;
  budgetUsedLabel?: string;
  [key: string]: unknown;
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
  summary?: WorkspaceRunOpsSummary | null;
  items: WorkspaceOpsMetricRead[];
  opsEvalMetrics: WorkspaceOpsEvalMetric[];
  opsSignals: WorkspaceOpsSignal[];
  latencySamples: WorkspaceLatencySample[];
  regressionWatch: WorkspaceRegressionWatch;
  computedAt: string | null;
}

interface WorkspaceRunOpsParams {
  runId?: string;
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
      retry: retryOnTransientNetworkError,
      retryDelay: transientNetworkRetryDelay,
      ...options,
      enabled: !!params.runId && (options?.enabled ?? true),
    },
  );

  return queryResult;
};
