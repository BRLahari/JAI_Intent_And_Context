import type { UseQueryResult } from "@tanstack/react-query";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import type {
  WorkspaceRunDisplayInfo,
  WorkspaceStageStatus,
} from "./use-get-run-detail";
import type { WorkspaceRunStatus } from "./use-post-create-run";
import {
  retryOnTransientNetworkError,
  transientNetworkRetryDelay,
} from "@/features/agent-workspace/utils/requestErrors";

export interface WorkspaceRunTopBarStage {
  id: string;
  label: string;
  status: WorkspaceStageStatus;
  position: number;
}

export interface WorkspaceRunTopBarMetricsText {
  step: string;
  elapsed: string;
  events: string;
  p95: string;
  tokens: string;
  cost: string;
}

export interface WorkspaceRunTopBarApprovalSummary {
  pendingCount: number;
}

export interface WorkspaceRunTopBarNotificationSummary {
  warningCount: number;
  errorCount: number;
  attentionCount: number;
}

export interface WorkspaceRunTopBarResponse {
  id: string;
  title: string;
  status: WorkspaceRunStatus;
  environment: string;
  scope: string;
  tenant: string;
  display: WorkspaceRunDisplayInfo;
  stages: WorkspaceRunTopBarStage[];
  metricsText: WorkspaceRunTopBarMetricsText;
  approvalSummary: WorkspaceRunTopBarApprovalSummary;
  notificationSummary: WorkspaceRunTopBarNotificationSummary;
}

export const useGetWorkspaceRunTopBar: useQueryFunctionType<
  { runId?: string },
  WorkspaceRunTopBarResponse
> = (params, options?) => {
  const { query } = UseRequestProcessor();

  const getWorkspaceRunTopBarFn =
    async (): Promise<WorkspaceRunTopBarResponse> => {
      const response = await api.get<WorkspaceRunTopBarResponse>(
        `${getURL("WORKSPACE")}/runs/${params.runId}/topbar`,
      );
      return response.data;
    };

  const queryResult: UseQueryResult<WorkspaceRunTopBarResponse, Error> = query(
    ["useGetWorkspaceRunTopBar", params.runId],
    getWorkspaceRunTopBarFn,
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
