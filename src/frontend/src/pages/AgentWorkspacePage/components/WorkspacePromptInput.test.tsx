import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import {
  type ComponentProps,
  type Dispatch,
  type SetStateAction,
  useState,
} from "react";

import { workspaceLightTheme } from "../theme";
import {
  type WorkspacePromptFileChip,
  WorkspacePromptInput,
} from "./WorkspacePromptInput";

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
      isLoading: false,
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
      "Attachments are enabled after this session has a persisted workspace run.",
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
        agentName: "api_detail_agent",
      });
    });
  });
});
