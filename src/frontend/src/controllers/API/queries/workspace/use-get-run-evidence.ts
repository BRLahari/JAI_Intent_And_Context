import type { UseQueryResult } from "@tanstack/react-query";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import {
  retryOnTransientNetworkError,
  transientNetworkRetryDelay,
} from "@/features/agent-workspace/utils/requestErrors";

export type WorkspaceEvidenceSourceType =
  | "table"
  | "query"
  | "document"
  | "knowledge_base"
  | "file"
  | "api"
  | "policy"
  | "public_document"
  | "web"
  | "database"
  | "unknown"
  | (string & {});

export interface WorkspaceEvidenceSourceItem {
  id: string;
  runId?: string;
  name: string | null;
  nameRedacted: boolean;
  sourceType: WorkspaceEvidenceSourceType;
  confidence: number | null;
  freshness: string | null;
  metadata: Record<string, unknown>;
  createdAt: string;
}

export interface WorkspaceRunEvidenceResponse {
  summary: Record<string, unknown>;
  sources: WorkspaceEvidenceSourceItem[];
  evidenceSources: WorkspaceEvidenceSourceItem[];
  confidence: number | null;
  freshness: string | null;
}

interface WorkspaceRunEvidenceParams {
  runId?: string;
}

export const useGetWorkspaceRunEvidence: useQueryFunctionType<
  WorkspaceRunEvidenceParams,
  WorkspaceRunEvidenceResponse
> = (params, options?) => {
  const { query } = UseRequestProcessor();

  const getWorkspaceRunEvidenceFn =
    async (): Promise<WorkspaceRunEvidenceResponse> => {
      const response = await api.get<WorkspaceRunEvidenceResponse>(
        `${getURL("WORKSPACE")}/runs/${params.runId}/evidence`,
      );
      return response.data;
    };

  const queryResult: UseQueryResult<WorkspaceRunEvidenceResponse, Error> =
    query(
      ["useGetWorkspaceRunEvidence", params.runId],
      getWorkspaceRunEvidenceFn,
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
