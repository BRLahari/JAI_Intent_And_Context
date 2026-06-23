import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import useFlowStore from "@/stores/flowStore";
import { FlowPageSlidingContainerContent } from "./flow-page-sliding-container";

jest.mock("@/customization/feature-flags", () => ({
  ENABLE_FILES_ON_PLAYGROUND: true,
}));

jest.mock("@/constants/playground-backgrounds", () => ({
  PLAYGROUND_BACKGROUNDS: { main: "main-bg", sidebar: "sidebar-bg" },
}));

jest.mock("@/components/common/shadTooltipComponent", () => ({
  __esModule: true,
  default: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));

jest.mock("@/components/common/genericIconComponent", () => ({
  __esModule: true,
  default: () => <span data-testid="file-icon" />,
}));

jest.mock("@/shared/hooks/use-chat-file-upload", () => ({
  useChatFileUpload: () => ({ handleFileChange: jest.fn() }),
}));

jest.mock(
  "@/components/core/playgroundComponent/hooks/use-get-flow-id",
  () => ({
    useGetFlowId: () => "flow-1",
  }),
);

jest.mock(
  "@/components/core/playgroundComponent/hooks/use-session-manager",
  () => ({
    useSessionManager: () => ({
      activeSessionId: "session-1",
      sessions: [],
      fetchedSessions: [],
      createSession: jest.fn(),
      deleteSession: jest.fn(),
      deleteSessionLocalOnly: jest.fn(),
      bulkDeleteSessions: jest.fn(),
      renameSession: jest.fn(),
      selectSession: jest.fn(),
      clearDefaultSession: jest.fn(),
    }),
  }),
);

jest.mock(
  "@/components/core/playgroundComponent/chat-view/hooks/use-send-message",
  () => ({
    useSendMessage: () => ({
      sendMessage: jest.fn().mockResolvedValue(undefined),
    }),
  }),
);

jest.mock("../../chat-view/chat-messages", () => ({
  Messages: () => <div data-testid="messages" />,
}));

jest.mock("../../chat-view/chat-messages/hooks/use-chat-history", () => ({
  useChatHistory: () => [],
}));

jest.mock(
  "@/components/core/playgroundComponent/chat-view/chat-header/components/chat-header",
  () => ({
    ChatHeader: () => <div data-testid="chat-header" />,
  }),
);

jest.mock(
  "@/components/core/playgroundComponent/chat-view/chat-header/components/chat-sidebar",
  () => ({
    ChatSidebar: () => <div data-testid="chat-sidebar" />,
  }),
);

jest.mock("@/components/ui/simple-sidebar", () => ({
  useSimpleSidebar: () => ({ setOpen: jest.fn(), setWidth: jest.fn() }),
}));

jest.mock("@/components/ui/animated-close", () => ({
  AnimatedConditional: ({
    children,
    isOpen,
  }: {
    children: React.ReactNode;
    isOpen: boolean;
  }) => (isOpen ? <div>{children}</div> : null),
}));

jest.mock("use-stick-to-bottom", () => ({
  StickToBottom: Object.assign(
    ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
    {
      Content: ({ children }: { children: React.ReactNode }) => (
        <div>{children}</div>
      ),
    },
  ),
  useStickToBottom: () => ({ scrollToBottom: jest.fn() }),
}));

jest.mock("@/components/common/safari-scroll-fix", () => ({
  SafariScrollFix: () => null,
}));

const disabledReason = "This workflow does not accept file uploads.";

const chatInputNode = (template: Record<string, unknown> = {}) => ({
  id: "chat-input-1",
  type: "genericNode",
  data: {
    type: "ChatInput",
    node: {
      template: { input_value: { value: "", type: "str" }, ...template },
    },
  },
});

const fileNode = {
  id: "file-1",
  type: "genericNode",
  data: { type: "File", node: { template: { file_path: { type: "file" } } } },
};

const renderContainer = ({ supportsUpload }: { supportsUpload: boolean }) => {
  useFlowStore.setState({
    inputs: [{ id: "chat-input-1", type: "ChatInput" }],
    nodes: [
      supportsUpload
        ? chatInputNode({ files: { type: "file" } })
        : chatInputNode(),
      fileNode,
    ],
    isBuilding: false,
  });

  return render(
    <FlowPageSlidingContainerContent
      isFullscreen={false}
      setIsFullscreen={jest.fn()}
    />,
  );
};

describe("FlowPageSlidingContainerContent upload support", () => {
  afterEach(() => {
    jest.restoreAllMocks();
    useFlowStore.setState({ inputs: [], nodes: [], isBuilding: false });
  });

  it("disables the upload button for unsupported workflows through the Playground parent path", () => {
    renderContainer({ supportsUpload: false });
    const clickSpy = jest.spyOn(HTMLInputElement.prototype, "click");

    const button = screen.getByTestId("upload-file-button");

    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(button).toHaveAttribute("title", disabledReason);
    expect(button).toHaveAttribute("aria-label", disabledReason);

    fireEvent.click(button);

    expect(clickSpy).not.toHaveBeenCalled();
    clickSpy.mockRestore();
  });

  it("keeps the upload button enabled for supported workflows through the Playground parent path", () => {
    renderContainer({ supportsUpload: true });

    const button = screen.getByTestId("upload-file-button");

    expect(button).toBeEnabled();
    expect(button).toHaveAttribute("aria-disabled", "false");
  });
});
