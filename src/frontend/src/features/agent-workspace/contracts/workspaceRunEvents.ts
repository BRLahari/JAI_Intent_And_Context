import type {
  WorkspaceRunMessageListResponse,
  WorkspaceRunMessageRead,
  WorkspaceRunStatus,
} from "@/controllers/API/queries/workspace";
import type {
  AgentWorkspaceRun,
  TraceEvent,
} from "@/features/agent-workspace/contracts/agentWorkspaceRun";
import type { WorkspaceSidebarSessionItem } from "./workspaceUiTypes";

export const WORKSPACE_RUN_EVENT_TYPES = [
  "run.created",
  "run.branched",
  "run.branch.created",
  "run.status.updated",
  "run.stage.updated",
  "message.created",
  "workspace.build.started",
  "message.delta",
  "message.completed",
  "message.removed",
  "workspace.error",
  "session.promoted",
  "session.renamed",
  "session.deleted",
  "session.archived",
  "trace.event.created",
  "guardrail.check.updated",
  "evidence.source.created",
  "approval.created",
  "approval.resolved",
  "memory.entry.created",
  "ops.metric.updated",
  "run.completed",
  "run.failed",
] as const;

export type WorkspaceRunEventType = (typeof WORKSPACE_RUN_EVENT_TYPES)[number];

export type WorkspaceRunStreamEvent = {
  type: string;
  data?: string;
  lastEventId?: string;
};

export type WorkspaceRunEventEnvelope = {
  type?: string;
  event?: string;
  eventType?: string;
  runId?: string;
  run_id?: string;
  payload?: unknown;
  data?: unknown;
};

export type WorkspaceRunEventsReduction = {
  type?: WorkspaceRunEventType;
  known: boolean;
  malformed: boolean;
  runId?: string;
  isCurrentRun: boolean;
  payload: Record<string, unknown>;
  status?: WorkspaceRunStatus;
  message?: WorkspaceRunMessageRead;
  session?: WorkspaceSidebarSessionItem;
  sessionHasStatus?: boolean;
  traceEvent?: TraceEvent;
  stages?: AgentWorkspaceRun["stages"];
  shouldRemoveSession?: boolean;
  shouldArchiveSession?: boolean;
  // Refetch flags only drive query refetch/invalidation and must not own layout state.
  shouldRefetchRunDetail?: boolean;
  shouldRefetchTopBar?: boolean;
  shouldRefetchMessages?: boolean;
  shouldRefetchTrace?: boolean;
  shouldRefetchTraceSummary?: boolean;
  shouldRefetchGuardrails?: boolean;
  shouldRefetchEvidence?: boolean;
  shouldRefetchMemory?: boolean;
  shouldRefetchOps?: boolean;
  shouldRefetchEvents?: boolean;
  shouldRefetchSharedSessions?: boolean;
};

export type WorkspaceConversationStreamEventType =
  | "message.created"
  | "message.delta"
  | "message.completed"
  | "message.removed"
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

export type NormalizedWorkspaceConversationStreamEvent =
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
      kind: "message.removed";
      known: true;
      malformed: false;
      runId?: string;
      messageId: string;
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

export type KnownWorkspaceRunStreamEvent =
  | {
      kind: "known";
      type: WorkspaceRunEventType;
      envelope: WorkspaceRunEventEnvelope;
    }
  | {
      kind: "unknown";
      type?: string;
      envelope: WorkspaceRunEventEnvelope;
    };

export type WorkspaceRunEventReducerState = Record<string, AgentWorkspaceRun>;
