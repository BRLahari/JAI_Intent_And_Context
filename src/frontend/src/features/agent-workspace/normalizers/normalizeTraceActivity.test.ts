import type { TraceTimelineItem } from "@/features/agent-workspace/contracts/agentWorkspaceRun";
import {
  formatDurationLabel,
  humanizeEventType,
  normalizeTraceActivity,
} from "./normalizeTraceActivity";

const item = (
  overrides: Partial<TraceTimelineItem> & Pick<TraceTimelineItem, "id">,
): TraceTimelineItem => ({
  tone: "blue",
  time: "2026-08-05T14:46:06.314032+00:00",
  title: "",
  detail: "",
  ...overrides,
});

/** Mirrors the real run captured from the workspace Trace tab. */
const REAL_RUN_TIMELINE: TraceTimelineItem[] = [
  item({
    id: "1",
    time: "2026-08-05T14:46:06.314032+00:00",
    eventType: "session.promoted",
    detail: "Workspace session promoted to a run",
  }),
  item({
    id: "2",
    time: "2026-08-05T14:46:06.324436+00:00",
    eventType: "run.created",
    detail: "Workspace run created",
  }),
  item({
    id: "3",
    time: "2026-08-05T14:46:06.760511+00:00",
    eventType: "run.status.updated",
    detail: "Run status changed from PENDING to RUNNING",
  }),
  item({
    id: "4",
    time: "2026-08-05T14:46:06.776770+00:00",
    eventType: "message.created",
    actor: "user",
    detail: "User message accepted (221 chars, 0 files)",
  }),
  item({
    id: "5",
    time: "2026-08-05T14:46:07.259422+00:00",
    eventType: "workspace.build.started",
    detail: "Workspace build job started",
  }),
  ...["08.809097", "09.112879", "10.011916", "10.046496", "10.146940"].map(
    (suffix, index) =>
      item({
        id: `trace-${index}`,
        time: `2026-08-05T14:46:${suffix}+00:00`,
        eventType: "trace.event.created",
        detail: "vertex_output_not_chat_visible",
      }),
  ),
  item({
    id: "last",
    time: "2026-08-05T14:46:22.963903+00:00",
    eventType: "trace.event.created",
    detail: "Build add_message partial agent step captured as trace",
  }),
];

describe("normalizeTraceActivity", () => {
  it("collapses a raw run timeline into a short plain-language feed", () => {
    const activity = normalizeTraceActivity(REAL_RUN_TIMELINE);

    expect(activity.eventCount).toBe(11);
    expect(activity.steps.map((step) => step.label)).toEqual([
      "Request received",
      "Started working",
      "Working through the request",
    ]);
    expect(activity.steps.map((step) => step.eventCount)).toEqual([3, 2, 6]);
    expect(activity.hasError).toBe(false);
  });

  it("does not fold a late event back above a later phase", () => {
    const activity = normalizeTraceActivity([
      item({
        id: "a",
        time: "2026-08-05T14:46:00.000Z",
        eventType: "run.created",
      }),
      item({
        id: "b",
        time: "2026-08-05T14:46:01.000Z",
        eventType: "trace.event.created",
      }),
      item({
        id: "c",
        time: "2026-08-05T14:46:02.000Z",
        eventType: "message.created",
        actor: "assistant",
      }),
      item({
        id: "d",
        time: "2026-08-05T14:46:03.000Z",
        eventType: "trace.event.created",
      }),
    ]);

    expect(activity.steps.map((step) => step.kind)).toEqual([
      "received",
      "working",
      "answer",
      "working",
    ]);
  });

  it("groups the repeated internal events into a single counted step", () => {
    const activity = normalizeTraceActivity(REAL_RUN_TIMELINE);
    const workingStep = activity.steps.at(-1);

    expect(workingStep?.kind).toBe("working");
    expect(workingStep?.eventCount).toBe(6);
    expect(workingStep?.description).toContain("6 steps");
    expect(workingStep?.details).toHaveLength(6);
  });

  it("reports total run duration and per-step durations", () => {
    const activity = normalizeTraceActivity(REAL_RUN_TIMELINE);

    expect(activity.totalDurationLabel).toBe("16.6s");
    expect(activity.steps[0].offsetLabel).toBe("start");
    expect(activity.steps[1].offsetLabel).toBe("+446ms");
  });

  it("keeps every raw event reachable through step details", () => {
    const activity = normalizeTraceActivity(REAL_RUN_TIMELINE);
    const detailCount = activity.steps.reduce(
      (total, step) => total + step.details.length,
      0,
    );

    expect(detailCount).toBe(REAL_RUN_TIMELINE.length);
    expect(activity.steps.at(-1)?.details.at(-1)?.detail).toBe(
      "Build add_message partial agent step captured as trace",
    );
  });

  it("classifies assistant messages as the answer step", () => {
    const activity = normalizeTraceActivity([
      item({
        id: "a",
        eventType: "message.created",
        actor: "assistant",
        detail: "Assistant message stored",
      }),
    ]);

    expect(activity.steps[0].kind).toBe("answer");
    expect(activity.steps[0].label).toBe("Wrote the answer");
  });

  it("surfaces failures with an error tone", () => {
    const activity = normalizeTraceActivity([
      item({
        id: "a",
        eventType: "run.created",
        detail: "Workspace run created",
      }),
      item({
        id: "b",
        time: "2026-08-05T14:46:08.000000+00:00",
        eventType: "run.failed",
        level: "error",
        detail: "Run failed",
      }),
    ]);

    expect(activity.hasError).toBe(true);
    expect(activity.steps.at(-1)?.label).toBe("Something went wrong");
    expect(activity.steps.at(-1)?.tone).toBe("error");
  });

  it("treats a completed status update as the finished step", () => {
    const activity = normalizeTraceActivity([
      item({
        id: "a",
        eventType: "run.status.updated",
        detail: "Run status changed from RUNNING to COMPLETED",
      }),
    ]);

    expect(activity.steps[0].kind).toBe("done");
  });

  it("falls back to a humanized label for unmapped event types", () => {
    const activity = normalizeTraceActivity([
      item({ id: "a", eventType: "run.branch.created", detail: "Branch made" }),
    ]);

    expect(activity.steps[0].kind).toBe("other");
    expect(activity.steps[0].label).toBe("Run branch created");
  });

  it("returns an empty activity for an empty timeline", () => {
    expect(normalizeTraceActivity([])).toEqual({
      steps: [],
      eventCount: 0,
      hasError: false,
    });
  });

  it("survives unparseable timestamps without producing NaN labels", () => {
    const activity = normalizeTraceActivity([
      item({ id: "a", time: "not-a-date", eventType: "run.created" }),
      item({ id: "b", time: "", eventType: "trace.event.created" }),
    ]);

    expect(activity.steps).toHaveLength(2);
    expect(activity.totalDurationLabel).toBeUndefined();
    for (const step of activity.steps) {
      expect(step.offsetLabel).toBe("start");
      expect(step.durationLabel).toBeUndefined();
    }
  });
});

describe("formatDurationLabel", () => {
  it.each([
    [420, "420ms"],
    [1000, "1.0s"],
    [16_649, "16.6s"],
    [64_000, "1m 4s"],
    [120_000, "2m"],
    [3_720_000, "1h 2m"],
  ])("formats %ims as %s", (ms, expected) => {
    expect(formatDurationLabel(ms)).toBe(expected);
  });

  it("returns an empty string for invalid input", () => {
    expect(formatDurationLabel(Number.NaN)).toBe("");
    expect(formatDurationLabel(-1)).toBe("");
  });
});

describe("humanizeEventType", () => {
  it("converts dotted event names into sentence case", () => {
    expect(humanizeEventType("run.branch.created")).toBe("Run branch created");
    expect(humanizeEventType("memory_entry_created")).toBe(
      "Memory entry created",
    );
    expect(humanizeEventType("")).toBe("Activity");
  });
});
