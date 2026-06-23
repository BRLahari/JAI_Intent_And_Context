import { renderHook } from "@testing-library/react";
import useAuthStore from "@/stores/authStore";
import { useUtilityStore } from "@/stores/utilityStore";
import { useConversationSessions } from "./useConversationSessions";

const mockUseGetSharedWorkspaceSessions = jest.fn();

jest.mock(
  "@/controllers/API/queries/workspace/use-get-shared-sessions",
  () => ({
    useGetSharedWorkspaceSessions: (...args: unknown[]) =>
      mockUseGetSharedWorkspaceSessions(...args),
  }),
);

const SOURCE_FLOW_ID = "source-flow-1";
const CLIENT_ID = "client-1";

describe("useConversationSessions", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.sessionStorage.clear();
    jest.clearAllMocks();
    mockUseGetSharedWorkspaceSessions.mockReturnValue({
      data: undefined,
      isLoading: false,
      isFetching: false,
      error: null,
    });
    useUtilityStore.setState({ clientId: CLIENT_ID });
    useAuthStore.setState({
      isAuthenticated: false,
      autoLogin: true,
      userData: null,
    });
  });

  it("returns the virtual default session for anonymous users", () => {
    const { result } = renderHook(() =>
      useConversationSessions({ sourceFlowId: SOURCE_FLOW_ID }),
    );

    expect(result.current.sessions).toEqual([
      expect.objectContaining({
        id: result.current.identity.virtualFlowId,
        title: "Default Session",
        isDefault: true,
        hasMessages: false,
      }),
    ]);
  });

  it("enables the DB-backed shared session endpoint for authenticated users", () => {
    useAuthStore.setState({
      isAuthenticated: true,
      autoLogin: false,
      userData: { id: "user-1" } as never,
    });
    mockUseGetSharedWorkspaceSessions.mockReturnValue({
      data: {
        items: [
          {
            id: "session-1",
            title: "Shared session",
            hasMessages: true,
            isDefault: false,
          },
        ],
      },
      isLoading: false,
      isFetching: false,
      error: null,
    });

    const { result } = renderHook(() =>
      useConversationSessions({ sourceFlowId: SOURCE_FLOW_ID }),
    );

    expect(mockUseGetSharedWorkspaceSessions).toHaveBeenCalledWith(
      { sourceFlowId: SOURCE_FLOW_ID },
      { enabled: true },
    );
    expect(result.current.sessions).toEqual([
      expect.objectContaining({ id: "session-1", title: "Shared session" }),
    ]);
  });
});
