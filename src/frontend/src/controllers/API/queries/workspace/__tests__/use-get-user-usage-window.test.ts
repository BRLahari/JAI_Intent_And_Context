const mockApiGet = jest.fn();
const mockQuery = jest.fn();

jest.mock("@/controllers/API/api", () => ({
  api: { get: mockApiGet },
}));

jest.mock("@/controllers/API/helpers/constants", () => ({
  getURL: jest.fn(() => "/api/v1/workspace"),
}));

jest.mock("@/controllers/API/services/request-processor", () => ({
  UseRequestProcessor: jest.fn(() => ({
    query: mockQuery,
  })),
}));

import { useGetWorkspaceUserUsageWindow } from "../use-get-user-usage-window";

type QueryFn = () => Promise<unknown>;

describe("useGetWorkspaceUserUsageWindow", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockQuery.mockImplementation(
      (_queryKey: unknown[], queryFn: QueryFn, options: unknown) => ({
        queryFn,
        options,
      }),
    );
  });

  it("requests the shared usage-window endpoint when sourceFlowId is provided", async () => {
    const response = {
      windowStart: "2026-06-20T00:00:00Z",
      windowEnd: "2026-06-21T00:00:00Z",
      windowHours: 24,
      totalTokens: 40000,
      agentWorkingTimeMs: 6 * 60 * 60_000,
      runCount: 2,
      activeRunCount: 1,
      scope: "shared_flow" as const,
      sourceFlowId: "source-flow-1",
      flowId: null,
      computedAt: "2026-06-21T00:00:00Z",
    };
    mockApiGet.mockResolvedValue({ data: response });

    const result = useGetWorkspaceUserUsageWindow({
      sourceFlowId: "source-flow-1",
    });
    const data = await (result as unknown as { queryFn: QueryFn }).queryFn();

    expect(mockApiGet).toHaveBeenCalledWith(
      "/api/v1/workspace/shared/flows/source-flow-1/usage/window",
      { params: { window_hours: 24 } },
    );
    expect(data).toBe(response);
  });

  it("requests the usage-window endpoint with flow_id when flowId is provided without sourceFlowId", async () => {
    mockApiGet.mockResolvedValue({ data: { totalTokens: 300000 } });

    const result = useGetWorkspaceUserUsageWindow({ flowId: "flow-1" });
    await (result as unknown as { queryFn: QueryFn }).queryFn();

    expect(mockApiGet).toHaveBeenCalledWith("/api/v1/workspace/usage/window", {
      params: { window_hours: 24, flow_id: "flow-1" },
    });
  });

  it("requests the global usage-window endpoint when no flow id is provided", async () => {
    mockApiGet.mockResolvedValue({ data: { totalTokens: 0 } });

    const result = useGetWorkspaceUserUsageWindow({});
    await (result as unknown as { queryFn: QueryFn }).queryFn();

    expect(mockApiGet).toHaveBeenCalledWith("/api/v1/workspace/usage/window", {
      params: { window_hours: 24 },
    });
  });

  it("uses the expected query key and respects enabled options", () => {
    useGetWorkspaceUserUsageWindow(
      { sourceFlowId: "source-flow-1", flowId: "flow-1", windowHours: 48 },
      { enabled: false },
    );

    expect(mockQuery).toHaveBeenCalledWith(
      ["useGetWorkspaceUserUsageWindow", "source-flow-1", "flow-1", 48],
      expect.any(Function),
      expect.objectContaining({
        enabled: false,
        refetchOnWindowFocus: false,
      }),
    );
  });
  it("requests a separate rolling ten-minute window", async () => {
    mockApiGet.mockResolvedValue({ data: { totalTokens: 120 } });
    const result = useGetWorkspaceUserUsageWindow({ windowMinutes: 10 });
    await (result as unknown as { queryFn: QueryFn }).queryFn();
    expect(mockApiGet).toHaveBeenCalledWith("/api/v1/workspace/usage/window", {
      params: { window_minutes: 10 },
    });
    expect(mockQuery).toHaveBeenCalledWith(
      ["useGetWorkspaceUserUsageWindow", null, null, "minutes", 10],
      expect.any(Function),
      expect.any(Object),
    );
  });
});
