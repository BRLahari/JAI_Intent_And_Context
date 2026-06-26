import type { WorkspaceRunStatus } from "@/controllers/API/queries/workspace";
import type { ConversationFile } from "@/features/conversation/contracts/conversationTypes";

export type RunStatus = WorkspaceRunStatus;

export type RunFilter = "all" | "active" | "pending" | "failed";

export type RunListItem = {
  id: string;
  title: string;
  agentName: string;
  status: RunStatus;
  timeLabel: string;
};

export type WorkspaceSessionGroupLabel = "PINNED" | "TODAY" | "EARLIER";

export type LocalShellSessionMarker = {
  /** Local-only sessions are UI shells and must not imply backend persistence. */
  isLocalShell?: boolean;
};

export type WorkspaceSidebarSessionItem = LocalShellSessionMarker & {
  id: string;
  title: string;
  agentName: string;
  timeLabel: string;
  status: RunStatus;
  runId?: string;
  runDisplayId?: string;
  updatedAt?: string | null;
  isDefault?: boolean;
  hasMessages?: boolean;
};

export type WorkspaceSessionGroup = {
  label: WorkspaceSessionGroupLabel;
  sessions: WorkspaceSidebarSessionItem[];
};

export type RunGroup = {
  label: WorkspaceSessionGroupLabel;
  runs: RunListItem[];
};

export type WorkspaceTab =
  | "overview"
  | "guardrails"
  | "evidence"
  | "trace"
  | "memory"
  | "ops";

export type TraceTab = "timeline" | "raw" | "guardrails" | "retries";

export type SharedPersistenceMode = "unknown" | "available" | "unavailable";

export type WorkspacePromptAiRenameGeneration = {
  enabled: boolean;
  provider?: string;
  name?: string;
};

export type WorkspacePromptSubmitPayload = {
  text: string;
  /** Runtime file references sent to the workspace execution API. */
  files: string[];
  /** Display metadata for optimistic/local conversation chips. */
  fileRefs?: ConversationFile[];
  evidenceScopeId?: string;
  agentName: string;
  sessionDisplayTitleGeneration?: WorkspacePromptAiRenameGeneration;
};

export type WorkspacePromptSubmitResult =
  | boolean
  | {
      accepted: boolean;
    };

export type WorkspacePromptSubmitSource = "composer" | "topbar";

export type RunPatchAction = "save" | "pin" | "scope-lock";

export type RunActionError = { title: string; message: string };

export type StoredWorkspaceSelection = {
  selectedSessionId?: string;
  selectedRunId?: string;
};
