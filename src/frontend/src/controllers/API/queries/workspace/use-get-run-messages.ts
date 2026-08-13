import type { UseQueryResult } from "@tanstack/react-query";
import type { ConversationFile } from "@/features/conversation/contracts/conversationTypes";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import {
  retryOnTransientNetworkError,
  transientNetworkRetryDelay,
} from "@/features/agent-workspace/utils/requestErrors";

export interface WorkspaceRunMessageRead {
  id: string;
  flowId?: string | null;
  sessionId: string;
  timestamp: string;
  actor?: "user" | "assistant" | "tool" | string | null;
  sender: string;
  senderName: string;
  text: string;
  files: Array<string | ConversationFile | Record<string, unknown>>;
  error: boolean;
  edit: boolean;
  category: string;
  contentBlocks: Array<Record<string, unknown>>;
  properties?: Record<string, unknown> | null;
  sessionMetadata?: Record<string, unknown> | null;
  streaming?: boolean;
  streamStopped?: boolean;
  clientOnly?: boolean;
}

export interface WorkspaceRunMessageListResponse {
  items: WorkspaceRunMessageRead[];
  nextCursor?: string | null;
}

export interface WorkspaceRunMessagesParams {
  runId?: string;
  limit?: number;
  cursor?: string | null;
  order_by?: "timestamp" | string | null;
}

export const useGetWorkspaceRunMessages: useQueryFunctionType<
  WorkspaceRunMessagesParams,
  WorkspaceRunMessageListResponse
> = (params, options?) => {
  const { query } = UseRequestProcessor();

  const getWorkspaceRunMessagesFn =
    async (): Promise<WorkspaceRunMessageListResponse> => {
      const { limit, cursor, order_by } = params;
      const response = await api.get<WorkspaceRunMessageListResponse>(
        `${getURL("WORKSPACE")}/runs/${params.runId}/messages`,
        { params: { limit, cursor, order_by } },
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
        params.order_by,
      ],
      getWorkspaceRunMessagesFn,
      {
        enabled: !!params.runId && (options?.enabled ?? true),
        refetchOnWindowFocus: false,
        retry: retryOnTransientNetworkError,
        retryDelay: transientNetworkRetryDelay,
        ...options,
      },
    );

  return queryResult;
};
