import type { UseQueryResult } from "@tanstack/react-query";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import {
  retryOnTransientNetworkError,
  transientNetworkRetryDelay,
} from "@/features/agent-workspace/utils/requestErrors";

export interface WorkspaceMemoryLedgerRow {
  id: string;
  scope: string;
  operation: string;
  key: string;
  value: string | null;
  redactedValue: string | null;
  reason: string | null;
  expiry?: string | null;
  expiresAt?: string | null;
  rollbackAllowed: boolean;
  createdAt: string;
  traceEventId: string | null;
  source?: string | null;
  /** Tokens this row avoided (reuse) or cost to produce (write). Counts only. */
  tokensSaved?: number | null;
  metadata?: Record<string, unknown>;
}

export interface WorkspaceRunMemoryResponse {
  items: WorkspaceMemoryLedgerRow[];
}

interface WorkspaceRunMemoryParams {
  runId?: string;
}

export const useGetWorkspaceRunMemory: useQueryFunctionType<
  WorkspaceRunMemoryParams,
  WorkspaceRunMemoryResponse
> = (params, options?) => {
  const { query } = UseRequestProcessor();

  const getWorkspaceRunMemoryFn =
    async (): Promise<WorkspaceRunMemoryResponse> => {
      const response = await api.get<WorkspaceRunMemoryResponse>(
        `${getURL("WORKSPACE")}/runs/${params.runId}/memory`,
      );
      return response.data;
    };

  const queryResult: UseQueryResult<WorkspaceRunMemoryResponse, Error> = query(
    ["useGetWorkspaceRunMemory", params.runId],
    getWorkspaceRunMemoryFn,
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
