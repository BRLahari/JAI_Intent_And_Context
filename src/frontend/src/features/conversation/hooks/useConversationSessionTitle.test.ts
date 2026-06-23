import { renderHook } from "@testing-library/react";
import { act } from "react";
import { clientConversationStore } from "@/features/conversation/storage/clientConversationStore";
import useAuthStore from "@/stores/authStore";
import { useUtilityStore } from "@/stores/utilityStore";
import { useConversationIdentity } from "./useConversationIdentity";
import { useConversationSessionTitle } from "./useConversationSessionTitle";

const mockRename = jest.fn();

jest.mock(
  "@/controllers/API/queries/workspace/use-patch-rename-shared-session",
  () => ({
    usePatchRenameSharedWorkspaceSession: () => ({
      mutate: mockRename,
      isPending: false,
      error: null,
    }),
  }),
);

const SOURCE_FLOW_ID = "source-flow-1";
const CLIENT_ID = "client-1";

describe("useConversationSessionTitle", () => {
  beforeEach(() => {
    window.localStorage.clear();
    jest.clearAllMocks();
    useUtilityStore.setState({ clientId: CLIENT_ID });
    useAuthStore.setState({
      isAuthenticated: false,
      autoLogin: true,
      userData: null,
    });
  });

  it("renames anonymous display title without mutating session id", () => {
    const { result: identityResult } = renderHook(() =>
      useConversationIdentity(SOURCE_FLOW_ID),
    );
    const sessionId = identityResult.current.defaultSessionId;
    clientConversationStore.appendOrUpdateMessage(
      identityResult.current.virtualFlowId,
      {
        id: "message-1",
        sessionId,
        role: "user",
        senderName: "User",
        text: "Hello",
        files: [],
        contentBlocks: [],
      },
    );

    const { result } = renderHook(() =>
      useConversationSessionTitle({ sourceFlowId: SOURCE_FLOW_ID }),
    );
    act(() => result.current.renameSessionTitle(sessionId, "Renamed"));

    expect(
      clientConversationStore.getSessions(identityResult.current.virtualFlowId),
    ).toContainEqual(
      expect.objectContaining({ id: sessionId, title: "Renamed" }),
    );
    expect(
      clientConversationStore.getMessages(
        identityResult.current.virtualFlowId,
        sessionId,
      )[0],
    ).toEqual(expect.objectContaining({ sessionId }));
  });

  it("uses shared session title endpoint for authenticated users", () => {
    useAuthStore.setState({
      isAuthenticated: true,
      autoLogin: false,
      userData: { id: "user-1" } as never,
    });
    const { result } = renderHook(() =>
      useConversationSessionTitle({ sourceFlowId: SOURCE_FLOW_ID }),
    );

    act(() => result.current.renameSessionTitle("session-1", "Renamed"));

    expect(mockRename).toHaveBeenCalledWith({
      sourceFlowId: SOURCE_FLOW_ID,
      sessionId: "session-1",
      title: "Renamed",
    });
  });
});
