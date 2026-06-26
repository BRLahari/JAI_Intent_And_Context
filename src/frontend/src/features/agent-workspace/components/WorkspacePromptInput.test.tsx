import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ComponentProps } from "react";
import type { WorkspacePromptSubmitPayload } from "@/features/agent-workspace/contracts/workspaceUiTypes";
import {
  type WorkspacePromptFileChip,
  WorkspacePromptInput,
} from "./WorkspacePromptInput";

const mockUseGetModelProviders = jest.fn();
const mockUseGetEnabledModels = jest.fn();

jest.mock("@/controllers/API/queries/models/use-get-model-providers", () => ({
  useGetModelProviders: (...args: unknown[]) =>
    mockUseGetModelProviders(...args),
}));

jest.mock("@/controllers/API/queries/models/use-get-enabled-models", () => ({
  useGetEnabledModels: (...args: unknown[]) => mockUseGetEnabledModels(...args),
}));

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
  onSubmitPrompt = jest.fn<boolean, [WorkspacePromptSubmitPayload]>(() => true),
  props = {},
}: {
  pendingFiles?: WorkspacePromptFileChip[];
  onSubmitPrompt?: jest.Mock<boolean, [WorkspacePromptSubmitPayload]>;
  props?: Partial<ComponentProps<typeof WorkspacePromptInput>>;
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
      {...props}
    />,
  );

describe("WorkspacePromptInput", () => {
  beforeEach(() => {
    mockUseGetModelProviders.mockReturnValue({
      data: [
        {
          provider: "OpenAI",
          is_enabled: true,
          models: [
            { model_name: "gpt-4.1", metadata: { model_type: "llm" } },
            {
              model_name: "text-embedding-3-small",
              metadata: { model_type: "embeddings" },
            },
          ],
        },
      ],
      error: null,
      isError: false,
      isLoading: false,
      isFetching: false,
      refetch: jest.fn(),
    });
    mockUseGetEnabledModels.mockReturnValue({
      data: {
        enabled_models: {
          OpenAI: { "gpt-4.1": true, "text-embedding-3-small": true },
        },
      },
      error: null,
      isError: false,
      isLoading: false,
      isFetching: false,
      refetch: jest.fn(),
    });
  });

  it("uses Entry hint and Send ↑ label", () => {
    renderPromptInput();

    expect(screen.getByText("Entry")).toBeInTheDocument();
    expect(screen.getByTestId("workspace-prompt-send")).toHaveTextContent(
      "Send ↑",
    );
  });

  it("opens the compact tools menu without exposing hidden scope or agent tools", () => {
    renderPromptInput();

    fireEvent.click(screen.getByTestId("workspace-composer-tools-button"));

    expect(
      screen.getByTestId("workspace-composer-tools-menu"),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId("workspace-tools-attach-files"),
    ).toHaveTextContent("Attach files");
    expect(screen.getByText("AI rename session")).toBeInTheDocument();
    expect(screen.queryByText(/Select scope/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Select agent/i)).not.toBeInTheDocument();
  });

  it("renders attachment chips in a tray outside the footer", () => {
    renderPromptInput({
      pendingFiles: [
        {
          id: "chip-1",
          name: "brief.pdf",
          sizeBytes: 123,
          status: "uploaded",
        },
      ],
    });

    const tray = screen.getByTestId("workspace-attachment-tray");
    const footer = screen.getByTestId("workspace-composer-footer");

    expect(tray).toContainElement(
      screen.getByTestId("workspace-attachment-chip"),
    );
    expect(tray).toHaveClass("max-h-[88px]", "overflow-y-auto", "shrink-0");
    expect(footer).not.toContainElement(
      screen.getByTestId("workspace-attachment-chip"),
    );
    expect(footer).toContainElement(
      screen.getByTestId("workspace-composer-tools-button"),
    );
    expect(footer).toContainElement(
      screen.getByTestId("workspace-prompt-send"),
    );
  });

  it("submits on Enter but not Shift+Enter or composing Enter", async () => {
    const onSubmitPrompt = jest.fn<boolean, [WorkspacePromptSubmitPayload]>(
      () => true,
    );
    renderPromptInput({ onSubmitPrompt });

    const textarea = screen.getByTestId("workspace-prompt-input");

    fireEvent.keyDown(textarea, { key: "Enter", shiftKey: true });
    fireEvent.keyDown(textarea, {
      key: "Enter",
      isComposing: true,
    });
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
    const onSubmitPrompt = jest.fn<boolean, [WorkspacePromptSubmitPayload]>(
      () => true,
    );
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

  it("shows AI rename model selector only when toggle is enabled", () => {
    renderPromptInput();

    expect(
      screen.getByTestId("workspace-composer-tools-button"),
    ).toBeInTheDocument();
    expect(screen.getByText("Entry")).toBeInTheDocument();
    expect(screen.getByTestId("workspace-prompt-send")).toBeInTheDocument();
    expect(
      screen.queryByTestId("workspace-attachment-label"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Select scope/i }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("AI rename session")).not.toBeInTheDocument();
    expect(
      screen.queryByTestId("workspace-ai-rename-model-select"),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("workspace-composer-tools-button"));
    fireEvent.click(screen.getByTestId("workspace-ai-rename-toggle"));

    expect(
      screen.getByTestId("workspace-ai-rename-model-select"),
    ).toBeInTheDocument();
  });

  it("filters embedding models out of AI rename choices", () => {
    renderPromptInput();

    fireEvent.click(screen.getByTestId("workspace-composer-tools-button"));
    fireEvent.click(screen.getByTestId("workspace-ai-rename-toggle"));

    expect(screen.getByText("OpenAI / gpt-4.1")).toBeInTheDocument();
    expect(
      screen.queryByText(/text-embedding-3-small/),
    ).not.toBeInTheDocument();
  });

  it("keeps send enabled and omits AI rename payload without an available model", async () => {
    const onSubmitPrompt = jest.fn<boolean, [WorkspacePromptSubmitPayload]>(
      () => true,
    );
    mockUseGetEnabledModels.mockReturnValue({
      data: { enabled_models: { OpenAI: { "gpt-4.1": false } } },
      error: null,
      isError: false,
      isLoading: false,
      isFetching: false,
      refetch: jest.fn(),
    });
    renderPromptInput({ onSubmitPrompt });

    fireEvent.click(screen.getByTestId("workspace-composer-tools-button"));
    fireEvent.click(screen.getByTestId("workspace-ai-rename-toggle"));

    expect(screen.getByTestId("workspace-prompt-send")).not.toBeDisabled();
    expect(screen.getByTestId("workspace-ai-rename-warning")).toHaveTextContent(
      "Select an available model",
    );

    fireEvent.click(screen.getByTestId("workspace-prompt-send"));

    await waitFor(() => expect(onSubmitPrompt).toHaveBeenCalled());
    expect(onSubmitPrompt.mock.calls[0][0]).not.toHaveProperty(
      "sessionDisplayTitleGeneration",
    );
  });

  it("shows retry UI and refetches model queries when model loading fails", () => {
    const providersRefetch = jest.fn();
    const enabledModelsRefetch = jest.fn();
    mockUseGetModelProviders.mockReturnValue({
      data: undefined,
      error: new Error("providers failed"),
      isError: true,
      isLoading: false,
      isFetching: false,
      refetch: providersRefetch,
    });
    mockUseGetEnabledModels.mockReturnValue({
      data: undefined,
      error: new Error("enabled failed"),
      isError: true,
      isLoading: false,
      isFetching: false,
      refetch: enabledModelsRefetch,
    });
    renderPromptInput();

    fireEvent.click(screen.getByTestId("workspace-composer-tools-button"));
    fireEvent.click(screen.getByTestId("workspace-ai-rename-toggle"));

    expect(screen.getByTestId("workspace-ai-rename-warning")).toHaveTextContent(
      "AI rename is unavailable right now",
    );
    expect(screen.getByTestId("workspace-prompt-send")).not.toBeDisabled();

    fireEvent.click(screen.getByTestId("workspace-ai-rename-retry"));

    expect(providersRefetch).toHaveBeenCalled();
    expect(enabledModelsRefetch).toHaveBeenCalled();
  });

  it("selecting an available model immediately updates availability state", () => {
    const setAiRenameModelAvailable = jest.fn();
    renderPromptInput({
      props: {
        aiRenameSessionEnabled: true,
        setAiRenameSessionEnabled: jest.fn(),
        setAiRenameModelAvailable,
      },
    });

    fireEvent.click(screen.getByTestId("workspace-composer-tools-button"));
    fireEvent.change(screen.getByTestId("workspace-ai-rename-model-select"), {
      target: { value: "OpenAI::gpt-4.1" },
    });

    expect(setAiRenameModelAvailable).toHaveBeenCalledWith(true);
  });

  it("keeps selected AI rename availability after the tools menu closes before sending", async () => {
    const onSubmitPrompt = jest.fn<boolean, [WorkspacePromptSubmitPayload]>(
      () => true,
    );
    renderPromptInput({ onSubmitPrompt });

    fireEvent.click(screen.getByTestId("workspace-composer-tools-button"));
    fireEvent.click(screen.getByTestId("workspace-ai-rename-toggle"));
    fireEvent.change(screen.getByTestId("workspace-ai-rename-model-select"), {
      target: { value: "OpenAI::gpt-4.1" },
    });
    fireEvent.keyDown(document, { key: "Escape" });

    expect(
      screen.queryByTestId("workspace-composer-tools-menu"),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("workspace-prompt-send"));

    await waitFor(() => expect(onSubmitPrompt).toHaveBeenCalled());
    expect(onSubmitPrompt).toHaveBeenCalledWith(
      expect.objectContaining({
        sessionDisplayTitleGeneration: {
          enabled: true,
          provider: "OpenAI",
          name: "gpt-4.1",
        },
      }),
    );
  });

  it("portals the tools menu outside the clipped composer wrapper", () => {
    renderPromptInput();

    fireEvent.click(screen.getByTestId("workspace-composer-tools-button"));

    expect(
      screen.getByTestId("workspace-composer-tools-menu").parentElement,
    ).toBe(document.body);
  });

  it("includes AI rename payload when enabled and an available model is selected", async () => {
    const onSubmitPrompt = jest.fn<boolean, [WorkspacePromptSubmitPayload]>(
      () => true,
    );
    renderPromptInput({ onSubmitPrompt });

    fireEvent.click(screen.getByTestId("workspace-composer-tools-button"));
    fireEvent.click(screen.getByTestId("workspace-ai-rename-toggle"));
    fireEvent.change(screen.getByTestId("workspace-ai-rename-model-select"), {
      target: { value: "OpenAI::gpt-4.1" },
    });
    fireEvent.click(screen.getByTestId("workspace-prompt-send"));

    await waitFor(() => expect(onSubmitPrompt).toHaveBeenCalled());
    expect(onSubmitPrompt).toHaveBeenCalledWith(
      expect.objectContaining({
        sessionDisplayTitleGeneration: {
          enabled: true,
          provider: "OpenAI",
          name: "gpt-4.1",
        },
      }),
    );
  });

  it("shows an unavailable selected model warning and omits AI rename payload", async () => {
    const onSubmitPrompt = jest.fn<boolean, [WorkspacePromptSubmitPayload]>(
      () => true,
    );
    renderPromptInput({
      onSubmitPrompt,
      props: {
        aiRenameSessionEnabled: true,
        setAiRenameSessionEnabled: jest.fn(),
        aiRenameModel: { provider: "OpenAI", name: "legacy-model" },
        setAiRenameModel: jest.fn(),
        aiRenameModelAvailable: false,
        setAiRenameModelAvailable: jest.fn(),
      },
    });

    fireEvent.click(screen.getByTestId("workspace-composer-tools-button"));
    expect(
      screen.getByText("OpenAI / legacy-model (unavailable)"),
    ).toBeInTheDocument();
    expect(screen.getByTestId("workspace-ai-rename-warning")).toHaveTextContent(
      "Selected model is unavailable",
    );
    expect(screen.getByTestId("workspace-prompt-send")).not.toBeDisabled();

    fireEvent.click(screen.getByTestId("workspace-prompt-send"));

    await waitFor(() => expect(onSubmitPrompt).toHaveBeenCalled());
    expect(onSubmitPrompt.mock.calls[0][0]).not.toHaveProperty(
      "sessionDisplayTitleGeneration",
    );
  });

  it("omits AI rename payload when disabled", async () => {
    const onSubmitPrompt = jest.fn<boolean, [WorkspacePromptSubmitPayload]>(
      () => true,
    );
    renderPromptInput({ onSubmitPrompt });

    fireEvent.click(screen.getByTestId("workspace-prompt-send"));

    await waitFor(() => expect(onSubmitPrompt).toHaveBeenCalled());
    expect(onSubmitPrompt.mock.calls[0][0]).not.toHaveProperty(
      "sessionDisplayTitleGeneration",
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
