export type {
  WorkspaceRunEventEnvelope,
  WorkspaceRunEventsReduction,
  WorkspaceRunEventType,
  WorkspaceRunStreamEvent,
} from "@/features/agent-workspace/contracts/workspaceRunEvents";
export { WORKSPACE_RUN_EVENT_TYPES } from "@/features/agent-workspace/contracts/workspaceRunEvents";

import type {
  WorkspaceRunMessageRead,
  WorkspaceRunStatus,
} from "@/controllers/API/queries/workspace";
import type {
  WorkspaceRunEventsReduction,
  WorkspaceRunEventType,
  WorkspaceRunStreamEvent,
} from "@/features/agent-workspace/contracts/workspaceRunEvents";
import { WORKSPACE_RUN_EVENT_TYPES } from "@/features/agent-workspace/contracts/workspaceRunEvents";
import type { WorkspaceSidebarSessionItem } from "@/features/agent-workspace/contracts/workspaceUiTypes";
import type { AgentWorkspaceRun, TraceEvent } from "../types";

export const applyWorkspaceRunEventReduction = (
  currentRuns: Record<string, AgentWorkspaceRun>,
  reduction: WorkspaceRunEventsReduction,
  buildRunShell?: (runId: string) => AgentWorkspaceRun,
): Record<string, AgentWorkspaceRun> => {
  const { runId } = reduction;

  if (
    !runId ||
    (!reduction.status &&
      !reduction.traceEvent &&
      !reduction.session?.title &&
      !reduction.stages)
  ) {
    return currentRuns;
  }

  const targetRunId = runId;
  let nextRun: AgentWorkspaceRun | undefined = currentRuns[targetRunId];
  let didChange = false;

  const getNextRun = () => {
    if (nextRun) {
      return nextRun;
    }

    nextRun = buildRunShell?.(targetRunId);
    didChange = !!nextRun;
    return nextRun;
  };

  if (reduction.status) {
    const run = getNextRun();

    if (run && run.status !== reduction.status) {
      nextRun = { ...run, status: reduction.status };
      didChange = true;
    }
  }

  if (reduction.session?.title) {
    const run = getNextRun();

    if (run && run.title !== reduction.session.title) {
      nextRun = { ...run, title: reduction.session.title };
      didChange = true;
    }
  }

  if (reduction.stages) {
    const run = getNextRun();
    if (run) {
      nextRun = { ...run, stages: reduction.stages };
      didChange = true;
    }
  }

  if (reduction.traceEvent) {
    const run = getNextRun();

    if (
      run &&
      !run.traceEvents.some((item) => item.id === reduction.traceEvent?.id)
    ) {
      nextRun = {
        ...run,
        traceEvents: [...run.traceEvents, reduction.traceEvent],
      };
      didChange = true;
    }
  }

  if (!didChange || !nextRun) {
    return currentRuns;
  }

  return {
    ...currentRuns,
    [targetRunId]: nextRun,
  };
};

const EVENT_TYPE_SET = new Set<string>(WORKSPACE_RUN_EVENT_TYPES);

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
): WorkspaceRunEventType | undefined =>
  candidate && EVENT_TYPE_SET.has(candidate)
    ? (candidate as WorkspaceRunEventType)
    : undefined;

const parseJsonObject = (data: string | undefined) => {
  if (!data) {
    return { value: {}, malformed: false };
  }

  try {
    return { value: asRecord(JSON.parse(data)), malformed: false };
  } catch {
    return { value: {}, malformed: true };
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
) => {
  const nestedPayload = asRecord(payload.payload);
  const session = asRecord(
    payload.session ??
      nestedPayload.session ??
      (Object.keys(nestedPayload).length > 0 ? nestedPayload : payload),
  );

  return (
    asString(payload.runId) ??
    asString(payload.run_id) ??
    asString(nestedPayload.runId) ??
    asString(nestedPayload.run_id) ??
    asString(session.runId) ??
    asString(session.run_id) ??
    asString(envelope.runId) ??
    asString(envelope.run_id)
  );
};

const getBranchRunId = (
  payload: Record<string, unknown>,
  envelope: Record<string, unknown>,
) =>
  asString(payload.childRunId) ??
  asString(payload.child_run_id) ??
  asString(payload.branchRunId) ??
  asString(payload.branch_run_id) ??
  asString(envelope.childRunId) ??
  asString(envelope.child_run_id) ??
  asString(envelope.branchRunId) ??
  asString(envelope.branch_run_id);

const getStatus = (payload: Record<string, unknown>, type?: string) => {
  const nested = asRecord(payload.payload);
  const explicitStatus =
    asWorkspaceRunStatus(payload.status) ??
    asWorkspaceRunStatus(payload.runStatus) ??
    asWorkspaceRunStatus(payload.run_status) ??
    asWorkspaceRunStatus(nested.status) ??
    asWorkspaceRunStatus(nested.runStatus) ??
    asWorkspaceRunStatus(nested.run_status);

  if (explicitStatus) {
    return explicitStatus;
  }

  if (type === "run.completed") {
    return "COMPLETED";
  }

  if (type === "run.failed") {
    return "FAILED";
  }

  return undefined;
};

const getCompleteMessage = (
  payload: Record<string, unknown>,
): WorkspaceRunMessageRead | undefined => {
  const message = asRecord(payload.message ?? payload);
  const id = asString(message.id);
  const sessionId = asString(message.sessionId ?? message.session_id);
  const timestamp = asString(message.timestamp);
  const sender = asString(message.sender);
  const senderName = asString(message.senderName ?? message.sender_name);
  const text = asString(message.text);
  const files = asStringArray(message.files);
  const error = asBoolean(message.error);
  const edit = asBoolean(message.edit);
  const category = asString(message.category);
  const contentBlocks = asRecordArray(message.contentBlocks);

  if (
    !id ||
    !sessionId ||
    !timestamp ||
    !sender ||
    !senderName ||
    text === undefined ||
    !files ||
    error === undefined ||
    edit === undefined ||
    !category ||
    !contentBlocks
  ) {
    return undefined;
  }

  return {
    id,
    flowId: asString(message.flowId ?? message.flow_id) ?? null,
    sessionId,
    timestamp,
    actor: asString(message.actor) ?? null,
    sender,
    senderName,
    text,
    files,
    error,
    edit,
    category,
    contentBlocks,
    sessionMetadata: asRecord(message.sessionMetadata).length
      ? asRecord(message.sessionMetadata)
      : null,
  };
};

const getDeltaMessage = (
  payload: Record<string, unknown>,
  runId?: string,
): WorkspaceRunMessageRead | undefined => {
  const delta = asString(payload.delta ?? payload.text ?? payload.chunk);

  if (delta === undefined || !runId) {
    return undefined;
  }

  return {
    id:
      asString(payload.messageId ?? payload.message_id ?? payload.id) ??
      `streaming-assistant-${runId}`,
    flowId: null,
    sessionId: asString(payload.sessionId ?? payload.session_id) ?? runId,
    timestamp: asString(payload.timestamp) ?? new Date().toISOString(),
    actor: "assistant",
    sender: "assistant",
    senderName:
      asString(payload.senderName ?? payload.sender_name) ?? "assistant",
    text: delta,
    files: [],
    error: false,
    edit: false,
    category: "message",
    contentBlocks: [],
    sessionMetadata: { streamState: "delta" },
  };
};

const getCompleteSession = (
  payload: Record<string, unknown>,
): WorkspaceSidebarSessionItem | undefined => {
  const nestedPayload = asRecord(payload.payload);
  const session = asRecord(
    payload.session ??
      nestedPayload.session ??
      (Object.keys(nestedPayload).length > 0 ? nestedPayload : payload),
  );
  const id = asString(session.id ?? session.sessionId ?? session.session_id);
  const title = asString(session.title ?? payload.title ?? nestedPayload.title);
  const agentName = asString(session.agentName ?? session.agent_name);
  const timeLabel = asString(session.timeLabel ?? session.time_label);
  const isDefault =
    asBoolean(session.isDefault) ?? asBoolean(session.is_default);

  if (!id || !title) {
    return undefined;
  }

  return {
    id,
    title,
    agentName: agentName ?? "Agent",
    timeLabel: timeLabel ?? "now",
    status: asWorkspaceRunStatus(session.status) ?? "PENDING",
    runId: asString(session.runId ?? session.run_id),
    isLocalShell: false,
    isDefault,
  };
};

const hasCompleteSessionStatus = (payload: Record<string, unknown>) => {
  const nestedPayload = asRecord(payload.payload);
  const session = asRecord(
    payload.session ??
      nestedPayload.session ??
      (Object.keys(nestedPayload).length > 0 ? nestedPayload : payload),
  );
  return asWorkspaceRunStatus(session.status) !== undefined;
};

const getTraceEvent = (
  payload: Record<string, unknown>,
): TraceEvent | undefined => {
  const event = asRecord(payload.traceEvent ?? payload.event ?? payload);
  const id = asString(event.id);
  const message = asString(event.message ?? event.summary ?? event.title);

  if (!id || !message) {
    return undefined;
  }

  const level =
    event.level === "warning" || event.level === "error" ? event.level : "info";

  return {
    id,
    timestamp: asString(event.timestamp ?? event.time) ?? "—",
    laneId: asString(event.laneId ?? event.lane_id ?? event.lane) ?? "trace",
    level,
    message,
  };
};

export const reduceWorkspaceRunEvent = (
  rawEvent: WorkspaceRunStreamEvent,
  currentRunId?: string,
): WorkspaceRunEventsReduction => {
  const parsed = parseJsonObject(rawEvent.data);

  if (parsed.malformed) {
    return {
      known: false,
      malformed: true,
      isCurrentRun: false,
      payload: {},
    };
  }

  const envelope = parsed.value;
  const type =
    getCanonicalEventType(
      rawEvent.type === "message" ? undefined : rawEvent.type,
    ) ??
    getCanonicalEventType(
      asString(envelope.type) ??
        asString(envelope.event) ??
        asString(envelope.eventType),
    );
  const payload = getPayloadRecord(envelope);
  const runId =
    type === "run.branched" || type === "run.branch.created"
      ? (getBranchRunId(payload, envelope) ?? getRunId(payload, envelope))
      : getRunId(payload, envelope);
  const isCurrentRun = !!runId && !!currentRunId && runId === currentRunId;
  const base: WorkspaceRunEventsReduction = {
    type,
    known: !!type,
    malformed: parsed.malformed,
    runId,
    isCurrentRun,
    payload,
  };

  const taskStages = payload.stages ?? asRecord(payload.payload).stages;
  switch (type) {
    case "run.branched":
    case "run.branch.created":
      return {
        ...base,
        shouldRefetchRunDetail: !!runId,
        shouldRefetchSharedSessions: true,
      };
    case "run.stage.updated":
      return {
        ...base,
        stages: Array.isArray(taskStages)
          ? taskStages.filter(
              (stage): stage is AgentWorkspaceRun["stages"][number] => {
                const task = asRecord(stage);
                return (
                  typeof task.id === "string" &&
                  typeof task.label === "string" &&
                  ["DONE", "ACTIVE", "PENDING", "BLOCKED"].includes(
                    String(task.status),
                  )
                );
              },
            )
          : undefined,
        shouldRefetchRunDetail: !!runId,
        shouldRefetchTopBar: !!runId,
      };
    case "run.created":
      return {
        ...base,
        status: getStatus(payload, type),
        shouldRefetchRunDetail: !!runId,
        shouldRefetchTopBar: !!runId,
      };
    case "workspace.build.started":
      return {
        ...base,
        shouldRefetchRunDetail: !!runId,
        shouldRefetchTopBar: !!runId,
        shouldRefetchEvents: !!runId,
      };
    case "workspace.error":
      return {
        ...base,
        shouldRefetchRunDetail: !!runId,
        shouldRefetchTopBar: !!runId,
        shouldRefetchEvents: !!runId,
      };
    case "run.status.updated":
    case "run.completed":
    case "run.failed":
      return {
        ...base,
        status: getStatus(payload, type),
        shouldRefetchRunDetail: !!runId,
        shouldRefetchTopBar: !!runId,
      };
    case "message.created":
    case "message.completed": {
      const message = getCompleteMessage(payload);
      return {
        ...base,
        message,
        shouldRefetchMessages: !!runId,
        shouldRefetchTopBar: !!runId && message?.error === true,
      };
    }
    case "message.delta": {
      const message = getDeltaMessage(payload, runId);
      return {
        ...base,
        message,
      };
    }
    case "trace.event.created":
      return {
        ...base,
        traceEvent: getTraceEvent(payload),
        shouldRefetchTrace: !!runId,
        shouldRefetchTraceSummary: !!runId,
        shouldRefetchTopBar: !!runId,
      };
    case "guardrail.check.updated":
      return {
        ...base,
        shouldRefetchGuardrails: !!runId,
        shouldRefetchRunDetail: !!runId,
        shouldRefetchTopBar: !!runId,
      };
    case "evidence.source.created":
      return {
        ...base,
        shouldRefetchEvidence: !!runId,
        shouldRefetchRunDetail: !!runId,
        shouldRefetchTopBar: false,
      };
    case "approval.created":
    case "approval.resolved":
      return {
        ...base,
        shouldRefetchRunDetail: !!runId,
        shouldRefetchTopBar: !!runId,
        shouldRefetchEvents: !!runId,
      };
    case "memory.entry.created":
      return {
        ...base,
        shouldRefetchMemory: !!runId,
        shouldRefetchRunDetail: !!runId,
        shouldRefetchEvents: !!runId,
        shouldRefetchTopBar: false,
        // Memory entries update the memory ledger, run detail snapshot, and raw event feed;
        // they do not affect summary/attention state.
      };
    case "ops.metric.updated":
      return {
        ...base,
        shouldRefetchOps: !!runId,
        shouldRefetchTopBar: !!runId,
      };
    case "session.promoted":
      return {
        ...base,
        session: getCompleteSession(payload),
        shouldRefetchSharedSessions: true,
      };
    case "session.renamed":
      return {
        ...base,
        session: getCompleteSession(payload),
        sessionHasStatus: hasCompleteSessionStatus(payload),
        shouldRefetchSharedSessions: true,
        shouldRefetchRunDetail: !!runId,
        shouldRefetchTopBar: !!runId,
      };
    case "session.deleted":
      return {
        ...base,
        session: getCompleteSession(payload),
        shouldRemoveSession: true,
        shouldRefetchSharedSessions: true,
      };
    case "session.archived":
      return {
        ...base,
        session: getCompleteSession(payload),
        shouldArchiveSession: true,
        shouldRefetchSharedSessions: true,
      };
    default:
      return base;
  }
};
