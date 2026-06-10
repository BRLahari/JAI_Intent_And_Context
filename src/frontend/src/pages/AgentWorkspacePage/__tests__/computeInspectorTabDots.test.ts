import {
  computeInspectorTabDots,
  type InspectorActionState,
} from "../inspectorTabDots";
import type {
  AgentWorkspaceRun,
  InspectorSectionMap,
  WorkspaceTab,
} from "../types";

const buildRun = (
  overrides: Partial<AgentWorkspaceRun> = {},
): AgentWorkspaceRun => ({
  id: "run-1",
  title: "Run",
  runDisplayId: "run · 1",
  agentName: "agent",
  agentPath: "agent → responder",
  environment: "STAGING",
  scope: "workspace",
  tenant: "tenant",
  startedAt: "2026-01-03T12:00:00Z",
  initiatedBy: "user@example.com",
  status: "RUNNING",
  currentStep: 1,
  totalSteps: 1,
  stages: [],
  plan: [],
  toolChoices: [],
  metrics: {
    p95Ms: 100,
    tokenCount: 10,
    costUsd: 0.01,
    eventCount: 1,
    retryCount: 0,
    spikeCount: 0,
    budgetUsedLabel: "$0.01 / $1.00",
  },
  approval: {
    id: "approval-1",
    pendingCount: 0,
    title: "No approval",
    description: "No approval needed",
    recommendedAction: "review",
  },
  uncertainty: { level: "low", confidence: 0.95, reasons: [] },
  evidence: {
    warehouse: "warehouse",
    source: "source",
    freshness: "fresh",
    rowsScanned: "10",
    queryHash: "hash",
  },
  guardrails: { passed: 1, total: 1, status: "pass" },
  trace: {
    activeTab: "timeline",
    tabs: ["timeline", "raw", "guardrails", "retries"],
    axisLabels: [],
    lanes: [],
    segments: [],
    retryGroups: [],
  },
  events: [],
  guardrailChecks: [
    { id: "guardrail-1", name: "Guardrail", status: "pass", detail: "ok" },
  ],
  guardrailEvents: [],
  evidenceSources: [
    {
      id: "source-1",
      name: "Source",
      type: "table",
      freshness: "fresh",
      confidence: 0.95,
      freshnessScore: 95,
      metadata: {},
    },
  ],
  traceEvents: [],
  memoryLedger: [],
  opsEvalMetrics: [
    {
      id: "ops-1",
      name: "quality",
      score: 0.95,
      threshold: 0.8,
      status: "pass",
    },
  ],
  latencySamples: [],
  ...overrides,
});

const buildSections = (
  overrides: Partial<InspectorSectionMap> = {},
): InspectorSectionMap => ({
  overview: {
    data: buildRun(),
    isLoading: false,
  },
  guardrails: {
    data: {
      summary: buildRun().guardrails,
      checks: buildRun().guardrailChecks,
      events: buildRun().guardrailEvents,
    },
    isLoading: false,
    error: null,
  },
  evidence: {
    data: {
      summaryCards: [],
      sourceRows: [
        {
          id: "source-1",
          name: "Source",
          typeLabel: "table",
          freshnessLabel: "fresh",
          confidenceLabel: "95%",
          detail: "table · fresh fresh · conf 95%",
          confidence: 0.95,
          freshnessScore: 95,
          metadata: {},
        },
      ],
      confidenceLabel: "95%",
      confidence: 0.95,
      freshnessLabel: "fresh",
      freshnessItems: [
        {
          id: "source-1-freshness",
          label: "Source",
          valueLabel: "fresh",
          freshnessScore: 95,
        },
      ],
    },
    isLoading: false,
    error: null,
  },
  trace: { data: {}, isLoading: false, error: null },
  memory: {
    data: { items: [], safetySummary: [] },
    isLoading: false,
    error: null,
  },
  ops: {
    data: {
      evalMetrics: [],
      signals: [],
      latencySamples: [],
      regressionWatch: {
        openCount: 0,
        label: "open regressions",
        trendPoints: [],
      },
      summary: {
        retryCount: 0,
        spikeCount: 0,
        eventCount: 0,
        budgetUsedLabel: "0%",
      },
      computedAt: null,
    },
    isLoading: false,
    error: null,
  },
  ...overrides,
});

const nonOverviewTabs: WorkspaceTab[] = [
  "guardrails",
  "evidence",
  "trace",
  "memory",
  "ops",
];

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
  it.each(["none", "local-shell"] as const)(
    "returns false for every tab when session state is %s",
    (sessionState) => {
      const sections = buildSections({
        evidence: {
          data: undefined,
          isLoading: false,
          error: new Error("Evidence failed"),
        },
      });

      expect(
        computeInspectorTabDots(buildRun(), sections, { sessionState }),
      ).toEqual({
        guardrails: false,
        evidence: false,
        trace: false,
        memory: false,
        ops: false,
      });
    },
  );

  it("does not mark Evidence when lazy data has not been attempted", () => {
    const sections = buildSections({
      evidence: { data: undefined, isLoading: false, error: null },
    });

    expect(
      computePersistedInspectorTabDots(buildRun(), sections).evidence,
    ).toBe(false);
  });

  it("marks Evidence when attempted normalized data has explicit empty source rows", () => {
    const sections = buildSections();
    sections.evidence.data = { ...sections.evidence.data!, sourceRows: [] };

    expect(
      computePersistedInspectorTabDots(buildRun(), sections).evidence,
    ).toBe(true);
  });

  it("marks Evidence for explicit stale freshness", () => {
    const sections = buildSections();
    sections.evidence.data = {
      ...sections.evidence.data!,
      freshnessStatus: "stale",
    };

    expect(
      computePersistedInspectorTabDots(buildRun(), sections).evidence,
    ).toBe(true);
  });

  it("returns no dots for empty normalized trace, guardrails, memory, and ops data while marking explicit empty evidence", () => {
    const sections = buildSections({
      guardrails: {
        data: {
          summary: { passed: 0, total: 0, status: "pass" },
          checks: [],
          events: [],
        },
        isLoading: false,
        error: null,
      },
      evidence: {
        data: {
          summaryCards: [],
          sourceRows: [],
          confidenceLabel: "—",
          freshnessLabel: "—",
          freshnessItems: [],
        },
        isLoading: false,
        error: null,
      },
      trace: {
        data: {
          summary: { timeline: [], handoffRows: [] },
          detail: { rawEvents: [], retryGroups: [], lanes: [], segments: [] },
        },
        isLoading: false,
        isFetching: false,
        error: null,
      },
      traceSummary: {
        data: { timeline: [], handoffRows: [] },
        isLoading: false,
        isFetching: false,
        error: null,
      },
      traceDetail: {
        data: { rawEvents: [], retryGroups: [], lanes: [], segments: [] },
        isLoading: false,
        isFetching: false,
        error: null,
      },
      memory: {
        data: { items: [], safetySummary: [] },
        isLoading: false,
        error: null,
      },
      ops: {
        data: {
          evalMetrics: [],
          signals: [],
          latencySamples: [],
          regressionWatch: {
            openCount: 0,
            label: "open regressions",
            trendPoints: [],
          },
          summary: {
            retryCount: 0,
            spikeCount: 0,
            eventCount: 0,
            budgetUsedLabel: "0%",
          },
          computedAt: null,
        },
        isLoading: false,
        error: null,
      },
    });

    expect(computePersistedInspectorTabDots(buildRun(), sections)).toEqual({
      guardrails: false,
      evidence: true,
      trace: false,
      memory: false,
      ops: false,
    });
  });

  it.each(["warning", "error"] as const)(
    "marks Trace for API-backed %s raw events",
    (level) => {
      const sections = buildSections({
        traceDetail: {
          data: {
            rawEvents: [
              {
                id: `raw-${level}`,
                timestamp: "2026-01-03T12:00:00Z",
                laneId: "agent",
                level,
                message: `${level} event`,
              },
            ],
            retryGroups: [],
            lanes: [],
            segments: [],
          },
          isLoading: false,
          error: null,
        },
      });

      expect(computePersistedInspectorTabDots(buildRun(), sections).trace).toBe(
        true,
      );
    },
  );

  it("marks Trace for retry groups even when the group has no unavailable marker", () => {
    const sections = buildSections({
      traceDetail: {
        data: {
          rawEvents: [],
          retryGroups: [{ id: "retry-plain", label: "Retry", count: 1 }],
          lanes: [],
          segments: [],
        },
        isLoading: false,
        error: null,
      },
    });

    expect(computePersistedInspectorTabDots(buildRun(), sections).trace).toBe(
      true,
    );
  });

  it("marks Trace when a completed run has no trace data", () => {
    const sections = buildSections({
      trace: {
        data: {
          summary: { timeline: [], handoffRows: [] },
          detail: { rawEvents: [], retryGroups: [], lanes: [], segments: [] },
        },
        isLoading: false,
        error: null,
      },
      traceSummary: {
        data: { timeline: [], handoffRows: [] },
        isLoading: false,
        error: null,
      },
      traceDetail: {
        data: { rawEvents: [], retryGroups: [], lanes: [], segments: [] },
        isLoading: false,
        error: null,
      },
    });

    expect(
      computePersistedInspectorTabDots(
        { ...buildRun(), status: "COMPLETED" },
        sections,
      ).trace,
    ).toBe(true);
  });

  it.each(nonOverviewTabs)(
    "returns false for %s when normalized data has no warning signals",
    (tab) => {
      expect(
        computePersistedInspectorTabDots(buildRun(), buildSections())[tab],
      ).toBe(false);
    },
  );

  it.each(nonOverviewTabs)(
    "returns true for %s when the corresponding inspector endpoint errors",
    (tab) => {
      expect(
        computePersistedInspectorTabDots(
          buildRun(),
          buildSections({
            [tab]: {
              data: undefined,
              isLoading: false,
              error: new Error(`${tab} failed`),
            },
          }),
        )[tab],
      ).toBe(true);
    },
  );

  it("marks Ops for a warning eval metric", () => {
    const sections = buildSections();
    sections.ops.data = {
      ...sections.ops.data!,
      evalMetrics: [
        {
          id: "metric-warning",
          name: "Warning metric",
          score: 0.7,
          threshold: 0.8,
          status: "warning",
        },
      ],
    };

    expect(computePersistedInspectorTabDots(buildRun(), sections).ops).toBe(
      true,
    );
  });

  it("marks Ops for a failed eval metric", () => {
    const sections = buildSections();
    sections.ops.data = {
      ...sections.ops.data!,
      evalMetrics: [
        {
          id: "metric-failed",
          name: "Failed metric",
          score: 0.4,
          threshold: 0.8,
          status: "failed",
        },
      ],
    };

    expect(computePersistedInspectorTabDots(buildRun(), sections).ops).toBe(
      true,
    );
  });

  it("marks Ops for a warning signal", () => {
    const sections = buildSections();
    sections.ops.data = {
      ...sections.ops.data!,
      signals: [
        {
          id: "signal-warning",
          label: "Normalized warning signal",
          value: "watch",
          tone: "warning",
        },
      ],
    };

    expect(computePersistedInspectorTabDots(buildRun(), sections).ops).toBe(
      true,
    );
  });

  it("marks Ops for regression openCount greater than zero", () => {
    const sections = buildSections();
    sections.ops.data = {
      ...sections.ops.data!,
      regressionWatch: {
        openCount: 2,
        label: "open regressions",
        trendPoints: [0, 2],
      },
    };

    expect(computePersistedInspectorTabDots(buildRun(), sections).ops).toBe(
      true,
    );
  });

  it("marks Ops for an endpoint error", () => {
    const sections = buildSections({
      ops: {
        data: undefined,
        isLoading: false,
        error: new Error("Ops endpoint failed"),
      },
    });

    expect(computePersistedInspectorTabDots(buildRun(), sections).ops).toBe(
      true,
    );
  });

  it("sets only the Memory dot for memory action errors", () => {
    expect(
      computePersistedInspectorTabDots(buildRun(), buildSections(), {
        memory: { error: "Rollback failed" },
      }),
    ).toEqual({
      guardrails: false,
      evidence: false,
      trace: false,
      memory: true,
      ops: false,
    });
  });

  it("sets only the Ops dot for ops action errors", () => {
    expect(
      computePersistedInspectorTabDots(buildRun(), buildSections(), {
        ops: { error: "Ops export failed" },
      }),
    ).toEqual({
      guardrails: false,
      evidence: false,
      trace: false,
      memory: false,
      ops: true,
    });
  });

  it("sets the Trace dot for trace action errors", () => {
    expect(
      computePersistedInspectorTabDots(buildRun(), buildSections(), {
        trace: { error: "Trace export failed" },
      }).trace,
    ).toBe(true);
  });

  it("sets the Overview dot for approval action errors", () => {
    expect(
      computePersistedInspectorTabDots(buildRun(), buildSections(), {
        approval: { error: "Approval failed" },
      }).overview,
    ).toBe(true);
  });
});
