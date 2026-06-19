import type { ConversationMessage } from "../contracts/conversationTypes";

export type ConversationTokenUsageSummary = {
  inputTokens: number;
  outputTokens: number;
  totalTokens: number;
  messageCount: number;
  hasUsage: boolean;
};

type ParsedTokenUsage = {
  inputTokens: number;
  outputTokens: number;
  totalTokens: number;
};

const EMPTY_SUMMARY: ConversationTokenUsageSummary = {
  inputTokens: 0,
  outputTokens: 0,
  totalTokens: 0,
  messageCount: 0,
  hasUsage: false,
};

const ASSISTANT_SENDERS = new Set(["ai", "machine", "assistant", "bot", "agent"]);

const getStringProperty = (value: unknown, key: string): string | undefined =>
  typeof value === "object" &&
  value !== null &&
  key in value &&
  typeof (value as Record<string, unknown>)[key] === "string"
    ? ((value as Record<string, unknown>)[key] as string)
    : undefined;

const isAssistantMessage = (message: ConversationMessage): boolean => {
  if (message.role === "assistant") {
    return true;
  }

  const sender =
    message.senderName ??
    getStringProperty(message, "sender_name") ??
    getStringProperty(message, "sender");

  return sender ? ASSISTANT_SENDERS.has(sender.trim().toLowerCase()) : false;
};

const getPositiveNumber = (
  source: Record<string, unknown>,
  keys: string[],
): number | undefined => {
  for (const key of keys) {
    const value = source[key];
    if (typeof value === "number" && Number.isFinite(value) && value > 0) {
      return value;
    }
  }
  return undefined;
};

const getUsage = (message: ConversationMessage) => {
  const usage = message.properties?.usage;
  return typeof usage === "object" && usage !== null
    ? (usage as Record<string, unknown>)
    : undefined;
};

const parseTokenUsage = (
  message: ConversationMessage,
): ParsedTokenUsage | undefined => {
  const usage = getUsage(message);
  if (!usage) {
    return undefined;
  }

  const inputTokens =
    getPositiveNumber(usage, [
      "input_tokens",
      "inputTokens",
      "prompt_tokens",
      "promptTokens",
    ]) ?? 0;
  const outputTokens =
    getPositiveNumber(usage, [
      "output_tokens",
      "outputTokens",
      "completion_tokens",
      "completionTokens",
    ]) ?? 0;
  const explicitTotal = getPositiveNumber(usage, [
    "total_tokens",
    "totalTokens",
  ]);
  const totalTokens = explicitTotal ?? inputTokens + outputTokens;

  if (totalTokens <= 0 && inputTokens <= 0 && outputTokens <= 0) {
    return undefined;
  }

  return { inputTokens, outputTokens, totalTokens };
};

const isTrueProperty = (
  source: Record<string, unknown> | undefined,
  key: string,
): boolean => source?.[key] === true;

const hasAgentStepsContentBlock = (message: ConversationMessage): boolean =>
  Array.isArray(message.contentBlocks) &&
  message.contentBlocks.some((block) => {
    const title = getStringProperty(block, "title");
    return title?.trim().toLowerCase() === "agent steps";
  });

const isAggregateAssistantMessage = (message: ConversationMessage): boolean => {
  if (!isAssistantMessage(message) || !parseTokenUsage(message)) {
    return false;
  }

  return (
    isTrueProperty(message.properties, "usage_includes_tool_usage") ||
    isTrueProperty(message.properties, "usageIncludesToolUsage") ||
    isTrueProperty(message.properties, "usage_includes_child_usage") ||
    isTrueProperty(message.properties, "usageIncludesChildUsage") ||
    hasAgentStepsContentBlock(message)
  );
};

const addMessageUsageToSummary = (
  summary: ConversationTokenUsageSummary,
  usage: ParsedTokenUsage,
): ConversationTokenUsageSummary => ({
  inputTokens: summary.inputTokens + usage.inputTokens,
  outputTokens: summary.outputTokens + usage.outputTokens,
  totalTokens: summary.totalTokens + usage.totalTokens,
  messageCount: summary.messageCount + 1,
  hasUsage: true,
});

export function summarizeConversationTokenUsage(
  messages: ConversationMessage[] | undefined | null,
  selectedSessionId?: string | null,
): ConversationTokenUsageSummary {
  if (!Array.isArray(messages)) {
    return EMPTY_SUMMARY;
  }

  let summary = EMPTY_SUMMARY;
  let currentTurnMessages: ConversationMessage[] = [];

  const flushTurn = () => {
    if (currentTurnMessages.length === 0) {
      return;
    }

    const assistantMessagesWithUsage = currentTurnMessages.flatMap((message) => {
      try {
        if (!isAssistantMessage(message)) {
          return [];
        }
        const usage = parseTokenUsage(message);
        return usage ? [{ message, usage }] : [];
      } catch (_error) {
        return [];
      }
    });
    const aggregateMessages = assistantMessagesWithUsage.filter(({ message }) =>
      isAggregateAssistantMessage(message),
    );
    const messagesToCount =
      aggregateMessages.length > 0
        ? aggregateMessages
        : assistantMessagesWithUsage;

    for (const { usage } of messagesToCount) {
      summary = addMessageUsageToSummary(summary, usage);
    }

    currentTurnMessages = [];
  };

  for (const message of messages) {
    if (
      selectedSessionId &&
      message.sessionId &&
      message.sessionId !== selectedSessionId
    ) {
      continue;
    }

    if (message.role === "user") {
      flushTurn();
    }
    currentTurnMessages.push(message);
  }

  flushTurn();
  return summary;
}
