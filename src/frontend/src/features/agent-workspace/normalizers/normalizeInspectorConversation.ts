import type {
  InspectorConversationMessage,
  InspectorConversationStatus,
  NormalizedInspectorConversation,
} from "@/features/agent-workspace/contracts/agentWorkspaceRun";
import type {
  ConversationFile,
  ConversationMessage,
} from "@/features/conversation/contracts/conversationTypes";
import {
  getConversationBlockText,
  getSafeConversationText,
} from "@/features/conversation/utils/normalizeConversationMessage";

const APPROVED_CATEGORIES = new Set(["", "message", "chat"]);
const UUID_LIKE_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const TOKEN_LIKE_PATTERN = /^[a-z0-9_-]{24,}$/i;
const THINK_REGION_PATTERN = /<think\b[^>]*>[\s\S]*?(?:<\/think>|$)/gi;
const STACK_TRACE_PATTERN =
  /(?:traceback \(most recent call last\)|^\s*at\s+\S+\s+\(|^\s*File ".+", line \d+)/gim;
const DIAGNOSTIC_LINE_PATTERN =
  /^\s*(?:https?:\/\/\S+|traceback\b.*|.*\bstack\s+(?:trace|secret)\b.*)\s*$/i;

export type NormalizeInspectorConversationInput = {
  activeSourceFlowId?: string | null;
  activeSessionId?: string | null;
  resolvedSourceFlowId?: string | null;
  resolvedSessionId?: string | null;
  /**
   * The per-user namespace id that persisted messages are actually stamped with.
   *
   * `/monitor/messages/shared` stores and returns rows under a virtual flow id
   * derived from (user, source flow) rather than the source flow id in the URL, so
   * a message's `flowId` legitimately differs from `activeSourceFlowId`. Comparing
   * only against the source id discarded every server-loaded message.
   */
  virtualFlowId?: string | null;
  messages: ConversationMessage[];
};

const normalizeIdentity = (value?: string | null) => value?.trim() ?? "";

const hasExactIdentity = ({
  activeSessionId,
  activeSourceFlowId,
  resolvedSessionId,
  resolvedSourceFlowId,
}: Omit<NormalizeInspectorConversationInput, "messages">) => {
  const activeFlow = normalizeIdentity(activeSourceFlowId);
  const activeSession = normalizeIdentity(activeSessionId);

  return (
    activeFlow.length > 0 &&
    activeSession.length > 0 &&
    activeFlow === normalizeIdentity(resolvedSourceFlowId) &&
    activeSession === normalizeIdentity(resolvedSessionId)
  );
};

const normalizeCategory = (category?: string) =>
  category?.trim().toLowerCase() ?? "";

const toCanonicalTimestamp = (timestamp?: string) => {
  if (!timestamp?.trim()) {
    return undefined;
  }

  const parsed = new Date(timestamp);

  return Number.isNaN(parsed.getTime()) ? undefined : parsed.toISOString();
};

const removeHiddenAndDiagnosticText = (value: string) =>
  value
    .replace(THINK_REGION_PATTERN, "")
    .split("\n")
    .map((line) => line.replace(STACK_TRACE_PATTERN, "").trim())
    .filter((line) => line.length > 0 && !DIAGNOSTIC_LINE_PATTERN.test(line))
    .join("\n")
    .trim();

const readApprovedBody = (message: ConversationMessage) => {
  const text = getSafeConversationText(message.text);
  const body = text
    ? [text]
    : message.contentBlocks.flatMap((block) =>
        block && typeof block === "object" && !Array.isArray(block)
          ? getConversationBlockText(
              block as unknown as Record<string, unknown>,
            )
          : [],
      );

  return body
    .map(removeHiddenAndDiagnosticText)
    .filter((item) => item.length > 0);
};

const basename = (value: string) =>
  [...value]
    .filter((character) => {
      const codePoint = character.codePointAt(0);

      return codePoint !== undefined && codePoint >= 32 && codePoint !== 127;
    })
    .join("")
    .replace(/\\/g, "/")
    .split("/")
    .filter(Boolean)
    .at(-1)
    ?.trim() ?? "";

export const sanitizeInspectorFilename = (
  file: ConversationFile,
): string | undefined => {
  const rawName = basename(file.name) || basename(file.filePath);
  const withoutTraversal = rawName
    .replace(/\.\.+/g, ".")
    .replace(/^\.([^.])/, "$1")
    .trim();
  const safeName =
    UUID_LIKE_PATTERN.test(withoutTraversal) ||
    TOKEN_LIKE_PATTERN.test(withoutTraversal)
      ? "attachment"
      : withoutTraversal;

  if (!safeName) {
    return undefined;
  }

  return safeName.length > 64 ? `${safeName.slice(0, 61)}...` : safeName;
};

const getStatus = (
  message: ConversationMessage,
): InspectorConversationStatus =>
  message.error === true
    ? "failed"
    : message.streaming === true
      ? "streaming"
      : "complete";

const isApprovedRole = (
  role: ConversationMessage["role"],
): role is InspectorConversationMessage["role"] =>
  role === "user" || role === "assistant";

const toInspectorMessage = (
  message: ConversationMessage,
  activeSessionId: string,
  acceptedFlowIds: readonly string[],
): InspectorConversationMessage | undefined => {
  if (!isApprovedRole(message.role)) {
    return undefined;
  }

  if (message.sessionId !== activeSessionId) {
    return undefined;
  }

  // A message may be stamped with either the source flow id or the derived virtual
  // flow id, depending on whether it came from the stream or from persistence.
  if (message.flowId && !acceptedFlowIds.includes(message.flowId)) {
    return undefined;
  }

  if (!APPROVED_CATEGORIES.has(normalizeCategory(message.category))) {
    return undefined;
  }

  const body = readApprovedBody(message);
  const attachmentNames = message.files
    .map(sanitizeInspectorFilename)
    .filter((name): name is string => name !== undefined);
  const status = getStatus(message);

  if (
    body.length === 0 &&
    attachmentNames.length === 0 &&
    status === "complete"
  ) {
    return undefined;
  }

  return {
    role: message.role,
    senderLabel: message.role === "user" ? "You" : "Assistant",
    body,
    ...(toCanonicalTimestamp(message.timestamp)
      ? { timestamp: toCanonicalTimestamp(message.timestamp) }
      : {}),
    status,
    attachmentNames,
  };
};

export function normalizeInspectorConversation({
  activeSessionId,
  activeSourceFlowId,
  messages,
  resolvedSessionId,
  resolvedSourceFlowId,
  virtualFlowId,
}: NormalizeInspectorConversationInput):
  | NormalizedInspectorConversation
  | undefined {
  if (
    !hasExactIdentity({
      activeSessionId,
      activeSourceFlowId,
      resolvedSessionId,
      resolvedSourceFlowId,
    })
  ) {
    return undefined;
  }

  const activeFlow = normalizeIdentity(activeSourceFlowId);
  const activeSession = normalizeIdentity(activeSessionId);
  const acceptedFlowIds = [activeFlow, normalizeIdentity(virtualFlowId)].filter(
    (value) => value.length > 0,
  );
  const projectedMessages = messages
    .map((message) =>
      toInspectorMessage(message, activeSession, acceptedFlowIds),
    )
    .filter(
      (message): message is InspectorConversationMessage =>
        message !== undefined,
    );

  return { messages: projectedMessages };
}
