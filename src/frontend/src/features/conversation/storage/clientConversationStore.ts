import type {
  ConversationMessage,
  ConversationSessionItem,
} from "@/features/conversation/contracts/conversationMessage";
import { normalizeConversationFiles } from "@/features/conversation/utils/normalizeConversationFiles";

const STORAGE_PREFIX = "langflow:conversation";
const SELECTED_SESSION_PREFIX = `${STORAGE_PREFIX}:selected`;
const RECORD_VERSION = 1;
const DEFAULT_SESSION_TITLE = "Default Session";
const DEFAULT_TTL_MS = 1000 * 60 * 60 * 24 * 30;

type StoredSession = {
  title?: string;
  updatedAt?: string;
};

export type ClientConversationSessionSnapshot = {
  id: string;
  title: string;
  isDefault: boolean;
  messageCount: number;
  revision: number;
};

type StoredConversationRecord = {
  version: number;
  virtualFlowId: string;
  createdAt: number;
  updatedAt: number;
  revision: number;
  expiresAt?: number;
  sessions: Record<string, StoredSession>;
  messagesBySession: Record<string, ConversationMessage[]>;
};

type ClientConversationStoreOptions = {
  storage?: Storage;
  sessionStorage?: Storage;
  ttlMs?: number;
  now?: () => number;
  broadcastChannelFactory?: (
    name: string,
  ) => Pick<
    BroadcastChannel,
    "postMessage" | "close" | "addEventListener" | "removeEventListener"
  >;
  windowRef?: Pick<Window, "addEventListener" | "removeEventListener">;
};

type ConversationStoreEvent = {
  type: "conversation:update";
  virtualFlowId: string;
  originId?: string;
};

export type ConversationStoreCallback = () => void;

const isBrowserStorageAvailable = (storage?: Storage): storage is Storage =>
  typeof storage !== "undefined" && storage !== null;

const getDefaultStorage = () =>
  typeof window === "undefined" ? undefined : window.localStorage;

const getDefaultSessionStorage = () =>
  typeof window === "undefined" ? undefined : window.sessionStorage;

const getDefaultWindow = () =>
  typeof window === "undefined" ? undefined : window;

const getDefaultBroadcastChannelFactory = () => {
  if (typeof BroadcastChannel === "undefined") {
    return undefined;
  }

  return (name: string) => new BroadcastChannel(name);
};

export function safeJsonParse<T>(
  value: string | null | undefined,
): T | undefined {
  if (!value) {
    return undefined;
  }

  try {
    return JSON.parse(value) as T;
  } catch {
    return undefined;
  }
}

export function safeJsonStringify(value: unknown): string | undefined {
  try {
    return JSON.stringify(value);
  } catch {
    return undefined;
  }
}

const getRecordKey = (virtualFlowId: string) =>
  `${STORAGE_PREFIX}:flow:${virtualFlowId}`;

const getSelectedSessionKey = (sourceFlowId: string) =>
  `${SELECTED_SESSION_PREFIX}:${sourceFlowId}`;

const normalizeMessage = (
  virtualFlowId: string,
  message: ConversationMessage,
): ConversationMessage => ({
  ...message,
  sessionId: message.sessionId || virtualFlowId,
  files: normalizeConversationFiles(message.files),
  contentBlocks: Array.isArray(message.contentBlocks)
    ? message.contentBlocks
    : [],
});

const isCompatibleLegacyMessage = (
  value: unknown,
): value is ConversationMessage =>
  typeof value === "object" &&
  value !== null &&
  typeof (value as { id?: unknown }).id === "string" &&
  (typeof (value as { text?: unknown }).text === "string" ||
    Array.isArray((value as { contentBlocks?: unknown }).contentBlocks));

export class ClientConversationStore {
  private readonly originId = `client-conversation-store-${Math.random()}`;
  private readonly localListeners = new Map<
    string,
    Set<ConversationStoreCallback>
  >();
  private readonly storage?: Storage;
  private readonly sessionStorage?: Storage;
  private readonly ttlMs: number;
  private readonly now: () => number;
  private readonly broadcastChannelFactory?: ClientConversationStoreOptions["broadcastChannelFactory"];
  private readonly windowRef?: ClientConversationStoreOptions["windowRef"];

  constructor(options: ClientConversationStoreOptions = {}) {
    this.storage = options.storage ?? getDefaultStorage();
    this.sessionStorage = options.sessionStorage ?? getDefaultSessionStorage();
    this.ttlMs = options.ttlMs ?? DEFAULT_TTL_MS;
    this.now = options.now ?? Date.now;
    this.broadcastChannelFactory =
      options.broadcastChannelFactory ?? getDefaultBroadcastChannelFactory();
    this.windowRef = options.windowRef ?? getDefaultWindow();
  }

  getSessions(virtualFlowId: string): ConversationSessionItem[] {
    const record = this.readRecord(virtualFlowId);
    const sessionIds = new Set([
      virtualFlowId,
      ...Object.keys(record.sessions),
      ...Object.keys(record.messagesBySession),
    ]);

    return Array.from(sessionIds).map((sessionId) => {
      const session = record.sessions[sessionId] ?? {};
      const messages = record.messagesBySession[sessionId] ?? [];

      return {
        id: sessionId,
        title:
          session.title?.trim() ||
          (sessionId === virtualFlowId ? DEFAULT_SESSION_TITLE : sessionId),
        isDefault: sessionId === virtualFlowId,
        messageCount: messages.length,
        updatedAt:
          session.updatedAt ?? this.getLatestMessageTimestamp(messages),
      };
    });
  }

  getMessages(
    virtualFlowId: string,
    sessionId = virtualFlowId,
  ): ConversationMessage[] {
    const record = this.readRecord(virtualFlowId);

    return [...(record.messagesBySession[sessionId] ?? [])];
  }

  getRevision(virtualFlowId: string): number {
    return this.readRecord(virtualFlowId).revision ?? 0;
  }

  peekRevision(virtualFlowId: string): number {
    return this.peekRecord(virtualFlowId)?.revision ?? 0;
  }

  peekSessionSnapshot(
    virtualFlowId: string,
  ): ClientConversationSessionSnapshot[] {
    const record = this.peekRecord(virtualFlowId);
    const revision = record?.revision ?? 0;

    if (!record || this.isExpired(record)) {
      return [this.createDefaultSessionSnapshot(virtualFlowId, revision)];
    }

    const sessionIds = new Set([
      virtualFlowId,
      ...Object.keys(record.sessions ?? {}),
      ...Object.keys(record.messagesBySession ?? {}),
    ]);

    return Array.from(sessionIds).map((sessionId) => {
      const session = record.sessions?.[sessionId] ?? {};
      const messages = record.messagesBySession?.[sessionId] ?? [];

      return {
        id: sessionId,
        title:
          session.title?.trim() ||
          (sessionId === virtualFlowId ? DEFAULT_SESSION_TITLE : sessionId),
        isDefault: sessionId === virtualFlowId,
        messageCount: messages.length,
        revision,
      };
    });
  }

  setMessages(virtualFlowId: string, messages: ConversationMessage[]) {
    const record = this.readRecord(virtualFlowId);
    const messagesBySession = messages.reduce<
      Record<string, ConversationMessage[]>
    >((accumulator, message) => {
      const normalizedMessage = normalizeMessage(virtualFlowId, message);
      const sessionId = normalizedMessage.sessionId || virtualFlowId;

      accumulator[sessionId] = [
        ...(accumulator[sessionId] ?? []),
        normalizedMessage,
      ];

      return accumulator;
    }, {});

    if (!Object.keys(messagesBySession).length) {
      record.messagesBySession[virtualFlowId] = [];
      this.ensureSession(record, virtualFlowId);
    }

    for (const [sessionId, sessionMessages] of Object.entries(
      messagesBySession,
    )) {
      record.messagesBySession[sessionId] = sessionMessages;
      this.ensureSession(record, sessionId);
    }

    this.incrementRevision(record);
    this.writeRecord(record);
  }

  appendOrUpdateMessage(virtualFlowId: string, message: ConversationMessage) {
    const record = this.readRecord(virtualFlowId);
    const normalizedMessage = normalizeMessage(virtualFlowId, message);
    const sessionId = normalizedMessage.sessionId || virtualFlowId;
    const messages = record.messagesBySession[sessionId] ?? [];
    const existingIndex = messages.findIndex(
      (item) => item.id === normalizedMessage.id,
    );

    if (existingIndex >= 0) {
      messages[existingIndex] = normalizedMessage;
    } else {
      messages.push(normalizedMessage);
    }

    record.messagesBySession[sessionId] = messages;
    this.ensureSession(record, sessionId);
    this.incrementRevision(record);
    this.writeRecord(record);
  }

  removeMessage(virtualFlowId: string, messageId: string) {
    const record = this.readRecord(virtualFlowId);
    let didRemove = false;

    for (const [sessionId, messages] of Object.entries(
      record.messagesBySession,
    )) {
      const filteredMessages = messages.filter(
        (message) => message.id !== messageId,
      );
      didRemove ||= filteredMessages.length !== messages.length;
      record.messagesBySession[sessionId] = filteredMessages;
    }

    if (didRemove) {
      this.incrementRevision(record);
      this.writeRecord(record);
    }
  }

  setSessionTitle(virtualFlowId: string, sessionId: string, title: string) {
    const record = this.readRecord(virtualFlowId);
    this.ensureSession(record, sessionId);
    if (record.sessions[sessionId]?.title === title) {
      return;
    }

    record.sessions[sessionId] = {
      ...record.sessions[sessionId],
      title,
    };
    this.incrementRevision(record);
    this.writeRecord(record);
  }

  deleteSession(virtualFlowId: string, sessionId: string) {
    const record = this.readRecord(virtualFlowId);
    const hadSession =
      sessionId in record.messagesBySession || sessionId in record.sessions;
    delete record.messagesBySession[sessionId];
    delete record.sessions[sessionId];

    if (hadSession) {
      this.incrementRevision(record);
      this.writeRecord(record);
    }
  }

  getSelectedSession(sourceFlowId: string) {
    if (!isBrowserStorageAvailable(this.storage)) {
      return undefined;
    }

    return (
      this.storage.getItem(getSelectedSessionKey(sourceFlowId)) ?? undefined
    );
  }

  setSelectedSession(sourceFlowId: string, sessionId: string) {
    if (!isBrowserStorageAvailable(this.storage)) {
      return;
    }

    this.storage.setItem(getSelectedSessionKey(sourceFlowId), sessionId);
  }

  subscribe(virtualFlowId: string, callback: ConversationStoreCallback) {
    const listeners = this.localListeners.get(virtualFlowId) ?? new Set();
    listeners.add(callback);
    this.localListeners.set(virtualFlowId, listeners);

    const broadcastChannel = this.broadcastChannelFactory?.(
      `${STORAGE_PREFIX}:${virtualFlowId}`,
    );
    const handleBroadcast = (event: MessageEvent<ConversationStoreEvent>) => {
      if (
        event.data?.virtualFlowId === virtualFlowId &&
        event.data.originId !== this.originId
      ) {
        callback();
      }
    };
    const handleStorage = (event: Event) => {
      const storageEvent = event as StorageEvent;

      if (storageEvent.key === getRecordKey(virtualFlowId)) {
        callback();
      }
    };

    broadcastChannel?.addEventListener(
      "message",
      handleBroadcast as EventListener,
    );
    this.windowRef?.addEventListener("storage", handleStorage);

    return () => {
      const currentListeners = this.localListeners.get(virtualFlowId);
      currentListeners?.delete(callback);
      if (currentListeners?.size === 0) {
        this.localListeners.delete(virtualFlowId);
      }
      broadcastChannel?.removeEventListener(
        "message",
        handleBroadcast as EventListener,
      );
      broadcastChannel?.close();
      this.windowRef?.removeEventListener("storage", handleStorage);
    };
  }

  private readRecord(virtualFlowId: string): StoredConversationRecord {
    const record =
      this.readStoredRecord(virtualFlowId) ?? this.createRecord(virtualFlowId);

    if (this.isExpired(record)) {
      this.storage?.removeItem(getRecordKey(virtualFlowId));
      return this.createRecord(virtualFlowId);
    }

    this.migrateLegacySessionMessages(record);
    this.ensureSession(record, virtualFlowId);

    return record;
  }

  private peekRecord(virtualFlowId: string) {
    return this.readStoredRecord(virtualFlowId);
  }

  private readStoredRecord(virtualFlowId: string) {
    if (!isBrowserStorageAvailable(this.storage)) {
      return undefined;
    }

    return safeJsonParse<StoredConversationRecord>(
      this.storage.getItem(getRecordKey(virtualFlowId)),
    );
  }

  private createDefaultSessionSnapshot(
    virtualFlowId: string,
    revision: number,
  ): ClientConversationSessionSnapshot {
    return {
      id: virtualFlowId,
      title: DEFAULT_SESSION_TITLE,
      isDefault: true,
      messageCount: 0,
      revision,
    };
  }

  private createRecord(virtualFlowId: string): StoredConversationRecord {
    const now = this.now();

    return {
      version: RECORD_VERSION,
      virtualFlowId,
      createdAt: now,
      updatedAt: now,
      revision: 0,
      expiresAt: now + this.ttlMs,
      sessions: {
        [virtualFlowId]: {
          title: DEFAULT_SESSION_TITLE,
          updatedAt: new Date(now).toISOString(),
        },
      },
      messagesBySession: {},
    };
  }

  private writeRecord(record: StoredConversationRecord) {
    record.revision ??= 0;
    record.updatedAt = this.now();
    record.expiresAt = record.updatedAt + this.ttlMs;

    const value = safeJsonStringify(record);
    if (value && isBrowserStorageAvailable(this.storage)) {
      this.storage.setItem(getRecordKey(record.virtualFlowId), value);
    }

    this.notifyLocalListeners(record.virtualFlowId);
    this.broadcast(record.virtualFlowId);
  }

  private ensureSession(record: StoredConversationRecord, sessionId: string) {
    record.sessions[sessionId] = {
      title:
        record.sessions[sessionId]?.title ||
        (sessionId === record.virtualFlowId
          ? DEFAULT_SESSION_TITLE
          : sessionId),
      updatedAt: new Date(this.now()).toISOString(),
      ...record.sessions[sessionId],
    };
  }

  private incrementRevision(record: StoredConversationRecord) {
    record.revision = (record.revision ?? 0) + 1;
  }

  private isExpired(record: StoredConversationRecord) {
    return (
      typeof record.expiresAt === "number" && record.expiresAt <= this.now()
    );
  }

  private migrateLegacySessionMessages(record: StoredConversationRecord) {
    if (
      !isBrowserStorageAvailable(this.sessionStorage) ||
      record.messagesBySession[record.virtualFlowId]?.length
    ) {
      return;
    }

    const legacyValue = this.sessionStorage.getItem(record.virtualFlowId);
    const legacyMessages = safeJsonParse<unknown>(legacyValue);

    if (
      !Array.isArray(legacyMessages) ||
      !legacyMessages.every(isCompatibleLegacyMessage)
    ) {
      return;
    }

    record.messagesBySession[record.virtualFlowId] = legacyMessages.map(
      (message) => normalizeMessage(record.virtualFlowId, message),
    );
    this.ensureSession(record, record.virtualFlowId);
    this.incrementRevision(record);
    this.writeRecord(record);
  }

  private getLatestMessageTimestamp(messages: ConversationMessage[]) {
    return messages.at(-1)?.timestamp ?? null;
  }

  private notifyLocalListeners(virtualFlowId: string) {
    for (const listener of this.localListeners.get(virtualFlowId) ?? []) {
      listener();
    }
  }

  private broadcast(virtualFlowId: string) {
    const channel = this.broadcastChannelFactory?.(
      `${STORAGE_PREFIX}:${virtualFlowId}`,
    );
    channel?.postMessage({
      type: "conversation:update",
      virtualFlowId,
      originId: this.originId,
    });
    channel?.close();
  }
}

export const clientConversationStore = new ClientConversationStore();
