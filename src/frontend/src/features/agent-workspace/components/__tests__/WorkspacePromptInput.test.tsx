import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import type { ComponentProps } from "react";
import type { WorkspacePromptSubmitPayload } from "@/features/agent-workspace/contracts/workspaceUiTypes";
import { WorkspacePromptInput } from "../WorkspacePromptInput";

const mockUseAvailableLanguageModels = jest.fn();
const mockUseGetWorkspaceEvidenceScopes = jest.fn();
const mockUsePostWorkspaceRunAttachment = jest.fn();

jest.mock(
  "@/features/agent-workspace/model-selection/useAvailableLanguageModels",
  () => ({
    useAvailableLanguageModels: (args: unknown) =>
      mockUseAvailableLanguageModels(args),
  }),
);

jest.mock(
  "@/controllers/API/queries/workspace/use-get-evidence-scopes",
  () => ({
    useGetWorkspaceEvidenceScopes: (params: unknown) =>
      mockUseGetWorkspaceEvidenceScopes(params),
  }),
);

jest.mock(
  "@/controllers/API/queries/workspace/use-post-run-attachment",
  () => ({
    usePostWorkspaceRunAttachment: () => mockUsePostWorkspaceRunAttachment(),
  }),
);

const theme = {
  inputBg: "#fff",
  panelBorder: "#ddd",
  surface: "#fff",
  surfaceBase: "#fafafa",
  surfaceMuted: "#f5f5f5",
  textPrimary: "#111",
  textSecondary: "#333",
  textTertiary: "#666",
  textMuted: "#777",
  primary: "#0055ff",
  primaryStrong: "#0044cc",
  error: "#c00",
  pillBg: "#eee",
  pillBorder: "#ddd",
};

const renderComposer = (
  props: Partial<ComponentProps<typeof WorkspacePromptInput>> = {},
) =>
  render(
    <WorkspacePromptInput
      theme={theme}
      flowId="flow-1"
      onSubmitPrompt={jest.fn()}
      {...props}
    />,
  );

describe("WorkspacePromptInput tools layout", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockUseAvailableLanguageModels.mockReturnValue({
      options: [{ provider: "openai", name: "gpt-4.1", available: true }],
      groupedOptions: {},
      isLoading: false,
      isFetching: false,
      isError: false,
      retry: jest.fn(),
    });
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: { items: [] },
      isError: false,
      isLoading: false,
    });
    mockUsePostWorkspaceRunAttachment.mockReturnValue({
      mutate: jest.fn(),
      isPending: false,
    });
  });

  it("renders a dialog tools popover with footer-only primary controls", async () => {
    renderComposer({
      pendingFiles: [
        {
          id: "failed-file",
          name: "failed-upload.pdf",
          sizeBytes: 10,
          status: "failed",
          error: "Upload failed. Please try again.",
        },
      ],
      setPendingFiles: jest.fn(),
    });

    const footer = screen.getByTestId("workspace-composer-footer");
    expect(
      within(footer).getByTestId("workspace-composer-tools-button"),
    ).toHaveAttribute("aria-haspopup", "dialog");
    expect(within(footer).getByText("Entry")).toBeInTheDocument();
    expect(
      within(footer).getByTestId("workspace-prompt-send"),
    ).toBeInTheDocument();
    expect(
      within(footer).queryByTestId("workspace-attachment-chip"),
    ).not.toBeInTheDocument();
    expect(
      within(footer).queryByText(/AI rename session/i),
    ).not.toBeInTheDocument();
    expect(
      within(footer).queryByText(/Select evidence scope/i),
    ).not.toBeInTheDocument();
    expect(within(footer).queryByText(/^Agent$/i)).not.toBeInTheDocument();

    const tray = screen.getByTestId("workspace-attachment-tray");
    expect(tray).toHaveClass("max-h-[88px]");
    expect(
      within(tray).getByTestId("workspace-attachment-chip"),
    ).toHaveTextContent("failed-upload.pdf");
    expect(within(tray).getByRole("alert")).toHaveTextContent("Upload failed");

    fireEvent.click(screen.getByTestId("workspace-composer-tools-button"));

    const dialog = await screen.findByRole("dialog", {
      name: "Composer tools",
    });
    expect(dialog).toHaveAttribute(
      "data-testid",
      "workspace-composer-tools-menu",
    );
    expect(dialog).not.toHaveAttribute("role", "menu");
    expect(dialog).not.toHaveClass("-translate-y-full");
    expect(dialog).toHaveClass("fixed");
    expect(
      within(dialog).getByTestId("workspace-tools-attach-files"),
    ).not.toHaveAttribute("role", "menuitem");
    expect(within(dialog).getByText("Attach files")).toBeInTheDocument();
    expect(
      within(dialog).getByLabelText("AI rename session"),
    ).toBeInTheDocument();
    expect(
      within(dialog).queryByLabelText("AI rename model"),
    ).not.toBeInTheDocument();
    expect(
      within(dialog).queryByText(/Select evidence scope/i),
    ).not.toBeInTheDocument();
    expect(within(dialog).queryByText(/^Agent$/i)).not.toBeInTheDocument();

    expect(
      screen.getByTestId("workspace-composer-tools-button"),
    ).toHaveAttribute("aria-expanded", "true");

    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "Composer tools" }),
      ).not.toBeInTheDocument(),
    );

    fireEvent.click(screen.getByTestId("workspace-composer-tools-button"));
    expect(
      await screen.findByRole("dialog", { name: "Composer tools" }),
    ).toBeInTheDocument();
    fireEvent.pointerDown(document.body);
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "Composer tools" }),
      ).not.toBeInTheDocument(),
    );
  });

  it("keeps prompt textarea visible and chips outside footer with uploaded files", () => {
    renderComposer({
      pendingFiles: [
        {
          id: "uploaded-file",
          attachmentId: "attachment-1",
          filePath: "workspace/uploads/evidence.pdf",
          name: "evidence.pdf",
          sizeBytes: 42,
          status: "uploaded",
        },
      ],
      setPendingFiles: jest.fn(),
    });

    const textarea = screen.getByTestId("workspace-prompt-input");
    const tray = screen.getByTestId("workspace-attachment-tray");
    const footer = screen.getByTestId("workspace-composer-footer");

    expect(textarea).toBeInTheDocument();
    expect(textarea).toHaveClass("min-h-[52px]");
    expect(tray).toBeInTheDocument();
    expect(tray).toHaveClass("max-h-[88px]", "overflow-y-auto");
    expect(
      within(tray).getByTestId("workspace-attachment-chip"),
    ).toHaveTextContent("evidence.pdf");
    expect(footer).toHaveClass("shrink-0");
    expect(
      within(footer).queryByTestId("workspace-attachment-chip"),
    ).not.toBeInTheDocument();
    expect(
      within(footer).getByTestId("workspace-composer-tools-button"),
    ).toBeInTheDocument();
    expect(within(footer).getByText("Entry")).toBeInTheDocument();
    expect(
      within(footer).getByTestId("workspace-prompt-send"),
    ).toBeInTheDocument();
  });

  it("renders no attachment tray when no pending files exist", () => {
    renderComposer({ pendingFiles: [], setPendingFiles: jest.fn() });

    expect(screen.getByTestId("workspace-prompt-input")).toBeInTheDocument();
    expect(screen.getByTestId("workspace-composer-footer")).toBeInTheDocument();
    expect(
      screen.queryByTestId("workspace-attachment-tray"),
    ).not.toBeInTheDocument();
  });

  it("renders the AI rename model selector only inside tools and submits payload only for an available model", async () => {
    const onSubmitPrompt = jest.fn().mockResolvedValue(true);
    renderComposer({ onSubmitPrompt });

    fireEvent.change(screen.getByTestId("workspace-prompt-input"), {
      target: { value: "Summarize the evidence" },
    });
    fireEvent.click(screen.getByTestId("workspace-composer-tools-button"));

    const dialog = await screen.findByRole("dialog", {
      name: "Composer tools",
    });
    fireEvent.click(within(dialog).getByLabelText("AI rename session"));

    const modelSelect = await within(dialog).findByLabelText("AI rename model");
    fireEvent.change(modelSelect, { target: { value: "openai::gpt-4.1" } });
    expect(screen.queryAllByLabelText("AI rename model")).toHaveLength(1);

    fireEvent.click(screen.getByTestId("workspace-prompt-send"));

    await waitFor(() => expect(onSubmitPrompt).toHaveBeenCalledTimes(1));
    const payload = onSubmitPrompt.mock
      .calls[0][0] as WorkspacePromptSubmitPayload;
    expect(payload.sessionDisplayTitleGeneration).toEqual({
      enabled: true,
      provider: "openai",
      name: "gpt-4.1",
    });
  });

  it("does not block Send or include AI rename payload when the selected model is unavailable", async () => {
    mockUseAvailableLanguageModels.mockReturnValue({
      options: [
        { provider: "openai", name: "retired-model", available: false },
      ],
      groupedOptions: {},
      isLoading: false,
      isFetching: false,
      isError: false,
      retry: jest.fn(),
    });
    const onSubmitPrompt = jest.fn().mockResolvedValue(true);
    renderComposer({
      onSubmitPrompt,
      aiRenameSessionEnabled: true,
      aiRenameModel: { provider: "openai", name: "retired-model" },
      aiRenameModelAvailable: false,
    });

    fireEvent.change(screen.getByTestId("workspace-prompt-input"), {
      target: { value: "Send anyway" },
    });
    expect(screen.getByTestId("workspace-prompt-send")).not.toBeDisabled();

    fireEvent.click(screen.getByTestId("workspace-prompt-send"));

    await waitFor(() => expect(onSubmitPrompt).toHaveBeenCalledTimes(1));
    const payload = onSubmitPrompt.mock
      .calls[0][0] as WorkspacePromptSubmitPayload;
    expect(payload.sessionDisplayTitleGeneration).toBeUndefined();
  });
});
