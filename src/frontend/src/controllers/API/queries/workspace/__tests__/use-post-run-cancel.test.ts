const mockApiPost = jest.fn();
const mockInvalidateQueries = jest.fn();

jest.mock("@/controllers/API/api", () => ({
  api: {
    post: mockApiPost,
  },
}));

jest.mock("@/controllers/API/helpers/constants", () => ({
  getURL: jest.fn(() => "/api/v1/workspace"),
}));

type MockMutationOptions = {
  onSettled?: (
    data: unknown,
    error: unknown,
    variables: Record<string, unknown>,
  ) => void;
};

type MockMutationFn = (payload: Record<string, unknown>) => Promise<unknown>;

jest.mock("@/controllers/API/services/request-processor", () => ({
  UseRequestProcessor: jest.fn(() => ({
    mutate: jest.fn(
      (_key: unknown, fn: MockMutationFn, options?: MockMutationOptions) => ({
        mutate: async (payload: Record<string, unknown>) => {
          try {
            const result = await fn(payload);
            options?.onSettled?.(result, null, payload);
            return result;
          } catch (error) {
            options?.onSettled?.(undefined, error, payload);
            throw error;
          }
        },
      }),
    ),
    queryClient: {
      invalidateQueries: mockInvalidateQueries,
    },
  })),
}));

import { usePostWorkspaceRunCancel } from "../use-post-run-cancel";

const expectedRunScopedInvalidations = (runId: string) => [
  ["useGetWorkspaceRunDetail", runId],
  ["useGetWorkspaceRunTopBar", runId],
  ["useGetWorkspaceRunMessages", runId],
  ["useGetWorkspaceRunTrace", runId],
  ["useGetWorkspaceRunTraceSummary", runId],
  ["useGetWorkspaceRunGuardrails", runId],
  ["useGetWorkspaceRunOps", runId],
];

describe("usePostWorkspaceRunCancel", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it("posts cancellation and invalidates all run chrome and detail caches after success", async () => {
    const cancelledRun = {
      cancelled: true,
      eventId: "event-cancel-1",
      status: "FAILED",
      metadata: {
        cancelled: true,
        cancelled_at: "2026-01-03T12:20:00Z",
        cancel_reason: "User requested cancellation",
        cancelled_by: "api-user@example.com",
      },
      run: {
        id: "run-1",
        title: "Cancelled run",
        status: "FAILED",
      },
    };
    mockApiPost.mockResolvedValue({ data: cancelledRun });

    const mutation = usePostWorkspaceRunCancel();
    const result = await mutation.mutate({
      runId: "run-1",
      reason: "User requested cancellation",
    });

    expect(mockApiPost).toHaveBeenCalledWith(
      "/api/v1/workspace/runs/run-1/cancel",
      { reason: "User requested cancellation" },
    );
    expect(mockApiPost.mock.calls[0][1]).not.toHaveProperty("runId");
    for (const queryKey of expectedRunScopedInvalidations("run-1")) {
      expect(mockInvalidateQueries).toHaveBeenCalledWith({ queryKey });
    }
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetSharedWorkspaceSessions"],
    });
    expect(result).toEqual(cancelledRun);
  });

  it("invalidates TopBar summary and run caches when cancellation settles after failure", async () => {
    mockApiPost.mockRejectedValue(new Error("Cancel failed"));

    const mutation = usePostWorkspaceRunCancel();
    await expect(mutation.mutate({ runId: "run-failed" })).rejects.toThrow(
      "Cancel failed",
    );

    for (const queryKey of expectedRunScopedInvalidations("run-failed")) {
      expect(mockInvalidateQueries).toHaveBeenCalledWith({ queryKey });
    }
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetSharedWorkspaceSessions"],
    });
  });

  it("omits the cancel reason payload field when no reason is provided", async () => {
    mockApiPost.mockResolvedValue({
      data: {
        cancelled: true,
        eventId: "event-cancel-2",
        status: "FAILED",
        metadata: {
          cancelled: true,
          cancelled_at: "2026-01-03T12:25:00Z",
          cancelled_by: "api-user@example.com",
        },
        run: null,
      },
    });

    const mutation = usePostWorkspaceRunCancel();
    await mutation.mutate({ runId: "run-2" });

    expect(mockApiPost).toHaveBeenCalledWith(
      "/api/v1/workspace/runs/run-2/cancel",
      {},
    );
    expect(mockApiPost.mock.calls[0][1]).not.toHaveProperty("reason");
  });
});
