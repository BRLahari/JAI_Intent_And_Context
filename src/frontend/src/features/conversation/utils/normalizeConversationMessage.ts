import { parseDataPresentation } from "../visualizations/presentation";
import type {
  ConversationContentBlock,
  ConversationMessage,
  ConversationRole,
} from "../contracts/conversationTypes";
import { normalizeConversationFiles } from "./normalizeConversationFiles";

type LegacyConversationMessage = Record<string, unknown>;

const USER_ROLE_NAMES = new Set(["user", "human", "you"]);
const ASSISTANT_ROLE_NAMES = new Set([
  "machine",
  "ai",
  "assistant",
  "bot",
  "agent",
]);
const TOOL_ROLE_NAMES = new Set(["tool", "function"]);
const SYSTEM_ROLE_NAMES = new Set(["system"]);

const RENDERABLE_CONVERSATION_BLOCK_TYPES = new Set([
  "markdown",
  "plain text",
  "plaintext",
  "text",
]);

const NON_RENDERABLE_MESSAGE_CATEGORIES = new Set([
  "tool",
  "status",
  "debug",
  "trace",
]);
const NON_RENDERABLE_MESSAGE_ROLES = new Set([
  "tool",
  "status",
  "debug",
  "trace",
]);
const CONTROL_PAYLOAD_KEYS = [
  "title",
  "contents",
  "tool",
  "trace",
  "payload",
  "event",
  "data",
  "steps",
  "status",
  "properties",
] as const;
const CONVERSATION_TEXT_BLOCK_FIELDS = ["text", "content", "message"] as const;

const readString = (record: LegacyConversationMessage, keys: string[]) => {
  for (const key of keys) {
    const value = record[key];

    if (typeof value === "string") {
      return value;
    }
  }

  return undefined;
};

const readBoolean = (record: LegacyConversationMessage, key: string) =>
  typeof record[key] === "boolean" ? record[key] : undefined;

const readRecord = (value: unknown) =>
  value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : undefined;

const normalizeControlValue = (value?: string | null) =>
  value
    ?.trim()
    .replace(/[\s_-]+/g, " ")
    .toLowerCase() ?? "";

const exactRoleToken = (value?: string | null) => normalizeControlValue(value);

export function normalizeRenderableMarkdownWhitespace(value: string) {
  return value.replace(/([^\n])(```[a-zA-Z0-9_-]+)/g, "$1\n\n$2");
}

export function normalizeConversationRole(
  messageOrRole: LegacyConversationMessage | string | null | undefined,
): ConversationRole {
  const roleCandidates =
    typeof messageOrRole === "string" || messageOrRole == null
      ? [messageOrRole]
      : [
          messageOrRole.role,
          messageOrRole.actor,
          messageOrRole.sender,
          messageOrRole.sender_name,
          messageOrRole.senderName,
        ];

  for (const candidate of roleCandidates) {
    if (typeof candidate !== "string") {
      continue;
    }

    const normalizedCandidate = exactRoleToken(candidate);

    if (USER_ROLE_NAMES.has(normalizedCandidate)) {
      return "user";
    }

    if (ASSISTANT_ROLE_NAMES.has(normalizedCandidate)) {
      return "assistant";
    }

    if (TOOL_ROLE_NAMES.has(normalizedCandidate)) {
      return "tool";
    }

    if (SYSTEM_ROLE_NAMES.has(normalizedCandidate)) {
      return "system";
    }
  }

  return "unknown";
}

function isJsonObjectOrArrayString(value: string) {
  try {
    const parsedValue = JSON.parse(value);

    return typeof parsedValue === "object" && parsedValue !== null;
  } catch {
    return false;
  }
}

function isJsonLikeString(value: string) {
  return (
    (value.startsWith("{") && value.includes("}")) ||
    (value.startsWith("[") && value.includes("]"))
  );
}

function hasControlPayloadKey(value: string) {
  return CONTROL_PAYLOAD_KEYS.some((key) =>
    new RegExp(`(?:["']?${key}["']?\\s*:)`, "i").test(value),
  );
}

export function getSafeConversationText(value?: string | null) {
  const trimmedValue = value?.trim();

  if (!trimmedValue) {
    return undefined;
  }

  if (trimmedValue.includes("```")) {
    return normalizeRenderableMarkdownWhitespace(value ?? trimmedValue);
  }

  if (isJsonObjectOrArrayString(trimmedValue)) {
    return undefined;
  }

  if (isJsonLikeString(trimmedValue) && hasControlPayloadKey(trimmedValue)) {
    return undefined;
  }

  return value ?? undefined;
}

export function normalizeConversationBlockType(blockType: string) {
  return blockType
    .trim()
    .toLowerCase()
    .replace(/[\s_-]+/g, " ");
}

export function isRenderableConversationBlock(block: Record<string, unknown>) {
  const blockType = block.type;

  return (
    typeof blockType === "string" &&
    RENDERABLE_CONVERSATION_BLOCK_TYPES.has(
      normalizeConversationBlockType(blockType),
    )
  );
}

export function getConversationBlockText(block: Record<string, unknown>) {
  if (!isRenderableConversationBlock(block)) {
    return [];
  }

  return CONVERSATION_TEXT_BLOCK_FIELDS.map((field) => {
    const value = block[field];

    return typeof value === "string"
      ? getSafeConversationText(value)
      : undefined;
  }).filter((value): value is string => value !== undefined);
}

const NON_CONVERSATION_BLOCK_MARKERS = new Set([
  "agent steps",
  "agent step",
  "agent_steps",
  "tool use",
  "tool_use",
  "tools",
  "tool",
  "trace",
  "status",
  "debug",
]);

const hasRenderableToolUseBlock = (
  contentBlocks: ConversationContentBlock[] | undefined,
) =>
  Array.isArray(contentBlocks) &&
  contentBlocks.some((block) => {
    const contents = readRecord(block)?.contents;

    return (
      Array.isArray(contents) &&
      contents.some((content) => readRecord(content)?.type === "tool_use")
    );
  });

const hasNonConversationContentBlockMarker = (
  contentBlocks: ConversationContentBlock[] | undefined,
) =>
  Array.isArray(contentBlocks) &&
  contentBlocks.some((block) => {
    const record = readRecord(block);
    const blockType =
      typeof record?.type === "string"
        ? normalizeControlValue(record.type)
        : "";
    const blockTitle =
      typeof record?.title === "string"
        ? normalizeControlValue(record.title)
        : "";

    if (
      NON_CONVERSATION_BLOCK_MARKERS.has(blockType) ||
      NON_CONVERSATION_BLOCK_MARKERS.has(blockTitle)
    ) {
      return true;
    }

    const contents = record?.contents;
    return (
      Array.isArray(contents) &&
      contents.some((content) => {
        const contentRecord = readRecord(content);
        const contentType =
          typeof contentRecord?.type === "string"
            ? normalizeControlValue(contentRecord.type)
            : "";
        const header = readRecord(contentRecord?.header);
        const headerTitle =
          typeof header?.title === "string"
            ? normalizeControlValue(header.title)
            : "";

        return (
          NON_CONVERSATION_BLOCK_MARKERS.has(contentType) ||
          NON_CONVERSATION_BLOCK_MARKERS.has(headerTitle)
        );
      })
    );
  });

export function getConversationMessageBody(
  message: Pick<ConversationMessage, "text" | "contentBlocks">,
) {
  const text = getSafeConversationText(message.text);

  if (text) {
    return [text];
  }

  return message.contentBlocks.flatMap((block) =>
    getConversationBlockText(block as Record<string, unknown>),
  );
}

export function isRenderableConversationMessage(
  message: Pick<
    ConversationMessage,
    | "category"
    | "contentBlocks"
    | "error"
    | "files"
    | "role"
    | "senderName"
    | "streaming"
    | "text"
  >,
) {
  if (
    NON_RENDERABLE_MESSAGE_CATEGORIES.has(
      normalizeControlValue(message.category),
    ) ||
    NON_RENDERABLE_MESSAGE_ROLES.has(
      normalizeControlValue(message.senderName),
    ) ||
    NON_RENDERABLE_MESSAGE_ROLES.has(message.role)
  ) {
    return false;
  }

  const messageBody = getConversationMessageBody(message);

  if (messageBody.length > 0) {
    return true;
  }

  if (message.streaming === true || message.error === true) {
    return true;
  }

  if ((message.files?.length ?? 0) > 0) {
    return true;
  }

  if (
    message.role === "assistant" &&
    message.contentBlocks.some((block) => !!parseDataPresentation(block))
  )
    return true;

  const hasToolUseBlock = hasRenderableToolUseBlock(message.contentBlocks);

  if (
    message.role === "assistant" &&
    hasNonConversationContentBlockMarker(message.contentBlocks) &&
    !hasToolUseBlock
  ) {
    return false;
  }

  return hasToolUseBlock;
}

export function formatConversationTimestamp(timestamp?: string | null) {
  if (!timestamp) {
    return undefined;
  }

  const isoDateMatch = timestamp.match(/^(\d{4})-(\d{2})-(\d{2})T/);
  const parsedTimestamp = new Date(timestamp);

  if (Number.isNaN(parsedTimestamp.getTime())) {
    return timestamp;
  }

  if (isoDateMatch) {
    const [, year, month, day] = isoDateMatch;
    if (
      parsedTimestamp.getUTCFullYear() !== Number(year) ||
      parsedTimestamp.getUTCMonth() + 1 !== Number(month) ||
      parsedTimestamp.getUTCDate() !== Number(day)
    ) {
      return timestamp;
    }
  }

  const pad = (value: number) => String(value).padStart(2, "0");

  return `${parsedTimestamp.getFullYear()}-${pad(
    parsedTimestamp.getMonth() + 1,
  )}-${pad(parsedTimestamp.getDate())} ${pad(parsedTimestamp.getHours())}:${pad(
    parsedTimestamp.getMinutes(),
  )}:${pad(parsedTimestamp.getSeconds())}`;
}

export function normalizeContentBlocks(
  contentBlocks: unknown,
): ConversationContentBlock[] {
  if (!Array.isArray(contentBlocks)) {
    return [];
  }

  return contentBlocks.filter(
    (block): block is ConversationContentBlock =>
      Boolean(block) && typeof block === "object" && !Array.isArray(block),
  );
}

export function normalizeConversationMessage(
  message: LegacyConversationMessage,
): ConversationMessage {
  const role = normalizeConversationRole(message);
  const senderName =
    readString(message, [
      "sender_name",
      "senderName",
      "sender",
      "actor",
      "role",
    ]) ?? "";
  const sessionId = readString(message, ["session_id", "sessionId"]) ?? "";
  const id = readString(message, ["id"]) ?? sessionId ?? "message";
  const flowId = readString(message, ["flow_id", "flowId"]);
  const runId = readString(message, ["run_id", "runId"]);
  const timestamp = readString(message, ["timestamp"]);
  const category = readString(message, ["category"]);
  const properties = readRecord(message.properties);
  const sessionMetadata =
    readRecord(message.session_metadata) ?? readRecord(message.sessionMetadata);

  return {
    id,
    ...(flowId !== undefined ? { flowId } : {}),
    sessionId,
    ...(runId ? { runId } : {}),
    role,
    senderName,
    text: readString(message, ["text"]) ?? "",
    files: normalizeConversationFiles(message.files),
    contentBlocks: normalizeContentBlocks(
      message.content_blocks ?? message.contentBlocks,
    ),
    ...(timestamp ? { timestamp } : {}),
    ...(readBoolean(message, "error") !== undefined
      ? { error: readBoolean(message, "error") }
      : {}),
    ...(readBoolean(message, "edit") !== undefined
      ? { edit: readBoolean(message, "edit") }
      : {}),
    ...(readBoolean(message, "streaming") !== undefined
      ? { streaming: readBoolean(message, "streaming") }
      : {}),
    ...(category ? { category } : {}),
    ...(properties ? { properties } : {}),
    ...(sessionMetadata ? { sessionMetadata } : {}),
  };
}

export function normalizeConversationMessages(
  messages: LegacyConversationMessage[],
): ConversationMessage[] {
  return messages.map(normalizeConversationMessage);
}
