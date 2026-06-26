import { act, renderHook } from "@testing-library/react";
import type { WorkspacePromptSubmitPayload } from "@/features/agent-workspace/contracts/workspaceUiTypes";
import { useWorkspacePromptComposer } from "./useWorkspacePromptComposer";

const defaults = {
  evidenceScopeId: "",
  evidenceScopeLabel: "Select scope",
  agentName: "agent",
};

describe("useWorkspacePromptComposer", () => {
  it("keeps AI rename state fresh in the memoized composer", () => {
    const onSubmitPrompt = jest.fn<
      boolean,
      [WorkspacePromptSubmitPayload, "composer" | "topbar"]
    >(() => true);
    const { result } = renderHook(() =>
      useWorkspacePromptComposer({ defaults, onSubmitPrompt }),
    );

    act(() => {
      result.current.setAiRenameSessionEnabled(true);
      result.current.setAiRenameModel({ provider: "OpenAI", name: "gpt-4.1" });
      result.current.setAiRenameModelAvailable(true);
    });

    expect(result.current.aiRenameSessionEnabled).toBe(true);
    expect(result.current.aiRenameModel).toEqual({
      provider: "OpenAI",
      name: "gpt-4.1",
    });
    expect(result.current.aiRenameModelAvailable).toBe(true);
  });

  it("forwards AI rename generation when shared composer submits with an available model", async () => {
    const onSubmitPrompt = jest.fn<
      boolean,
      [WorkspacePromptSubmitPayload, "composer" | "topbar"]
    >(() => true);
    const { result } = renderHook(() =>
      useWorkspacePromptComposer({ defaults, onSubmitPrompt }),
    );

    await act(async () => {
      result.current.setPrompt("Summarize this workspace");
      result.current.setAiRenameSessionEnabled(true);
      result.current.setAiRenameModel({ provider: "OpenAI", name: "gpt-4.1" });
      result.current.setAiRenameModelAvailable(true);
    });

    await act(async () => {
      await result.current.submitPrompt("composer");
    });

    expect(onSubmitPrompt).toHaveBeenCalledWith(
      expect.objectContaining({
        sessionDisplayTitleGeneration: {
          enabled: true,
          provider: "OpenAI",
          name: "gpt-4.1",
        },
      }),
      "composer",
    );
  });

  it("omits AI rename generation when the selected model is unavailable", async () => {
    const onSubmitPrompt = jest.fn<
      boolean,
      [WorkspacePromptSubmitPayload, "composer" | "topbar"]
    >(() => true);
    const { result } = renderHook(() =>
      useWorkspacePromptComposer({ defaults, onSubmitPrompt }),
    );

    await act(async () => {
      result.current.setPrompt("Summarize this workspace");
      result.current.setAiRenameSessionEnabled(true);
      result.current.setAiRenameModel({ provider: "OpenAI", name: "gpt-4.1" });
      result.current.setAiRenameModelAvailable(false);
    });

    await act(async () => {
      await result.current.submitPrompt("composer");
    });

    expect(onSubmitPrompt.mock.calls[0][0]).not.toHaveProperty(
      "sessionDisplayTitleGeneration",
    );
  });
});
