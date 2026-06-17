import type { ConversationMessage } from "../contracts/conversationTypes";

const GENERIC_ASSISTANT_NAMES = new Set(["machine", "ai", "assistant", "bot"]);
const GENERIC_USER_NAMES = new Set(["human", "user", "workspace user", "you"]);

const trimName = (name?: string | null) => {
  const trimmedName = name?.trim();

  return trimmedName ? trimmedName : undefined;
};

export function isGenericAssistantName(name?: string | null) {
  const normalizedName = trimName(name)?.toLowerCase();

  return normalizedName ? GENERIC_ASSISTANT_NAMES.has(normalizedName) : false;
}

function isGenericUserName(name?: string | null) {
  const normalizedName = trimName(name)?.toLowerCase();

  return normalizedName ? GENERIC_USER_NAMES.has(normalizedName) : false;
}

export function resolveConversationDisplayName({
  message,
  currentUserName,
  runAgentName,
}: {
  message: Pick<ConversationMessage, "role" | "senderName">;
  currentUserName?: string | null;
  runAgentName?: string | null;
}) {
  const senderName = trimName(message.senderName);

  if (message.role === "user") {
    if (senderName && !isGenericUserName(senderName)) {
      return senderName;
    }

    return trimName(currentUserName) ?? senderName ?? "User";
  }

  if (message.role === "assistant") {
    if (senderName && !isGenericAssistantName(senderName)) {
      return senderName;
    }

    return trimName(runAgentName) ?? senderName ?? "Assistant";
  }

  if (message.role === "tool") {
    return senderName ?? "Tool";
  }

  return senderName ?? "Message";
}
