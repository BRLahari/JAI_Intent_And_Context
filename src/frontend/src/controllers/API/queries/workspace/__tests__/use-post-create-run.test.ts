const mockApiPost = jest.fn();

jest.mock("@/controllers/API/api", () => ({
  api: { post: mockApiPost },
}));

jest.mock("@/controllers/API/helpers/constants", () => ({
  getURL: jest.fn(() => "/api/v1/workspace"),
}));

type MockMutationOptions = {
  onSettled?: (result: unknown) => void;
};

type MockMutationFn = (payload: unknown) => Promise<unknown>;

jest.mock("@/controllers/API/services/request-processor", () => ({
  UseRequestProcessor: jest.fn(() => ({
    mutate: jest.fn(
      (_key: unknown, fn: MockMutationFn, options?: MockMutationOptions) => ({
        mutate: async (payload: unknown) => {
          const result = await fn(payload);
          options?.onSettled?.(result);
          return result;
        },
      }),
    ),
  })),
}));

import { usePostCreateWorkspaceRun } from "../use-post-create-run";

describe("usePostCreateWorkspaceRun", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it("posts workspace run creation to the selected flow", async () => {
    const createdRun = {
      id: "run-1",
      sessionId: "session-1",
      status: "RUNNING",
      title: "Default Session",
    };
    mockApiPost.mockResolvedValue({ data: createdRun });

    const mutation = usePostCreateWorkspaceRun();
    const result = await mutation.mutate({
      flowId: "flow-1",
      sessionId: "session-1",
      title: "Default Session",
      initialMessage: "Start run",
      files: ["file-1"],
      evidenceScopeId: "123e4567-e89b-12d3-a456-426614174000",
      agentName: "finance_sql_agent",
    });

    expect(mockApiPost).toHaveBeenCalledWith(
      "/api/v1/workspace/flows/flow-1/runs",
      {
        sessionId: "session-1",
        title: "Default Session",
        initialMessage: "Start run",
        files: ["file-1"],
        evidenceScopeId: "123e4567-e89b-12d3-a456-426614174000",
        agentName: "finance_sql_agent",
      },
      expect.objectContaining({ signal: undefined }),
    );
    expect(result).toEqual(createdRun);
  });

  it("forwards workspace run creation API rejections", async () => {
    const error = new Error("Unable to create run");
    mockApiPost.mockRejectedValue(error);

    const mutation = usePostCreateWorkspaceRun();

    await expect(
      mutation.mutate({
        flowId: "flow-1",
        sessionId: "session-1",
        title: "Default Session",
        initialMessage: "Start run",
      }),
    ).rejects.toThrow("Unable to create run");
    expect(mockApiPost).toHaveBeenCalledWith(
      "/api/v1/workspace/flows/flow-1/runs",
      {
        sessionId: "session-1",
        title: "Default Session",
        initialMessage: "Start run",
      },
      expect.objectContaining({ signal: undefined }),
    );
  });
});
