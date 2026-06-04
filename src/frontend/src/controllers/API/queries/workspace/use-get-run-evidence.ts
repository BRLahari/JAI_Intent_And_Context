import type { UseQueryResult } from "@tanstack/react-query";
import type { WorkspaceTab } from "@/pages/AgentWorkspacePage/types";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";

export interface WorkspaceRunEvidenceResponse {
  summary: Record<string, unknown>;
  sources: Array<Record<string, unknown>>;
  evidenceSources: Array<Record<string, unknown>>;
  confidence: number | null;
  freshness: string | null;
}

interface WorkspaceRunEvidenceParams {
  runId?: string;
  activeTab?: WorkspaceTab;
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
        ...options,
        enabled:
          !!params.runId &&
          params.activeTab === "evidence" &&
          (options?.enabled ?? true),
      },
    );

  return queryResult;
};
