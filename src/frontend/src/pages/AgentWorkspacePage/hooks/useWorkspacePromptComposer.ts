import {
  type Dispatch,
  type SetStateAction,
  useCallback,
  useEffect,
  useMemo,
  useState,
} from "react";
import { isUuidEvidenceScopeId } from "@/utils/evidenceScope";
import type {
  WorkspacePromptComposer,
  WorkspacePromptFileChip,
  WorkspacePromptSubmitPayload,
} from "../components/WorkspacePromptInput";

type UseWorkspacePromptComposerDefaults = {
  evidenceScopeId: string;
  agentName: string;
};

type UseWorkspacePromptComposerOptions = {
  defaults: UseWorkspacePromptComposerDefaults;
  isSubmittingPrompt?: boolean;
  canSubmitPrompt?: boolean;
  onSubmitPrompt: (
    payload: WorkspacePromptSubmitPayload,
    source: "composer" | "topbar",
  ) => boolean | Promise<boolean>;
};

export type UseWorkspacePromptComposerResult = WorkspacePromptComposer & {
  isSubmittingPrompt: boolean;
  submitPrompt: (source: "composer" | "topbar") => Promise<boolean>;
  canSubmitPrompt: boolean;
  clearComposerAfterSuccess: () => void;
  preserveComposerAfterFailure: () => void;
};

const useSyncedComposerValue = <T>(
  defaultValue: T,
): [T, Dispatch<SetStateAction<T>>] => {
  const [value, setValue] = useState(defaultValue);

  useEffect(() => {
    setValue(defaultValue);
  }, [defaultValue]);

  return [value, setValue];
};

export const useWorkspacePromptComposer = ({
  defaults,
  isSubmittingPrompt = false,
  canSubmitPrompt: canSubmitPromptContext = true,
  onSubmitPrompt,
}: UseWorkspacePromptComposerOptions): UseWorkspacePromptComposerResult => {
  const [prompt, setPrompt] = useState("");
  const [pendingFiles, setPendingFiles] = useState<WorkspacePromptFileChip[]>(
    [],
  );
  const [selectedEvidenceScopeId, setSelectedEvidenceScopeId] =
    useSyncedComposerValue(defaults.evidenceScopeId);
  const [selectedAgentName, setSelectedAgentName] = useSyncedComposerValue(
    defaults.agentName,
  );

  const clearComposerAfterSuccess = useCallback(() => {
    setPrompt("");
    setPendingFiles([]);
  }, []);

  const preserveComposerAfterFailure = useCallback(() => {
    // Intentionally keep prompt text, selected context, and uploaded file chips
    // intact so users can retry a failed workspace submission.
  }, []);

  const canSubmitPrompt =
    prompt.trim().length > 0 && canSubmitPromptContext && !isSubmittingPrompt;

  const submitPrompt = useCallback(
    async (source: "composer" | "topbar") => {
      if (!canSubmitPrompt) {
        return false;
      }

      const evidenceScopeId = isUuidEvidenceScopeId(selectedEvidenceScopeId)
        ? selectedEvidenceScopeId
        : undefined;
      const didSubmit = await onSubmitPrompt(
        {
          text: prompt,
          files: pendingFiles.map((file) => file.id),
          ...(evidenceScopeId ? { evidenceScopeId } : {}),
          agentName: selectedAgentName,
        },
        source,
      );

      if (didSubmit) {
        clearComposerAfterSuccess();
      } else {
        preserveComposerAfterFailure();
      }

      return didSubmit;
    },
    [
      canSubmitPrompt,
      clearComposerAfterSuccess,
      onSubmitPrompt,
      pendingFiles,
      preserveComposerAfterFailure,
      prompt,
      selectedAgentName,
      selectedEvidenceScopeId,
    ],
  );

  return useMemo(
    () => ({
      prompt,
      setPrompt,
      pendingFiles,
      setPendingFiles,
      selectedEvidenceScopeId,
      setSelectedEvidenceScopeId,
      selectedAgentName,
      setSelectedAgentName,
      isSubmittingPrompt,
      submitPrompt,
      canSubmitPrompt,
      clearComposerAfterSuccess,
      preserveComposerAfterFailure,
    }),
    [
      canSubmitPrompt,
      clearComposerAfterSuccess,
      isSubmittingPrompt,
      pendingFiles,
      preserveComposerAfterFailure,
      prompt,
      selectedAgentName,
      selectedEvidenceScopeId,
      submitPrompt,
    ],
  );
};
