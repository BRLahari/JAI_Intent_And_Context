import type { UseQueryResult } from "@tanstack/react-query";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import {
  retryOnTransientNetworkError,
  transientNetworkRetryDelay,
} from "@/features/agent-workspace/utils/requestErrors";
export type WorkspaceGuardrailStatus = "pass" | "warn" | "warning" | "failed";

export interface WorkspaceGuardrailCheckRead {
  id: string;
  runId?: string;
  name: string;
  status: WorkspaceGuardrailStatus;
  detail?: string | null;
  metadata?: Record<string, unknown> | null;
  createdAt?: string;
}

export interface WorkspaceGuardrailEventRead {
  id: string;
  runId?: string;
  checkId?: string | null;
  status: "pass" | "warning" | "failed" | string;
  message: string;
  metadata?: Record<string, unknown> | null;
  createdAt?: string;
  timestamp?: string;
}

export interface WorkspaceRunGuardrailsResponse {
  summary: Record<string, unknown>;
  checks: WorkspaceGuardrailCheckRead[];
  events: WorkspaceGuardrailEventRead[];
}

interface WorkspaceRunGuardrailsParams {
  runId?: string;
}

export const useGetWorkspaceRunGuardrails: useQueryFunctionType<
  WorkspaceRunGuardrailsParams,
  WorkspaceRunGuardrailsResponse
> = (params, options?) => {
  const { query } = UseRequestProcessor();

  const getWorkspaceRunGuardrailsFn =
    async (): Promise<WorkspaceRunGuardrailsResponse> => {
      const response = await api.get<WorkspaceRunGuardrailsResponse>(
        `${getURL("WORKSPACE")}/runs/${params.runId}/guardrails`,
      );
      return response.data;
    };

  const queryResult: UseQueryResult<WorkspaceRunGuardrailsResponse, Error> =
    query(
      ["useGetWorkspaceRunGuardrails", params.runId],
      getWorkspaceRunGuardrailsFn,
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
