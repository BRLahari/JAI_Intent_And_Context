import {
  type ChangeEvent,
  type Dispatch,
  type FormEvent,
  type KeyboardEvent,
  type SetStateAction,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
} from "react";
import { useGetEnabledModels } from "@/controllers/API/queries/models/use-get-enabled-models";
import { useGetModelProviders } from "@/controllers/API/queries/models/use-get-model-providers";
import { useGetWorkspaceEvidenceScopes } from "@/controllers/API/queries/workspace/use-get-evidence-scopes";
import { usePostWorkspaceRunAttachment } from "@/controllers/API/queries/workspace/use-post-run-attachment";
import type { AgentWorkspaceRun } from "@/features/agent-workspace/contracts/agentWorkspaceRun";
import type {
  WorkspacePromptSubmitPayload,
  WorkspacePromptSubmitResult,
} from "@/features/agent-workspace/contracts/workspaceUiTypes";
import { normalizeConversationFiles } from "@/features/conversation/utils/normalizeConversationFiles";
import { isUuidEvidenceScopeId } from "@/utils/evidenceScope";

type WorkspacePromptTheme = {
  inputBg: string;
  panelBorder: string;
  surface: string;
  surfaceBase: string;
  surfaceMuted: string;
  textPrimary: string;
  textSecondary: string;
  textTertiary: string;
  textMuted: string;
  primary: string;
  primaryStrong: string;
  error: string;
  pillBg: string;
  pillBorder: string;
};

export type WorkspacePromptFileChip = {
  id: string;
  attachmentId?: string;
  filePath?: string;
  name: string;
  sizeBytes: number;
  mimeType?: string;
  status: "pending" | "uploading" | "uploaded" | "failed";
  file?: File;
  error?: string;
};

export type WorkspacePromptAiRenameModel = { provider: string; name: string };

export type WorkspacePromptComposerState = {
  prompt: string;
  pendingFiles: WorkspacePromptFileChip[];
  selectedEvidenceScopeId: string;
  selectedEvidenceScopeLabel: string;
  selectedAgentName: string;
  aiRenameSessionEnabled: boolean;
  aiRenameModel?: WorkspacePromptAiRenameModel;
  aiRenameModelAvailable: boolean;
};

export type WorkspacePromptComposerActions = {
  setPrompt: Dispatch<SetStateAction<string>>;
  setPendingFiles: Dispatch<SetStateAction<WorkspacePromptFileChip[]>>;
  setSelectedEvidenceScopeId: Dispatch<SetStateAction<string>>;
  setSelectedEvidenceScopeLabel: Dispatch<SetStateAction<string>>;
  setSelectedAgentName: Dispatch<SetStateAction<string>>;
  setAiRenameSessionEnabled: Dispatch<SetStateAction<boolean>>;
  setAiRenameModel: Dispatch<
    SetStateAction<WorkspacePromptAiRenameModel | undefined>
  >;
  setAiRenameModelAvailable: Dispatch<SetStateAction<boolean>>;
};

export type WorkspacePromptComposer = WorkspacePromptComposerState &
  WorkspacePromptComposerActions;

// WorkspacePromptInput is intentionally a smart composer child: it owns
// evidence scope discovery and run attachment uploads so each parent only
// supplies run context plus the final prompt-submission callback.
export type WorkspacePromptInputProps = {
  theme: WorkspacePromptTheme;
  run?: AgentWorkspaceRun;
  runId?: string;
  agentName?: string;
  availableAgents?: string[];
  purpose?: string;
  evidenceScopeLabel?: string;
  flowId?: string | null;
  tenantId?: string | null;
  onSubmitPrompt?: (
    payload: WorkspacePromptSubmitPayload,
  ) => WorkspacePromptSubmitResult | Promise<WorkspacePromptSubmitResult>;
  onAttach?: () => void;
  onSelectEvidenceScope?: () => void;
  onSelectAgent?: () => void;
  onAttachmentUploadInFlightChange?: (isUploadInFlight: boolean) => void;
  isLoading?: boolean;
  isSubmittingPrompt?: boolean;
  isPromptCancellable?: boolean;
  isStopLoading?: boolean;
  onStopPrompt?: () => void | Promise<void>;
  allowInitialRunCreation?: boolean;
  composer?: WorkspacePromptComposer;
  prompt?: string;
  setPrompt?: Dispatch<SetStateAction<string>>;
  pendingFiles?: WorkspacePromptFileChip[];
  setPendingFiles?: Dispatch<SetStateAction<WorkspacePromptFileChip[]>>;
  selectedEvidenceScopeId?: string;
  setSelectedEvidenceScopeId?: Dispatch<SetStateAction<string>>;
  selectedEvidenceScopeLabel?: string;
  setSelectedEvidenceScopeLabel?: Dispatch<SetStateAction<string>>;
  selectedAgentName?: string;
  setSelectedAgentName?: Dispatch<SetStateAction<string>>;
  aiRenameSessionEnabled?: boolean;
  setAiRenameSessionEnabled?: Dispatch<SetStateAction<boolean>>;
  aiRenameModel?: WorkspacePromptAiRenameModel;
  setAiRenameModel?: Dispatch<
    SetStateAction<WorkspacePromptAiRenameModel | undefined>
  >;
  aiRenameModelAvailable?: boolean;
  setAiRenameModelAvailable?: Dispatch<SetStateAction<boolean>>;
};

type WorkspaceAiRenameModelSelectorProps = {
  aiRenameModel?: WorkspacePromptAiRenameModel;
  setAiRenameModel: Dispatch<
    SetStateAction<WorkspacePromptAiRenameModel | undefined>
  >;
  theme: WorkspacePromptTheme;
  onAvailabilityChange: (isAvailable: boolean) => void;
};

function WorkspaceAiRenameModelSelector({
  aiRenameModel,
  setAiRenameModel,
  theme,
  onAvailabilityChange,
}: WorkspaceAiRenameModelSelectorProps) {
  const {
    data: modelProvidersData,
    isError: isModelProvidersError,
    isLoading: isLoadingModelProviders,
  } = useGetModelProviders(undefined, { enabled: true });
  const {
    data: enabledModelsData,
    isError: isEnabledModelsError,
    isLoading: isLoadingEnabledModels,
  } = useGetEnabledModels({ enabled: true });

  const aiRenameModelOptions = useMemo(
    () =>
      (modelProvidersData ?? []).flatMap((provider) =>
        provider.models.map((model) => ({
          provider: provider.provider,
          name: model.model_name,
          available:
            Boolean(provider.is_enabled) &&
            Boolean(
              enabledModelsData?.enabled_models?.[provider.provider]?.[
                model.model_name
              ],
            ),
        })),
      ),
    [enabledModelsData?.enabled_models, modelProvidersData],
  );
  const selectedAiRenameModelOption = useMemo(
    () =>
      aiRenameModelOptions.find(
        (model) =>
          model.provider === aiRenameModel?.provider &&
          model.name === aiRenameModel.name,
      ),
    [aiRenameModel?.name, aiRenameModel?.provider, aiRenameModelOptions],
  );
  const isAiRenameModelAvailable = Boolean(
    aiRenameModel && selectedAiRenameModelOption?.available,
  );

  useEffect(() => {
    onAvailabilityChange(isAiRenameModelAvailable);
    return () => onAvailabilityChange(false);
  }, [isAiRenameModelAvailable, onAvailabilityChange]);

  const aiRenameWarning =
    isModelProvidersError || isEnabledModelsError
      ? "AI rename is unavailable right now; sending will continue without it."
      : aiRenameModel && !isAiRenameModelAvailable
        ? "Selected model is unavailable; sending will continue without AI rename."
        : !aiRenameModel && !isLoadingModelProviders && !isLoadingEnabledModels
          ? "Select an available model to generate a session title."
          : undefined;

  return (
    <div className="flex shrink-0 items-center gap-2">
      <select
        aria-label="AI rename model"
        className="rounded-[8px] border px-3 py-1.5 text-[12px]"
        data-testid="workspace-ai-rename-model-select"
        style={{
          borderColor: theme.panelBorder,
          backgroundColor: theme.surfaceMuted,
          color: theme.textSecondary,
        }}
        value={
          aiRenameModel
            ? `${aiRenameModel.provider}::${aiRenameModel.name}`
            : ""
        }
        onChange={(event) => {
          const [provider, name] = event.target.value.split("::");
          setAiRenameModel(provider && name ? { provider, name } : undefined);
        }}
      >
        <option value="">
          {isLoadingModelProviders || isLoadingEnabledModels
            ? "Loading models…"
            : "Select model"}
        </option>
        {aiRenameModelOptions.map((model) => (
          <option
            key={`${model.provider}::${model.name}`}
            disabled={!model.available}
            value={`${model.provider}::${model.name}`}
          >
            {model.provider} / {model.name}
            {model.available ? "" : " (unavailable)"}
          </option>
        ))}
      </select>
      {aiRenameWarning ? (
        <span
          data-testid="workspace-ai-rename-warning"
          role="status"
          style={{ color: theme.textTertiary }}
        >
          {aiRenameWarning}
        </span>
      ) : null}
    </div>
  );
}

export function WorkspacePromptInput({
  theme,
  run,
  runId: runIdProp,
  agentName,
  availableAgents,
  purpose,
  evidenceScopeLabel: evidenceScopeLabelProp,
  flowId,
  tenantId,
  onSubmitPrompt,
  onAttach,
  onSelectEvidenceScope,
  onSelectAgent,
  onAttachmentUploadInFlightChange,
  isLoading = false,
  isSubmittingPrompt = false,
  isPromptCancellable = false,
  isStopLoading = false,
  onStopPrompt,
  allowInitialRunCreation = false,
  composer,
  prompt: controlledPrompt,
  setPrompt: setControlledPrompt,
  pendingFiles: controlledPendingFiles,
  setPendingFiles: setControlledPendingFiles,
  selectedEvidenceScopeId: controlledSelectedEvidenceScopeId,
  setSelectedEvidenceScopeId: setControlledSelectedEvidenceScopeId,
  selectedEvidenceScopeLabel: controlledSelectedEvidenceScopeLabel,
  setSelectedEvidenceScopeLabel: setControlledSelectedEvidenceScopeLabel,
  selectedAgentName: controlledSelectedAgentName,
  setSelectedAgentName: setControlledSelectedAgentName,
  aiRenameSessionEnabled: controlledAiRenameSessionEnabled,
  setAiRenameSessionEnabled: setControlledAiRenameSessionEnabled,
  aiRenameModel: controlledAiRenameModel,
  setAiRenameModel: setControlledAiRenameModel,
  aiRenameModelAvailable: controlledAiRenameModelAvailable,
  setAiRenameModelAvailable: setControlledAiRenameModelAvailable,
}: WorkspacePromptInputProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const generatedFileInputId = useId();
  const {
    mutate: uploadWorkspaceRunAttachment,
    isPending: isAttachmentMutationPending = false,
  } = usePostWorkspaceRunAttachment();
  const [localPrompt, setLocalPrompt] = useState("");
  const [localPendingFiles, setLocalPendingFiles] = useState<
    WorkspacePromptFileChip[]
  >([]);
  const [uploadInFlightCount, setUploadInFlightCount] = useState(0);
  const [localAiRenameSessionEnabled, setLocalAiRenameSessionEnabled] =
    useState(false);
  const [localAiRenameModel, setLocalAiRenameModel] = useState<
    WorkspacePromptAiRenameModel | undefined
  >(undefined);
  const [localAiRenameModelAvailable, setLocalAiRenameModelAvailable] =
    useState(false);

  const defaultEvidenceScopeId = useMemo(() => {
    const runEvidenceScope = run?.evidence?.warehouse;
    return (
      evidenceScopeLabelProp ??
      (isUuidEvidenceScopeId(runEvidenceScope) ? runEvidenceScope : "")
    );
  }, [evidenceScopeLabelProp, run?.evidence?.warehouse]);
  const defaultAgentName = useMemo(
    () => agentName ?? run?.agentName ?? "agent",
    [agentName, run?.agentName],
  );
  const [localSelectedEvidenceScopeId, setLocalSelectedEvidenceScopeId] =
    useState(defaultEvidenceScopeId);
  const [localSelectedEvidenceScopeLabel, setLocalSelectedEvidenceScopeLabel] =
    useState(defaultEvidenceScopeId);
  const [localSelectedAgentName, setLocalSelectedAgentName] =
    useState(defaultAgentName);
  const prompt = controlledPrompt ?? composer?.prompt ?? localPrompt;
  const setPrompt =
    setControlledPrompt ?? composer?.setPrompt ?? setLocalPrompt;
  const pendingFiles =
    controlledPendingFiles ?? composer?.pendingFiles ?? localPendingFiles;
  const setPendingFiles =
    setControlledPendingFiles ??
    composer?.setPendingFiles ??
    setLocalPendingFiles;
  const selectedEvidenceScopeId =
    controlledSelectedEvidenceScopeId ??
    composer?.selectedEvidenceScopeId ??
    localSelectedEvidenceScopeId;
  const setSelectedEvidenceScopeId =
    setControlledSelectedEvidenceScopeId ??
    composer?.setSelectedEvidenceScopeId ??
    setLocalSelectedEvidenceScopeId;
  const selectedEvidenceScopeLabel =
    controlledSelectedEvidenceScopeLabel ??
    composer?.selectedEvidenceScopeLabel ??
    localSelectedEvidenceScopeLabel;
  const setSelectedEvidenceScopeLabel =
    setControlledSelectedEvidenceScopeLabel ??
    composer?.setSelectedEvidenceScopeLabel ??
    setLocalSelectedEvidenceScopeLabel;
  const selectedAgentName =
    controlledSelectedAgentName ??
    composer?.selectedAgentName ??
    localSelectedAgentName;
  const setSelectedAgentName =
    setControlledSelectedAgentName ??
    composer?.setSelectedAgentName ??
    setLocalSelectedAgentName;
  const aiRenameSessionEnabled =
    controlledAiRenameSessionEnabled ??
    composer?.aiRenameSessionEnabled ??
    localAiRenameSessionEnabled;
  const setAiRenameSessionEnabled =
    setControlledAiRenameSessionEnabled ??
    composer?.setAiRenameSessionEnabled ??
    setLocalAiRenameSessionEnabled;
  const aiRenameModel =
    controlledAiRenameModel ?? composer?.aiRenameModel ?? localAiRenameModel;
  const setAiRenameModel =
    setControlledAiRenameModel ??
    composer?.setAiRenameModel ??
    setLocalAiRenameModel;
  const isAiRenameModelAvailable =
    controlledAiRenameModelAvailable ??
    composer?.aiRenameModelAvailable ??
    localAiRenameModelAvailable;
  const setAiRenameModelAvailable =
    setControlledAiRenameModelAvailable ??
    composer?.setAiRenameModelAvailable ??
    setLocalAiRenameModelAvailable;
  const [isEvidenceScopePopoverOpen, setIsEvidenceScopePopoverOpen] =
    useState(false);
  const [isAgentPopoverOpen, setIsAgentPopoverOpen] = useState(false);
  const {
    data: evidenceScopesData,
    error: evidenceScopesError,
    isError: isEvidenceScopesError,
    isLoading: isLoadingEvidenceScopes,
    refetch: refetchEvidenceScopes,
  } = useGetWorkspaceEvidenceScopes({ flowId, tenantId });
  const resolvedRunId = runIdProp ?? run?.id;
  const fileInputId = `workspace-attachment-input-${generatedFileInputId.replace(/:/g, "")}`;
  const trimmedPrompt = prompt.trim();
  const isPromptEmpty = trimmedPrompt.length === 0;
  const hasPersistedRunId = Boolean(run?.id);
  const hasUploadTarget = Boolean(resolvedRunId || flowId);
  const canCreateInitialPersistedRun = allowInitialRunCreation && !run?.id;
  const isUploadInFlight =
    isAttachmentMutationPending || uploadInFlightCount > 0;
  const isSubmitInFlight = isSubmittingPrompt;
  const shouldShowStopPrompt = isPromptCancellable || isStopLoading;
  const isStopPromptDisabled = !isPromptCancellable || isStopLoading;
  const stopPromptLabel = isStopLoading ? "Stopping…" : "Stop";
  const isComposerLoading = isLoading;
  const isSendDisabled =
    isPromptEmpty ||
    isComposerLoading ||
    isSubmitInFlight ||
    isUploadInFlight ||
    (!hasPersistedRunId && !canCreateInitialPersistedRun && !flowId);
  const isAttachDisabled = !hasUploadTarget;
  const attachUnavailableTitle =
    "Attachments are enabled when this workspace has a persisted run or shared source flow.";
  const attachButtonTitle = isAttachDisabled
    ? attachUnavailableTitle
    : "Attach files to this workspace run";

  useEffect(() => {
    onAttachmentUploadInFlightChange?.(isUploadInFlight);
  }, [isUploadInFlight, onAttachmentUploadInFlightChange]);

  useEffect(
    () => () => {
      onAttachmentUploadInFlightChange?.(false);
    },
    [onAttachmentUploadInFlightChange],
  );

  const evidenceScopeOptions = useMemo(
    () =>
      (evidenceScopesData?.items ?? []).map((scope) => {
        const hasUuidId = isUuidEvidenceScopeId(scope.id);
        const id =
          hasUuidId && typeof scope.id === "string"
            ? scope.id
            : `${scope.scope}-${scope.tenantId ?? "global"}`;
        const label = scope.label ?? scope.scope;
        const disabledReason =
          scope.disabledReason ??
          scope.reason ??
          (!hasUuidId
            ? "This evidence scope cannot be selected because the server did not return a UUID id."
            : undefined);
        return {
          ...scope,
          id,
          label,
          disabled: scope.disabled ?? !hasUuidId,
          disabledReason,
        };
      }),
    [evidenceScopesData?.items],
  );
  const selectableEvidenceScopeOptions = useMemo(
    () => evidenceScopeOptions.filter((scope) => !scope.disabled),
    [evidenceScopeOptions],
  );
  const selectedEvidenceScopeOption = useMemo(
    () =>
      selectableEvidenceScopeOptions.find(
        (scope) => scope.id === selectedEvidenceScopeId,
      ),
    [selectableEvidenceScopeOptions, selectedEvidenceScopeId],
  );
  const isSelectedEvidenceScopeSendable =
    Boolean(selectedEvidenceScopeOption) &&
    isUuidEvidenceScopeId(selectedEvidenceScopeId);
  const visibleEvidenceScopeLabel =
    selectedEvidenceScopeLabel || selectedEvidenceScopeId || "Select scope";
  const shouldIncludeAiRenameGeneration =
    aiRenameSessionEnabled && isAiRenameModelAvailable && aiRenameModel;

  const availableAgentOptions = useMemo(
    () =>
      Array.from(
        new Set(
          (availableAgents ?? [])
            .map((availableAgent) => availableAgent.trim())
            .filter(Boolean),
        ),
      ),
    [availableAgents],
  );
  const agentOptions = useMemo(
    () =>
      Array.from(
        new Set(
          [defaultAgentName.trim(), ...availableAgentOptions].filter(Boolean),
        ),
      ),
    [availableAgentOptions, defaultAgentName],
  );
  const hasSelectableAgentOptions = availableAgentOptions.length > 0;

  useEffect(() => {
    if (isLoadingEvidenceScopes) {
      return;
    }

    if (isEvidenceScopesError) {
      setSelectedEvidenceScopeId("");
      setSelectedEvidenceScopeLabel("Select scope");
      return;
    }

    if (!evidenceScopesData) {
      return;
    }

    if (selectedEvidenceScopeOption) {
      const nextLabel = selectedEvidenceScopeOption.label;
      setSelectedEvidenceScopeLabel((currentLabel) =>
        currentLabel === nextLabel ? currentLabel : nextLabel,
      );
      return;
    }

    if (selectedEvidenceScopeId) {
      setSelectedEvidenceScopeId("");
      setSelectedEvidenceScopeLabel("Select scope");
    }
  }, [
    evidenceScopesData,
    isEvidenceScopesError,
    isLoadingEvidenceScopes,
    selectedEvidenceScopeId,
    selectedEvidenceScopeOption,
    setSelectedEvidenceScopeId,
    setSelectedEvidenceScopeLabel,
  ]);

  useEffect(() => {
    setSelectedAgentName(defaultAgentName);
    setIsAgentPopoverOpen(false);
  }, [defaultAgentName, setSelectedAgentName]);

  const isAcceptedSubmitResult = (result: WorkspacePromptSubmitResult) =>
    typeof result === "boolean" ? result : result.accepted;

  const handleSubmit = async (event?: FormEvent) => {
    event?.preventDefault();

    if (isSendDisabled) {
      return;
    }

    const evidenceScopeId = isSelectedEvidenceScopeSendable
      ? selectedEvidenceScopeId
      : undefined;
    const submittableFiles = pendingFiles.filter(
      (file) => file.status === "uploaded" || file.status === "pending",
    );
    const fileRefs = normalizeConversationFiles(
      submittableFiles.map((file) => ({
        attachmentId: file.attachmentId,
        filePath: file.filePath ?? (file.attachmentId ? undefined : file.id),
        name: file.name,
        mimeType: file.mimeType,
        sizeBytes: file.sizeBytes,
      })),
    );
    const payload: WorkspacePromptSubmitPayload = {
      text: prompt,
      files: submittableFiles
        // Runtime /messages/stream expects storage paths/URIs, not workspace attachment audit IDs.
        .map(
          (file) => file.filePath ?? (file.attachmentId ? undefined : file.id),
        )
        .filter((filePath): filePath is string => Boolean(filePath)),
      ...(fileRefs.length > 0 ? { fileRefs } : {}),
      // Follow-up workspace messages preserve the selected composer context in
      // the backend message payload.
      ...(evidenceScopeId ? { evidenceScopeId } : {}),
      agentName: selectedAgentName,
      ...(shouldIncludeAiRenameGeneration
        ? {
            sessionDisplayTitleGeneration: {
              enabled: true,
              provider: aiRenameModel.provider,
              name: aiRenameModel.name,
            },
          }
        : {}),
    };

    if (onSubmitPrompt) {
      try {
        const submitResult = await onSubmitPrompt(payload);
        if (isAcceptedSubmitResult(submitResult)) {
          setPrompt("");
          setPendingFiles([]);
        }
      } catch {
        // Preserve composer text and pending file chips so users can retry.
      }
      return;
    }

    // Standalone prompt inputs require a parent onSubmitPrompt callback because
    // endpoint choice depends on whether the selected session is local or promoted.
  };

  const handleKeyboardSubmit = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key !== "Enter") {
      return;
    }

    if (event.nativeEvent.isComposing) {
      return;
    }

    if (event.shiftKey) {
      return;
    }

    event.preventDefault();
    handleSubmit();
  };

  const sanitizeAttachmentFilename = (filename: string | undefined) => {
    const safeFilename = (filename ?? "")
      .split(/[\\/]/)
      .pop()
      // biome-ignore lint/suspicious/noControlCharactersInRegex: file names may include ASCII control characters from drag/drop metadata.
      ?.replace(/[\u0000-\u001f\u007f]/g, "")
      .trim();

    return safeFilename || "attachment";
  };

  const getSafeUploadError = (error: unknown) => {
    if (error instanceof Error && error.message.trim()) {
      return error.message
        .replace(/[\r\n]+/g, " ")
        .replace(/(?:[A-Za-z]:)?[\\/][^\s]+/g, "[path]")
        .slice(0, 180);
    }

    return "Upload failed. Please try again.";
  };

  const uploadAttachmentFile = (
    file: File,
    chipId: string,
    currentRunId: string | undefined,
    currentSourceFlowId: string | null | undefined,
  ) => {
    const evidenceScopeId = isSelectedEvidenceScopeSendable
      ? selectedEvidenceScopeId
      : undefined;

    setUploadInFlightCount((currentCount) => currentCount + 1);
    setPendingFiles((currentFiles) => {
      const pendingChip = {
        id: chipId,
        name: sanitizeAttachmentFilename(file.name),
        sizeBytes: file.size,
        mimeType: file.type,
        status: "uploading" as const,
        file,
      };
      const existingChipIndex = currentFiles.findIndex(
        (currentFile) => currentFile.id === chipId,
      );

      if (existingChipIndex === -1) {
        return [...currentFiles, pendingChip];
      }

      return currentFiles.map((currentFile) =>
        currentFile.id === chipId ? pendingChip : currentFile,
      );
    });

    uploadWorkspaceRunAttachment(
      {
        ...(currentRunId
          ? { runId: currentRunId }
          : { sourceFlowId: currentSourceFlowId ?? undefined }),
        file,
        purpose,
        ...(evidenceScopeId ? { evidenceScopeId } : {}),
      },
      {
        onSuccess: (attachment) => {
          setPendingFiles((currentFiles) =>
            currentFiles.map((currentFile) =>
              currentFile.id === chipId
                ? {
                    id: chipId,
                    attachmentId: attachment.id,
                    filePath: attachment.filePath ?? attachment.uri,
                    name: sanitizeAttachmentFilename(
                      attachment.filename || file.name,
                    ),
                    sizeBytes: attachment.sizeBytes,
                    mimeType: attachment.mimeType ?? file.type,
                    status: "uploaded" as const,
                  }
                : currentFile,
            ),
          );
        },
        onError: (error) => {
          setPendingFiles((currentFiles) =>
            currentFiles.map((currentFile) =>
              currentFile.id === chipId
                ? {
                    ...currentFile,
                    name: sanitizeAttachmentFilename(file.name),
                    sizeBytes: file.size,
                    mimeType: file.type,
                    status: "failed" as const,
                    file,
                    error: getSafeUploadError(error),
                  }
                : currentFile,
            ),
          );
        },
        onSettled: () => {
          setUploadInFlightCount((currentCount) =>
            Math.max(0, currentCount - 1),
          );
        },
      },
    );
  };

  const handleAttachClick = () => {
    if (isAttachDisabled) {
      return;
    }

    onAttach?.();
  };

  const handleFileInputChange = (event: ChangeEvent<HTMLInputElement>) => {
    const selectedFiles = Array.from<File>(event.target.files ?? []);
    const currentRunId = resolvedRunId;
    const currentSourceFlowId = flowId;

    if (selectedFiles.length === 0 || (!currentRunId && !currentSourceFlowId)) {
      event.target.value = "";
      return;
    }

    for (const file of selectedFiles) {
      uploadAttachmentFile(
        file,
        `pending-${globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${file.name}`}`,
        currentRunId,
        currentSourceFlowId,
      );
    }

    event.target.value = "";
  };

  const handleRemovePendingFile = (fileId: string) => {
    setPendingFiles((currentFiles) =>
      currentFiles.filter((file) => file.id !== fileId),
    );
  };

  const handleRetryPendingFile = (fileChip: WorkspacePromptFileChip) => {
    if ((!resolvedRunId && !flowId) || !fileChip.file) {
      return;
    }

    uploadAttachmentFile(fileChip.file, fileChip.id, resolvedRunId, flowId);
  };

  const handleSelectEvidenceScopeClick = () => {
    setIsEvidenceScopePopoverOpen((isOpen) => !isOpen);

    if (onSelectEvidenceScope) {
      onSelectEvidenceScope();
    }
  };

  const handleSelectEvidenceScope = (scopeId: string) => {
    const selectedScope = selectableEvidenceScopeOptions.find(
      (scope) => scope.id === scopeId,
    );

    if (!selectedScope) {
      return;
    }

    setSelectedEvidenceScopeId(selectedScope.id);
    setSelectedEvidenceScopeLabel(selectedScope.label);
    setIsEvidenceScopePopoverOpen(false);
  };

  const handleEvidenceScopeOptionKeyDown = (
    event: KeyboardEvent<HTMLButtonElement>,
    scopeId: string,
  ) => {
    if (event.key !== "Enter" && event.key !== " ") {
      return;
    }

    event.preventDefault();
    handleSelectEvidenceScope(scopeId);
  };

  const handleSelectAgentClick = () => {
    if (onSelectAgent) {
      onSelectAgent();
    }

    if (!hasSelectableAgentOptions) {
      setIsAgentPopoverOpen(false);
      return;
    }

    setIsAgentPopoverOpen((isOpen) => !isOpen);
  };

  const handleSelectAgent = (selectedAgent: string) => {
    setSelectedAgentName(selectedAgent);
    setIsAgentPopoverOpen(false);
  };

  const handleStopPrompt = () => {
    void onStopPrompt?.();
  };

  return (
    <div
      className="h-full min-h-0 min-w-0 overflow-hidden border-t px-3 py-2 sm:px-4"
      style={{ borderColor: theme.panelBorder }}
    >
      <div
        className="mx-auto h-full min-h-0 w-full min-w-0 max-w-[760px]"
        data-testid="workspace-composer-centered-wrapper"
      >
        <form
          className="flex h-full min-h-0 min-w-0 flex-col rounded-[10px] border px-3 py-2"
          style={{
            borderColor: theme.panelBorder,
            backgroundColor: theme.surface,
          }}
          onSubmit={handleSubmit}
        >
          <textarea
            aria-label="Continue run prompt"
            data-testid="workspace-prompt-input"
            className="min-h-0 w-full min-w-0 flex-1 resize-none bg-transparent text-sm leading-[1.35] outline-none"
            style={{ color: theme.textPrimary }}
            placeholder="Ask the agent, refine the analysis, or paste a URL…"
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            onKeyDown={handleKeyboardSubmit}
          />
          <div
            className="mt-auto flex min-w-0 items-center justify-between gap-2 text-xs"
            style={{ color: theme.textTertiary }}
          >
            <div className="flex min-w-0 flex-1 gap-2 overflow-x-auto pb-1">
              <input
                ref={fileInputRef}
                aria-describedby={
                  !resolvedRunId ? "workspace-attach-help" : undefined
                }
                className="sr-only"
                data-testid="workspace-attachment-input"
                disabled={isAttachDisabled}
                id={fileInputId}
                multiple
                type="file"
                onChange={handleFileInputChange}
              />
              <label
                aria-disabled={isAttachDisabled}
                className="rounded-[8px] border px-3 py-1.5 text-[12px] disabled:cursor-not-allowed disabled:opacity-60"
                data-testid="workspace-attachment-label"
                htmlFor={fileInputId}
                role="button"
                style={{
                  borderColor: theme.panelBorder,
                  backgroundColor: theme.surfaceMuted,
                  color: theme.textSecondary,
                  cursor: isAttachDisabled ? "not-allowed" : "pointer",
                  opacity: isAttachDisabled ? 0.6 : 1,
                }}
                tabIndex={isAttachDisabled ? -1 : 0}
                title={attachButtonTitle}
                onClick={(event) => {
                  event.preventDefault();
                  if (isAttachDisabled) {
                    return;
                  }

                  handleAttachClick();
                  fileInputRef.current?.click();
                }}
                onKeyDown={(event) => {
                  if (event.key !== "Enter" && event.key !== " ") {
                    return;
                  }

                  event.preventDefault();
                  if (isAttachDisabled) {
                    return;
                  }

                  handleAttachClick();
                  fileInputRef.current?.click();
                }}
              >
                📎 Attach
              </label>
              {!resolvedRunId ? (
                <span id="workspace-attach-help" className="sr-only">
                  {attachUnavailableTitle}
                </span>
              ) : null}
              <div className="relative shrink-0">
                <button
                  aria-expanded={isEvidenceScopePopoverOpen}
                  aria-haspopup="listbox"
                  className="rounded-[8px] border px-3 py-1.5 text-[12px]"
                  style={{
                    borderColor: theme.panelBorder,
                    backgroundColor: theme.surfaceMuted,
                    color: theme.textSecondary,
                  }}
                  type="button"
                  onClick={handleSelectEvidenceScopeClick}
                >
                  ⊞ {visibleEvidenceScopeLabel}
                </button>
                {isEvidenceScopePopoverOpen ? (
                  <div
                    className="absolute bottom-full left-0 z-20 mb-2 max-h-48 min-w-56 overflow-y-auto rounded-[10px] border p-1 shadow-lg"
                    data-testid="workspace-evidence-scope-popover"
                    role="listbox"
                    style={{
                      borderColor: theme.panelBorder,
                      backgroundColor: theme.surface,
                      color: theme.textSecondary,
                    }}
                  >
                    {isLoadingEvidenceScopes ? (
                      <div className="px-3 py-2 text-[12px]">
                        Loading scopes…
                      </div>
                    ) : null}
                    {isEvidenceScopesError ? (
                      <div
                        className="space-y-2 px-3 py-2 text-[12px]"
                        role="alert"
                      >
                        <div style={{ color: theme.error }}>
                          {evidenceScopesError?.message ||
                            "Unable to load evidence scopes."}
                        </div>
                        <button
                          className="rounded-[6px] border px-2 py-1 text-[12px]"
                          style={{
                            borderColor: theme.panelBorder,
                            color: theme.textSecondary,
                          }}
                          type="button"
                          onClick={() => void refetchEvidenceScopes()}
                        >
                          Retry
                        </button>
                      </div>
                    ) : null}
                    {!isLoadingEvidenceScopes &&
                    !isEvidenceScopesError &&
                    evidenceScopeOptions.length === 0 ? (
                      <div className="px-3 py-2 text-[12px]">
                        No evidence scopes available.
                      </div>
                    ) : null}
                    {!isLoadingEvidenceScopes &&
                    !isEvidenceScopesError &&
                    evidenceScopeOptions.length > 0 &&
                    selectableEvidenceScopeOptions.length === 0 ? (
                      <div className="px-3 py-2 text-[12px]">
                        No selectable evidence scopes available. Persisted
                        UUID-backed scopes are required.
                      </div>
                    ) : null}
                    {evidenceScopeOptions.map((scope) => {
                      const isDisabled = scope.disabled;
                      const optionDescriptionId = scope.disabledReason
                        ? `workspace-evidence-scope-${scope.id}-reason`
                        : undefined;

                      return (
                        <button
                          key={`${scope.id}-${scope.tenantId ?? "global"}`}
                          aria-describedby={optionDescriptionId}
                          aria-disabled={isDisabled}
                          aria-selected={scope.id === selectedEvidenceScopeId}
                          disabled={isDisabled}
                          className="flex w-full items-start justify-between gap-3 rounded-[8px] px-3 py-2 text-left text-[12px]"
                          role="option"
                          style={{
                            backgroundColor:
                              scope.id === selectedEvidenceScopeId
                                ? theme.surfaceMuted
                                : "transparent",
                            color: isDisabled
                              ? theme.textTertiary
                              : theme.textSecondary,
                            cursor: isDisabled ? "not-allowed" : "pointer",
                            opacity: isDisabled ? 0.6 : 1,
                          }}
                          title={scope.disabledReason}
                          type="button"
                          onClick={() => handleSelectEvidenceScope(scope.id)}
                          onKeyDown={(event) =>
                            handleEvidenceScopeOptionKeyDown(event, scope.id)
                          }
                        >
                          <span className="min-w-0">
                            <span className="block truncate font-medium">
                              {scope.label}
                            </span>
                            {scope.disabledReason ? (
                              <span
                                id={optionDescriptionId}
                                className="block text-[11px]"
                                style={{ color: theme.textTertiary }}
                              >
                                {scope.disabledReason}
                              </span>
                            ) : null}
                          </span>
                          <span
                            className="shrink-0"
                            style={{ color: theme.textTertiary }}
                          >
                            {scope.runCount} runs
                          </span>
                        </button>
                      );
                    })}
                  </div>
                ) : null}
              </div>
              <div className="relative shrink-0">
                <button
                  aria-expanded={
                    hasSelectableAgentOptions ? isAgentPopoverOpen : undefined
                  }
                  aria-haspopup={
                    hasSelectableAgentOptions ? "listbox" : undefined
                  }
                  className="rounded-[8px] border px-3 py-1.5 text-[12px]"
                  style={{
                    borderColor: theme.panelBorder,
                    backgroundColor: theme.surfaceMuted,
                    color: theme.textSecondary,
                  }}
                  type="button"
                  onClick={handleSelectAgentClick}
                >
                  ⚙ {selectedAgentName}
                </button>
                {isAgentPopoverOpen && hasSelectableAgentOptions ? (
                  <div
                    className="absolute bottom-full left-0 z-20 mb-2 max-h-48 min-w-56 overflow-y-auto rounded-[10px] border p-1 shadow-lg"
                    data-testid="workspace-agent-popover"
                    role="listbox"
                    style={{
                      borderColor: theme.panelBorder,
                      backgroundColor: theme.surface,
                      color: theme.textSecondary,
                    }}
                  >
                    {agentOptions.map((agentOption) => (
                      <button
                        key={agentOption}
                        aria-selected={agentOption === selectedAgentName}
                        className="flex w-full items-center justify-between gap-3 rounded-[8px] px-3 py-2 text-left text-[12px]"
                        role="option"
                        style={{
                          backgroundColor:
                            agentOption === selectedAgentName
                              ? theme.surfaceMuted
                              : "transparent",
                          color: theme.textSecondary,
                        }}
                        type="button"
                        onClick={() => handleSelectAgent(agentOption)}
                      >
                        <span className="font-medium">{agentOption}</span>
                      </button>
                    ))}
                  </div>
                ) : null}
              </div>

              <label
                className="flex shrink-0 items-center gap-2 rounded-[8px] border px-3 py-1.5 text-[12px]"
                style={{
                  borderColor: theme.panelBorder,
                  backgroundColor: theme.surfaceMuted,
                  color: theme.textSecondary,
                }}
              >
                <input
                  aria-label="AI rename session"
                  checked={aiRenameSessionEnabled}
                  data-testid="workspace-ai-rename-toggle"
                  type="checkbox"
                  onChange={(event) =>
                    setAiRenameSessionEnabled(event.target.checked)
                  }
                />
                AI rename session
              </label>
              {aiRenameSessionEnabled ? (
                <WorkspaceAiRenameModelSelector
                  aiRenameModel={aiRenameModel}
                  setAiRenameModel={setAiRenameModel}
                  theme={theme}
                  onAvailabilityChange={setAiRenameModelAvailable}
                />
              ) : null}
              {pendingFiles.map((file) => (
                <span
                  key={file.id}
                  className="inline-flex items-center gap-1 rounded-[8px] border px-2 py-1 text-[12px]"
                  data-testid="workspace-attachment-chip"
                  style={{
                    borderColor: theme.panelBorder,
                    backgroundColor: theme.surfaceMuted,
                    color: theme.textSecondary,
                  }}
                >
                  <button
                    aria-label={`Remove ${file.name}`}
                    className="text-left"
                    type="button"
                    onClick={() => handleRemovePendingFile(file.id)}
                  >
                    📄 {file.name} {file.status === "uploading" ? "…" : "×"}
                  </button>
                  {file.status === "failed" ? (
                    <>
                      <span role="alert" style={{ color: theme.error }}>
                        {file.error ?? "Upload failed. Please try again."}
                      </span>
                      <button
                        className="underline"
                        type="button"
                        onClick={() => handleRetryPendingFile(file)}
                      >
                        Retry
                      </button>
                    </>
                  ) : null}
                </span>
              ))}
            </div>
            <div className="flex shrink-0 items-center gap-2 sm:gap-3">
              <span>Entry</span>
              {shouldShowStopPrompt ? (
                <button
                  className="rounded px-3 py-1.5 text-[12px] disabled:cursor-not-allowed disabled:opacity-60"
                  aria-busy={isStopLoading || undefined}
                  aria-label={stopPromptLabel}
                  data-testid="workspace-prompt-stop"
                  disabled={isStopPromptDisabled}
                  style={{
                    border: `1px solid ${theme.panelBorder}`,
                    backgroundColor: theme.surfaceMuted,
                    color: theme.textPrimary,
                  }}
                  type="button"
                  onClick={handleStopPrompt}
                >
                  ■ {stopPromptLabel}
                </button>
              ) : null}
              <button
                className="rounded px-3 py-1.5 text-[12px] disabled:cursor-not-allowed disabled:opacity-60"
                data-testid="workspace-prompt-send"
                disabled={isSendDisabled}
                style={{ backgroundColor: theme.primary, color: theme.surface }}
                type="submit"
              >
                Send ↑
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
