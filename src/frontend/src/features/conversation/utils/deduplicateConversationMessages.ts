import type { ConversationMessage } from "../contracts/conversationTypes";

/** Replayed events and multiple output nodes can report the same final reply. */
export function deduplicateConversationMessages(
  messages: ConversationMessage[],
) {
  const result: ConversationMessage[] = [];
  const ids = new Map<string, number>();
  const replies = new Map<string, number>();
  const turnReplies = new Map<string, number>();
  for (const message of messages) {
    const existingId = ids.get(message.id);
    if (existingId !== undefined) {
      const previous = result[existingId];
      // A late partial replay must never replace a completed response.
      if (!message.streaming || previous.streaming)
        result[existingId] = message;
      continue;
    }
    if (message.role === "user") {
      replies.clear();
      turnReplies.clear();
    }
    const execution =
      message.sessionMetadata?.workspace_turn_id ??
      message.sessionMetadata?.parent_message_id ??
      message.sessionMetadata?.workspace_run_id ??
      message.sessionMetadata?.graph_run_id ??
      message.runId;
    const text = message.text.trim();
    const key =
      message.role === "assistant" &&
      !message.streaming &&
      !message.error &&
      typeof execution === "string" &&
      execution &&
      text
        ? JSON.stringify([message.sessionId, execution, text, message.files])
        : undefined;
    const textKey =
      message.role === "assistant" &&
      !message.streaming &&
      !message.error &&
      text
        ? JSON.stringify([message.sessionId, text, message.files])
        : undefined;
    const matchingText = textKey ? turnReplies.get(textKey) : undefined;
    const isWorkspaceFallback =
      message.sessionMetadata?.source === "workspace_chat_output";
    const matchingFallback =
      matchingText !== undefined &&
      (isWorkspaceFallback ||
        result[matchingText].sessionMetadata?.source ===
          "workspace_chat_output");
    const duplicate =
      (key ? replies.get(key) : undefined) ??
      (matchingFallback ? matchingText : undefined);
    if (duplicate !== undefined) {
      const previous = result[duplicate];
      // Prefer the richer final record (for example structured chart evidence).
      const selected =
        message.contentBlocks.length > previous.contentBlocks.length
          ? message
          : previous;
      result[duplicate] = {
        ...selected,
        sessionMetadata: {
          ...previous.sessionMetadata,
          ...message.sessionMetadata,
        },
      };
      ids.set(message.id, duplicate);
      continue;
    }
    ids.set(message.id, result.length);
    if (key) replies.set(key, result.length);
    if (textKey) turnReplies.set(textKey, result.length);
    result.push(message);
  }
  return result;
}
