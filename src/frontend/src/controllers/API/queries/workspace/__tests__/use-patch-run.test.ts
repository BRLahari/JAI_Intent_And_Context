const mockApiPatch = jest.fn();
const mockInvalidateQueries = jest.fn();

jest.mock("@/controllers/API/api", () => ({
  api: { patch: mockApiPatch },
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

import { usePatchWorkspaceRun } from "../use-patch-run";

describe("usePatchWorkspaceRun", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it("sends only the safe Scope Lock PATCH body fields", async () => {
    const patchedRun = {
      id: "run-1",
      title: "Renamed run",
      status: "RUNNING",
    };
    mockApiPatch.mockResolvedValue({ data: patchedRun });

    const mutation = usePatchWorkspaceRun();
    const unsafePayload = {
      runId: "run-1",
      title: "Renamed run",
      scopeLocked: true,
      scope_locked: true,
      pinned: false,
      status: "FAILED",
      flow_id: "flow-1",
      flowId: "flow-2",
      created_by: "attacker@example.com",
      createdBy: "attacker@example.com",
      tenant_id: "tenant-1",
      tenantId: "tenant-2",
      source_flow_id: "source-flow-1",
      sourceFlowId: "source-flow-2",
      virtual_flow_id: "virtual-flow-1",
      virtualFlowId: "virtual-flow-2",
      selectedAgent: "unsafe-agent",
      metadata: {
        scopeLocked: true,
        pinned: false,
        priority: "high",
        tenant_id: "tenant-from-metadata",
      },
    } as never;
    const result = await mutation.mutate(unsafePayload);

    expect(mockApiPatch).toHaveBeenCalledWith("/api/v1/workspace/runs/run-1", {
      title: "Renamed run",
      scopeLocked: true,
      scope_locked: true,
      pinned: false,
      metadata: {
        scopeLocked: true,
        pinned: false,
      },
    });
    expect(mockApiPatch.mock.calls[0][1]).not.toMatchObject({
      status: expect.anything(),
      flow_id: expect.anything(),
      flowId: expect.anything(),
      created_by: expect.anything(),
      createdBy: expect.anything(),
      tenant_id: expect.anything(),
      tenantId: expect.anything(),
      source_flow_id: expect.anything(),
      sourceFlowId: expect.anything(),
      virtual_flow_id: expect.anything(),
      virtualFlowId: expect.anything(),
      selectedAgent: expect.anything(),
    });
    expect(mockApiPatch.mock.calls[0][1].metadata).not.toHaveProperty(
      "priority",
    );
    expect(mockApiPatch.mock.calls[0][1].metadata).not.toHaveProperty(
      "tenant_id",
    );
    expect(result).toEqual(patchedRun);
  });

  it("omits metadata when Scope Lock metadata contains no safe display flags", async () => {
    mockApiPatch.mockResolvedValue({ data: { id: "run-1" } });

    const mutation = usePatchWorkspaceRun();
    const unsafePayload = {
      runId: "run-1",
      scopeLocked: true,
      metadata: {
        priority: "high",
        tenant_id: "tenant-from-metadata",
      },
    } as never;
    await mutation.mutate(unsafePayload);

    expect(mockApiPatch).toHaveBeenCalledWith("/api/v1/workspace/runs/run-1", {
      scopeLocked: true,
    });
  });
});
