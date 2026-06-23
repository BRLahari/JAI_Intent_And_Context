import type { ContentBlock } from "@/types/chat";

export type ConversationContentBlock = ContentBlock | Record<string, unknown>;

export type ConversationRole =
  | "user"
  | "assistant"
  | "tool"
  | "system"
  | "unknown";

export type ConversationFile = {
  attachmentId?: string;
  filePath: string;
  name: string;
  mimeType?: string;
  sizeBytes?: number;
};

export type ConversationMessage = {
  id: string;
  flowId?: string | null;
  sessionId: string;
  runId?: string;
  role: ConversationRole;
  senderName: string;
  text: string;
  files: ConversationFile[];
  contentBlocks: ConversationContentBlock[];
  timestamp?: string;
  error?: boolean;
  edit?: boolean;
  streaming?: boolean;
  category?: string;
  properties?: Record<string, unknown>;
  sessionMetadata?: Record<string, unknown>;
};

export type ConversationSessionItem = {
  id: string;
  title: string;
  hasMessages: boolean;
  runId?: string;
  status?: "PENDING" | "RUNNING" | "BLOCKED" | "COMPLETED" | "FAILED";
  agentName?: string;
  updatedAt?: string;
  timeLabel?: string;
  isDefault?: boolean;
};
