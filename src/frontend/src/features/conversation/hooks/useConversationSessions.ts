import { useMemo } from "react";
import { useGetSharedWorkspaceSessions } from "@/controllers/API/queries/workspace/use-get-shared-sessions";
import type { ConversationSessionItem as SharedConversationSessionItem } from "@/features/conversation/contracts/conversationTypes";
import { useClientConversationStore } from "@/features/conversation/storage/useClientConversationStore";
import { useConversationIdentity } from "./useConversationIdentity";

export type ConversationRunOverlay = Partial<
  Pick<
    SharedConversationSessionItem,
    "runId" | "status" | "agentName" | "updatedAt" | "timeLabel"
  >
> & { sessionId?: string; id?: string };

type UseConversationSessionsParams = {
  sourceFlowId: string;
  overlays?: ConversationRunOverlay[];
  enabled?: boolean;
};

const applyOverlay = (
  session: SharedConversationSessionItem,
  overlay?: ConversationRunOverlay,
): SharedConversationSessionItem => ({
  ...session,
  ...(overlay?.runId ? { runId: overlay.runId } : {}),
  ...(overlay?.status ? { status: overlay.status } : {}),
  ...(overlay?.agentName ? { agentName: overlay.agentName } : {}),
  ...(overlay?.updatedAt ? { updatedAt: overlay.updatedAt } : {}),
  ...(overlay?.timeLabel ? { timeLabel: overlay.timeLabel } : {}),
});

export function useConversationSessions({
  sourceFlowId,
  overlays = [],
  enabled = true,
}: UseConversationSessionsParams) {
  const identity = useConversationIdentity(sourceFlowId);
  const clientStore = useClientConversationStore(identity.virtualFlowId);
  const authenticatedSessionsQuery = useGetSharedWorkspaceSessions(
    { sourceFlowId },
    { enabled: enabled && identity.isAuthenticatedUser && !!sourceFlowId },
  );

  const overlayBySessionId = useMemo(
    () =>
      new Map(
        overlays.map((overlay) => [
          overlay.sessionId ?? overlay.id ?? "",
          overlay,
        ]),
      ),
    [overlays],
  );

  const sessions = useMemo(() => {
    const baseSessions = identity.isAuthenticatedUser
      ? (authenticatedSessionsQuery.data?.items ?? [
          {
            id: identity.defaultSessionId,
            title: identity.defaultSessionTitle,
            hasMessages: false,
            isDefault: true,
          },
        ])
      : clientStore.getSessions().map((session) => ({
          ...session,
          hasMessages: session.messageCount > 0,
        }));

    return baseSessions.map((session) =>
      applyOverlay(session, overlayBySessionId.get(session.id)),
    );
  }, [
    authenticatedSessionsQuery.data?.items,
    clientStore,
    identity,
    overlayBySessionId,
  ]);

  return {
    ...authenticatedSessionsQuery,
    data: sessions,
    sessions,
    identity,
    isLoading: identity.isAuthenticatedUser
      ? authenticatedSessionsQuery.isLoading
      : false,
    isFetching: identity.isAuthenticatedUser
      ? authenticatedSessionsQuery.isFetching
      : false,
    error: identity.isAuthenticatedUser
      ? authenticatedSessionsQuery.error
      : null,
  };
}
