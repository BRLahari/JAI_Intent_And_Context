import { useCallback, useSyncExternalStore } from "react";
import type { ConversationMessage } from "@/features/conversation/contracts/conversationMessage";
import { clientConversationStore } from "./clientConversationStore";

export function useClientConversationStore(virtualFlowId: string) {
  const subscribe = useCallback(
    (callback: () => void) =>
      virtualFlowId
        ? clientConversationStore.subscribe(virtualFlowId, callback)
        : () => undefined,
    [virtualFlowId],
  );

  const getSnapshot = useCallback(() => {
    if (!virtualFlowId) {
      return "[]";
    }

    const revision = clientConversationStore.getRevision(virtualFlowId);

    return JSON.stringify(
      clientConversationStore.getSessions(virtualFlowId).map((session) => {
        const snapshotSession: Record<string, unknown> = {
          id: session.id,
          title: session.title,
          isDefault: session.isDefault,
          messageCount: session.messageCount,
          revision,
        };

        return snapshotSession;
      }),
    );
  }, [virtualFlowId]);

  useSyncExternalStore(subscribe, getSnapshot, getSnapshot);

  return {
    getSessions: () => clientConversationStore.getSessions(virtualFlowId),
    getMessages: (sessionId = virtualFlowId) =>
      clientConversationStore.getMessages(virtualFlowId, sessionId),
    setMessages: (messages: ConversationMessage[]) =>
      clientConversationStore.setMessages(virtualFlowId, messages),
    appendOrUpdateMessage: (message: ConversationMessage) =>
      clientConversationStore.appendOrUpdateMessage(virtualFlowId, message),
    removeMessage: (messageId: string) =>
      clientConversationStore.removeMessage(virtualFlowId, messageId),
    setSessionTitle: (sessionId: string, title: string) =>
      clientConversationStore.setSessionTitle(virtualFlowId, sessionId, title),
    deleteSession: (sessionId: string) =>
      clientConversationStore.deleteSession(virtualFlowId, sessionId),
    getSelectedSession: (sourceFlowId: string) =>
      clientConversationStore.getSelectedSession(sourceFlowId),
    setSelectedSession: (sourceFlowId: string, sessionId: string) =>
      clientConversationStore.setSelectedSession(sourceFlowId, sessionId),
  };
}
