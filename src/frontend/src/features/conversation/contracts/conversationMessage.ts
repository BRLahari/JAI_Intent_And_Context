export type ConversationRole =
  | "user"
  | "assistant"
  | "tool"
  | "system"
  | "unknown";

export type ConversationMessage = {
  id: string;
  sessionId?: string | null;
  timestamp?: string | null;
  actor?: ConversationRole | string | null;
  role?: ConversationRole | string | null;
  sender?: string | null;
  senderName?: string | null;
  text?: string | null;
  files?: unknown[];
  error?: boolean;
  edit?: boolean;
  category?: string | null;
  contentBlocks?: Array<Record<string, unknown>>;
  sessionMetadata?: Record<string, unknown> | null;
  streaming?: boolean;
  streamStopped?: boolean;
  clientOnly?: boolean;
};

export type ConversationSessionItem = {
  id: string;
  title: string;
  isDefault: boolean;
  messageCount: number;
  updatedAt?: string | null;
};
