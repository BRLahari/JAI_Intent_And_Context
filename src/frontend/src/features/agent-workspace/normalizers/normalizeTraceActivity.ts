import type { TraceTimelineItem } from "@/features/agent-workspace/contracts/agentWorkspaceRun";

/**
 * Turns the raw workspace trace timeline into a plain-language activity feed.
 *
 * The trace endpoint returns machine event names (`trace.event.created`,
 * `vertex_output_not_chat_visible`) that only mean something to a backend
 * engineer. This module maps them to phases a non-technical user recognises,
 * collapses consecutive events of the same phase into one step, and keeps the
 * underlying raw rows attached so the technical view can still show everything.
 *
 * Pure and React-free by design, matching the other normalizers in this folder.
 */

export type TraceActivityKind =
  | "received"
  | "started"
  | "working"
  | "sources"
  | "checks"
  | "approval"
  | "memory"
  | "answer"
  | "done"
  | "failed"
  | "other";

export type TraceActivityTone =
  | "neutral"
  | "active"
  | "success"
  | "warning"
  | "error";

export type TraceActivityDetail = {
  id: string;
  clockLabel: string;
  offsetLabel: string;
  title: string;
  detail: string;
};

export type TraceActivityStep = {
  id: string;
  kind: TraceActivityKind;
  label: string;
  description: string;
  tone: TraceActivityTone;
  offsetLabel: string;
  clockLabel: string;
  /** 0-based prompt this step belongs to; a session can hold several. */
  turnIndex: number;
  durationMs: number;
  durationLabel?: string;
  eventCount: number;
  details: TraceActivityDetail[];
};

export type TraceActivity = {
  steps: TraceActivityStep[];
  eventCount: number;
  /** Number of prompts in this session. */
  turnCount: number;
  /** Time spent working — the sum of the phases, excluding user idle gaps. */
  totalDurationLabel?: string;
  hasError: boolean;
};

type Classification = {
  kind: TraceActivityKind;
  label: string;
  tone: TraceActivityTone;
};

/** How far along a run each phase sits; drives out-of-order event folding. */
const KIND_ORDER: Record<TraceActivityKind, number> = {
  received: 0,
  started: 1,
  working: 2,
  sources: 2,
  checks: 2,
  approval: 2,
  memory: 2,
  answer: 3,
  done: 4,
  failed: 4,
  other: 2,
};

/** Run bookkeeping that happens concurrently rather than as a distinct phase. */
const isSetupKind = (kind: TraceActivityKind) => KIND_ORDER[kind] <= 1;

/** Phases that end a turn; the next prompt after one starts a new turn. */
const isTerminalKind = (kind: TraceActivityKind) => KIND_ORDER[kind] >= 3;

const MS_PER_SECOND = 1000;
const MS_PER_MINUTE = 60_000;
const MS_PER_HOUR = 3_600_000;

const parseTimestamp = (value: string): number | undefined => {
  if (!value?.trim()) {
    return undefined;
  }
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : undefined;
};

/** Browser-local `HH:mm:ss`; falls back to the raw string when unparseable. */
export const formatClockLabel = (value: string): string => {
  const parsed = parseTimestamp(value);
  if (parsed === undefined) {
    return value ?? "";
  }
  const date = new Date(parsed);
  const pad = (part: number) => String(part).padStart(2, "0");
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
};

/** Human duration: `420ms`, `16.6s`, `1m 4s`, `1h 2m`. */
export const formatDurationLabel = (ms: number): string => {
  if (!Number.isFinite(ms) || ms < 0) {
    return "";
  }
  if (ms < MS_PER_SECOND) {
    return `${Math.round(ms)}ms`;
  }
  if (ms < MS_PER_MINUTE) {
    return `${(ms / MS_PER_SECOND).toFixed(1)}s`;
  }
  if (ms < MS_PER_HOUR) {
    const minutes = Math.floor(ms / MS_PER_MINUTE);
    const seconds = Math.round((ms % MS_PER_MINUTE) / MS_PER_SECOND);
    return seconds ? `${minutes}m ${seconds}s` : `${minutes}m`;
  }
  const hours = Math.floor(ms / MS_PER_HOUR);
  const minutes = Math.round((ms % MS_PER_HOUR) / MS_PER_MINUTE);
  return minutes ? `${hours}h ${minutes}m` : `${hours}h`;
};

const formatOffsetLabel = (ms?: number): string => {
  if (ms === undefined || !Number.isFinite(ms) || ms <= 0) {
    return "start";
  }
  return `+${formatDurationLabel(ms)}`;
};

/** `run.branch.created` -> `Run branch created`, for event names we have no copy for. */
export const humanizeEventType = (value: string): string => {
  const cleaned = value.replace(/[._-]+/g, " ").trim();
  if (!cleaned) {
    return "Activity";
  }
  return cleaned.charAt(0).toUpperCase() + cleaned.slice(1).toLowerCase();
};

const FAILURE_STATUSES = ["failed", "error", "cancelled", "canceled"];
const COMPLETION_STATUSES = ["completed", "complete", "success", "succeeded"];

const includesAny = (value: string, needles: string[]) =>
  needles.some((needle) => value.includes(needle));

const classifyEvent = (item: TraceTimelineItem): Classification => {
  const eventType = (item.eventType ?? item.title ?? "").toLowerCase();
  const detail = (item.detail ?? "").toLowerCase();
  const level = (item.level ?? "").toLowerCase();
  const status = (item.status ?? "").toLowerCase();
  const actor = (item.actor ?? "").toLowerCase();

  if (
    level === "error" ||
    eventType === "run.failed" ||
    eventType === "workspace.error" ||
    includesAny(status, FAILURE_STATUSES)
  ) {
    return { kind: "failed", label: "Something went wrong", tone: "error" };
  }

  if (eventType === "session.promoted" || eventType === "run.created") {
    return { kind: "received", label: "Request received", tone: "neutral" };
  }

  if (eventType === "message.created" || eventType === "message.completed") {
    // Backend actors are "user" | "assistant" | "tool". Only an explicit
    // assistant message is the answer — defaulting an unknown actor to the
    // answer would drop a phase boundary and mis-order the whole feed.
    if (actor === "assistant") {
      return { kind: "answer", label: "Wrote the answer", tone: "success" };
    }
    if (actor === "tool") {
      return {
        kind: "working",
        label: "Working through the request",
        tone: "active",
      };
    }
    return { kind: "received", label: "Request received", tone: "neutral" };
  }

  if (eventType === "message.delta") {
    return { kind: "answer", label: "Wrote the answer", tone: "active" };
  }

  if (eventType === "workspace.build.started") {
    return { kind: "started", label: "Started working", tone: "active" };
  }

  if (eventType === "run.completed") {
    return { kind: "done", label: "Finished", tone: "success" };
  }

  if (eventType === "run.status.updated" || eventType === "run.stage.updated") {
    if (includesAny(detail, COMPLETION_STATUSES)) {
      return { kind: "done", label: "Finished", tone: "success" };
    }
    if (includesAny(detail, FAILURE_STATUSES)) {
      return { kind: "failed", label: "Something went wrong", tone: "error" };
    }
    return { kind: "started", label: "Started working", tone: "active" };
  }

  if (eventType.startsWith("evidence.")) {
    return { kind: "sources", label: "Gathered sources", tone: "neutral" };
  }

  if (eventType.startsWith("guardrail.")) {
    return { kind: "checks", label: "Ran safety checks", tone: "neutral" };
  }

  if (eventType.startsWith("approval.")) {
    return eventType === "approval.resolved"
      ? { kind: "approval", label: "Approval resolved", tone: "success" }
      : { kind: "approval", label: "Waiting for approval", tone: "warning" };
  }

  if (eventType.startsWith("memory.")) {
    return { kind: "memory", label: "Updated memory", tone: "neutral" };
  }

  if (eventType === "trace.event.created" || level === "warning") {
    return {
      kind: "working",
      label: "Working through the request",
      tone: level === "warning" ? "warning" : "active",
    };
  }

  return {
    kind: "other",
    label: humanizeEventType(item.eventType ?? item.title ?? ""),
    tone: "neutral",
  };
};

const describeStep = (kind: TraceActivityKind, eventCount: number): string => {
  const plural = eventCount === 1 ? "step" : "steps";
  switch (kind) {
    case "received":
      return "Your prompt was accepted and a run was created.";
    case "started":
      return "The agent picked up the request and began processing.";
    case "working":
      return `Reasoning and internal tool calls · ${eventCount} ${plural}.`;
    case "sources":
      return eventCount === 1
        ? "Collected 1 supporting source."
        : `Collected ${eventCount} supporting sources.`;
    case "checks":
      return eventCount === 1
        ? "Ran 1 safety check."
        : `Ran ${eventCount} safety checks.`;
    case "approval":
      return "A human decision was required before continuing.";
    case "memory":
      return "Stored context for future turns.";
    case "answer":
      return "Composed and delivered the response.";
    case "done":
      return "The run completed.";
    case "failed":
      return "The run stopped before finishing.";
    default:
      return `${eventCount} ${plural} recorded.`;
  }
};

/**
 * Groups consecutive same-kind events into steps.
 *
 * A step's duration runs to the start of the next step (not to its own last
 * event), so the phases add up to the wall-clock run duration the way a user
 * would expect. The final step falls back to its own span.
 */
export const normalizeTraceActivity = (
  timeline: TraceTimelineItem[] = [],
): TraceActivity => {
  if (timeline.length === 0) {
    return { steps: [], eventCount: 0, turnCount: 0, hasError: false };
  }

  type Group = {
    classification: Classification;
    items: TraceTimelineItem[];
    startMs?: number;
    endMs?: number;
    turnIndex: number;
  };

  const groups: Group[] = [];
  // A session can hold several prompts. Tracking turns keeps a step from
  // absorbing the user's idle time between one answer and the next prompt.
  let turnIndex = 0;
  let turnHasEnded = false;

  for (const item of timeline) {
    const classification = classifyEvent(item);
    const timestamp = parseTimestamp(item.time);

    if (turnHasEnded && classification.kind === "received") {
      turnIndex += 1;
      turnHasEnded = false;
    }
    if (isTerminalKind(classification.kind)) {
      turnHasEnded = true;
    }

    // Setup events interleave (run.created, status change, message.created,
    // build.started), so consecutive-only grouping alternates phases. Fold
    // those back into their earlier group, but only while everything since is
    // also setup — a "working" event after the answer is a real second phase
    // and must stay where it is.
    const last = groups.at(-1);
    let target =
      last && last.classification.kind === classification.kind
        ? last
        : undefined;

    if (!target && isSetupKind(classification.kind)) {
      for (let index = groups.length - 1; index >= 0; index -= 1) {
        if (
          groups[index].turnIndex !== turnIndex ||
          !isSetupKind(groups[index].classification.kind)
        ) {
          break;
        }
        if (groups[index].classification.kind === classification.kind) {
          target = groups[index];
          break;
        }
      }
    }

    if (target) {
      target.items.push(item);
      if (timestamp !== undefined) {
        target.startMs = Math.min(target.startMs ?? timestamp, timestamp);
        target.endMs = Math.max(target.endMs ?? timestamp, timestamp);
      }
      // A warning or error anywhere in the group should surface on the step.
      if (
        classification.tone === "warning" ||
        classification.tone === "error"
      ) {
        target.classification = classification;
      }
      continue;
    }

    groups.push({
      classification,
      items: [item],
      startMs: timestamp,
      endMs: timestamp,
      turnIndex,
    });
  }

  const runStartMs = groups.find(
    (group) => group.startMs !== undefined,
  )?.startMs;

  const steps = groups.map((group, index) => {
    // Run to the start of the next phase so single-event steps still show the
    // time they actually occupied, but never shorter than the group's own span
    // (merged setup phases can overlap the phase that follows). Only phases in
    // the same turn count — otherwise the last step of a turn would swallow the
    // user's idle time until the next prompt.
    const nextStartMs = groups
      .slice(index + 1)
      .filter((candidate) => candidate.turnIndex === group.turnIndex)
      .map((candidate) => candidate.startMs)
      .filter((value): value is number => value !== undefined)
      .reduce<number | undefined>(
        (earliest, value) =>
          earliest === undefined ? value : Math.min(earliest, value),
        undefined,
      );
    const endMs =
      nextStartMs !== undefined && group.endMs !== undefined
        ? Math.max(nextStartMs, group.endMs)
        : (nextStartMs ?? group.endMs);
    const durationMs =
      group.startMs !== undefined && endMs !== undefined
        ? endMs - group.startMs
        : undefined;
    const offsetMs =
      group.startMs !== undefined && runStartMs !== undefined
        ? group.startMs - runStartMs
        : undefined;
    const firstItem = group.items[0];

    return {
      id: `trace-activity-${index}-${firstItem.id}`,
      kind: group.classification.kind,
      label: group.classification.label,
      description: describeStep(group.classification.kind, group.items.length),
      tone: group.classification.tone,
      offsetLabel: formatOffsetLabel(offsetMs),
      clockLabel: formatClockLabel(firstItem.time),
      turnIndex: group.turnIndex,
      durationMs: durationMs !== undefined && durationMs > 0 ? durationMs : 0,
      durationLabel:
        durationMs !== undefined && durationMs > 0
          ? formatDurationLabel(durationMs)
          : undefined,
      eventCount: group.items.length,
      details: group.items.map((item) => ({
        id: item.id,
        clockLabel: formatClockLabel(item.time),
        offsetLabel: formatOffsetLabel(
          parseTimestamp(item.time) !== undefined && runStartMs !== undefined
            ? (parseTimestamp(item.time) as number) - runStartMs
            : undefined,
        ),
        title: item.eventType ?? item.title ?? "",
        detail: item.detail ?? "",
      })),
    } satisfies TraceActivityStep;
  });

  // Time actually spent working: each turn's own span, summed. Deliberately
  // not last-event-minus-first-event, which across turns is mostly the user
  // thinking between prompts and would read as a 48-minute agent run. Summing
  // step durations instead would double-count the overlap between merged setup
  // phases, so measure each turn end-to-end.
  const turnSpans = new Map<number, { start: number; end: number }>();
  for (const group of groups) {
    if (group.startMs === undefined || group.endMs === undefined) {
      continue;
    }
    const span = turnSpans.get(group.turnIndex);
    if (span) {
      span.start = Math.min(span.start, group.startMs);
      span.end = Math.max(span.end, group.endMs);
    } else {
      turnSpans.set(group.turnIndex, {
        start: group.startMs,
        end: group.endMs,
      });
    }
  }
  const activeDurationMs = [...turnSpans.values()].reduce(
    (total, span) => total + (span.end - span.start),
    0,
  );

  return {
    steps,
    eventCount: timeline.length,
    turnCount: (groups.at(-1)?.turnIndex ?? 0) + 1,
    totalDurationLabel:
      activeDurationMs > 0 ? formatDurationLabel(activeDurationMs) : undefined,
    hasError: steps.some((step) => step.tone === "error"),
  };
};
