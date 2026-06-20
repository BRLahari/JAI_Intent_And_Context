import {
  type Dispatch,
  type SetStateAction,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type {
  WorkspacePromptComposer,
  WorkspacePromptFileChip,
} from "@/features/agent-workspace/components/WorkspacePromptInput";
import type { WorkspacePromptSubmitPayload } from "@/features/agent-workspace/contracts/workspaceUiTypes";
import { normalizeConversationFiles } from "@/features/conversation/utils/normalizeConversationFiles";
import { isUuidEvidenceScopeId } from "@/utils/evidenceScope";

type UseWorkspacePromptComposerDefaults = {
  evidenceScopeId: string;
  evidenceScopeLabel: string;
  agentName: string;
};

type UseWorkspacePromptComposerOptions = {
  defaults: UseWorkspacePromptComposerDefaults;
  isSubmittingPrompt?: boolean;
  canSubmitPrompt?: boolean;
  isAttachmentUploadInFlight?: boolean;
  shouldBlockSubmit?: () => boolean;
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
  isAttachmentUploadInFlight = false,
  shouldBlockSubmit,
  onSubmitPrompt,
}: UseWorkspacePromptComposerOptions): UseWorkspacePromptComposerResult => {
  const [prompt, setPrompt] = useState("");
  const [pendingFiles, setPendingFiles] = useState<WorkspacePromptFileChip[]>(
    [],
  );
  const [selectedEvidenceScopeId, setSelectedEvidenceScopeId] =
    useSyncedComposerValue(defaults.evidenceScopeId);
  const [selectedEvidenceScopeLabel, setSelectedEvidenceScopeLabel] =
    useSyncedComposerValue(defaults.evidenceScopeLabel);
  const [selectedAgentName, setSelectedAgentName] = useSyncedComposerValue(
    defaults.agentName,
  );
  const [aiRenameSessionEnabled, setAiRenameSessionEnabled] = useState(false);
  const [aiRenameModel, setAiRenameModel] = useState<
    { provider: string; name: string } | undefined
  >(undefined);
  const [aiRenameModelAvailable, setAiRenameModelAvailable] = useState(false);
  const isSubmitGuardActiveRef = useRef(false);

  const clearComposerAfterSuccess = useCallback(() => {
    setPrompt("");
    setPendingFiles([]);
  }, []);

  const preserveComposerAfterFailure = useCallback(() => {
    // Intentionally keep prompt text, selected context, and uploaded file chips
    // intact so users can retry a failed workspace submission.
  }, []);

  const trimmedPrompt = prompt.trim();
  const canSubmitPrompt =
    trimmedPrompt.length > 0 &&
    canSubmitPromptContext &&
    !isSubmittingPrompt &&
    !isAttachmentUploadInFlight &&
    !shouldBlockSubmit?.();

  const submitPrompt = useCallback(
    async (source: "composer" | "topbar") => {
      if (
        isSubmitGuardActiveRef.current ||
        isSubmittingPrompt ||
        isAttachmentUploadInFlight ||
        !canSubmitPromptContext ||
        !trimmedPrompt ||
        shouldBlockSubmit?.()
      ) {
        return false;
      }

      isSubmitGuardActiveRef.current = true;

      const evidenceScopeId = isUuidEvidenceScopeId(selectedEvidenceScopeId)
        ? selectedEvidenceScopeId
        : undefined;
      const fileRefs = normalizeConversationFiles(
        pendingFiles.map((file) => ({
          attachmentId: file.attachmentId,
          filePath: file.filePath ?? (file.attachmentId ? undefined : file.id),
          name: file.name,
          mimeType: file.mimeType,
          sizeBytes: file.sizeBytes,
        })),
      );

      try {
        const didSubmit = await onSubmitPrompt(
          {
            text: prompt,
            files: pendingFiles
              .map((file) => file.filePath ?? file.id)
              .filter((filePath): filePath is string => Boolean(filePath)),
            ...(fileRefs.length > 0 ? { fileRefs } : {}),
            ...(evidenceScopeId ? { evidenceScopeId } : {}),
            agentName: selectedAgentName,
            ...(aiRenameSessionEnabled &&
            aiRenameModelAvailable &&
            aiRenameModel
              ? {
                  sessionDisplayTitleGeneration: {
                    enabled: true,
                    provider: aiRenameModel.provider,
                    name: aiRenameModel.name,
                  },
                }
              : {}),
          },
          source,
        );

        if (didSubmit) {
          clearComposerAfterSuccess();
        } else {
          preserveComposerAfterFailure();
        }

        return didSubmit;
      } finally {
        isSubmitGuardActiveRef.current = false;
      }
    },
    [
      aiRenameModel,
      aiRenameModelAvailable,
      aiRenameSessionEnabled,
      canSubmitPromptContext,
      clearComposerAfterSuccess,
      isAttachmentUploadInFlight,
      isSubmittingPrompt,
      onSubmitPrompt,
      pendingFiles,
      preserveComposerAfterFailure,
      prompt,
      selectedAgentName,
      selectedEvidenceScopeId,
      selectedEvidenceScopeLabel,
      shouldBlockSubmit,
      trimmedPrompt,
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
      selectedEvidenceScopeLabel,
      setSelectedEvidenceScopeLabel,
      selectedAgentName,
      setSelectedAgentName,
      aiRenameSessionEnabled,
      setAiRenameSessionEnabled,
      aiRenameModel,
      setAiRenameModel,
      aiRenameModelAvailable,
      setAiRenameModelAvailable,
      isSubmittingPrompt,
      submitPrompt,
      canSubmitPrompt,
      clearComposerAfterSuccess,
      preserveComposerAfterFailure,
    }),
    [
      aiRenameModel,
      aiRenameModelAvailable,
      aiRenameSessionEnabled,
      canSubmitPrompt,
      clearComposerAfterSuccess,
      isSubmittingPrompt,
      pendingFiles,
      preserveComposerAfterFailure,
      prompt,
      selectedAgentName,
      selectedEvidenceScopeId,
      selectedEvidenceScopeLabel,
      submitPrompt,
    ],
  );
};
