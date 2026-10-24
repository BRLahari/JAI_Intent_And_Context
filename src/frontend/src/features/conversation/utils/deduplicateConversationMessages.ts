import type { ConversationMessage } from "../contracts/conversationTypes";

/** Replayed events and multiple output nodes can report the same final reply. */
export function deduplicateConversationMessages(
  messages: ConversationMessage[],
) {
  const result: ConversationMessage[] = [];
  const ids = new Map<string, number>();
  const replies = new Map<string, number>();
  for (const message of messages) {
    const existingId = ids.get(message.id);
    if (existingId !== undefined) {
      const previous = result[existingId];
      // A late partial replay must never replace a completed response.
      if (!message.streaming || previous.streaming)
        result[existingId] = message;
      continue;
    }
    if (message.role === "user") replies.clear();
    const execution = message.sessionMetadata?.graph_run_id ?? message.runId;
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
    const duplicate = key ? replies.get(key) : undefined;
    if (duplicate !== undefined) {
      const previous = result[duplicate];
      // Prefer the richer final record (for example structured chart evidence).
      if (message.contentBlocks.length > previous.contentBlocks.length)
        result[duplicate] = message;
      ids.set(message.id, duplicate);
      continue;
    }
    ids.set(message.id, result.length);
    if (key) replies.set(key, result.length);
    result.push(message);
  }
  return result;
}
