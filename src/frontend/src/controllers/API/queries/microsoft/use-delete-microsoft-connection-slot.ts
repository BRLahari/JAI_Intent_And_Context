import type { UseMutationResult } from "@tanstack/react-query";
import type { useMutationFunctionType } from "@/types/api";
import { api } from "../../api";
import { UseRequestProcessor } from "../../services/request-processor";
import {
  MICROSOFT_CONNECTION_QUERY_KEY,
  microsoftConnectionSlotUrl,
} from "./helpers";

type Params = { connectionSlot: string; flowId?: string };

export const useDeleteMicrosoftConnectionSlot: useMutationFunctionType<
  Params,
  undefined
> = (params, options?) => {
  const { mutate, queryClient } = UseRequestProcessor();

  const deleteFn = async (): Promise<unknown> => {
    const response = await api.delete(
      microsoftConnectionSlotUrl(params.connectionSlot),
      {
        params: params.flowId ? { flow_id: params.flowId } : undefined,
      },
    );
    return response.data;
  };

  const mutation: UseMutationResult<unknown, unknown, undefined> = mutate(
    ["useDeleteMicrosoftConnectionSlot", params.connectionSlot],
    deleteFn,
    {
      onSettled: () => {
        queryClient.invalidateQueries({
          queryKey: [MICROSOFT_CONNECTION_QUERY_KEY, params.connectionSlot],
        });
      },
      ...options,
    },
  );

  return mutation;
};
