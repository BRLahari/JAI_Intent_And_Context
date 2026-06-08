import type {
  WorkspaceRunMessageListResponse,
  WorkspaceRunMessageRead,
  WorkspaceRunStatus,
} from "@/controllers/API/queries/workspace";

export type WorkspaceConversationStreamEventType =
  | "message.created"
  | "message.delta"
  | "message.completed"
  | "workspace.error"
  | "run.status.updated";

export type WorkspaceConversationStreamEnvelope = {
  event?: WorkspaceConversationStreamEventType | string;
  type?: WorkspaceConversationStreamEventType | string;
  eventType?: WorkspaceConversationStreamEventType | string;
  run_id?: string;
  runId?: string;
  timestamp?: string;
  payload?: unknown;
  data?: unknown;
};

export type WorkspaceConversationStreamEvent = {
  type: WorkspaceConversationStreamEventType | string;
  data?: string;
  lastEventId?: string;
};

export type WorkspaceConversationStreamReduction = {
  type?: WorkspaceConversationStreamEventType;
  known: boolean;
  malformed: boolean;
  runId?: string;
  status?: WorkspaceRunStatus;
  error?: string;
  messages?: WorkspaceRunMessageListResponse;
};

const STREAM_EVENT_TYPES = new Set<string>([
  "message.created",
  "message.delta",
  "message.completed",
  "workspace.error",
  "run.status.updated",
]);

const asRecord = (value: unknown): Record<string, unknown> =>
  typeof value === "object" && value !== null
    ? (value as Record<string, unknown>)
    : {};

const asString = (value: unknown) =>
  typeof value === "string" && value.trim() ? value : undefined;

const asBoolean = (value: unknown) =>
  typeof value === "boolean" ? value : undefined;

const asStringArray = (value: unknown) =>
  Array.isArray(value) && value.every((item) => typeof item === "string")
    ? value
    : undefined;

const asRecordArray = (value: unknown) =>
  Array.isArray(value) &&
  value.every((item) => typeof item === "object" && item !== null)
    ? (value as Array<Record<string, unknown>>)
    : undefined;

const asWorkspaceRunStatus = (
  value: unknown,
): WorkspaceRunStatus | undefined =>
  value === "RUNNING" ||
  value === "PENDING" ||
  value === "COMPLETED" ||
  value === "FAILED" ||
  value === "BLOCKED"
    ? value
    : undefined;

const getCanonicalEventType = (
  candidate?: string,
): WorkspaceConversationStreamEventType | undefined =>
  candidate && STREAM_EVENT_TYPES.has(candidate)
    ? (candidate as WorkspaceConversationStreamEventType)
    : undefined;

const parseEnvelope = (event: WorkspaceConversationStreamEvent) => {
  if (!event.data) {
    return { envelope: {}, malformed: false };
  }

  try {
    return { envelope: asRecord(JSON.parse(event.data)), malformed: false };
  } catch {
    return { envelope: {}, malformed: true };
  }
};

const getPayloadRecord = (envelope: Record<string, unknown>) => {
  const nestedPayload = envelope.payload ?? envelope.data;
  const payload = asRecord(nestedPayload);
  return Object.keys(payload).length > 0 ? payload : envelope;
};

const getRunId = (
  payload: Record<string, unknown>,
  envelope: Record<string, unknown>,
) =>
  asString(payload.runId) ??
  asString(payload.run_id) ??
  asString(envelope.runId) ??
  asString(envelope.run_id);

const getStatus = (payload: Record<string, unknown>) =>
  asWorkspaceRunStatus(payload.status) ??
  asWorkspaceRunStatus(payload.runStatus) ??
  asWorkspaceRunStatus(payload.run_status);

const getMessagePayload = (payload: Record<string, unknown>) =>
  asRecord(payload.message ?? payload);

const getCompleteMessage = (
  payload: Record<string, unknown>,
): WorkspaceRunMessageRead | undefined => {
  const message = getMessagePayload(payload);
  const id = asString(message.id ?? message.messageId ?? message.message_id);
  const sessionId = asString(message.sessionId ?? message.session_id);
  const timestamp = asString(message.timestamp);
  const text = asString(message.text) ?? "";

  if (!id || !sessionId || !timestamp) {
    return undefined;
  }

  const sender = asString(message.sender) ?? "assistant";
  const senderName =
    asString(message.senderName ?? message.sender_name) ?? sender;

  return {
    id,
    flowId: asString(message.flowId ?? message.flow_id) ?? null,
    sessionId,
    timestamp,
    actor: asString(message.actor) ?? null,
    sender,
    senderName,
    text,
    files: asStringArray(message.files) ?? [],
    error: asBoolean(message.error) ?? false,
    edit: asBoolean(message.edit) ?? false,
    category: asString(message.category) ?? "message",
    contentBlocks:
      asRecordArray(message.contentBlocks ?? message.content_blocks) ?? [],
    sessionMetadata:
      Object.keys(asRecord(message.sessionMetadata ?? message.session_metadata))
        .length > 0
        ? asRecord(message.sessionMetadata ?? message.session_metadata)
        : null,
  };
};

const DELTA_KEYS = ["delta", "chunk", "token", "text"] as const;

const isStructuredJsonString = (value: string) => {
  const trimmedValue = value.trim();

  return (
    trimmedValue.startsWith("{") &&
    /"(?:event|data|payload)"\s*:/.test(trimmedValue)
  );
};

const getDelta = (payload: Record<string, unknown>) => {
  for (const key of DELTA_KEYS) {
    const value = payload[key];

    if (typeof value !== "string") {
      continue;
    }

    if (!value.trim()) {
      return "";
    }

    if (isStructuredJsonString(value)) {
      return undefined;
    }

    return value;
  }

  return undefined;
};

const normalizeRole = (message: WorkspaceRunMessageRead) => {
  const role = (message.actor ?? message.sender).trim().toLowerCase();

  return role === "human" ? "user" : role;
};

const isSameUserPromptMessage = (
  a: WorkspaceRunMessageRead,
  b: WorkspaceRunMessageRead,
) =>
  normalizeRole(a) === "user" &&
  normalizeRole(b) === "user" &&
  a.sessionId === b.sessionId &&
  a.text.trim() === b.text.trim();

const getMessageId = (payload: Record<string, unknown>, runId?: string) =>
  asString(payload.messageId ?? payload.message_id ?? payload.id) ??
  (runId ? `streaming-assistant-${runId}` : undefined);

const getErrorText = (payload: Record<string, unknown>) =>
  asString(payload.error) ??
  asString(payload.message) ??
  asString(payload.detail) ??
  "Workspace run stream failed.";

const makePartialAssistantMessage = ({
  messageId,
  runId,
  chunk,
  payload,
}: {
  messageId: string;
  runId?: string;
  chunk: string;
  payload: Record<string, unknown>;
}): WorkspaceRunMessageRead => ({
  id: messageId,
  flowId: null,
  sessionId:
    asString(payload.sessionId ?? payload.session_id) ?? runId ?? messageId,
  timestamp: asString(payload.timestamp) ?? new Date().toISOString(),
  actor: "assistant",
  sender: "assistant",
  senderName:
    asString(payload.senderName ?? payload.sender_name) ?? "assistant",
  text: chunk,
  files: [],
  error: false,
  edit: false,
  category: "message",
  contentBlocks: [],
  sessionMetadata: null,
  streaming: true,
  clientOnly: true,
});

const makeErrorMessage = ({
  runId,
  error,
  payload,
}: {
  runId?: string;
  error: string;
  payload: Record<string, unknown>;
}): WorkspaceRunMessageRead => ({
  id:
    asString(payload.id ?? payload.messageId ?? payload.message_id) ??
    `workspace-error-${runId ?? "unknown"}`,
  flowId: null,
  sessionId: asString(payload.sessionId ?? payload.session_id) ?? runId ?? "",
  timestamp: asString(payload.timestamp) ?? new Date().toISOString(),
  actor: "assistant",
  sender: "assistant",
  senderName: "assistant",
  text: error,
  files: [],
  error: true,
  edit: false,
  category: "error",
  contentBlocks: [],
  sessionMetadata: null,
  clientOnly: true,
});

const upsertMessageById = (
  messages: WorkspaceRunMessageRead[],
  message: WorkspaceRunMessageRead,
) => {
  const existingIndex = messages.findIndex((item) => item.id === message.id);

  if (existingIndex === -1) {
    return [...messages, message];
  }

  return messages.map((item, index) =>
    index === existingIndex ? { ...item, ...message } : item,
  );
};

const applyCreatedMessage = (
  currentMessages: WorkspaceRunMessageListResponse,
  payload: Record<string, unknown>,
) => {
  const message = getCompleteMessage(payload);

  if (!message) {
    return currentMessages;
  }

  const hasMessageWithSameId = currentMessages.items.some(
    (item) => item.id === message.id,
  );

  if (
    !hasMessageWithSameId &&
    normalizeRole(message) === "user" &&
    currentMessages.items.some((item) => isSameUserPromptMessage(item, message))
  ) {
    return currentMessages;
  }

  return {
    ...currentMessages,
    items: upsertMessageById(currentMessages.items, message),
  };
};

const applyDeltaMessage = (
  currentMessages: WorkspaceRunMessageListResponse,
  payload: Record<string, unknown>,
  runId?: string,
) => {
  const chunk = getDelta(payload);

  if (!chunk) {
    return currentMessages;
  }

  const messageId = getMessageId(payload, runId);

  if (!messageId) {
    return currentMessages;
  }

  const existingIndex = currentMessages.items.findIndex(
    (message) => message.id === messageId,
  );

  if (existingIndex === -1) {
    return {
      ...currentMessages,
      items: [
        ...currentMessages.items,
        makePartialAssistantMessage({ messageId, runId, chunk, payload }),
      ],
    };
  }

  return {
    ...currentMessages,
    items: currentMessages.items.map((message, index) => {
      if (index !== existingIndex) {
        return message;
      }

      return {
        ...message,
        text: `${message.text}${chunk}`,
        streaming: true,
        clientOnly: true,
      };
    }),
  };
};

const applyCompletedMessage = (
  currentMessages: WorkspaceRunMessageListResponse,
  payload: Record<string, unknown>,
) => {
  const message = getCompleteMessage(payload);

  if (!message) {
    return currentMessages;
  }

  const existingIndex = currentMessages.items.findIndex(
    (item) => item.id === message.id,
  );

  if (existingIndex === -1) {
    return {
      ...currentMessages,
      items: [...currentMessages.items, message],
    };
  }

  return {
    ...currentMessages,
    items: currentMessages.items.map((item, index) =>
      index === existingIndex ? message : item,
    ),
  };
};

const applyErrorMessage = (
  currentMessages: WorkspaceRunMessageListResponse,
  payload: Record<string, unknown>,
  runId?: string,
) => {
  const error = getErrorText(payload);
  const message = makeErrorMessage({ runId, error, payload });

  return {
    ...currentMessages,
    items: upsertMessageById(currentMessages.items, message),
  };
};

export const reduceWorkspaceConversationStreamEvent = (
  currentMessages: WorkspaceRunMessageListResponse | undefined,
  event: WorkspaceConversationStreamEvent,
): WorkspaceConversationStreamReduction => {
  const parsed = parseEnvelope(event);
  const envelope = parsed.envelope;
  const payload = getPayloadRecord(envelope);
  const type =
    getCanonicalEventType(event.type) ??
    getCanonicalEventType(
      asString(envelope.event) ??
        asString(envelope.type) ??
        asString(envelope.eventType),
    );
  const runId = getRunId(payload, envelope);
  const base = {
    type,
    known: !!type,
    malformed: parsed.malformed,
    runId,
  };

  if (!type || parsed.malformed) {
    return base;
  }

  if (type === "run.status.updated") {
    return {
      ...base,
      status: getStatus(payload),
    };
  }

  if (type === "workspace.error" && !currentMessages) {
    return {
      ...base,
      error: getErrorText(payload),
    };
  }

  if (!currentMessages) {
    return base;
  }

  switch (type) {
    case "message.created":
      return {
        ...base,
        messages: applyCreatedMessage(currentMessages, payload),
      };
    case "message.delta":
      return {
        ...base,
        messages: applyDeltaMessage(currentMessages, payload, runId),
      };
    case "message.completed":
      return {
        ...base,
        messages: applyCompletedMessage(currentMessages, payload),
      };
    case "workspace.error": {
      const error = getErrorText(payload);
      return {
        ...base,
        error,
        messages: applyErrorMessage(currentMessages, payload, runId),
      };
    }
  }
};

export const applyWorkspaceConversationStreamEvent = (
  currentMessages: WorkspaceRunMessageListResponse | undefined,
  event: WorkspaceConversationStreamEvent,
) => reduceWorkspaceConversationStreamEvent(currentMessages, event).messages;
