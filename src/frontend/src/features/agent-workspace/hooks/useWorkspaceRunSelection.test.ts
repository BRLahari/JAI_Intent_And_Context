import { renderHook } from "@testing-library/react";
import {
  useGetWorkspaceRunDetail,
  useGetWorkspaceRunEvents,
  useGetWorkspaceRunMessages,
  useGetWorkspaceRunTopBar,
} from "@/controllers/API/queries/workspace";
import type { AgentWorkspaceRun } from "@/pages/AgentWorkspacePage/types";
import type { WorkspaceSidebarSessionItem } from "../contracts/workspaceUiTypes";
import { useWorkspaceRunSelection } from "./useWorkspaceRunSelection";

jest.mock("@/controllers/API/queries/workspace", () => ({
  useGetWorkspaceRunDetail: jest.fn(),
  useGetWorkspaceRunEvents: jest.fn(),
  useGetWorkspaceRunMessages: jest.fn(),
  useGetWorkspaceRunTopBar: jest.fn(),
}));

const mockUseGetWorkspaceRunDetail = jest.mocked(useGetWorkspaceRunDetail);
const mockUseGetWorkspaceRunEvents = jest.mocked(useGetWorkspaceRunEvents);
const mockUseGetWorkspaceRunMessages = jest.mocked(useGetWorkspaceRunMessages);
const mockUseGetWorkspaceRunTopBar = jest.mocked(useGetWorkspaceRunTopBar);

const queryResult = <TData>(overrides: Partial<Record<string, unknown>> = {}) =>
  ({
    data: undefined as TData | undefined,
    isLoading: false,
    isFetching: false,
    error: null,
    refetch: jest.fn(),
    ...overrides,
  }) as never;

const localSession = (overrides: Partial<WorkspaceSidebarSessionItem> = {}) =>
  ({
    id: "session-local",
    title: "Local shell",
    agentName: "Agent",
    timeLabel: "now",
    status: "PENDING",
    isLocalShell: true,
    ...overrides,
  }) satisfies WorkspaceSidebarSessionItem;

const persistedSession = (
  overrides: Partial<WorkspaceSidebarSessionItem> = {},
) =>
  ({
    id: "session-run",
    title: "Persisted run",
    agentName: "Agent",
    timeLabel: "now",
    status: "RUNNING",
    runId: "run-1",
    isLocalShell: false,
    ...overrides,
  }) satisfies WorkspaceSidebarSessionItem;

const selectedRun = {
  id: "run-1",
  title: "Cached run",
  status: "RUNNING",
} as AgentWorkspaceRun;

const renderSelection = (
  params: Partial<Parameters<typeof useWorkspaceRunSelection>[0]> = {},
) =>
  renderHook(() =>
    useWorkspaceRunSelection({
      selectedSession: undefined,
      workspaceRunsById: {},
      ...params,
    }),
  );

describe("useWorkspaceRunSelection", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockUseGetWorkspaceRunDetail.mockReturnValue(queryResult());
    mockUseGetWorkspaceRunTopBar.mockReturnValue(queryResult());
    mockUseGetWorkspaceRunMessages.mockReturnValue(queryResult());
    mockUseGetWorkspaceRunEvents.mockReturnValue(queryResult());
  });

  it("handles no selected run with run-scoped queries disabled", () => {
    const { result } = renderSelection();

    expect(result.current.selectedRunId).toBeUndefined();
    expect(result.current.selectedSessionKind).toBe("none");
    expect(result.current.isPersistedRunSelected).toBe(false);
    expect(mockUseGetWorkspaceRunDetail).toHaveBeenCalledWith(
      { runId: undefined },
      { enabled: false, retry: false },
    );
    expect(mockUseGetWorkspaceRunMessages).toHaveBeenCalledWith(
      { runId: undefined, limit: 50, order_by: "timestamp" },
      { enabled: false, retry: false },
    );
  });

  it("detects the default local shell and keeps queries disabled", () => {
    const { result } = renderSelection({
      selectedSession: localSession({
        id: "default-session",
        title: "Default Session",
        isDefault: true,
      }),
      fallbackSelectedRunId: "local-run-id",
    });

    expect(result.current.selectedRunId).toBe("local-run-id");
    expect(result.current.selectedSessionKind).toBe("default-session");
    expect(result.current.isDefaultSession).toBe(true);
    expect(result.current.isLocalShell).toBe(true);
    expect(result.current.selectedRunScopedQueryId).toBeUndefined();
    expect(mockUseGetWorkspaceRunTopBar).toHaveBeenCalledWith(
      { runId: undefined },
      { enabled: false, retry: false },
    );
  });

  it("detects non-default local shell sessions and keeps queries disabled", () => {
    const { result } = renderSelection({
      selectedSession: localSession(),
      fallbackSelectedRunId: "local-run-id",
    });

    expect(result.current.selectedSessionKind).toBe("local-shell");
    expect(result.current.selectedRunScopedQueryId).toBeUndefined();
    expect(mockUseGetWorkspaceRunEvents).toHaveBeenCalledWith(
      { runId: undefined, limit: 100 },
      { enabled: false, retry: false },
    );
  });

  it("enables run queries when a persisted run id exists", () => {
    const { result } = renderSelection({
      selectedSession: persistedSession(),
      workspaceRunsById: { "run-1": selectedRun },
      consoleRawEventsEnabled: true,
    });

    expect(result.current.selectedRunId).toBe("run-1");
    expect(result.current.selectedRunScopedQueryId).toBe("run-1");
    expect(result.current.selectedSessionKind).toBe("persisted-run");
    expect(result.current.selectedRun).toBe(selectedRun);
    expect(mockUseGetWorkspaceRunDetail).toHaveBeenCalledWith(
      { runId: "run-1" },
      { enabled: true, retry: false },
    );
    expect(mockUseGetWorkspaceRunEvents).toHaveBeenCalledWith(
      { runId: "run-1", limit: 100 },
      { enabled: true, retry: false },
    );
  });

  it("keeps the events query disabled until the console raw-events panel needs it", () => {
    renderSelection({ selectedSession: persistedSession() });

    expect(mockUseGetWorkspaceRunEvents).toHaveBeenCalledWith(
      { runId: "run-1", limit: 100 },
      { enabled: false, retry: false },
    );
  });

  it("propagates loading and error state from run-scoped queries", () => {
    const detailError = new Error("run detail failed");
    mockUseGetWorkspaceRunDetail.mockReturnValue(
      queryResult({ isLoading: true, error: detailError }),
    );
    mockUseGetWorkspaceRunMessages.mockReturnValue(
      queryResult({ data: { items: [] }, isFetching: true }),
    );

    const { result } = renderSelection({ selectedSession: persistedSession() });

    expect(result.current.isRunSelectionLoading).toBe(true);
    expect(result.current.isRunSelectionFetching).toBe(true);
    expect(result.current.runSelectionError).toBe(detailError);
    expect(result.current.messages).toEqual({ items: [] });
  });
});
