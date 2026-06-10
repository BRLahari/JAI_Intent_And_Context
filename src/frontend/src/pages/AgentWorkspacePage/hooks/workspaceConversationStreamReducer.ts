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
  ignored?: boolean;
  runId?: string;
  status?: WorkspaceRunStatus;
  error?: string;
  messages?: WorkspaceRunMessageListResponse;
};

type NormalizedWorkspaceConversationStreamEvent =
  | {
      kind: "message.delta";
      known: true;
      malformed: false;
      runId?: string;
      messageId: string;
      delta: string;
      payload: Record<string, unknown>;
    }
  | {
      kind: "message.created" | "message.completed";
      known: true;
      malformed: false;
      runId?: string;
      message: WorkspaceRunMessageRead;
      payload: Record<string, unknown>;
    }
  | {
      kind: "workspace.error";
      known: true;
      malformed: false;
      runId?: string;
      error: string;
      payload: Record<string, unknown>;
    }
  | {
      kind: "ignored";
      known: boolean;
      malformed: boolean;
      runId?: string;
      type?: WorkspaceConversationStreamEventType;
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

const CONTROL_DELTA_KEYS = [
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

const isJsonObjectOrArrayString = (value: string) => {
  try {
    const parsedValue = JSON.parse(value);

    return typeof parsedValue === "object" && parsedValue !== null;
  } catch {
    return false;
  }
};

const isJsonLikeString = (value: string) =>
  (value.startsWith("{") && value.includes("}")) ||
  (value.startsWith("[") && value.includes("]"));

const hasControlDeltaKey = (value: string) =>
  CONTROL_DELTA_KEYS.some((key) =>
    new RegExp(`(?:["']?${key}["']?\\s*:)`, "i").test(value),
  );

const NON_RENDERABLE_MESSAGE_CATEGORIES = new Set([
  "tool",
  "status",
  "debug",
  "trace",
]);

const NON_RENDERABLE_MESSAGE_AUTHOR_ROLES = new Set([
  "tool",
  "status",
  "debug",
  "trace",
]);

const RENDERABLE_ASSISTANT_ROLE_ALIASES = new Set([
  "assistant",
  "agent",
  "ai",
  "bot",
  "machine",
]);

const STRUCTURED_CONTENT_BLOCK_TYPES = new Set([
  "agent_steps",
  "agent-steps",
  "tool",
  "status",
  "debug",
  "trace",
]);

const CONTROL_EVENT_TYPES = new Set([
  "status",
  "debug",
  "trace",
  "build",
  "build.start",
  "build.started",
  "build.end",
  "build.completed",
  "build.error",
  "tool",
  "tool.started",
  "tool.completed",
]);

const hasNonRenderableCategory = (message: WorkspaceRunMessageRead) => {
  const category = normalizeComparableString(message.category);

  return NON_RENDERABLE_MESSAGE_CATEGORIES.has(category);
};

const hasNonRenderableAuthorRole = (message: WorkspaceRunMessageRead) =>
  getPromptAuthorValues(message).some((value) =>
    NON_RENDERABLE_MESSAGE_AUTHOR_ROLES.has(normalizeRoleValue(value)),
  );

const isAssistantConversationMessage = (message: WorkspaceRunMessageRead) =>
  getPromptAuthorValues(message).some((value) =>
    RENDERABLE_ASSISTANT_ROLE_ALIASES.has(normalizeRoleValue(value)),
  );

const hasStructuredOnlyContentBlocks = (message: WorkspaceRunMessageRead) =>
  !message.text.trim() && message.contentBlocks.length > 0;

const hasNonRenderableContentBlock = (message: WorkspaceRunMessageRead) =>
  message.contentBlocks.some((block) => {
    const type = normalizeComparableString(asString(block.type));
    const title = normalizeComparableString(asString(block.title));

    return (
      STRUCTURED_CONTENT_BLOCK_TYPES.has(type) ||
      STRUCTURED_CONTENT_BLOCK_TYPES.has(title.replace(/\s+/g, "_")) ||
      title === "agent steps"
    );
  });

const hasRenderableText = (message: WorkspaceRunMessageRead) => {
  const trimmedText = message.text.trim();

  if (!trimmedText) {
    return false;
  }

  if (isJsonObjectOrArrayString(trimmedText)) {
    return false;
  }

  if (isJsonLikeString(trimmedText) && hasControlDeltaKey(trimmedText)) {
    return false;
  }

  return true;
};

const isExplicitSafeErrorMessage = (message: WorkspaceRunMessageRead) =>
  (message.error || normalizeComparableString(message.category) === "error") &&
  hasRenderableText(message);

export const isRenderableConversationMessage = (
  message: WorkspaceRunMessageRead,
) => {
  if (isExplicitSafeErrorMessage(message)) {
    return true;
  }

  if (
    hasNonRenderableCategory(message) ||
    hasNonRenderableAuthorRole(message)
  ) {
    return false;
  }

  if (hasStructuredOnlyContentBlocks(message)) {
    return false;
  }

  if (hasNonRenderableContentBlock(message)) {
    return false;
  }

  if (!hasRenderableText(message)) {
    return false;
  }

  return (
    isUserPromptMessage(message) ||
    isAssistantConversationMessage(message) ||
    !hasNonUserPromptRole(message)
  );
};

export const extractRenderableDelta = (payload: Record<string, unknown>) => {
  for (const key of DELTA_KEYS) {
    const value = payload[key];

    if (value === undefined || value === null) {
      continue;
    }

    if (typeof value !== "string") {
      return undefined;
    }

    const trimmedValue = value.trim();

    if (!trimmedValue) {
      return undefined;
    }

    if (isJsonObjectOrArrayString(trimmedValue)) {
      return undefined;
    }

    if (isJsonLikeString(trimmedValue) && hasControlDeltaKey(trimmedValue)) {
      return undefined;
    }

    return value;
  }

  return undefined;
};

const USER_PROMPT_ROLE_ALIASES = new Set(["user", "human", "you"]);
const NON_USER_PROMPT_ROLE_ALIASES = new Set([
  "assistant",
  "agent",
  "ai",
  "bot",
  "machine",
  "tool",
]);
const DEFAULT_USER_PROMPT_TIMESTAMP_TOLERANCE_MS = 5 * 60 * 1000;
const RUN_ID_KEYS = [
  "runId",
  "run_id",
  "workspaceRunId",
  "workspace_run_id",
] as const;
const CLIENT_CORRELATION_ID_KEYS = [
  "clientCorrelationId",
  "client_correlation_id",
  "correlationId",
  "correlation_id",
  "clientMessageId",
  "client_message_id",
  "requestId",
  "request_id",
] as const;

export type UserPromptIdentityContext = {
  payload?: Record<string, unknown>;
  runId?: string;
  timestampToleranceMs?: number;
};

const normalizeComparableString = (value?: string | null) =>
  value?.trim().replace(/\s+/g, " ").toLowerCase() ?? "";

const normalizePromptText = (value: string) =>
  value.trim().replace(/\s+/g, " ");

const normalizeRoleValue = (value?: string | null) => {
  const normalizedValue = normalizeComparableString(value);

  return USER_PROMPT_ROLE_ALIASES.has(normalizedValue)
    ? "user"
    : normalizedValue;
};

const getPromptAuthorValues = (message: WorkspaceRunMessageRead) => [
  message.actor,
  message.sender,
  message.senderName,
];

const hasNonUserPromptRole = (message: WorkspaceRunMessageRead) =>
  getPromptAuthorValues(message).some((value) => {
    const normalizedValue = normalizeRoleValue(value);

    return NON_USER_PROMPT_ROLE_ALIASES.has(normalizedValue);
  });

const isUserPromptMessage = (message: WorkspaceRunMessageRead) =>
  getPromptAuthorValues(message).some(
    (value) => normalizeRoleValue(value) === "user",
  );

const isUserPromptCandidate = (message: WorkspaceRunMessageRead) =>
  isUserPromptMessage(message) || !hasNonUserPromptRole(message);

const getPromptAuthorDisplayValues = (message: WorkspaceRunMessageRead) =>
  [message.sender, message.senderName]
    .map(normalizeComparableString)
    .filter(Boolean);

const haveMatchingPromptAuthorDisplayName = (
  existingMessage: WorkspaceRunMessageRead,
  serverMessage: WorkspaceRunMessageRead,
) => {
  const serverAuthorDisplayValues = new Set(
    getPromptAuthorDisplayValues(serverMessage),
  );

  return getPromptAuthorDisplayValues(existingMessage).some((value) =>
    serverAuthorDisplayValues.has(value),
  );
};

const haveUserPromptEquivalentAuthors = (
  existingMessage: WorkspaceRunMessageRead,
  serverMessage: WorkspaceRunMessageRead,
) => {
  const existingIsUserPrompt = isUserPromptMessage(existingMessage);
  const serverIsUserPrompt = isUserPromptMessage(serverMessage);

  if (existingIsUserPrompt && serverIsUserPrompt) {
    return true;
  }

  if (existingIsUserPrompt) {
    return isUserPromptCandidate(serverMessage);
  }

  if (serverIsUserPrompt) {
    return isUserPromptCandidate(existingMessage);
  }

  return (
    isUserPromptCandidate(existingMessage) &&
    isUserPromptCandidate(serverMessage) &&
    haveMatchingPromptAuthorDisplayName(existingMessage, serverMessage)
  );
};

const getNestedString = (
  record: Record<string, unknown>,
  keys: readonly string[],
): string | undefined => {
  for (const key of keys) {
    const value = asString(record[key]);

    if (value) {
      return value;
    }
  }

  return undefined;
};

const getMessageMetadata = (message: WorkspaceRunMessageRead) =>
  asRecord(message.sessionMetadata);

const getPayloadMessageRecord = (payload?: Record<string, unknown>) =>
  payload ? getMessagePayload(payload) : {};

const getRunIdFromMessage = (message: WorkspaceRunMessageRead) =>
  getNestedString(getMessageMetadata(message), RUN_ID_KEYS);

const getRunIdFromPayload = (payload?: Record<string, unknown>) =>
  payload
    ? (getNestedString(getPayloadMessageRecord(payload), RUN_ID_KEYS) ??
      getNestedString(payload, RUN_ID_KEYS))
    : undefined;

const getClientCorrelationIdFromMessage = (message: WorkspaceRunMessageRead) =>
  getNestedString(getMessageMetadata(message), CLIENT_CORRELATION_ID_KEYS);

const getClientCorrelationIdFromPayload = (
  payload?: Record<string, unknown>,
) =>
  payload
    ? (getNestedString(
        getPayloadMessageRecord(payload),
        CLIENT_CORRELATION_ID_KEYS,
      ) ?? getNestedString(payload, CLIENT_CORRELATION_ID_KEYS))
    : undefined;

const timestampsAreWithinTolerance = (
  a: WorkspaceRunMessageRead,
  b: WorkspaceRunMessageRead,
  timestampToleranceMs: number,
) => {
  const firstTimestamp = Date.parse(a.timestamp);
  const secondTimestamp = Date.parse(b.timestamp);

  if (Number.isNaN(firstTimestamp) || Number.isNaN(secondTimestamp)) {
    return true;
  }

  return Math.abs(firstTimestamp - secondTimestamp) <= timestampToleranceMs;
};

export const isSameUserPromptIdentity = (
  existingMessage: WorkspaceRunMessageRead,
  serverMessage: WorkspaceRunMessageRead,
  context: UserPromptIdentityContext = {},
) => {
  if (!haveUserPromptEquivalentAuthors(existingMessage, serverMessage)) {
    return false;
  }

  const existingRunId = getRunIdFromMessage(existingMessage);
  const serverRunId =
    getRunIdFromMessage(serverMessage) ??
    getRunIdFromPayload(context.payload) ??
    context.runId;

  if (existingRunId && serverRunId && existingRunId !== serverRunId) {
    return false;
  }

  if (existingMessage.sessionId !== serverMessage.sessionId) {
    return false;
  }

  const existingCorrelationId =
    getClientCorrelationIdFromMessage(existingMessage);
  const serverCorrelationId =
    getClientCorrelationIdFromMessage(serverMessage) ??
    getClientCorrelationIdFromPayload(context.payload);

  if (
    existingCorrelationId &&
    serverCorrelationId &&
    existingCorrelationId !== serverCorrelationId
  ) {
    return false;
  }

  if (
    normalizePromptText(existingMessage.text) !==
    normalizePromptText(serverMessage.text)
  ) {
    return false;
  }

  return timestampsAreWithinTolerance(
    existingMessage,
    serverMessage,
    context.timestampToleranceMs ?? DEFAULT_USER_PROMPT_TIMESTAMP_TOLERANCE_MS,
  );
};

export const reconcileClientOnlyUserPromptMessages = (
  currentMessages: WorkspaceRunMessageListResponse,
  context: UserPromptIdentityContext = {},
): WorkspaceRunMessageListResponse => {
  const persistedUserMessages = currentMessages.items.filter(
    (message) => !message.clientOnly && isUserPromptCandidate(message),
  );

  if (persistedUserMessages.length === 0) {
    return currentMessages;
  }

  const clientOnlyToPersistedMessage = new Map<
    string,
    WorkspaceRunMessageRead
  >();
  const matchedPersistedMessageIds = new Set<string>();

  for (const message of currentMessages.items) {
    if (!message.clientOnly || !isUserPromptMessage(message)) {
      continue;
    }

    const matchingPersistedMessage = persistedUserMessages.find(
      (persistedMessage) =>
        !matchedPersistedMessageIds.has(persistedMessage.id) &&
        isSameUserPromptIdentity(message, persistedMessage, context),
    );

    if (matchingPersistedMessage) {
      clientOnlyToPersistedMessage.set(message.id, matchingPersistedMessage);
      matchedPersistedMessageIds.add(matchingPersistedMessage.id);
    }
  }

  if (clientOnlyToPersistedMessage.size === 0) {
    return currentMessages;
  }

  const insertedPersistedMessageIds = new Set<string>();
  const reconciledItems = currentMessages.items.flatMap((message) => {
    const replacementMessage = clientOnlyToPersistedMessage.get(message.id);

    if (replacementMessage) {
      if (insertedPersistedMessageIds.has(replacementMessage.id)) {
        return [];
      }

      insertedPersistedMessageIds.add(replacementMessage.id);
      return [replacementMessage];
    }

    if (matchedPersistedMessageIds.has(message.id)) {
      if (insertedPersistedMessageIds.has(message.id)) {
        return [];
      }

      insertedPersistedMessageIds.add(message.id);
    }

    return [message];
  });

  return {
    ...currentMessages,
    items: reconciledItems,
  };
};

const getMessageId = (payload: Record<string, unknown>, runId?: string) =>
  asString(payload.messageId ?? payload.message_id ?? payload.id) ??
  (runId ? `streaming-assistant-${runId}` : undefined);

const asSafeRenderableString = (value: unknown) => {
  const stringValue = asString(value);

  if (!stringValue) {
    return undefined;
  }

  const trimmedValue = stringValue.trim();

  if (isJsonObjectOrArrayString(trimmedValue)) {
    return undefined;
  }

  if (isJsonLikeString(trimmedValue) && hasControlDeltaKey(trimmedValue)) {
    return undefined;
  }

  return stringValue;
};

const getErrorText = (payload: Record<string, unknown>) =>
  asSafeRenderableString(payload.error) ??
  asSafeRenderableString(payload.message) ??
  asSafeRenderableString(payload.detail) ??
  "Workspace run stream failed.";

const getEnvelopeEventType = (
  event: WorkspaceConversationStreamEvent,
  envelope: Record<string, unknown>,
) =>
  getCanonicalEventType(event.type) ??
  getCanonicalEventType(
    asString(envelope.event) ??
      asString(envelope.type) ??
      asString(envelope.eventType),
  );

const hasKnownControlEventType = (
  event: WorkspaceConversationStreamEvent,
  envelope: Record<string, unknown>,
) => {
  const rawType =
    asString(event.type) ??
    asString(envelope.event) ??
    asString(envelope.type) ??
    asString(envelope.eventType);

  return rawType ? CONTROL_EVENT_TYPES.has(rawType) : false;
};

const isStructuredControlRecord = (record: Record<string, unknown>) => {
  const category = normalizeComparableString(asString(record.category));
  const type = normalizeComparableString(asString(record.type));
  const eventType = normalizeComparableString(asString(record.event));
  const title = normalizeComparableString(asString(record.title));

  return (
    NON_RENDERABLE_MESSAGE_CATEGORIES.has(category) ||
    CONTROL_EVENT_TYPES.has(type) ||
    CONTROL_EVENT_TYPES.has(eventType) ||
    STRUCTURED_CONTENT_BLOCK_TYPES.has(type) ||
    STRUCTURED_CONTENT_BLOCK_TYPES.has(title.replace(/\s+/g, "_")) ||
    title === "agent steps"
  );
};

const isJsonControlPayload = (payload: Record<string, unknown>) => {
  if (isStructuredControlRecord(payload)) {
    return true;
  }

  const message = asRecord(payload.message);

  if (Object.keys(message).length > 0 && isStructuredControlRecord(message)) {
    return true;
  }

  const text = asString(payload.delta) ?? asString(payload.text);

  return text ? isJsonLikeString(text) && hasControlDeltaKey(text) : false;
};

export const normalizeWorkspaceStreamEnvelope = (
  event: WorkspaceConversationStreamEvent,
): NormalizedWorkspaceConversationStreamEvent => {
  const parsed = parseEnvelope(event);
  const envelope = parsed.envelope;
  const payload = getPayloadRecord(envelope);
  const type = getEnvelopeEventType(event, envelope);
  const runId = getRunId(payload, envelope);

  if (parsed.malformed) {
    return { kind: "ignored", known: !!type, malformed: true, runId, type };
  }

  if (!type || hasKnownControlEventType(event, envelope)) {
    return { kind: "ignored", known: false, malformed: false, runId, type };
  }

  if (type === "run.status.updated" || isJsonControlPayload(payload)) {
    return { kind: "ignored", known: false, malformed: false, runId, type };
  }

  if (type === "message.delta") {
    const delta = extractRenderableDelta(payload);
    const messageId = getMessageId(payload, runId);

    if (!delta || !messageId) {
      return { kind: "ignored", known: false, malformed: false, runId, type };
    }

    return {
      kind: "message.delta",
      known: true,
      malformed: false,
      runId,
      messageId,
      delta,
      payload,
    };
  }

  if (type === "message.created" || type === "message.completed") {
    const message = getCompleteMessage(payload);

    if (!message || !isRenderableConversationMessage(message)) {
      return { kind: "ignored", known: false, malformed: false, runId, type };
    }

    return {
      kind: type,
      known: true,
      malformed: false,
      runId,
      message,
      payload,
    };
  }

  return {
    kind: "workspace.error",
    known: true,
    malformed: false,
    runId,
    error: getErrorText(payload),
    payload,
  };
};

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
  message: WorkspaceRunMessageRead,
  payload: Record<string, unknown>,
  runId?: string,
) => {
  const hasMessageWithSameId = currentMessages.items.some(
    (item) => item.id === message.id,
  );

  if (!hasMessageWithSameId && isUserPromptMessage(message)) {
    const matchingPersistedPrompt = currentMessages.items.find(
      (item) =>
        !item.clientOnly &&
        isSameUserPromptIdentity(item, message, { payload, runId }),
    );

    if (matchingPersistedPrompt) {
      return currentMessages;
    }

    const reconciledMessages = reconcileClientOnlyUserPromptMessages(
      {
        ...currentMessages,
        items: [...currentMessages.items, message],
      },
      { payload, runId },
    );

    if (reconciledMessages.items.length !== currentMessages.items.length + 1) {
      return reconciledMessages;
    }
  }

  return {
    ...currentMessages,
    items: upsertMessageById(currentMessages.items, message),
  };
};

const applyDeltaMessage = (
  currentMessages: WorkspaceRunMessageListResponse,
  payload: Record<string, unknown>,
  messageId: string,
  chunk: string,
  runId?: string,
) => {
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
  message: WorkspaceRunMessageRead,
) => {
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
  const normalizedEvent = normalizeWorkspaceStreamEnvelope(event);

  if (normalizedEvent.kind === "ignored") {
    const parsed = parseEnvelope(event);
    const payload = getPayloadRecord(parsed.envelope);

    if (normalizedEvent.type === "run.status.updated" && !parsed.malformed) {
      return {
        type: normalizedEvent.type,
        known: true,
        malformed: false,
        ignored: true,
        runId: normalizedEvent.runId,
        status: getStatus(payload),
      };
    }

    return {
      type: normalizedEvent.type,
      known: normalizedEvent.known,
      malformed: normalizedEvent.malformed,
      ignored: true,
      runId: normalizedEvent.runId,
    };
  }

  const base = {
    type: normalizedEvent.kind,
    known: normalizedEvent.known,
    malformed: normalizedEvent.malformed,
    runId: normalizedEvent.runId,
  };

  if (normalizedEvent.kind === "workspace.error" && !currentMessages) {
    return {
      ...base,
      error: normalizedEvent.error,
    };
  }

  if (!currentMessages) {
    return base;
  }

  switch (normalizedEvent.kind) {
    case "message.created":
      return {
        ...base,
        messages: applyCreatedMessage(
          currentMessages,
          normalizedEvent.message,
          normalizedEvent.payload,
          normalizedEvent.runId,
        ),
      };
    case "message.delta":
      return {
        ...base,
        messages: applyDeltaMessage(
          currentMessages,
          normalizedEvent.payload,
          normalizedEvent.messageId,
          normalizedEvent.delta,
          normalizedEvent.runId,
        ),
      };
    case "message.completed":
      return {
        ...base,
        messages: applyCompletedMessage(
          currentMessages,
          normalizedEvent.message,
        ),
      };
    case "workspace.error":
      return {
        ...base,
        error: normalizedEvent.error,
        messages: applyErrorMessage(
          currentMessages,
          normalizedEvent.payload,
          normalizedEvent.runId,
        ),
      };
  }
};

export const applyWorkspaceConversationStreamEvent = (
  currentMessages: WorkspaceRunMessageListResponse | undefined,
  event: WorkspaceConversationStreamEvent,
) => reduceWorkspaceConversationStreamEvent(currentMessages, event).messages;
