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
import { createPortal } from "react-dom";
import { useGetWorkspaceEvidenceScopes } from "@/controllers/API/queries/workspace/use-get-evidence-scopes";
import { usePostWorkspaceRunAttachment } from "@/controllers/API/queries/workspace/use-post-run-attachment";
import type { AgentWorkspaceRun } from "@/features/agent-workspace/contracts/agentWorkspaceRun";
import type {
  WorkspacePromptSubmitPayload,
  WorkspacePromptSubmitResult,
} from "@/features/agent-workspace/contracts/workspaceUiTypes";
import { useAvailableLanguageModels } from "@/features/agent-workspace/model-selection/useAvailableLanguageModels";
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

const SHOW_WORKSPACE_COMPOSER_SCOPE_TOOL = false;
const SHOW_WORKSPACE_COMPOSER_AGENT_TOOL = false;

// Evidence scope and agent controls are intentionally hidden from the composer tools menu.
// Their state and backend payload plumbing are preserved so these tools can be re-enabled
// if product requirements change.
const HIDDEN_WORKSPACE_COMPOSER_TOOLS = {
  scope: !SHOW_WORKSPACE_COMPOSER_SCOPE_TOOL,
  agent: !SHOW_WORKSPACE_COMPOSER_AGENT_TOOL,
};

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

const aiRenameModelKey = (model: WorkspacePromptAiRenameModel) =>
  `${model.provider}::${model.name}`;

function WorkspaceAiRenameModelSelector({
  aiRenameModel,
  setAiRenameModel,
  theme,
  onAvailabilityChange,
}: WorkspaceAiRenameModelSelectorProps) {
  const { options, isLoading, isError, retry } = useAvailableLanguageModels({
    selectedModel: aiRenameModel,
  });
  const selectedAiRenameModelOption = useMemo(
    () =>
      aiRenameModel
        ? options.find(
            (model) =>
              aiRenameModelKey(model) === aiRenameModelKey(aiRenameModel),
          )
        : undefined,
    [aiRenameModel, options],
  );
  const isAiRenameModelAvailable = Boolean(
    selectedAiRenameModelOption?.available,
  );

  useEffect(() => {
    onAvailabilityChange(isAiRenameModelAvailable);
  }, [isAiRenameModelAvailable, onAvailabilityChange]);

  const aiRenameWarning = isError
    ? "AI rename is unavailable right now; sending will continue without it."
    : aiRenameModel && !isAiRenameModelAvailable
      ? "Selected model is unavailable; sending will continue without AI rename."
      : !aiRenameModel && !isLoading
        ? "Select an available model to generate a session title."
        : undefined;

  return (
    <div className="flex min-w-0 flex-col gap-2">
      <select
        aria-label="AI rename model"
        className="w-full rounded-[8px] border px-3 py-1.5 text-left text-[12px]"
        data-testid="workspace-ai-rename-model-select"
        style={{
          borderColor: theme.panelBorder,
          backgroundColor: theme.surfaceMuted,
          color: theme.textSecondary,
        }}
        value={aiRenameModel ? aiRenameModelKey(aiRenameModel) : ""}
        onChange={(event) => {
          const selectedModel = options.find(
            (model) => aiRenameModelKey(model) === event.target.value,
          );
          setAiRenameModel(
            selectedModel
              ? { provider: selectedModel.provider, name: selectedModel.name }
              : undefined,
          );
          onAvailabilityChange(Boolean(selectedModel?.available));
        }}
      >
        <option value="">
          {isLoading ? "Loading models…" : "Select model"}
        </option>
        {options.map((model) => (
          <option
            key={aiRenameModelKey(model)}
            disabled={!model.available}
            value={aiRenameModelKey(model)}
          >
            {model.provider} / {model.name}
            {model.available ? "" : " (unavailable)"}
          </option>
        ))}
      </select>
      {aiRenameWarning ? (
        <span
          className="text-[12px]"
          data-testid="workspace-ai-rename-warning"
          role="status"
          style={{ color: theme.textTertiary }}
        >
          {aiRenameWarning}
        </span>
      ) : null}
      {isError ? (
        <button
          className="rounded-[8px] border px-2 py-1 text-[12px]"
          data-testid="workspace-ai-rename-retry"
          style={{
            borderColor: theme.panelBorder,
            color: theme.textSecondary,
          }}
          type="button"
          onClick={retry}
        >
          Retry models
        </button>
      ) : null}
    </div>
  );
}

type WorkspaceAttachmentTrayProps = {
  pendingFiles: WorkspacePromptFileChip[];
  theme: WorkspacePromptTheme;
  onRemoveFile: (fileId: string) => void;
  onRetryFile: (file: WorkspacePromptFileChip) => void;
};

function WorkspaceAttachmentTray({
  pendingFiles,
  theme,
  onRemoveFile,
  onRetryFile,
}: WorkspaceAttachmentTrayProps) {
  if (pendingFiles.length === 0) return null;

  return (
    <div
      className="mt-1.5 flex max-h-[88px] min-w-0 shrink-0 flex-wrap gap-2 overflow-y-auto rounded-[8px] border px-2 py-1.5 text-xs"
      data-testid="workspace-attachment-tray"
      style={{
        borderColor: theme.panelBorder,
        backgroundColor: theme.surfaceBase,
      }}
    >
      {pendingFiles.map((file) => (
        <span
          key={file.id}
          className="inline-flex max-w-full items-center gap-1 rounded-[8px] border px-2 py-1 text-[12px]"
          data-testid="workspace-attachment-chip"
          style={{
            borderColor: theme.panelBorder,
            backgroundColor: theme.surfaceMuted,
            color: theme.textSecondary,
          }}
        >
          <button
            aria-label={`Remove ${file.name}`}
            className="min-w-0 truncate text-left"
            type="button"
            onClick={() => onRemoveFile(file.id)}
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
                onClick={() => onRetryFile(file)}
              >
                Retry
              </button>
            </>
          ) : null}
        </span>
      ))}
    </div>
  );
}

type WorkspaceComposerToolsMenuProps = {
  theme: WorkspacePromptTheme;
  isAttachDisabled: boolean;
  attachButtonTitle: string;
  onAttachFiles: () => void;
  aiRenameSessionEnabled: boolean;
  setAiRenameSessionEnabled: Dispatch<SetStateAction<boolean>>;
  aiRenameModel?: WorkspacePromptAiRenameModel;
  setAiRenameModel: Dispatch<
    SetStateAction<WorkspacePromptAiRenameModel | undefined>
  >;
  setAiRenameModelAvailable: Dispatch<SetStateAction<boolean>>;
};

function WorkspaceComposerToolsMenu({
  theme,
  isAttachDisabled,
  attachButtonTitle,
  onAttachFiles,
  aiRenameSessionEnabled,
  setAiRenameSessionEnabled,
  aiRenameModel,
  setAiRenameModel,
  setAiRenameModelAvailable,
}: WorkspaceComposerToolsMenuProps) {
  const [isOpen, setIsOpen] = useState(false);
  const [menuPosition, setMenuPosition] = useState({ left: 0, top: 0 });
  const toolsDialogId = useId();
  const buttonRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!isOpen) return;

    const updateMenuPosition = () => {
      const buttonRect = buttonRef.current?.getBoundingClientRect();
      if (!buttonRect) return;

      const menuWidth = Math.min(340, window.innerWidth - 32);
      const estimatedMenuHeight = aiRenameSessionEnabled ? 256 : 164;
      const gap = 8;
      const left = Math.max(
        16,
        Math.min(buttonRect.left, window.innerWidth - menuWidth - 16),
      );
      const preferredTop = buttonRect.top - estimatedMenuHeight - gap;
      const fallbackTop = buttonRect.bottom + gap;
      const top =
        preferredTop >= 16
          ? preferredTop
          : Math.min(
              fallbackTop,
              window.innerHeight - estimatedMenuHeight - 16,
            );

      setMenuPosition({
        left,
        top: Math.max(16, top),
      });
    };

    updateMenuPosition();
    window.addEventListener("resize", updateMenuPosition);
    window.addEventListener("scroll", updateMenuPosition, true);

    return () => {
      window.removeEventListener("resize", updateMenuPosition);
      window.removeEventListener("scroll", updateMenuPosition, true);
    };
  }, [aiRenameSessionEnabled, isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    const handlePointerDown = (event: PointerEvent) => {
      const eventTarget = event.target as Node;
      if (
        buttonRef.current?.contains(eventTarget) ||
        menuRef.current?.contains(eventTarget)
      ) {
        return;
      }
      setIsOpen(false);
    };
    const handleKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key === "Escape") setIsOpen(false);
    };
    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [isOpen]);

  return (
    <div className="relative min-w-0 shrink-0">
      <button
        ref={buttonRef}
        aria-expanded={isOpen}
        aria-haspopup="dialog"
        aria-controls={isOpen ? toolsDialogId : undefined}
        aria-label="Open composer tools"
        className="flex h-8 w-8 items-center justify-center rounded-full border text-lg leading-none"
        data-testid="workspace-composer-tools-button"
        style={{
          borderColor: theme.panelBorder,
          backgroundColor: theme.surfaceMuted,
          color: theme.textSecondary,
        }}
        type="button"
        onClick={() => setIsOpen((current) => !current)}
      >
        +
      </button>
      {isOpen
        ? createPortal(
            <div
              ref={menuRef}
              className="fixed z-50 max-h-[min(420px,calc(100vh-2rem))] w-[min(340px,calc(100vw-2rem))] overflow-y-auto rounded-[12px] border p-3 shadow-xl"
              aria-label="Composer tools"
              data-testid="workspace-composer-tools-menu"
              id={toolsDialogId}
              role="dialog"
              style={{
                left: menuPosition.left,
                top: menuPosition.top,
                borderColor: theme.panelBorder,
                backgroundColor: theme.surface,
                color: theme.textSecondary,
              }}
            >
              <div className="space-y-3">
                <button
                  className="flex w-full items-center justify-between rounded-[8px] border px-3 py-2 text-left text-[12px] disabled:cursor-not-allowed disabled:opacity-60"
                  data-testid="workspace-tools-attach-files"
                  disabled={isAttachDisabled}
                  style={{
                    borderColor: theme.panelBorder,
                    backgroundColor: theme.surfaceMuted,
                  }}
                  title={attachButtonTitle}
                  type="button"
                  onClick={() => {
                    if (isAttachDisabled) return;
                    onAttachFiles();
                    setIsOpen(false);
                  }}
                >
                  <span>Attach files</span>
                  <span aria-hidden="true">📎</span>
                </button>

                <label
                  className="flex cursor-pointer items-center gap-2 rounded-[8px] border px-3 py-2 text-[12px]"
                  style={{
                    borderColor: theme.panelBorder,
                    backgroundColor: theme.surfaceMuted,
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

                {HIDDEN_WORKSPACE_COMPOSER_TOOLS.scope ||
                HIDDEN_WORKSPACE_COMPOSER_TOOLS.agent ? (
                  <p className="sr-only">
                    Evidence scope and agent composer tools are intentionally
                    hidden for this iteration.
                  </p>
                ) : null}
              </div>
            </div>,
            document.body,
          )
        : null}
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
  const {
    data: evidenceScopesData,
    isError: isEvidenceScopesError,
    isLoading: isLoadingEvidenceScopes,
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
  const runStatus = run?.status;
  const runStatusDisabledReason =
    runStatus === "RUNNING" || runStatus === "BLOCKED"
      ? "This run is not ready for another message yet. Stop it or wait for it to finish before sending another message."
      : undefined;
  const shouldShowStopPrompt = isPromptCancellable || isStopLoading;
  const isStopPromptDisabled = !isPromptCancellable || isStopLoading;
  const stopPromptLabel = isStopLoading ? "Stopping…" : "Stop";
  const isComposerLoading = isLoading;
  const isSendDisabled =
    isPromptEmpty ||
    isComposerLoading ||
    isSubmitInFlight ||
    isUploadInFlight ||
    Boolean(runStatusDisabledReason) ||
    (!hasPersistedRunId && !canCreateInitialPersistedRun && !flowId);
  const isAttachDisabled = !hasUploadTarget;
  const attachUnavailableTitle =
    "Attachments are enabled when this workspace has a persisted run or shared source flow.";
  const attachButtonTitle = isAttachDisabled
    ? attachUnavailableTitle
    : "Attach files to this workspace run";

  // Hidden composer tools still receive their callbacks/state so defaults and payload plumbing
  // remain intact for a future product-approved reactivation.
  void onSelectEvidenceScope;
  void onSelectAgent;
  void selectedEvidenceScopeLabel;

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
  // Keep deriving available agent defaults even while the visible agent picker is hidden.
  void availableAgentOptions;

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
            aria-describedby={
              runStatusDisabledReason || (isSendDisabled && isUploadInFlight)
                ? "workspace-send-disabled-help"
                : undefined
            }
            data-testid="workspace-prompt-input"
            className="min-h-[52px] w-full min-w-0 flex-1 resize-none bg-transparent text-sm leading-[1.35] outline-none"
            style={{ color: theme.textPrimary }}
            placeholder="Ask the agent, refine the analysis, or paste a URL…"
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            onKeyDown={handleKeyboardSubmit}
          />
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
          {!resolvedRunId ? (
            <span id="workspace-attach-help" className="sr-only">
              {attachUnavailableTitle}
            </span>
          ) : null}
          {runStatusDisabledReason || (isSendDisabled && isUploadInFlight) ? (
            <span
              id="workspace-send-disabled-help"
              className="sr-only"
              data-testid="workspace-send-disabled-reason"
            >
              {runStatusDisabledReason ??
                "Attachments are still uploading. Wait for uploads to finish before sending."}
            </span>
          ) : null}
          <WorkspaceAttachmentTray
            pendingFiles={pendingFiles}
            theme={theme}
            onRemoveFile={handleRemovePendingFile}
            onRetryFile={handleRetryPendingFile}
          />
          <div
            className="mt-2 flex min-w-0 shrink-0 items-center justify-between gap-2 text-xs"
            data-testid="workspace-composer-footer"
            style={{ color: theme.textTertiary }}
          >
            <div className="flex min-w-0 items-center gap-2">
              <WorkspaceComposerToolsMenu
                theme={theme}
                isAttachDisabled={isAttachDisabled}
                attachButtonTitle={attachButtonTitle}
                onAttachFiles={() => {
                  handleAttachClick();
                  fileInputRef.current?.click();
                }}
                aiRenameSessionEnabled={aiRenameSessionEnabled}
                setAiRenameSessionEnabled={setAiRenameSessionEnabled}
                aiRenameModel={aiRenameModel}
                setAiRenameModel={setAiRenameModel}
                setAiRenameModelAvailable={setAiRenameModelAvailable}
              />
            </div>
            <div className="flex min-w-0 shrink-0 items-center gap-2 sm:gap-3">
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
                aria-describedby={
                  runStatusDisabledReason ||
                  (isSendDisabled && isUploadInFlight)
                    ? "workspace-send-disabled-help"
                    : undefined
                }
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
