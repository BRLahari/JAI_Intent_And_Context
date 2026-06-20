import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import {
  type ComponentProps,
  type Dispatch,
  type SetStateAction,
  useState,
} from "react";
import {
  type WorkspacePromptFileChip,
  WorkspacePromptInput,
} from "@/features/agent-workspace/components/WorkspacePromptInput";
import { workspaceLightTheme } from "../theme";

const mockUploadWorkspaceRunAttachment = jest.fn();
const mockUseGetWorkspaceEvidenceScopes = jest.fn();

jest.mock(
  "@/controllers/API/queries/workspace/use-get-evidence-scopes",
  () => ({
    useGetWorkspaceEvidenceScopes: (...args: unknown[]) =>
      mockUseGetWorkspaceEvidenceScopes(...args),
  }),
);

jest.mock(
  "@/controllers/API/queries/workspace/use-post-run-attachment",
  () => ({
    usePostWorkspaceRunAttachment: () => ({
      mutate: mockUploadWorkspaceRunAttachment,
      isPending: false,
    }),
  }),
);

const persistedRun = { id: "run-1", agentName: "api_detail_agent" };
const USER_SCOPE_ID = "123e4567-e89b-12d3-a456-426614174000";
const STALE_SCOPE_ID = "223e4567-e89b-12d3-a456-426614174000";

const renderPromptInput = (
  props: Partial<ComponentProps<typeof WorkspacePromptInput>> = {},
) =>
  render(
    <WorkspacePromptInput
      theme={workspaceLightTheme}
      run={persistedRun as ComponentProps<typeof WorkspacePromptInput>["run"]}
      agentName="api_detail_agent"
      onSubmitPrompt={jest.fn().mockResolvedValue(true)}
      {...props}
    />,
  );

describe("WorkspacePromptInput", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: { items: [] },
      error: null,
      isError: false,
      isLoading: false,
      refetch: jest.fn(),
    });
  });

  it("opens and lists evidence scopes from the workspace endpoint", async () => {
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: {
        items: [
          { id: USER_SCOPE_ID, scope: "user", label: "user", runCount: 1 },
        ],
      },
      error: null,
      isError: false,
      isLoading: false,
      refetch: jest.fn(),
    });

    renderPromptInput({ flowId: "8358e20e-55dc-49f7-bd30-cb69ad601cce" });
    fireEvent.click(screen.getByRole("button", { name: /⊞/ }));

    expect(
      await screen.findByTestId("workspace-evidence-scope-popover"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("option", { name: "user 1 runs" }),
    ).toBeInTheDocument();
    expect(mockUseGetWorkspaceEvidenceScopes).toHaveBeenCalledWith({
      flowId: "8358e20e-55dc-49f7-bd30-cb69ad601cce",
      tenantId: undefined,
    });
  });

  it("clicking an evidence scope option updates the visible label and closes the menu", async () => {
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: {
        items: [
          { id: USER_SCOPE_ID, scope: "user", label: "user", runCount: 1 },
        ],
      },
      error: null,
      isError: false,
      isLoading: false,
      refetch: jest.fn(),
    });

    renderPromptInput();
    fireEvent.click(screen.getByRole("button", { name: /⊞/ }));
    fireEvent.click(await screen.findByRole("option", { name: "user 1 runs" }));

    expect(screen.getByRole("button", { name: "⊞ user" })).toBeInTheDocument();
    expect(
      screen.queryByTestId("workspace-evidence-scope-popover"),
    ).not.toBeInTheDocument();
  });

  it("supports keyboard selection for evidence scope options", async () => {
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: {
        items: [
          { id: USER_SCOPE_ID, scope: "user", label: "user", runCount: 1 },
        ],
      },
      error: null,
      isError: false,
      isLoading: false,
      refetch: jest.fn(),
    });

    renderPromptInput();
    fireEvent.click(screen.getByRole("button", { name: /⊞/ }));
    const option = await screen.findByRole("option", { name: "user 1 runs" });
    fireEvent.keyDown(option, { key: "Enter" });

    expect(screen.getByRole("button", { name: "⊞ user" })).toBeInTheDocument();
    expect(
      screen.queryByTestId("workspace-evidence-scope-popover"),
    ).not.toBeInTheDocument();
  });

  it("disables evidence scope options that do not have a backend UUID id", async () => {
    const onSubmitPrompt = jest.fn().mockResolvedValue(true);
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: {
        items: [
          {
            scope: "run-only",
            label: "run-only",
            tenantId: "tenant-1",
            runCount: 2,
          },
        ],
      },
      error: null,
      isError: false,
      isLoading: false,
      refetch: jest.fn(),
    });

    renderPromptInput({ onSubmitPrompt });
    fireEvent.click(screen.getByRole("button", { name: /⊞/ }));
    const option = await screen.findByRole("option", {
      name: /run-only This evidence scope cannot be selected because the server did not return a UUID id\. 2 runs/,
    });

    expect(option).toBeDisabled();
    expect(option).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(option);
    expect(
      screen.getByRole("button", { name: "⊞ Select scope" }),
    ).toBeInTheDocument();

    fireEvent.change(
      screen.getByRole("textbox", { name: "Continue run prompt" }),
      { target: { value: "Do not send run-only scope" } },
    );
    fireEvent.click(screen.getByTestId("workspace-prompt-send"));

    await waitFor(() => {
      expect(onSubmitPrompt).toHaveBeenCalledWith({
        text: "Do not send run-only scope",
        files: [],
        agentName: "api_detail_agent",
      });
    });
  });

  it("clicking a selectable evidence scope updates the controlled selected id", async () => {
    const setSelectedEvidenceScopeId = jest.fn();
    const setSelectedEvidenceScopeLabel = jest.fn();
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: {
        items: [
          {
            id: USER_SCOPE_ID,
            scope: "user",
            label: "User scope",
            runCount: 1,
          },
        ],
      },
      error: null,
      isError: false,
      isLoading: false,
      refetch: jest.fn(),
    });

    renderPromptInput({
      selectedEvidenceScopeId: "",
      setSelectedEvidenceScopeId: setSelectedEvidenceScopeId as Dispatch<
        SetStateAction<string>
      >,
      selectedEvidenceScopeLabel: "Select scope",
      setSelectedEvidenceScopeLabel: setSelectedEvidenceScopeLabel as Dispatch<
        SetStateAction<string>
      >,
    });
    fireEvent.click(screen.getByRole("button", { name: /⊞/ }));
    fireEvent.click(
      await screen.findByRole("option", { name: "User scope 1 runs" }),
    );

    expect(setSelectedEvidenceScopeId).toHaveBeenCalledWith(USER_SCOPE_ID);
    expect(setSelectedEvidenceScopeLabel).toHaveBeenCalledWith("User scope");
  });

  it("does not select disabled evidence scope options and shows the disabled reason", async () => {
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: {
        items: [
          {
            id: USER_SCOPE_ID,
            scope: "user",
            label: "user",
            runCount: 1,
            disabled: true,
            disabledReason: "No accessible runs for this scope.",
          },
        ],
      },
      error: null,
      isError: false,
      isLoading: false,
      refetch: jest.fn(),
    });

    renderPromptInput();
    fireEvent.click(screen.getByRole("button", { name: /⊞/ }));
    const option = await screen.findByRole("option", {
      name: /user No accessible runs for this scope\. 1 runs/,
    });

    fireEvent.click(option);

    expect(
      screen.getByText("No accessible runs for this scope."),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "⊞ Select scope" }),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId("workspace-evidence-scope-popover"),
    ).toBeInTheDocument();
  });

  it("includes selected evidenceScopeId in the prompt payload only after endpoint validation", async () => {
    const onSubmitPrompt = jest.fn().mockResolvedValue(true);
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: {
        items: [
          { id: USER_SCOPE_ID, scope: "user", label: "user", runCount: 1 },
        ],
      },
      error: null,
      isError: false,
      isLoading: false,
      refetch: jest.fn(),
    });

    renderPromptInput({ onSubmitPrompt });
    fireEvent.click(screen.getByRole("button", { name: /⊞/ }));
    fireEvent.click(await screen.findByRole("option", { name: "user 1 runs" }));
    fireEvent.change(
      screen.getByRole("textbox", { name: "Continue run prompt" }),
      {
        target: { value: "Use user scope" },
      },
    );
    fireEvent.click(screen.getByTestId("workspace-prompt-send"));

    await waitFor(() => {
      expect(onSubmitPrompt).toHaveBeenCalledWith({
        text: "Use user scope",
        files: [],
        evidenceScopeId: USER_SCOPE_ID,
        agentName: "api_detail_agent",
      });
    });
  });

  it("shows retryable evidence-scope errors and clears invalid stale selection", async () => {
    const refetch = jest.fn();
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: undefined,
      error: new Error("Scopes unavailable"),
      isError: true,
      isLoading: false,
      refetch,
    });

    const setSelectedEvidenceScopeId = jest.fn();
    const setSelectedEvidenceScopeLabel = jest.fn();

    renderPromptInput({
      selectedEvidenceScopeId: STALE_SCOPE_ID,
      setSelectedEvidenceScopeId: setSelectedEvidenceScopeId as Dispatch<
        SetStateAction<string>
      >,
      selectedEvidenceScopeLabel: "stale scope",
      setSelectedEvidenceScopeLabel: setSelectedEvidenceScopeLabel as Dispatch<
        SetStateAction<string>
      >,
    });
    fireEvent.click(screen.getByRole("button", { name: /⊞/ }));

    expect(screen.getByRole("alert")).toHaveTextContent("Scopes unavailable");
    expect(setSelectedEvidenceScopeId).toHaveBeenCalledWith("");
    expect(setSelectedEvidenceScopeLabel).toHaveBeenCalledWith("Select scope");
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it("shows an empty state when evidence scopes are empty", () => {
    renderPromptInput();

    fireEvent.click(screen.getByRole("button", { name: /⊞/ }));

    expect(
      screen.getByText("No evidence scopes available."),
    ).toBeInTheDocument();
  });

  it("does not send an invalid stale evidenceScopeId", async () => {
    const onSubmitPrompt = jest.fn().mockResolvedValue(true);

    renderPromptInput({
      prompt: "Stale scope prompt",
      setPrompt: jest.fn() as Dispatch<SetStateAction<string>>,
      selectedEvidenceScopeId: STALE_SCOPE_ID,
      setSelectedEvidenceScopeId: jest.fn() as Dispatch<SetStateAction<string>>,
      selectedEvidenceScopeLabel: "stale scope",
      setSelectedEvidenceScopeLabel: jest.fn() as Dispatch<
        SetStateAction<string>
      >,
      onSubmitPrompt,
    });
    fireEvent.click(screen.getByTestId("workspace-prompt-send"));

    await waitFor(() => {
      expect(onSubmitPrompt).toHaveBeenCalledWith({
        text: "Stale scope prompt",
        files: [],
        agentName: "api_detail_agent",
      });
    });
  });

  it.each([
    ["Ctrl+Enter", { ctrlKey: true }],
    ["Cmd+Enter", { metaKey: true }],
  ] as const)("submits with %s", async (_label, shortcut) => {
    const onSubmitPrompt = jest.fn().mockResolvedValue(true);
    renderPromptInput({ onSubmitPrompt });

    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    }) as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "Keyboard prompt" } });
    fireEvent.keyDown(textarea, { key: "Enter", ...shortcut });

    await waitFor(() => {
      expect(onSubmitPrompt).toHaveBeenCalledWith({
        text: "Keyboard prompt",
        files: [],
        agentName: "api_detail_agent",
      });
    });
  });

  it("exposes accessible enabled and loading states for Stop", () => {
    const onStopPrompt = jest.fn();
    const { rerender } = renderPromptInput({
      isPromptCancellable: true,
      onStopPrompt,
    });

    const stopButton = screen.getByRole("button", { name: "Stop" });
    expect(stopButton).not.toBeDisabled();
    expect(stopButton).not.toHaveAttribute("aria-busy");
    fireEvent.click(stopButton);
    expect(onStopPrompt).toHaveBeenCalledTimes(1);

    rerender(
      <WorkspacePromptInput
        theme={workspaceLightTheme}
        run={persistedRun as ComponentProps<typeof WorkspacePromptInput>["run"]}
        onSubmitPrompt={jest.fn()}
        isPromptCancellable
        isStopLoading
        onStopPrompt={onStopPrompt}
      />,
    );

    const loadingStopButton = screen.getByRole("button", { name: "Stopping…" });
    expect(loadingStopButton).toBeDisabled();
    expect(loadingStopButton).toHaveAttribute("aria-busy", "true");
    fireEvent.click(loadingStopButton);
    expect(onStopPrompt).toHaveBeenCalledTimes(1);
  });

  it("follows controlled disabled state props for the Send button", () => {
    const { rerender } = render(
      <WorkspacePromptInput
        theme={workspaceLightTheme}
        run={persistedRun as ComponentProps<typeof WorkspacePromptInput>["run"]}
        prompt="Ready prompt"
        setPrompt={jest.fn() as Dispatch<SetStateAction<string>>}
        onSubmitPrompt={jest.fn()}
      />,
    );
    const sendButton = screen.getByTestId("workspace-prompt-send");

    expect(sendButton).not.toBeDisabled();

    rerender(
      <WorkspacePromptInput
        theme={workspaceLightTheme}
        run={persistedRun as ComponentProps<typeof WorkspacePromptInput>["run"]}
        prompt="Ready prompt"
        setPrompt={jest.fn() as Dispatch<SetStateAction<string>>}
        onSubmitPrompt={jest.fn()}
        isSubmittingPrompt
      />,
    );
    expect(sendButton).toBeDisabled();

    rerender(
      <WorkspacePromptInput
        theme={workspaceLightTheme}
        run={persistedRun as ComponentProps<typeof WorkspacePromptInput>["run"]}
        prompt="Ready prompt"
        setPrompt={jest.fn() as Dispatch<SetStateAction<string>>}
        onSubmitPrompt={jest.fn()}
        isLoading
      />,
    );
    expect(sendButton).toBeDisabled();
  });

  it("preserves controlled prompt behavior", () => {
    const ControlledPromptInput = () => {
      const [prompt, setPrompt] = useState("Controlled initial prompt");
      return (
        <WorkspacePromptInput
          theme={workspaceLightTheme}
          run={
            persistedRun as ComponentProps<typeof WorkspacePromptInput>["run"]
          }
          prompt={prompt}
          setPrompt={setPrompt}
          onSubmitPrompt={jest.fn().mockResolvedValue(false)}
        />
      );
    };

    render(<ControlledPromptInput />);
    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    }) as HTMLTextAreaElement;

    expect(textarea.value).toBe("Controlled initial prompt");
    fireEvent.change(textarea, { target: { value: "Controlled update" } });

    expect(textarea.value).toBe("Controlled update");
  });

  it("preserves uncontrolled prompt behavior and clears only after successful submit", async () => {
    const onSubmitPrompt = jest
      .fn()
      .mockResolvedValueOnce(false)
      .mockResolvedValueOnce(true);
    renderPromptInput({ onSubmitPrompt });

    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    }) as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "Uncontrolled prompt" } });
    fireEvent.click(screen.getByTestId("workspace-prompt-send"));

    await waitFor(() => {
      expect(onSubmitPrompt).toHaveBeenCalledTimes(1);
    });
    expect(textarea.value).toBe("Uncontrolled prompt");

    fireEvent.click(screen.getByTestId("workspace-prompt-send"));

    await waitFor(() => {
      expect(onSubmitPrompt).toHaveBeenCalledTimes(2);
      expect(textarea.value).toBe("");
    });
  });

  it("keeps the attachment button disabled without a runId and enabled with a runId", () => {
    const { rerender } = renderPromptInput({
      runId: undefined,
      run: undefined,
      allowInitialRunCreation: true,
    });
    const attachButton = screen.getByRole("button", { name: /attach/i });

    const fileInput = screen.getByTestId("workspace-attachment-input");

    expect(attachButton).toHaveAttribute("aria-disabled", "true");
    expect(fileInput).toBeDisabled();
    expect(attachButton).toHaveAttribute(
      "title",
      "Attachments are enabled when this workspace has a persisted run or shared source flow.",
    );

    rerender(
      <WorkspacePromptInput
        theme={workspaceLightTheme}
        run={persistedRun as ComponentProps<typeof WorkspacePromptInput>["run"]}
        onSubmitPrompt={jest.fn()}
      />,
    );

    const enabledAttachButton = screen.getByRole("button", { name: /attach/i });
    const enabledFileInput = screen.getByTestId("workspace-attachment-input");

    expect(enabledAttachButton).toHaveAttribute("aria-disabled", "false");
    expect(enabledFileInput).not.toBeDisabled();
    expect(enabledAttachButton).toHaveAttribute(
      "title",
      "Attach files to this workspace run",
    );
  });

  it("includes pending files when controlled props submit successfully", async () => {
    const pendingFiles: WorkspacePromptFileChip[] = [
      {
        id: "uploaded-file-1",
        name: "evidence.csv",
        status: "uploaded",
      },
    ];
    const onSubmitPrompt = jest.fn().mockResolvedValue(true);
    renderPromptInput({
      prompt: "Controlled prompt with file",
      setPrompt: jest.fn() as Dispatch<SetStateAction<string>>,
      pendingFiles,
      setPendingFiles: jest.fn() as Dispatch<
        SetStateAction<WorkspacePromptFileChip[]>
      >,
      onSubmitPrompt,
    });

    fireEvent.click(screen.getByTestId("workspace-prompt-send"));

    await waitFor(() => {
      expect(onSubmitPrompt).toHaveBeenCalledWith({
        text: "Controlled prompt with file",
        files: ["uploaded-file-1"],
        fileRefs: [
          {
            filePath: "uploaded-file-1",
            name: "evidence.csv",
          },
        ],
        agentName: "api_detail_agent",
      });
    });
  });
});
