import { act, renderHook } from "@testing-library/react";

var mockBuildFlow = jest.fn();
var mockAddUserMessage = jest.fn();
var mockRemovePlaceholderUserMessage = jest.fn();
var mockInvalidateQueries = jest.fn();

jest.mock("zustand/react/shallow", () => ({
  useShallow: (selector: unknown) => selector,
}));

jest.mock("@/contexts", () => ({
  queryClient: {
    invalidateQueries: mockInvalidateQueries,
  },
}));

jest.mock("@/stores/flowStore", () => ({
  __esModule: true,
  default: (selector: (state: unknown) => unknown) =>
    selector({
      buildFlow: mockBuildFlow,
      nodes: [{ id: "chat-input-node", data: { type: "ChatInput" } }],
    }),
}));

jest.mock("@/stores/flowsManagerStore", () => ({
  __esModule: true,
  default: (selector: (state: unknown) => unknown) =>
    selector({ currentFlowId: "flow-1" }),
}));

jest.mock("@/stores/utilityStore", () => ({
  useUtilityStore: (selector: (state: unknown) => unknown) =>
    selector({ eventDelivery: "streaming" }),
}));

jest.mock("../../../hooks/use-get-flow-id", () => ({
  useGetFlowId: () => "flow-1",
}));

jest.mock("../../utils/message-utils", () => ({
  addUserMessage: mockAddUserMessage,
  removePlaceholderUserMessage: mockRemovePlaceholderUserMessage,
}));

const { useSendMessage } = require("../use-send-message");

describe("useSendMessage", () => {
  beforeEach(() => {
    mockBuildFlow.mockReset();
    mockAddUserMessage.mockReset();
    mockRemovePlaceholderUserMessage.mockReset();
    mockInvalidateQueries.mockReset();
    mockBuildFlow.mockResolvedValue(undefined);
  });

  it("strips files from the placeholder message and buildFlow payload when the workflow does not support uploads", async () => {
    const { result } = renderHook(() =>
      useSendMessage({ sessionId: "session-1", supportsFileUpload: false }),
    );

    await act(async () => {
      await result.current.sendMessage({
        inputValue: "hello",
        files: ["uploads/a.png"],
      });
    });

    expect(mockAddUserMessage).toHaveBeenCalledWith(
      expect.objectContaining({ files: [] }),
    );
    expect(mockBuildFlow).toHaveBeenCalledWith(
      expect.objectContaining({ files: [] }),
    );
  });

  it("passes files to buildFlow when the workflow supports uploads", async () => {
    const { result } = renderHook(() =>
      useSendMessage({ sessionId: "session-1", supportsFileUpload: true }),
    );

    await act(async () => {
      await result.current.sendMessage({
        inputValue: "hello",
        files: ["uploads/a.png"],
      });
    });

    expect(mockAddUserMessage).toHaveBeenCalledWith(
      expect.objectContaining({ files: ["uploads/a.png"] }),
    );
    expect(mockBuildFlow).toHaveBeenCalledWith(
      expect.objectContaining({ files: ["uploads/a.png"] }),
    );
  });
});
