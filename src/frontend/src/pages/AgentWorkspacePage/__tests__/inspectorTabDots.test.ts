import { TEST_AGENT_WORKSPACE_RUN } from "../__fixtures__/agentWorkspaceRunFixtures";
import {
  computeInspectorTabDots,
  type InspectorActionState,
} from "../inspectorTabDots";
import type { AgentWorkspaceRun, InspectorSectionMap } from "../types";

const buildSections = (run: AgentWorkspaceRun): InspectorSectionMap => ({
  overview: {
    data: run,
    isLoading: false,
  },
  guardrails: {
    data: {
      summary: run.guardrails,
      checks: run.guardrailChecks,
      events: run.guardrailEvents,
    },
    isLoading: false,
  },
  evidence: {
    data: {
      summaryCards: [
        {
          id: "sources",
          label: "Sources",
          value: String(run.evidenceSources.length),
        },
      ],
      sourceRows: run.evidenceSources.map((source) => ({
        id: source.id,
        name: source.name,
        typeLabel: source.type,
        freshnessLabel: source.freshness,
        confidenceLabel: `${Math.round(source.confidence * 100)}%`,
        detail: `${source.type} · fresh ${source.freshness} · conf ${Math.round(source.confidence * 100)}%`,
        confidence: source.confidence,
        freshnessScore: source.freshnessScore,
        metadata: source.metadata,
      })),
      confidenceLabel: "99%",
      confidence: 0.99,
      freshnessLabel: run.evidence.freshness,
      freshnessItems: run.evidenceSources.map((source) => ({
        id: `${source.id}-freshness`,
        label: source.name,
        valueLabel: source.freshness,
        freshnessScore: source.freshnessScore,
      })),
    },
    isLoading: false,
  },
  trace: {
    data: {
      summary: {
        timeline: run.traceEvents.map((event) => ({
          id: `${event.id}-timeline`,
          tone: event.level === "info" ? "blue" : "amber",
          time: event.timestamp,
          title: event.laneId,
          detail: event.message,
        })),
        handoffRows: [],
      },
      detail: {
        rawEvents: run.traceEvents,
        warningEvents: run.traceEvents.filter((event) =>
          ["warning", "error"].includes(event.level),
        ),
        retryGroups: run.trace.retryGroups ?? [],
        lanes: run.trace.lanes,
        segments: run.trace.segments,
      },
      trace: run.trace,
      traceEvents: run.traceEvents,
      retryGroups: run.trace.retryGroups,
      latencySamples: run.latencySamples,
      metrics: run.metrics,
    },
    isLoading: false,
  },
  traceSummary: {
    data: {
      timeline: run.traceEvents.map((event) => ({
        id: `${event.id}-timeline`,
        tone: event.level === "info" ? "blue" : "amber",
        time: event.timestamp,
        title: event.laneId,
        detail: event.message,
      })),
      handoffRows: [],
    },
    isLoading: false,
  },
  traceDetail: {
    data: {
      rawEvents: run.traceEvents,
      warningEvents: run.traceEvents.filter((event) =>
        ["warning", "error"].includes(event.level),
      ),
      retryGroups: run.trace.retryGroups ?? [],
      lanes: run.trace.lanes,
      segments: run.trace.segments,
    },
    isLoading: false,
  },
  memory: {
    data: {
      items: run.memoryLedger.map((row) => ({
        ...row,
        displayKey: row.key,
        displayValue: row.value || "—",
        displayText: row.value ? `${row.key} = ${row.value}` : row.key,
        canRollback: row.rollbackAllowed === true,
      })),
      safetySummary: [],
    },
    isLoading: false,
  },
  ops: {
    data: {
      evalMetrics: run.opsEvalMetrics,
      latencySamples: run.latencySamples,
      signals: [],
      regressionWatch: {
        openCount: 0,
        label: "open regressions",
        trendPoints: [],
      },
      summary: {
        retryCount: run.metrics.retryCount,
        spikeCount: run.metrics.spikeCount,
        eventCount: run.metrics.eventCount,
        budgetUsedLabel: run.metrics.budgetUsedLabel,
      },
      computedAt: null,
    },
    isLoading: false,
  },
});

const buildQuietRun = (): AgentWorkspaceRun => ({
  ...TEST_AGENT_WORKSPACE_RUN,
  guardrails: { ...TEST_AGENT_WORKSPACE_RUN.guardrails, status: "pass" },
  metrics: {
    ...TEST_AGENT_WORKSPACE_RUN.metrics,
    retryCount: 0,
    spikeCount: 0,
  },
  guardrailChecks: TEST_AGENT_WORKSPACE_RUN.guardrailChecks.map((check) => ({
    ...check,
    status: "pass",
  })),
  guardrailEvents: TEST_AGENT_WORKSPACE_RUN.guardrailEvents.map((event) => ({
    ...event,
    status: "pass",
  })),
  evidenceSources: TEST_AGENT_WORKSPACE_RUN.evidenceSources.map((source) => ({
    ...source,
    confidence: 0.99,
    freshnessScore: 99,
    metadata: {},
  })),
  trace: { ...TEST_AGENT_WORKSPACE_RUN.trace, retryGroups: [] },
  traceEvents: TEST_AGENT_WORKSPACE_RUN.traceEvents.map((event) => ({
    ...event,
    level: "info",
  })),
  memoryLedger: TEST_AGENT_WORKSPACE_RUN.memoryLedger.map((row) => ({
    ...row,
    redactedValue: null,
    rollbackAllowed: false,
    metadata: {},
  })),
  opsEvalMetrics: TEST_AGENT_WORKSPACE_RUN.opsEvalMetrics.map((metric) => ({
    ...metric,
    status: "pass",
  })),
});

const computePersistedInspectorTabDots = (
  run: AgentWorkspaceRun,
  sections: InspectorSectionMap,
  actionState: InspectorActionState = {},
) =>
  computeInspectorTabDots(run, sections, {
    sessionState: "persisted-run",
    ...actionState,
  });

describe("computeInspectorTabDots", () => {
  it("returns no attention dots for quiet normalized run data", () => {
    const run = buildQuietRun();

    expect(computePersistedInspectorTabDots(run, buildSections(run))).toEqual({
      guardrails: false,
      evidence: false,
      trace: false,
      memory: false,
      ops: false,
    });
  });

  it("marks tabs for section-specific attention rules", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);
    sections.guardrails.data = {
      summary: run.guardrails,
      events: run.guardrailEvents,
      checks: [{ ...run.guardrailChecks[0], status: "warn" }],
    };
    sections.evidence.data = {
      ...sections.evidence.data!,
      sourceRows: [
        {
          id: run.evidenceSources[0].id,
          name: run.evidenceSources[0].name,
          typeLabel: run.evidenceSources[0].type,
          freshnessLabel: run.evidenceSources[0].freshness,
          confidenceLabel: "40%",
          detail: "table · fresh fresh · conf 40%",
          confidence: 0.4,
          freshnessScore: 20,
          metadata: { restricted: true },
        },
      ],
    };
    sections.traceDetail!.data = {
      ...sections.traceDetail!.data!,
      rawEvents: [{ ...run.traceEvents[0], level: "error" }],
      retryGroups: [{ id: "retry-1", label: "Retry", count: 1 }],
    };
    sections.memory.data = {
      items: [
        {
          ...run.memoryLedger[0],
          displayKey: run.memoryLedger[0].key,
          displayValue: run.memoryLedger[0].value || "—",
          displayText: run.memoryLedger[0].value
            ? `${run.memoryLedger[0].key} = ${run.memoryLedger[0].value}`
            : run.memoryLedger[0].key,
          canRollback: true,
          rollbackAllowed: true,
          metadata: { redacted: true },
        },
      ],
      safetySummary: [],
    };
    sections.ops.data = {
      ...sections.ops.data,
      evalMetrics: [{ ...run.opsEvalMetrics[0], status: "failed" }],
      signals: [
        { id: "signal-1", label: "Warning", value: "on", tone: "warning" },
      ],
      latencySamples: run.latencySamples,
      summary: {
        retryCount: run.metrics.retryCount,
        spikeCount: 1,
        eventCount: run.metrics.eventCount,
        budgetUsedLabel: run.metrics.budgetUsedLabel,
      },
      regressionWatch: {
        openCount: 1,
        label: "open regressions",
        trendPoints: [0, 1],
      },
      computedAt: null,
    };

    expect(
      computePersistedInspectorTabDots(run, sections, {
        memory: { error: "Rollback failed" },
      }),
    ).toEqual({
      guardrails: true,
      evidence: true,
      trace: true,
      memory: true,
      ops: true,
    });
  });

  it.each(["none", "local-shell"] as const)(
    "returns all false for %s session state",
    (sessionState) => {
      const run = buildQuietRun();
      const sections = buildSections(run);
      sections.guardrails.error = new Error("Guardrails failed");
      sections.evidence.error = new Error("Evidence failed");
      sections.traceDetail!.data = {
        ...sections.traceDetail!.data!,
        rawEvents: [{ ...run.traceEvents[0], level: "error" }],
      };
      sections.memory.error = new Error("Memory failed");
      sections.ops.error = new Error("Ops failed");

      expect(computeInspectorTabDots(run, sections, { sessionState })).toEqual({
        guardrails: false,
        evidence: false,
        trace: false,
        memory: false,
        ops: false,
      });
    },
  );

  it("does not mark Evidence before lazy evidence data or errors exist", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);
    sections.evidence.data = undefined;
    sections.evidence.error = null;

    expect(computePersistedInspectorTabDots(run, sections).evidence).toBe(
      false,
    );
  });

  it("marks Evidence when normalized sources are empty even if fallback run sources exist", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);
    sections.evidence.data = {
      ...sections.evidence.data!,
      sourceRows: [],
      freshnessItems: [],
    };

    expect(computePersistedInspectorTabDots(run, sections).evidence).toBe(true);
  });

  it("marks Evidence when the evidence endpoint returns an error", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);
    sections.evidence.error = new Error("Evidence failed");

    expect(computePersistedInspectorTabDots(run, sections).evidence).toBe(true);
  });

  it("marks Evidence for top-level and source-level confidence below 0.5", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);
    sections.evidence.data = {
      ...sections.evidence.data!,
      confidence: 0.49,
      sourceRows: sections.evidence.data!.sourceRows.map((source) => ({
        ...source,
        confidence: 0.99,
      })),
    };

    expect(computePersistedInspectorTabDots(run, sections).evidence).toBe(true);

    sections.evidence.data = {
      ...sections.evidence.data!,
      confidence: 0.99,
      sourceRows: [
        {
          ...sections.evidence.data!.sourceRows[0],
          confidence: 0.49,
        },
      ],
    };

    expect(computePersistedInspectorTabDots(run, sections).evidence).toBe(true);
  });

  it("does not mark Evidence for confidence exactly at the 0.5 threshold", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);
    sections.evidence.data = {
      ...sections.evidence.data!,
      confidence: 0.5,
      sourceRows: [
        {
          ...sections.evidence.data!.sourceRows[0],
          confidence: 0.5,
        },
      ],
      freshnessItems: [
        {
          ...sections.evidence.data!.freshnessItems[0],
          freshnessScore: 99,
        },
      ],
    };

    expect(computePersistedInspectorTabDots(run, sections).evidence).toBe(
      false,
    );
  });

  it("does not mark Evidence when null confidence normalizes to an absent numeric value", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);
    const quietEvidenceData = sections.evidence.data!;
    sections.evidence.data = {
      ...quietEvidenceData,
      confidence: undefined,
      sourceRows: quietEvidenceData.sourceRows.map((source) => ({
        ...source,
        confidence: undefined,
        freshnessScore: 99,
        freshnessStatus: undefined,
      })),
      freshnessStatus: undefined,
      freshnessItems: quietEvidenceData.freshnessItems.map((item) => ({
        ...item,
        freshnessScore: 99,
        freshnessStatus: undefined,
      })),
    };

    expect(computePersistedInspectorTabDots(run, sections).evidence).toBe(
      false,
    );
  });

  it.each([
    { freshnessScore: 95, expected: false },
    { freshnessScore: 0.95, expected: false },
    { freshnessScore: 20, expected: true },
    { freshnessScore: 0.2, expected: true },
  ])(
    "uses normalized freshness score $freshnessScore for Evidence warning dots",
    ({ freshnessScore, expected }) => {
      const run = buildQuietRun();
      const sections = buildSections(run);
      const quietEvidenceData = sections.evidence.data!;
      sections.evidence.data = {
        ...quietEvidenceData,
        confidence: 0.99,
        sourceRows: quietEvidenceData.sourceRows.map((source) => ({
          ...source,
          confidence: 0.99,
          freshnessScore,
          freshnessStatus: undefined,
        })),
        freshnessStatus: undefined,
        freshnessItems: quietEvidenceData.freshnessItems.map((item) => ({
          ...item,
          freshnessScore,
          freshnessStatus: undefined,
        })),
      };

      expect(computePersistedInspectorTabDots(run, sections).evidence).toBe(
        expected,
      );
    },
  );

  it("marks Evidence for stale normalized freshness status or numeric freshness score", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);
    sections.evidence.data = {
      ...sections.evidence.data!,
      freshnessStatus: "stale",
    };

    expect(computePersistedInspectorTabDots(run, sections).evidence).toBe(true);

    sections.evidence.data = {
      ...buildSections(run).evidence.data!,
      sourceRows: [
        {
          ...buildSections(run).evidence.data!.sourceRows[0],
          freshnessScore: 79,
        },
      ],
    };

    expect(computePersistedInspectorTabDots(run, sections).evidence).toBe(true);
  });

  it("marks Evidence for stale freshness items even when source rows are otherwise healthy", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);
    const quietEvidenceData = sections.evidence.data!;
    sections.evidence.data = {
      ...quietEvidenceData,
      sourceRows: quietEvidenceData.sourceRows.map((source) => ({
        ...source,
        confidence: 0.99,
        freshnessScore: 99,
        freshnessStatus: undefined,
      })),
      freshnessStatus: undefined,
      freshnessItems: [
        {
          ...quietEvidenceData.freshnessItems[0],
          freshnessScore: 79,
        },
      ],
    };

    expect(computePersistedInspectorTabDots(run, sections).evidence).toBe(true);
  });

  it("marks Evidence for redacted or restricted normalized sources requiring attention", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);
    const quietEvidenceData = sections.evidence.data!;
    sections.evidence.data = {
      ...quietEvidenceData,
      sourceRows: [
        {
          ...quietEvidenceData.sourceRows[0],
          metadata: { access: "restricted" },
        },
      ],
    };

    expect(computePersistedInspectorTabDots(run, sections).evidence).toBe(true);

    const redactedSections = buildSections(run);
    const redactedEvidenceData = redactedSections.evidence.data!;
    redactedSections.evidence.data = {
      ...redactedEvidenceData,
      sourceRows: [
        {
          ...redactedEvidenceData.sourceRows[0],
          nameRedacted: true,
        },
      ],
    };

    expect(
      computePersistedInspectorTabDots(run, redactedSections).evidence,
    ).toBe(true);
  });

  it("marks Memory for a rollbackable row", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);
    sections.memory.data = {
      items: [
        {
          ...sections.memory.data!.items[0],
          rollbackAllowed: true,
          canRollback: true,
          redactedValue: null,
          metadata: {},
        },
      ],
      safetySummary: [],
    };

    expect(computePersistedInspectorTabDots(run, sections).memory).toBe(true);
  });

  it("uses API-normalized memory section rows instead of fallback run ledger rows", () => {
    const run = buildQuietRun();
    run.memoryLedger = run.memoryLedger.map((row) => ({
      ...row,
      redactedValue: "••••",
      rollbackAllowed: true,
    }));
    const sections = buildSections(run);
    sections.memory.data = {
      items: [
        {
          ...sections.memory.data!.items[0],
          rollbackAllowed: false,
          canRollback: false,
          redactedValue: null,
          metadata: {},
        },
      ],
      safetySummary: [],
    };

    expect(computePersistedInspectorTabDots(run, sections).memory).toBe(false);
  });

  it("marks Memory for a redactedValue row without metadata flags", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);
    sections.memory.data = {
      items: [
        {
          ...sections.memory.data!.items[0],
          rollbackAllowed: false,
          canRollback: false,
          redactedValue: "••••",
          metadata: {},
        },
      ],
      safetySummary: [],
    };

    expect(computePersistedInspectorTabDots(run, sections).memory).toBe(true);
  });

  it("marks Memory when normalized row or metadata indicates redacted or restricted", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);
    const restrictedRow = Object.assign(
      {
        ...sections.memory.data!.items[0],
        rollbackAllowed: false,
        canRollback: false,
        redactedValue: null,
        metadata: {},
      },
      { restricted: true },
    );
    sections.memory.data = {
      items: [restrictedRow],
      safetySummary: [],
    };

    expect(computePersistedInspectorTabDots(run, sections).memory).toBe(true);

    const metadataSections = buildSections(run);
    metadataSections.memory.data = {
      items: [
        {
          ...metadataSections.memory.data!.items[0],
          rollbackAllowed: false,
          canRollback: false,
          redactedValue: null,
          metadata: { access: "restricted" },
        },
      ],
      safetySummary: [],
    };

    expect(computePersistedInspectorTabDots(run, metadataSections).memory).toBe(
      true,
    );
  });

  it("marks Memory when the memory endpoint returns an error", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);
    sections.memory.error = new Error("Memory failed");

    expect(computePersistedInspectorTabDots(run, sections).memory).toBe(true);
  });

  it("marks Memory when a memory action reports an error", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);

    expect(
      computePersistedInspectorTabDots(run, sections, {
        memory: { error: "Rollback failed" },
      }).memory,
    ).toBe(true);
  });

  it("marks Trace when either trace endpoint returns an error", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);

    sections.traceSummary!.error = new Error("Trace summary failed");
    expect(computePersistedInspectorTabDots(run, sections).trace).toBe(true);

    sections.traceSummary!.error = null;
    sections.traceDetail!.error = new Error("Trace detail failed");
    expect(computePersistedInspectorTabDots(run, sections).trace).toBe(true);
  });

  it("marks Trace for normalized warning raw events", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);
    sections.traceDetail!.data = {
      ...sections.traceDetail!.data!,
      rawEvents: [{ ...run.traceEvents[0], level: "warning" }],
    };

    expect(computePersistedInspectorTabDots(run, sections).trace).toBe(true);
  });

  it("marks Trace for normalized error raw events", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);
    sections.traceDetail!.data = {
      ...sections.traceDetail!.data!,
      rawEvents: [{ ...run.traceEvents[0], level: "error" }],
    };

    expect(computePersistedInspectorTabDots(run, sections).trace).toBe(true);
  });

  it("marks Trace when normalized retry groups are present", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);
    sections.traceDetail!.data = {
      ...sections.traceDetail!.data!,
      retryGroups: [{ id: "retry-1", label: "Retry", count: 1 }],
    };

    expect(computePersistedInspectorTabDots(run, sections).trace).toBe(true);
  });

  it("does not mark a completed run for absent trace data before trace is attempted", () => {
    const run: AgentWorkspaceRun = {
      ...buildQuietRun(),
      status: "COMPLETED",
      traceEvents: [],
      trace: {
        ...buildQuietRun().trace,
        lanes: [],
        segments: [],
        retryGroups: [],
      },
    };
    const sections = buildSections(run);
    sections.trace.data = undefined;
    sections.traceSummary!.data = undefined;
    sections.traceDetail!.data = undefined;
    sections.trace.error = null;
    sections.traceSummary!.error = null;
    sections.traceDetail!.error = null;

    expect(computePersistedInspectorTabDots(run, sections).trace).toBe(false);
  });

  it("marks Trace for a completed persisted run with no normalized or fallback trace data", () => {
    const run: AgentWorkspaceRun = {
      ...buildQuietRun(),
      status: "COMPLETED",
      traceEvents: [],
      trace: {
        ...buildQuietRun().trace,
        lanes: [],
        segments: [],
        retryGroups: [],
      },
    };
    const sections = buildSections(run);
    sections.trace.data = {
      ...sections.trace.data!,
      traceEvents: [],
      trace: {
        ...run.trace,
        lanes: [],
        segments: [],
        retryGroups: [],
      },
    };
    sections.traceSummary!.data = { timeline: [], handoffRows: [] };
    sections.traceDetail!.data = {
      rawEvents: [],
      retryGroups: [],
      lanes: [],
      segments: [],
    };

    expect(
      computePersistedInspectorTabDots(run, sections, {
        trace: { enabled: true, sessionState: "persisted-run" },
      }).trace,
    ).toBe(true);
  });

  it("does not mark Trace for local shell but keeps inactive Trace warnings visible", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);
    sections.traceDetail!.data = {
      ...sections.traceDetail!.data!,
      rawEvents: [{ ...run.traceEvents[0], level: "error" }],
      retryGroups: [{ id: "retry-1", label: "Retry", count: 1 }],
    };

    expect(
      computeInspectorTabDots(run, sections, {
        sessionState: "local-shell",
        trace: { sessionState: "local-shell" },
      }).trace,
    ).toBe(false);
    expect(
      computeInspectorTabDots(run, sections, {
        sessionState: "persisted-run",
        trace: { enabled: false, sessionState: "persisted-run" },
      }).trace,
    ).toBe(true);
  });
});
