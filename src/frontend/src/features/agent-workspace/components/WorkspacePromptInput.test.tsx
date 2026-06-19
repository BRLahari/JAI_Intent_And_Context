import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import {
  type WorkspacePromptFileChip,
  WorkspacePromptInput,
} from "./WorkspacePromptInput";

jest.mock(
  "@/controllers/API/queries/workspace/use-get-evidence-scopes",
  () => ({
    useGetWorkspaceEvidenceScopes: () => ({
      data: { items: [] },
      error: null,
      isError: false,
      isLoading: false,
      refetch: jest.fn(),
    }),
  }),
);

jest.mock(
  "@/controllers/API/queries/workspace/use-post-run-attachment",
  () => ({
    usePostWorkspaceRunAttachment: () => ({
      mutate: jest.fn(),
      isPending: false,
    }),
  }),
);

const theme = {
  inputBg: "#fff",
  panelBorder: "#ddd",
  surface: "#fff",
  surfaceBase: "#fff",
  surfaceMuted: "#f3f4f6",
  textPrimary: "#111",
  textSecondary: "#333",
  textTertiary: "#666",
  textMuted: "#999",
  primary: "#2563eb",
  primaryStrong: "#1d4ed8",
  error: "#dc2626",
  pillBg: "#eff6ff",
  pillBorder: "#bfdbfe",
};

const renderPromptInput = ({
  pendingFiles = [],
  onSubmitPrompt = jest.fn(() => true),
}: {
  pendingFiles?: WorkspacePromptFileChip[];
  onSubmitPrompt?: jest.Mock;
} = {}) =>
  render(
    <WorkspacePromptInput
      theme={theme}
      runId="run-1"
      flowId="flow-1"
      prompt="Send this"
      setPrompt={jest.fn()}
      pendingFiles={pendingFiles}
      setPendingFiles={jest.fn()}
      onSubmitPrompt={onSubmitPrompt}
    />,
  );

describe("WorkspacePromptInput", () => {

  it("uses Entry hint and Send ↑ label", () => {
    renderPromptInput();

    expect(screen.getByText("Entry")).toBeInTheDocument();
    expect(screen.getByTestId("workspace-prompt-send")).toHaveTextContent("Send ↑");
  });

  it("submits on Enter but not Shift+Enter or composing Enter", async () => {
    const onSubmitPrompt = jest.fn(() => true);
    renderPromptInput({ onSubmitPrompt });

    const textarea = screen.getByTestId("workspace-prompt-input");

    fireEvent.keyDown(textarea, { key: "Enter", shiftKey: true });
    fireEvent.keyDown(textarea, { key: "Enter", nativeEvent: { isComposing: true } });
    expect(onSubmitPrompt).not.toHaveBeenCalled();

    fireEvent.keyDown(textarea, { key: "Enter" });

    await waitFor(() => expect(onSubmitPrompt).toHaveBeenCalled());
  });
  it("shows the original uploaded filename before send", () => {
    renderPromptInput({
      pendingFiles: [
        {
          id: "chip-1",
          attachmentId: "attachment-row-1",
          filePath: "flow/uploads/generated-storage-name.pdf",
          name: "Original Contract.pdf",
          sizeBytes: 123,
          mimeType: "application/pdf",
          status: "uploaded",
        },
      ],
    });

    expect(screen.getByTestId("workspace-attachment-chip")).toHaveTextContent(
      "Original Contract.pdf",
    );
  });

  it("sends runtime files from filePath/id but never attachmentId, and keeps display fileRefs", async () => {
    const onSubmitPrompt = jest.fn(() => true);
    renderPromptInput({
      onSubmitPrompt,
      pendingFiles: [
        {
          id: "attachment-row-ignored",
          attachmentId: "audit-id-never-runtime",
          filePath: "flow/uploads/original.txt",
          name: "original.txt",
          sizeBytes: 10,
          status: "uploaded",
        },
        {
          id: "file:///pending/local.csv",
          name: "local.csv",
          sizeBytes: 20,
          status: "pending",
        },
        {
          id: "attachment-id-only",
          attachmentId: "attachment-id-only",
          name: "ignored-name.pdf",
          sizeBytes: 30,
          status: "uploaded",
        },
      ],
    });

    fireEvent.click(screen.getByTestId("workspace-prompt-send"));

    await waitFor(() => expect(onSubmitPrompt).toHaveBeenCalled());
    expect(onSubmitPrompt).toHaveBeenCalledWith(
      expect.objectContaining({
        files: ["flow/uploads/original.txt", "file:///pending/local.csv"],
        fileRefs: [
          expect.objectContaining({
            filePath: "flow/uploads/original.txt",
            name: "original.txt",
          }),
          expect.objectContaining({
            filePath: "file:///pending/local.csv",
            name: "local.csv",
          }),
        ],
      }),
    );
    expect(onSubmitPrompt.mock.calls[0][0].files).not.toContain(
      "audit-id-never-runtime",
    );
    expect(onSubmitPrompt.mock.calls[0][0].fileRefs).not.toContainEqual(
      expect.objectContaining({ name: "ignored-name.pdf" }),
    );
  });

  it("clears the composer once submission is accepted", async () => {
    const setPrompt = jest.fn();
    const setPendingFiles = jest.fn();
    render(
      <WorkspacePromptInput
        theme={theme}
        runId="run-1"
        flowId="flow-1"
        prompt="Send this"
        setPrompt={setPrompt}
        pendingFiles={[]}
        setPendingFiles={setPendingFiles}
        onSubmitPrompt={jest.fn(() => ({ accepted: true }))}
      />,
    );

    fireEvent.click(screen.getByTestId("workspace-prompt-send"));

    await waitFor(() => expect(setPrompt).toHaveBeenCalledWith(""));
    expect(setPendingFiles).toHaveBeenCalledWith([]);
  });
});
