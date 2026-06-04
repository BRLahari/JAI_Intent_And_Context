import type { UseQueryResult } from "@tanstack/react-query";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";

export interface WorkspaceRunMessageRead {
  id: string;
  flowId?: string | null;
  sessionId: string;
  timestamp: string;
  actor?: "user" | "assistant" | "tool" | string | null;
  sender: string;
  senderName: string;
  text: string;
  files: string[];
  error: boolean;
  edit: boolean;
  category: string;
  contentBlocks: Array<Record<string, unknown>>;
  sessionMetadata?: Record<string, unknown> | null;
}

export interface WorkspaceRunMessageListResponse {
  items: WorkspaceRunMessageRead[];
  nextCursor?: string | null;
}

export interface WorkspaceRunMessagesParams {
  runId?: string;
  limit?: number;
  cursor?: string | null;
  orderBy?: "timestamp" | string | null;
}

export const useGetWorkspaceRunMessages: useQueryFunctionType<
  WorkspaceRunMessagesParams,
  WorkspaceRunMessageListResponse
> = (params, options?) => {
  const { query } = UseRequestProcessor();

  const getWorkspaceRunMessagesFn =
    async (): Promise<WorkspaceRunMessageListResponse> => {
      const { limit, cursor, orderBy } = params;
      const response = await api.get<WorkspaceRunMessageListResponse>(
        `${getURL("WORKSPACE")}/runs/${params.runId}/messages`,
        { params: { limit, cursor, orderBy } },
      );
      return response.data;
    };

  const queryResult: UseQueryResult<WorkspaceRunMessageListResponse, Error> =
    query(
      [
        "useGetWorkspaceRunMessages",
        params.runId,
        params.limit,
        params.cursor,
        params.orderBy,
      ],
      getWorkspaceRunMessagesFn,
      {
        enabled: !!params.runId && (options?.enabled ?? true),
        refetchOnWindowFocus: false,
        ...options,
      },
    );

  return queryResult;
};
