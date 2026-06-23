import { useCallback } from "react";
import { usePatchRenameSharedWorkspaceSession } from "@/controllers/API/queries/workspace/use-patch-rename-shared-session";
import { useClientConversationStore } from "@/features/conversation/storage/useClientConversationStore";
import { useConversationIdentity } from "./useConversationIdentity";

type UseConversationSessionTitleParams = {
  sourceFlowId: string;
};

export function useConversationSessionTitle({
  sourceFlowId,
}: UseConversationSessionTitleParams) {
  const identity = useConversationIdentity(sourceFlowId);
  const clientStore = useClientConversationStore(identity.virtualFlowId);
  const renameSharedSession = usePatchRenameSharedWorkspaceSession();

  const renameSessionTitle = useCallback(
    (sessionId: string, title: string) => {
      if (identity.isAuthenticatedUser) {
        renameSharedSession.mutate({ sourceFlowId, sessionId, title });
        return;
      }

      clientStore.setSessionTitle(sessionId, title);
    },
    [
      clientStore,
      identity.isAuthenticatedUser,
      renameSharedSession,
      sourceFlowId,
    ],
  );

  return {
    renameSessionTitle,
    identity,
    isRenaming: renameSharedSession.isPending,
    error: renameSharedSession.error,
  };
}
