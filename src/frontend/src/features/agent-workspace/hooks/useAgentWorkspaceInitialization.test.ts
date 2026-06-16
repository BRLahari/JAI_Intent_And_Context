import { renderHook, waitFor } from "@testing-library/react";
import { useAgentWorkspaceInitialization } from "./useAgentWorkspaceInitialization";

const getFlow = jest.fn();
const setCurrentFlow = jest.fn();
const getInputsAndOutputs = jest.fn();

jest.mock("@/controllers/API/queries/flows/use-get-flow", () => ({
  useGetFlow: () => ({ mutateAsync: getFlow }),
}));

jest.mock("@/stores/flowsManagerStore", () =>
  jest.fn((selector) => selector({ setCurrentFlow })),
);

jest.mock("@/utils/storeUtils", () => ({
  getInputsAndOutputs: (...args: unknown[]) => getInputsAndOutputs(...args),
}));

const publicFlow = {
  id: "flow-1",
  name: "Public agent",
  access_type: "PUBLIC",
  data: { nodes: [{ id: "input" }, { id: "output" }] },
};

const renderInitialization = (workspaceId = "flow-1") =>
  renderHook(() => useAgentWorkspaceInitialization(workspaceId));

describe("useAgentWorkspaceInitialization", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    document.title = "Langflow";
    getFlow.mockResolvedValue(publicFlow);
    getInputsAndOutputs.mockReturnValue({ inputs: [{}], outputs: [{}] });
  });

  it("loads a valid public flow from the public/shared route and stores it", async () => {
    const { result } = renderInitialization();

    await waitFor(() =>
      expect(result.current.isInitializationLoading).toBe(false),
    );

    expect(getFlow).toHaveBeenCalledWith({ id: "flow-1", public: true });
    expect(result.current.flow).toBe(publicFlow);
    expect(result.current.flowName).toBe("Public agent");
    expect(result.current.agentName).toBe("Public agent");
    expect(result.current.sourceFlowId).toBe("flow-1");
    expect(result.current.isInvalidWorkspace).toBe(false);
    expect(setCurrentFlow).toHaveBeenCalledWith(publicFlow);
    expect(document.title).toBe("Public agent · Agent Workspace");
  });

  it("marks a non-public flow as an invalid workspace", async () => {
    getFlow.mockResolvedValue({ ...publicFlow, access_type: "PRIVATE" });

    const { result } = renderInitialization();

    await waitFor(() =>
      expect(result.current.isInitializationLoading).toBe(false),
    );

    expect(result.current.flow).toBeUndefined();
    expect(result.current.isInvalidWorkspace).toBe(true);
    expect(setCurrentFlow).not.toHaveBeenCalled();
  });

  it("marks a public flow with no input node as invalid", async () => {
    getInputsAndOutputs.mockReturnValue({ inputs: [], outputs: [{}] });

    const { result } = renderInitialization();

    await waitFor(() =>
      expect(result.current.isInitializationLoading).toBe(false),
    );

    expect(result.current.isInvalidWorkspace).toBe(true);
    expect(result.current.flow).toBeUndefined();
  });

  it("marks a public flow with no output node as invalid", async () => {
    getInputsAndOutputs.mockReturnValue({ inputs: [{}], outputs: [] });

    const { result } = renderInitialization();

    await waitFor(() =>
      expect(result.current.isInitializationLoading).toBe(false),
    );

    expect(result.current.isInvalidWorkspace).toBe(true);
    expect(result.current.flow).toBeUndefined();
  });

  it("exposes loading state while the flow request is pending", () => {
    getFlow.mockReturnValue(new Promise(() => undefined));

    const { result } = renderInitialization();

    expect(result.current.isInitializationLoading).toBe(true);
    expect(result.current.flow).toBeUndefined();
    expect(result.current.initializationError).toBeNull();
  });

  it("surfaces API errors without marking the workspace invalid", async () => {
    const error = new Error("Flow request failed");
    getFlow.mockRejectedValue(error);

    const { result } = renderInitialization();

    await waitFor(() =>
      expect(result.current.isInitializationLoading).toBe(false),
    );

    expect(result.current.initializationError).toBe(error);
    expect(result.current.isInvalidWorkspace).toBe(false);
    expect(result.current.flow).toBeUndefined();
  });
});
