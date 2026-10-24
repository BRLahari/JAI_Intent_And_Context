import { act, renderHook } from "@testing-library/react";
import {
  useGetWorkspaceRunEvents,
  useGetWorkspaceRunGuardrails,
  useGetWorkspaceRunOps,
  useGetWorkspaceRunTrace,
  useGetWorkspaceRunTraceSummary,
} from "@/controllers/API/queries/workspace";
import type { AgentWorkspaceRun } from "@/features/agent-workspace/contracts/agentWorkspaceRun";
import type { WorkspaceSidebarSessionItem } from "../contracts/workspaceUiTypes";
import { useWorkspaceTraceConsoleData } from "./useWorkspaceTraceConsoleData";

jest.mock("@/controllers/API/queries/workspace", () => ({
  useGetWorkspaceRunEvents: jest.fn(),
  useGetWorkspaceRunGuardrails: jest.fn(),
  useGetWorkspaceRunOps: jest.fn(),
  useGetWorkspaceRunTrace: jest.fn(),
  useGetWorkspaceRunTraceSummary: jest.fn(),
}));

const mockUseGetWorkspaceRunEvents = jest.mocked(useGetWorkspaceRunEvents);
const mockUseGetWorkspaceRunGuardrails = jest.mocked(
  useGetWorkspaceRunGuardrails,
);
const mockUseGetWorkspaceRunOps = jest.mocked(useGetWorkspaceRunOps);
const mockUseGetWorkspaceRunTrace = jest.mocked(useGetWorkspaceRunTrace);
const mockUseGetWorkspaceRunTraceSummary = jest.mocked(
  useGetWorkspaceRunTraceSummary,
);

const queryResult = <TData>(overrides: Partial<Record<string, unknown>> = {}) =>
  ({
    data: undefined as TData | undefined,
    isLoading: false,
    isFetching: false,
    error: null,
    refetch: jest.fn(),
    ...overrides,
  }) as never;

const persistedSession = (
  overrides: Partial<WorkspaceSidebarSessionItem> = {},
) =>
  ({
    id: "session-1",
    title: "Persisted run",
    agentName: "Agent",
    timeLabel: "now",
    status: "PENDING" as const,
    runId: "run-1",
    isLocalShell: false,
    ...overrides,
  }) satisfies WorkspaceSidebarSessionItem;

const localSession = (overrides: Partial<WorkspaceSidebarSessionItem> = {}) =>
  persistedSession({
    id: "local-session",
    title: "Local shell",
    runId: "local-run",
    isLocalShell: true,
    ...overrides,
  });

const workspaceRun: AgentWorkspaceRun = {
  id: "run-1",
  title: "Run 1",
  runDisplayId: "run · 1",
  agentName: "agent",
  agentPath: "agent → responder",
  environment: "STAGING",
  scope: "workspace",
  tenant: "tenant",
  startedAt: "2026-06-16T00:00:00Z",
  initiatedBy: "User",
  status: "RUNNING" as const,
  currentStep: 1,
  totalSteps: 1,
  stages: [],
  plan: [],
  toolChoices: [],
  guardrails: { passed: 0, total: 0, status: "pass" },
  guardrailChecks: [],
  guardrailEvents: [],
  evidence: {
    warehouse: "",
    source: "",
    freshness: "",
    rowsScanned: "0",
    queryHash: "",
  },
  evidenceSources: [],
  trace: {
    activeTab: "timeline",
    tabs: ["timeline", "raw", "guardrails", "retries"],
    axisLabels: [],
    lanes: [],
    segments: [],
    retryGroups: [],
  },
  traceEvents: [],
  memoryLedger: [],
  opsEvalMetrics: [],
  latencySamples: [],
  metrics: {
    p95Ms: 0,
    tokenCount: 0,
    costUsd: 0,
    eventCount: 0,
    retryCount: 0,
    spikeCount: 0,
    budgetUsedLabel: "0%",
  },
  approval: {
    id: "approval-1",
    pendingCount: 0,
    title: "Approval",
    description: "",
    recommendedAction: "review",
  },
  uncertainty: { level: "low", confidence: 1, reasons: [] },
  events: [],
  display: {},
};

const defaultOptions = () => ({
  selectedRunId: "run-1",
  selectedRunScopedQueryId: "run-1",
  selectedSession: persistedSession(),
  selectedWorkspaceRun: workspaceRun,
  workspaceRunForChrome: workspaceRun,
});

const renderTraceConsole = (
  overrides: Partial<ReturnType<typeof defaultOptions>> = {},
) =>
  renderHook(() =>
    useWorkspaceTraceConsoleData({ ...defaultOptions(), ...overrides }),
  );

const expectRunIdQueryEnabled = (mock: jest.Mock, enabled: boolean) =>
  expect(mock).toHaveBeenLastCalledWith(
    { runId: expect.anything() },
    { enabled },
  );

describe("useWorkspaceTraceConsoleData", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockUseGetWorkspaceRunEvents.mockReturnValue(queryResult());
    mockUseGetWorkspaceRunGuardrails.mockReturnValue(queryResult());
    mockUseGetWorkspaceRunOps.mockReturnValue(queryResult());
    mockUseGetWorkspaceRunTrace.mockReturnValue(queryResult());
    mockUseGetWorkspaceRunTraceSummary.mockReturnValue(queryResult());
  });

  it("does not fetch console data while the console is collapsed", () => {
    const { result } = renderTraceConsole();

    expect(result.current.traceCollapsed).toBe(true);

    expect(mockUseGetWorkspaceRunEvents).toHaveBeenLastCalledWith(
      { runId: "run-1", limit: 100 },
      { enabled: false },
    );
    expectQueryEnabled(mockUseGetWorkspaceRunTrace, false);
    expectQueryEnabled(mockUseGetWorkspaceRunTraceSummary, false);
    expectQueryEnabled(mockUseGetWorkspaceRunGuardrails, false);
    expectQueryEnabled(mockUseGetWorkspaceRunOps, false);
  });

  it("fetches timeline trace data when expanded on timeline", () => {
    const { result } = renderTraceConsole();
    act(() => result.current.setTraceCollapsed(false));

    expectQueryEnabled(mockUseGetWorkspaceRunTrace, true);
    expectQueryEnabled(mockUseGetWorkspaceRunTraceSummary, true);
    expect(mockUseGetWorkspaceRunEvents).toHaveBeenLastCalledWith(
      { runId: "run-1", limit: 100 },
      { enabled: false },
    );
  });

  it("fetches raw events when the raw tab is active", () => {
    const { result } = renderTraceConsole();

    act(() => result.current.setTraceCollapsed(false));
    act(() => result.current.setTraceConsoleTab("raw"));

    expect(mockUseGetWorkspaceRunEvents).toHaveBeenLastCalledWith(
      { runId: "run-1", limit: 100 },
      { enabled: true },
    );
    expectQueryEnabled(mockUseGetWorkspaceRunTrace, true);
  });

  it("fetches guardrails only when the guardrails tab is active", () => {
    const { result } = renderTraceConsole();

    act(() => result.current.setTraceCollapsed(false));
    expectQueryEnabled(mockUseGetWorkspaceRunGuardrails, false);

    act(() => result.current.setTraceConsoleTab("guardrails"));

    expectQueryEnabled(mockUseGetWorkspaceRunGuardrails, true);
  });

  it("fetches ops and retry trace data when the retries tab is active", () => {
    const { result } = renderTraceConsole();

    act(() => result.current.setTraceCollapsed(false));
    act(() => result.current.setTraceConsoleTab("retries"));

    expectQueryEnabled(mockUseGetWorkspaceRunOps, true);
    expectQueryEnabled(mockUseGetWorkspaceRunTrace, true);
  });

  it("keeps persisted-run console fetches disabled for a local shell", () => {
    const { result } = renderTraceConsole({
      selectedRunId: "local-run",
      selectedRunScopedQueryId: undefined,
      selectedSession: localSession(),
    });

    act(() => result.current.setTraceConsoleTab("raw"));
    act(() => result.current.setTraceConsoleTab("guardrails"));
    act(() => result.current.setTraceConsoleTab("retries"));

    expect(mockUseGetWorkspaceRunEvents).toHaveBeenLastCalledWith(
      { runId: undefined, limit: 100 },
      { enabled: false },
    );
    expect(mockUseGetWorkspaceRunTrace).toHaveBeenLastCalledWith(
      { runId: undefined },
      { enabled: false },
    );
    expect(mockUseGetWorkspaceRunGuardrails).toHaveBeenLastCalledWith(
      { runId: undefined },
      { enabled: false },
    );
    expect(mockUseGetWorkspaceRunOps).toHaveBeenLastCalledWith(
      { runId: undefined },
      { enabled: false },
    );
  });

  it("preserves guardrail check metadata from console guardrails data", () => {
    mockUseGetWorkspaceRunGuardrails.mockReturnValue(
      queryResult({
        data: {
          summary: { passed: 0, total: 1, status: "failed" },
          checks: [
            {
              id: "check-policy",
              name: "PII policy",
              status: "failed",
              detail: "Policy failed",
              metadata: {
                toolName: "sql_query",
                policyName: "PII export block",
              },
            },
            {
              id: "check-empty-metadata",
              name: "Empty metadata",
              status: "pass",
              detail: "Passed",
              metadata: {},
            },
          ],
          events: [],
        },
      }),
    );

    const { result } = renderTraceConsole();

    act(() => result.current.setTraceConsoleTab("guardrails"));

    expect(result.current.traceConsoleRun.guardrailChecks[0].metadata).toEqual({
      toolName: "sql_query",
      policyName: "PII export block",
    });
    expect(
      result.current.traceConsoleRun.guardrailChecks[1],
    ).not.toHaveProperty("metadata");
  });

  it("keeps console state independent from inspector trace query state", () => {
    const { result } = renderTraceConsole();

    act(() => result.current.setTraceCollapsed(true));
    act(() => result.current.setTraceConsoleTab("raw"));

    expect(result.current.traceCollapsed).toBe(true);
    expect(result.current.traceConsoleTab).toBe("raw");
    expect(mockUseGetWorkspaceRunTrace).toHaveBeenLastCalledWith(
      { runId: "run-1" },
      { enabled: false },
    );
  });
});

function expectQueryEnabled(mock: jest.Mock, enabled: boolean) {
  expectRunIdQueryEnabled(mock, enabled);
}
