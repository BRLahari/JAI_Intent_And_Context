import { useMemo } from "react";
import { v5 as uuidv5 } from "uuid";
import useAuthStore from "@/stores/authStore";
import { useUtilityStore } from "@/stores/utilityStore";
import { cookieManager } from "@/utils/cookie-manager";

export const DEFAULT_CONVERSATION_SESSION_TITLE = "Default Session";

export type ConversationIdentity = {
  sourceFlowId: string;
  virtualFlowId: string;
  defaultSessionId: string;
  defaultSessionTitle: typeof DEFAULT_CONVERSATION_SESSION_TITLE;
  identityKey: string;
  identityMode: "authenticated" | "client";
  isAuthenticatedUser: boolean;
};

export type ComputeConversationIdentityParams = {
  sourceFlowId: string;
  userId?: string | null;
  clientId?: string | null;
  isAuthenticated?: boolean;
  autoLogin?: boolean | null;
};

const getClientId = (storeClientId?: string | null) =>
  storeClientId?.trim() || cookieManager.get("client_id") || "";

export function computeConversationIdentity({
  sourceFlowId,
  userId,
  clientId,
  isAuthenticated = false,
  autoLogin = null,
}: ComputeConversationIdentityParams): ConversationIdentity {
  const isAuthenticatedUser = Boolean(
    isAuthenticated && autoLogin === false && userId,
  );
  const identityKey = isAuthenticatedUser ? String(userId) : (clientId ?? "");
  const virtualFlowId = uuidv5(`${identityKey}_${sourceFlowId}`, uuidv5.DNS);

  return {
    sourceFlowId,
    virtualFlowId,
    defaultSessionId: virtualFlowId,
    defaultSessionTitle: DEFAULT_CONVERSATION_SESSION_TITLE,
    identityKey,
    identityMode: isAuthenticatedUser ? "authenticated" : "client",
    isAuthenticatedUser,
  };
}

export function useConversationIdentity(
  sourceFlowId: string,
): ConversationIdentity {
  const clientId = useUtilityStore((state) => state.clientId);
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);
  const autoLogin = useAuthStore((state) => state.autoLogin);
  const userId = useAuthStore((state) => state.userData?.id);

  return useMemo(
    () =>
      computeConversationIdentity({
        sourceFlowId,
        userId,
        clientId: getClientId(clientId),
        isAuthenticated,
        autoLogin,
      }),
    [autoLogin, clientId, isAuthenticated, sourceFlowId, userId],
  );
}
