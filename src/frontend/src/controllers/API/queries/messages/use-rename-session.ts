import type { UseMutationResult } from "@tanstack/react-query";
import { useGetFlowId } from "@/modals/IOModal/hooks/useGetFlowId";
import { isAuthenticatedPlayground } from "@/modals/IOModal/helpers/playground-auth";
import useFlowStore from "@/stores/flowStore";
import useFlowsManagerStore from "@/stores/flowsManagerStore";
import { usePlaygroundStore } from "@/stores/playgroundStore";
import type { useMutationFunctionType } from "@/types/api";
import type { Message } from "@/types/messages";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";

interface UpdateSessionParams {
  old_session_id: string;
  new_session_id: string;
}

export const useUpdateSessionName: useMutationFunctionType<
  undefined,
  UpdateSessionParams
> = (options?) => {
  const { mutate, queryClient } = UseRequestProcessor();

  const flowId = useGetFlowId();

  const updateSessionApi = async (data: UpdateSessionParams) => {
    const isPlaygroundFromFlow = useFlowStore.getState().playgroundPage;
    const isPlaygroundFromPlayground =
      usePlaygroundStore.getState().isPlayground;
    const isPlayground = isPlaygroundFromFlow || isPlaygroundFromPlayground;
    // if we are in playground we will edit the local storage instead of the API
    if (isPlayground && flowId) {
      // Authenticated users on playground: rename via shared API endpoint
      if (isAuthenticatedPlayground()) {
        const sourceFlowId = useFlowsManagerStore.getState().currentFlowId;
        const result = await api.patch(
          `${getURL("MESSAGES")}/shared/session/${data.old_session_id}`,
          null,
          {
            params: {
              display_title: data.new_session_id,
              source_flow_id: sourceFlowId,
            },
          },
        );

        if (result.data && flowId) {
          const stableCacheKey = [
            "useGetMessagesQuery",
            { id: flowId, session_id: data.old_session_id },
          ];
          queryClient.setQueryData(stableCacheKey, result.data);
        }

        return result.data;
      }

      // Anonymous/auto-login: keep the stable session_id and store the display title only.
      const messages = JSON.parse(sessionStorage.getItem(flowId) || "[]");
      const messagesWithDisplayTitle = messages.map((message: Message) =>
        message.session_id === data.old_session_id
          ? {
              ...message,
              session_metadata: {
                ...((
                  message as Message & {
                    session_metadata?: Record<string, unknown>;
                  }
                ).session_metadata ?? {}),
                display_title: data.new_session_id,
              },
            }
          : message,
      );
      sessionStorage.setItem(flowId, JSON.stringify(messagesWithDisplayTitle));

      const stableCacheKey = [
        "useGetMessagesQuery",
        { id: flowId, session_id: data.old_session_id },
      ];
      queryClient.setQueryData(
        stableCacheKey,
        messagesWithDisplayTitle.filter(
          (msg: Message) => msg.session_id === data.old_session_id,
        ),
      );

      queryClient.invalidateQueries({
        queryKey: ["useGetSessionsFromFlowQuery"],
      });

      return {
        data: messagesWithDisplayTitle,
      };
    } else {
      const result = await api.patch(
        `${getURL("MESSAGES")}/session/${data.old_session_id}`,
        null,
        {
          params: { display_title: data.new_session_id },
        },
      );

      // Update React Query cache with the renamed messages
      if (result.data && flowId) {
        const stableCacheKey = [
          "useGetMessagesQuery",
          { id: flowId, session_id: data.old_session_id },
        ];

        queryClient.setQueryData(stableCacheKey, result.data);
      }

      return result.data;
    }
  };

  const mutation: UseMutationResult<Message[], any, UpdateSessionParams> =
    mutate(["useUpdateSessionName"], updateSessionApi, {
      onMutate: (variables) => {},
      onSuccess: (data, variables, context, ...rest) => {
        // Call the original onSuccess if provided
        options?.onSuccess?.(data, variables, context, ...rest);
      },
      onError: (error, variables, context, ...rest) => {
        options?.onError?.(error, variables, context, ...rest);
      },
      onSettled: (data, error, variables, context, ...rest) => {
        queryClient.invalidateQueries({
          queryKey: ["useGetSessionsFromFlowQuery"],
        });
        // Call the original onSettled if provided
        options?.onSettled?.(data, error, variables, context, ...rest);
      },
    });

  return mutation;
};
