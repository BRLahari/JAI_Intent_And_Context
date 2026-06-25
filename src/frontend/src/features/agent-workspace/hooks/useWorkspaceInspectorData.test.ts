import { act, renderHook } from "@testing-library/react";
import {
  useGetWorkspaceRunEvidence,
  useGetWorkspaceRunGuardrails,
  useGetWorkspaceRunMemory,
  useGetWorkspaceRunOps,
  useGetWorkspaceRunTrace,
  useGetWorkspaceRunTraceSummary,
} from "@/controllers/API/queries/workspace";
import type { AgentWorkspaceRun } from "@/features/agent-workspace/contracts/agentWorkspaceRun";
import type { WorkspaceSidebarSessionItem } from "../contracts/workspaceUiTypes";
import { useWorkspaceInspectorData } from "./useWorkspaceInspectorData";

jest.mock("@/controllers/API/queries/workspace", () => ({
  useGetWorkspaceRunEvidence: jest.fn(),
  useGetWorkspaceRunGuardrails: jest.fn(),
  useGetWorkspaceRunMemory: jest.fn(),
  useGetWorkspaceRunOps: jest.fn(),
  useGetWorkspaceRunTrace: jest.fn(),
  useGetWorkspaceRunTraceSummary: jest.fn(),
}));

const mockUseGetWorkspaceRunEvidence = jest.mocked(useGetWorkspaceRunEvidence);
const mockUseGetWorkspaceRunGuardrails = jest.mocked(
  useGetWorkspaceRunGuardrails,
);
const mockUseGetWorkspaceRunMemory = jest.mocked(useGetWorkspaceRunMemory);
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
  isWorkspaceRunDetailLoading: false,
  workspaceRunDetailError: null,
  refetchWorkspaceRunDetail: jest.fn(),
  approvalActionError: null,
  isResolvingApproval: false,
  resolvingApprovalAction: null,
  memoryActionError: null,
  isRollingBackMemory: false,
  rollingBackMemoryEntryId: null,
  isExportingMemory: false,
});

const renderInspector = (
  overrides: Partial<ReturnType<typeof defaultOptions>> = {},
) =>
  renderHook(() =>
    useWorkspaceInspectorData({ ...defaultOptions(), ...overrides }),
  );

const expectQueryEnabled = (mock: jest.Mock, enabled: boolean) =>
  expect(mock).toHaveBeenLastCalledWith(
    { runId: expect.anything() },
    { enabled, retry: false },
  );

describe("useWorkspaceInspectorData", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockUseGetWorkspaceRunEvidence.mockReturnValue(queryResult());
    mockUseGetWorkspaceRunGuardrails.mockReturnValue(queryResult());
    mockUseGetWorkspaceRunMemory.mockReturnValue(queryResult());
    mockUseGetWorkspaceRunOps.mockReturnValue(queryResult());
    mockUseGetWorkspaceRunTrace.mockReturnValue(queryResult());
    mockUseGetWorkspaceRunTraceSummary.mockReturnValue(queryResult());
  });

  it("starts on the Overview tab", () => {
    const { result } = renderInspector();

    expect(result.current.activeTab).toBe("overview");
    expect(result.current.sections.overview.data).toBe(workspaceRun);
  });

  it("enables guardrails only after switching to Guardrails", () => {
    const { result } = renderInspector();

    expectQueryEnabled(mockUseGetWorkspaceRunGuardrails, false);

    act(() => result.current.setActiveTab("guardrails"));

    expectQueryEnabled(mockUseGetWorkspaceRunGuardrails, true);
  });

  it("enables evidence only after switching to Evidence", () => {
    const { result } = renderInspector();

    expectQueryEnabled(mockUseGetWorkspaceRunEvidence, false);

    act(() => result.current.setActiveTab("evidence"));

    expectQueryEnabled(mockUseGetWorkspaceRunEvidence, true);
  });

  it("enables trace summary and detail only after switching to Trace", () => {
    const { result } = renderInspector();

    expectQueryEnabled(mockUseGetWorkspaceRunTraceSummary, false);
    expectQueryEnabled(mockUseGetWorkspaceRunTrace, false);

    act(() => result.current.setActiveTab("trace"));

    expectQueryEnabled(mockUseGetWorkspaceRunTraceSummary, true);
    expectQueryEnabled(mockUseGetWorkspaceRunTrace, true);
  });

  it("keeps persisted-run queries disabled for a local shell", () => {
    const { result } = renderInspector({
      selectedRunId: "local-run",
      selectedRunScopedQueryId: undefined,
      selectedSession: localSession(),
    });

    act(() => result.current.setActiveTab("guardrails"));
    act(() => result.current.setActiveTab("evidence"));
    act(() => result.current.setActiveTab("trace"));

    expect(mockUseGetWorkspaceRunGuardrails).toHaveBeenLastCalledWith(
      { runId: undefined },
      { enabled: false, retry: false },
    );
    expect(mockUseGetWorkspaceRunEvidence).toHaveBeenLastCalledWith(
      { runId: undefined },
      { enabled: false, retry: false },
    );
    expect(mockUseGetWorkspaceRunTrace).toHaveBeenLastCalledWith(
      { runId: undefined },
      { enabled: false, retry: false },
    );
  });

  it("returns tab dots compatible with the current inspector UI", () => {
    const warningRun = {
      ...workspaceRun,
      guardrailChecks: [
        { id: "check-1", name: "Policy", status: "warning", detail: "Check" },
      ],
    } as AgentWorkspaceRun;

    const { result } = renderInspector({
      selectedWorkspaceRun: warningRun,
      workspaceRunForChrome: warningRun,
    });

    expect(result.current.tabDots).toEqual(
      expect.objectContaining({
        guardrails: true,
        evidence: false,
        trace: false,
        memory: false,
        ops: false,
      }),
    );
  });
});
