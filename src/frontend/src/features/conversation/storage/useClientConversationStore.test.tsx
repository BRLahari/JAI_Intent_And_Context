import { act, renderHook } from "@testing-library/react";
import { clientConversationStore } from "./clientConversationStore";
import { useClientConversationStore } from "./useClientConversationStore";

const VIRTUAL_FLOW_ID = "virtual-flow-hook";
const PLAYGROUND_SOURCE_FLOW_ID = "source-flow-hook";

describe("useClientConversationStore", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.sessionStorage.clear();
  });

  it("keeps useSyncExternalStore snapshots stable when storage is unchanged", () => {
    const consoleError = jest.spyOn(console, "error").mockImplementation();

    const { result, rerender } = renderHook(() =>
      useClientConversationStore(VIRTUAL_FLOW_ID),
    );
    expect(result.current.getSessions()).toEqual([
      expect.objectContaining({
        id: VIRTUAL_FLOW_ID,
        title: "Default Session",
        messageCount: 0,
      }),
    ]);

    rerender();

    expect(consoleError).not.toHaveBeenCalledWith(
      expect.stringContaining("The result of getSnapshot should be cached"),
    );

    consoleError.mockRestore();
  });

  it("shares anonymous Playground-style writes with Workspace reads by virtualFlowId", () => {
    clientConversationStore.setMessages(VIRTUAL_FLOW_ID, [
      {
        id: "playground-message-1",
        role: "user",
        text: "Hello from Playground",
        sessionId: VIRTUAL_FLOW_ID,
      },
    ]);

    const { result } = renderHook(() =>
      useClientConversationStore(VIRTUAL_FLOW_ID),
    );

    expect(result.current.getMessages()).toEqual([
      expect.objectContaining({
        id: "playground-message-1",
        text: "Hello from Playground",
        sessionId: VIRTUAL_FLOW_ID,
      }),
    ]);
  });

  it("shares Workspace writes with anonymous Playground-style reads and stable selected session metadata", () => {
    const { result } = renderHook(() =>
      useClientConversationStore(VIRTUAL_FLOW_ID),
    );

    act(() => {
      result.current.appendOrUpdateMessage({
        id: "workspace-message-1",
        role: "assistant",
        text: "Hello from Workspace",
        sessionId: "analysis-session",
      });
      result.current.setSessionTitle("analysis-session", "Analysis chat");
      result.current.setSelectedSession(
        PLAYGROUND_SOURCE_FLOW_ID,
        "analysis-session",
      );
    });

    expect(
      clientConversationStore.getMessages(VIRTUAL_FLOW_ID, "analysis-session"),
    ).toEqual([
      expect.objectContaining({
        id: "workspace-message-1",
        text: "Hello from Workspace",
        sessionId: "analysis-session",
      }),
    ]);
    expect(clientConversationStore.getSessions(VIRTUAL_FLOW_ID)).toContainEqual(
      expect.objectContaining({
        id: "analysis-session",
        title: "Analysis chat",
      }),
    );
    expect(
      clientConversationStore.getSelectedSession(PLAYGROUND_SOURCE_FLOW_ID),
    ).toBe("analysis-session");
  });
});
