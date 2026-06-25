import type { UseMutationResult } from "@tanstack/react-query";
import type { useMutationFunctionType } from "@/types/api";
import { api } from "../../api";
import { UseRequestProcessor } from "../../services/request-processor";
import {
  MICROSOFT_CONNECTION_QUERY_KEY,
  microsoftConnectionSlotUrl,
} from "./helpers";
import type {
  MicrosoftAuthorizePayload,
  MicrosoftAuthorizeResponse,
} from "./types";

type Params = { connectionSlot: string; flowId?: string };

export const usePostMicrosoftAuthorize: useMutationFunctionType<
  Params,
  MicrosoftAuthorizePayload
> = (params, options?) => {
  const { mutate, queryClient } = UseRequestProcessor();

  const authorizeFn = async (
    payload: MicrosoftAuthorizePayload,
  ): Promise<MicrosoftAuthorizeResponse> => {
    const response = await api.post(
      `${microsoftConnectionSlotUrl(params.connectionSlot)}/authorize`,
      {
        flow_id: payload.flow_id ?? params.flowId,
        return_url: payload.return_url,
        requested_scopes: payload.requested_scopes,
        requested_applications: payload.requested_applications,
      },
    );
    return response.data;
  };

  const mutation: UseMutationResult<
    MicrosoftAuthorizeResponse,
    unknown,
    MicrosoftAuthorizePayload
  > = mutate(
    ["usePostMicrosoftAuthorize", params.connectionSlot],
    authorizeFn,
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
