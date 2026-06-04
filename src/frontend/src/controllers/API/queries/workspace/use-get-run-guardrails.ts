import type { UseQueryResult } from "@tanstack/react-query";
import type { WorkspaceTab } from "@/pages/AgentWorkspacePage/types";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
export type WorkspaceGuardrailStatus = "pass" | "warn" | "warning" | "failed";

export interface WorkspaceGuardrailCheckRead {
  id: string;
  runId?: string;
  name: string;
  status: WorkspaceGuardrailStatus;
  detail?: string | null;
  createdAt?: string;
}

export interface WorkspaceGuardrailEventRead {
  id: string;
  runId?: string;
  checkId?: string | null;
  status: "pass" | "warning" | "failed" | string;
  message: string;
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
  activeTab?: WorkspaceTab;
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
        ...options,
        enabled:
          !!params.runId &&
          params.activeTab === "guardrails" &&
          (options?.enabled ?? true),
      },
    );

  return queryResult;
};
