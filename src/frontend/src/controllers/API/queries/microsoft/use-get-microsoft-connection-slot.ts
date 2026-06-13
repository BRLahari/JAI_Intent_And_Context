import type { UseQueryResult } from "@tanstack/react-query";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { UseRequestProcessor } from "../../services/request-processor";
import {
  MICROSOFT_CONNECTION_QUERY_KEY,
  microsoftConnectionSlotUrl,
} from "./helpers";
import type { MicrosoftConnectionStatus } from "./types";

type Params = { connectionSlot: string; flowId?: string };

export const useGetMicrosoftConnectionSlot: useQueryFunctionType<
  Params,
  MicrosoftConnectionStatus
> = (params, options?) => {
  const { query } = UseRequestProcessor();

  const getConnectionSlotFn = async (): Promise<MicrosoftConnectionStatus> => {
    if (!params.connectionSlot) return { ok: true, data: { connected: false } };
    const response = await api.get(
      microsoftConnectionSlotUrl(params.connectionSlot),
      {
        params: params.flowId ? { flow_id: params.flowId } : undefined,
      },
    );
    return response.data;
  };

  const queryResult: UseQueryResult<MicrosoftConnectionStatus, Error> = query(
    [MICROSOFT_CONNECTION_QUERY_KEY, params.connectionSlot, params.flowId],
    getConnectionSlotFn,
    {
      refetchOnWindowFocus: false,
      enabled: !!params.connectionSlot && (options?.enabled ?? true),
      ...options,
    },
  );

  return queryResult;
};
