import type { ConversationMessage } from "../contracts/conversationTypes";
import { getConversationMessageBody } from "./normalizeConversationMessage";

export function requestsSql(message: ConversationMessage): boolean {
  const text = getConversationMessageBody(message).join("\n");
  return (
    message.role === "user" &&
    /\b(?:sql|postgresql|mysql|query)\b/i.test(text) &&
    !/\b(?:no|without|hide|omit|do not show|don't show)\s+(?:the\s+)?sql\b/i.test(
      text,
    ) &&
    (/\b(?:show|send|give|provide|write|generate|display|include|return|view|see|share|output)\b[\s\S]*\b(?:sql|postgresql|mysql|query)\b/i.test(
      text,
    ) ||
      /\bsql\s*(?:query|code)?\s*(?:please)?[?.!]*$/i.test(text.trim()))
  );
}

export function splitSqlReply(text: string) {
  const sql: string[] = [];
  const notes: string[] = [];
  const prose = text
    .replace(
      /```(?:sql|postgresql|mysql|tsql)\s*\n([\s\S]*?)```/gi,
      (_, code: string) => {
        sql.push(code.trim());
        notes.push(
          ...code
            .split("\n")
            .filter((line) => /^\s*--/.test(line))
            .map((line) => line.replace(/^\s*--\s?/, "")),
        );
        return "";
      },
    )
    .trim();
  return { prose: prose || notes.join("\n"), sql };
}

// A one-cell greeting is prose, not a business data table.
export function formatChatReply(text: string): string {
  return text
    .replace(
      /(?:^|\n)\s*\|\s*greeting\s*\|\s*\n\s*\|\s*:?-+:?\s*\|\s*\n\s*\|([^|\n]+)\|/gi,
      (_, greeting: string) => `\n${greeting.trim()}`,
    )
    .replace(/^#{1,6}[ \t]+SQL[ \t]*\(read-only\)[^\n]*$/gim, "")
    .replace(/^#{0,4}\s*Read-only SQL executed\s*$/gim, "")
    .replace(/^The following query was executed in read-only mode\.\s*$/gim, "")
    .trim();
}

export function getRecordedSql(message: ConversationMessage): string[] {
  const queries: string[] = [];
  for (const block of message.contentBlocks) {
    if (!Array.isArray(block.contents)) continue;
    for (const content of block.contents) {
      if (
        content?.type !== "tool_use" ||
        !content.tool_input ||
        typeof content.tool_input !== "object"
      )
        continue;
      for (const key of ["query", "sql", "sql_query", "statement"]) {
        const value = content.tool_input[key];
        if (
          typeof value === "string" &&
          /^\s*(?:--[^\n]*\n\s*)*(?:select|with|explain)\b/i.test(value)
        )
          queries.push(value.trim());
      }
    }
  }
  return [...new Set(queries)];
}

export function getRecordedResultPreview(message: ConversationMessage) {
  for (const block of message.contentBlocks) {
    if (!Array.isArray(block.contents)) continue;
    for (const content of block.contents) {
      if (content?.type !== "tool_use" || !/sql/i.test(content.name ?? ""))
        continue;
      const output = content.output;
      if (!output || typeof output !== "object" || Array.isArray(output))
        continue;
      const text = output.content;
      if (typeof text !== "string") continue;
      const lines = text.trim().split("\n");
      const columns = lines[0].trim().split(/\s+/);
      const rows = lines
        .slice(1)
        .filter((line) => /^\s*\d+\s/.test(line))
        .map((line) => line.trim().split(/\s+/).slice(1))
        .filter((cells) => cells.length === columns.length);
      if (rows.length)
        return { columns, rows, truncated: /\.\.\.|\[\d+ rows x/.test(text) };
    }
  }
  return undefined;
}
