import { MOCK_AGENT_WORKSPACE_RUN } from "../__fixtures__/agentWorkspaceRunFixtures";
import { computeInspectorTabDots } from "../inspectorTabDots";
import type { AgentWorkspaceRun, InspectorSectionMap } from "../types";

const buildSections = (run: AgentWorkspaceRun): InspectorSectionMap => ({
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
      trace: run.trace,
      traceEvents: run.traceEvents,
      retryGroups: run.trace.retryGroups,
      latencySamples: run.latencySamples,
      metrics: run.metrics,
    },
    isLoading: false,
  },
  memory: {
    data: { memoryLedger: run.memoryLedger },
    isLoading: false,
  },
  ops: {
    data: {
      opsEvalMetrics: run.opsEvalMetrics,
      latencySamples: run.latencySamples,
      metrics: run.metrics,
      opsSignals: [],
      regressionWatch: { openCount: 0 },
    },
    isLoading: false,
  },
});

const buildQuietRun = (): AgentWorkspaceRun => ({
  ...MOCK_AGENT_WORKSPACE_RUN,
  guardrails: { ...MOCK_AGENT_WORKSPACE_RUN.guardrails, status: "pass" },
  metrics: {
    ...MOCK_AGENT_WORKSPACE_RUN.metrics,
    retryCount: 0,
    spikeCount: 0,
  },
  guardrailChecks: MOCK_AGENT_WORKSPACE_RUN.guardrailChecks.map((check) => ({
    ...check,
    status: "pass",
  })),
  guardrailEvents: MOCK_AGENT_WORKSPACE_RUN.guardrailEvents.map((event) => ({
    ...event,
    status: "pass",
  })),
  evidenceSources: MOCK_AGENT_WORKSPACE_RUN.evidenceSources.map((source) => ({
    ...source,
    confidence: 0.99,
    freshnessScore: 99,
    metadata: {},
  })),
  trace: { ...MOCK_AGENT_WORKSPACE_RUN.trace, retryGroups: [] },
  traceEvents: MOCK_AGENT_WORKSPACE_RUN.traceEvents.map((event) => ({
    ...event,
    level: "info",
  })),
  memoryLedger: MOCK_AGENT_WORKSPACE_RUN.memoryLedger.map((row) => ({
    ...row,
    redactedValue: null,
    rollbackAllowed: false,
    metadata: {},
  })),
  opsEvalMetrics: MOCK_AGENT_WORKSPACE_RUN.opsEvalMetrics.map((metric) => ({
    ...metric,
    status: "pass",
  })),
});

describe("computeInspectorTabDots", () => {
  it("returns no attention dots for quiet normalized run data", () => {
    const run = buildQuietRun();

    expect(computeInspectorTabDots(run, buildSections(run))).toEqual({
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
    sections.trace.data = {
      ...sections.trace.data,
      traceEvents: [{ ...run.traceEvents[0], level: "error" }],
      retryGroups: [{ id: "retry-1", label: "Retry", count: 1 }],
    };
    sections.memory.data = {
      memoryLedger: [
        {
          ...run.memoryLedger[0],
          rollbackAllowed: true,
          metadata: { redacted: true },
        },
      ],
    };
    sections.ops.data = {
      ...sections.ops.data,
      opsEvalMetrics: [{ ...run.opsEvalMetrics[0], status: "failed" }],
      opsSignals: [
        { id: "signal-1", label: "Warning", value: "on", tone: "warning" },
      ],
      metrics: { ...run.metrics, spikeCount: 1 },
      regressionWatch: { openCount: 1 },
    };

    expect(
      computeInspectorTabDots(run, sections, {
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

  it("marks trace for unexpected unavailable data without reading UI state", () => {
    const run = buildQuietRun();
    const sections = buildSections(run);
    sections.trace.data = undefined;

    expect(computeInspectorTabDots(run, sections).trace).toBe(true);
  });
});
