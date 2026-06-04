import type { UseQueryResult } from "@tanstack/react-query";
import type { WorkspaceTab } from "@/pages/AgentWorkspacePage/types";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";

export interface WorkspaceEvidenceSourceItem {
  id: string;
  runId?: string;
  name: string | null;
  nameRedacted: boolean;
  sourceType: string;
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
