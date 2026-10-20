import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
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
  it("clears immediately on Send and keeps a new draft when execution finishes", async () => {
    let finish!: (accepted: boolean) => void;
    const onSubmitPrompt = jest.fn(
      () =>
        new Promise<boolean>((resolve) => {
          finish = resolve;
        }),
    );
    renderPromptInput({ onSubmitPrompt });
    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    });
    fireEvent.change(textarea, { target: { value: "First question" } });
    fireEvent.click(screen.getByTestId("workspace-prompt-send"));
    expect(textarea).toHaveValue("");
    expect(onSubmitPrompt).toHaveBeenCalledWith(
      expect.objectContaining({ text: "First question" }),
    );
    fireEvent.change(textarea, { target: { value: "Next question" } });
    await act(async () => {
      finish(true);
    });
    expect(textarea).toHaveValue("Next question");
  });

  it("restores a failed draft only if the composer is still empty", async () => {
    let finish!: (accepted: boolean) => void;
    const onSubmitPrompt = jest.fn(
      () =>
        new Promise<boolean>((resolve) => {
          finish = resolve;
        }),
    );
    renderPromptInput({ onSubmitPrompt });
    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    });
    fireEvent.change(textarea, { target: { value: "Retry this" } });
    fireEvent.click(screen.getByTestId("workspace-prompt-send"));
    expect(textarea).toHaveValue("");
    await act(async () => {
      finish(false);
    });
    expect(textarea).toHaveValue("Retry this");
    fireEvent.click(screen.getByTestId("workspace-prompt-send"));
    fireEvent.change(textarea, { target: { value: "Keep my new draft" } });
    await act(async () => {
      finish(false);
    });
    expect(textarea).toHaveValue("Keep my new draft");
  });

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

  it("keeps evidence scope controls hidden while preserving scope discovery", () => {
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
    fireEvent.click(screen.getByTestId("workspace-composer-tools-button"));

    expect(
      screen.getByTestId("workspace-composer-tools-menu"),
    ).toBeInTheDocument();
    expect(
      screen.queryByTestId("workspace-evidence-scope-popover"),
    ).not.toBeInTheDocument();
    expect(screen.queryByText(/Select scope/i)).not.toBeInTheDocument();
    expect(mockUseGetWorkspaceEvidenceScopes).toHaveBeenCalledWith({
      flowId: "8358e20e-55dc-49f7-bd30-cb69ad601cce",
      tenantId: undefined,
    });
  });

  it("preserves controlled evidenceScopeId payload plumbing without exposing a picker", async () => {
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

    renderPromptInput({
      prompt: "Use user scope",
      setPrompt: jest.fn() as Dispatch<SetStateAction<string>>,
      selectedEvidenceScopeId: USER_SCOPE_ID,
      setSelectedEvidenceScopeId: jest.fn() as Dispatch<SetStateAction<string>>,
      selectedEvidenceScopeLabel: "user",
      setSelectedEvidenceScopeLabel: jest.fn() as Dispatch<
        SetStateAction<string>
      >,
      onSubmitPrompt,
    });

    expect(screen.queryByText(/Select scope/i)).not.toBeInTheDocument();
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
    fireEvent.click(screen.getByTestId("workspace-composer-tools-button"));
    const attachButton = screen.getByTestId("workspace-tools-attach-files");
    const fileInput = screen.getByTestId("workspace-attachment-input");

    expect(attachButton).toBeDisabled();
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

    fireEvent.click(screen.getByTestId("workspace-composer-tools-button"));
    if (!screen.queryByTestId("workspace-tools-attach-files")) {
      fireEvent.click(screen.getByTestId("workspace-composer-tools-button"));
    }
    const enabledAttachButton = screen.getByTestId(
      "workspace-tools-attach-files",
    );
    const enabledFileInput = screen.getByTestId("workspace-attachment-input");

    expect(enabledAttachButton).not.toBeDisabled();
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
        sizeBytes: 10,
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
            sizeBytes: 10,
          },
        ],
        agentName: "api_detail_agent",
      });
    });
  });
});
