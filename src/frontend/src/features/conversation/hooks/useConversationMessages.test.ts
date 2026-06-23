import { renderHook } from "@testing-library/react";
import { api } from "@/controllers/API/api";
import { clientConversationStore } from "@/features/conversation/storage/clientConversationStore";
import useAuthStore from "@/stores/authStore";
import { useUtilityStore } from "@/stores/utilityStore";
import { useConversationIdentity } from "./useConversationIdentity";
import { useConversationMessages } from "./useConversationMessages";

const mockQuery = jest.fn();

jest.mock("@/controllers/API/services/request-processor", () => ({
  UseRequestProcessor: () => ({ query: mockQuery }),
}));

jest.mock("@/controllers/API/api", () => ({
  api: { get: jest.fn() },
}));

const SOURCE_FLOW_ID = "source-flow-1";
const CLIENT_ID = "client-1";

const setupAnonymous = () => {
  useUtilityStore.setState({ clientId: CLIENT_ID });
  useAuthStore.setState({
    isAuthenticated: false,
    autoLogin: true,
    userData: null,
  });
};

const setupAuthenticated = () => {
  useUtilityStore.setState({ clientId: CLIENT_ID });
  useAuthStore.setState({
    isAuthenticated: true,
    autoLogin: false,
    userData: { id: "user-1" } as never,
  });
};

describe("useConversationMessages", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.sessionStorage.clear();
    jest.clearAllMocks();
    mockQuery.mockReturnValue({
      data: undefined,
      isLoading: false,
      isFetching: false,
      error: null,
    });
  });

  it("reads anonymous messages from ClientConversationStore", () => {
    setupAnonymous();
    const { result: identityResult } = renderHook(() =>
      useConversationIdentity(SOURCE_FLOW_ID),
    );
    clientConversationStore.appendOrUpdateMessage(
      identityResult.current.virtualFlowId,
      {
        id: "message-1",
        sessionId: identityResult.current.defaultSessionId,
        role: "user",
        senderName: "User",
        text: "Hello from local store",
        files: [],
        contentBlocks: [],
      },
    );

    const { result } = renderHook(() =>
      useConversationMessages({ sourceFlowId: SOURCE_FLOW_ID }),
    );

    expect(result.current.messages).toEqual([
      expect.objectContaining({
        id: "message-1",
        text: "Hello from local store",
      }),
    ]);
  });

  it("calls the shared messages endpoint with sourceFlowId and sessionId for authenticated users", () => {
    setupAuthenticated();
    mockQuery.mockImplementation((_key, queryFn) => {
      void queryFn();
      return { data: [], isLoading: false, isFetching: false, error: null };
    });
    jest.mocked(api.get).mockResolvedValue({ data: [] });

    renderHook(() =>
      useConversationMessages({
        sourceFlowId: SOURCE_FLOW_ID,
        selectedSessionId: "session-a",
      }),
    );

    expect(api.get).toHaveBeenCalledWith(expect.stringContaining("/shared"), {
      params: { source_flow_id: SOURCE_FLOW_ID, session_id: "session-a" },
    });
  });

  it("filters authenticated data by stable session id", () => {
    setupAuthenticated();
    mockQuery.mockReturnValue({
      data: [
        { id: "message-a", sessionId: "session-a", text: "A" },
        { id: "message-b", sessionId: "session-b", text: "B" },
      ],
      isLoading: false,
      isFetching: false,
      error: null,
    });

    const { result } = renderHook(() =>
      useConversationMessages({
        sourceFlowId: SOURCE_FLOW_ID,
        selectedSessionId: "session-a",
      }),
    );

    expect(result.current.messages).toEqual([
      expect.objectContaining({ id: "message-a", sessionId: "session-a" }),
    ]);
  });

  it("uses distinct query keys for authenticated session A/B queries", () => {
    setupAuthenticated();

    renderHook(() =>
      useConversationMessages({
        sourceFlowId: SOURCE_FLOW_ID,
        selectedSessionId: "session-a",
      }),
    );
    renderHook(() =>
      useConversationMessages({
        sourceFlowId: SOURCE_FLOW_ID,
        selectedSessionId: "session-b",
      }),
    );

    expect(mockQuery).toHaveBeenCalledWith(
      ["useConversationMessages", SOURCE_FLOW_ID, "session-a"],
      expect.any(Function),
      expect.any(Object),
    );
    expect(mockQuery).toHaveBeenCalledWith(
      ["useConversationMessages", SOURCE_FLOW_ID, "session-b"],
      expect.any(Function),
      expect.any(Object),
    );
  });
});
