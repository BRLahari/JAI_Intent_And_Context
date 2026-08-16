import type { UseQueryResult } from "@tanstack/react-query";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import {
  retryOnTransientNetworkError,
  transientNetworkRetryDelay,
} from "@/features/agent-workspace/utils/requestErrors";

export interface WorkspaceEvidenceScopeItem {
  scope: string;
  id?: string;
  label?: string;
  tenantId?: string | null;
  runCount: number;
  disabled?: boolean;
  disabledReason?: string;
  reason?: string;
}

export interface WorkspaceEvidenceScopesResponse {
  items: WorkspaceEvidenceScopeItem[];
}

export interface GetWorkspaceEvidenceScopesParams {
  flowId?: string | null;
  tenantId?: string | null;
}

export const useGetWorkspaceEvidenceScopes: useQueryFunctionType<
  GetWorkspaceEvidenceScopesParams,
  WorkspaceEvidenceScopesResponse
> = (params = {}, options?) => {
  const { query } = UseRequestProcessor();

  const getWorkspaceEvidenceScopesFn =
    async (): Promise<WorkspaceEvidenceScopesResponse> => {
      const response = await api.get<WorkspaceEvidenceScopesResponse>(
        `${getURL("WORKSPACE")}/evidence-scopes`,
        {
          params: {
            ...(params.flowId ? { flow_id: params.flowId } : {}),
            ...(params.tenantId ? { tenant_id: params.tenantId } : {}),
          },
        },
      );
      return response.data;
    };

  const queryResult: UseQueryResult<WorkspaceEvidenceScopesResponse, Error> =
    query(
      ["useGetWorkspaceEvidenceScopes", params.flowId, params.tenantId],
      getWorkspaceEvidenceScopesFn,
      {
        refetchOnWindowFocus: false,
        retry: retryOnTransientNetworkError,
        retryDelay: transientNetworkRetryDelay,
        ...options,
        enabled: options?.enabled ?? true,
      },
    );

  return queryResult;
};
