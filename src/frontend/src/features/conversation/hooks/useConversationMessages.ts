import { useMemo } from "react";
import { api } from "@/controllers/API/api";
import { getURL } from "@/controllers/API/helpers/constants";
import { UseRequestProcessor } from "@/controllers/API/services/request-processor";
import type { ConversationMessage } from "@/features/conversation/contracts/conversationTypes";
import { useClientConversationStore } from "@/features/conversation/storage/useClientConversationStore";
import { normalizeConversationMessages } from "@/features/conversation/utils/normalizeConversationMessage";
import { useConversationIdentity } from "./useConversationIdentity";

type UseConversationMessagesParams = {
  sourceFlowId: string;
  selectedSessionId?: string;
  enabled?: boolean;
};

export function useConversationMessages({
  sourceFlowId,
  selectedSessionId,
  enabled = true,
}: UseConversationMessagesParams) {
  const identity = useConversationIdentity(sourceFlowId);
  const sessionId = selectedSessionId || identity.defaultSessionId;
  const clientStore = useClientConversationStore(identity.virtualFlowId);
  const { query } = UseRequestProcessor();

  const authenticatedMessagesQuery = query(
    ["useConversationMessages", sourceFlowId, sessionId],
    async () => {
      const response = await api.get<unknown[]>(
        `${getURL("MESSAGES")}/shared`,
        {
          params: {
            source_flow_id: sourceFlowId,
            ...(sessionId ? { session_id: sessionId } : {}),
          },
        },
      );
      return normalizeConversationMessages(
        (Array.isArray(response.data) ? response.data : []) as Record<
          string,
          unknown
        >[],
      );
    },
    { enabled: enabled && identity.isAuthenticatedUser && !!sourceFlowId },
  );

  const messages = useMemo<ConversationMessage[]>(() => {
    if (!identity.isAuthenticatedUser) {
      return clientStore
        .getMessages(sessionId)
        .map(
          (message) =>
            normalizeConversationMessages([
              message as unknown as Record<string, unknown>,
            ])[0],
        );
    }

    return (authenticatedMessagesQuery.data ?? []).filter(
      (message) => !sessionId || message.sessionId === sessionId,
    );
  }, [
    authenticatedMessagesQuery.data,
    clientStore,
    identity.isAuthenticatedUser,
    sessionId,
  ]);

  return {
    ...authenticatedMessagesQuery,
    data: messages,
    messages,
    identity,
    selectedSessionId: sessionId,
    isLoading: identity.isAuthenticatedUser
      ? authenticatedMessagesQuery.isLoading
      : false,
    isFetching: identity.isAuthenticatedUser
      ? authenticatedMessagesQuery.isFetching
      : false,
    error: identity.isAuthenticatedUser
      ? authenticatedMessagesQuery.error
      : null,
  };
}
