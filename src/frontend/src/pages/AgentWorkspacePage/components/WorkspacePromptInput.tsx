import {
  type ChangeEvent,
  type FormEvent,
  type KeyboardEvent,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { WorkspaceTheme } from "../theme";
import type { AgentWorkspaceRun } from "../types";

export type WorkspacePromptFileChip = {
  id: string;
  name: string;
  size?: number;
  type?: string;
  status: "pending" | "uploaded";
  file?: File;
};

export type WorkspacePromptSubmitPayload = {
  text: string;
  files: WorkspacePromptFileChip[];
  evidenceScopeId: string;
  agentName: string;
};

type WorkspacePromptInputProps = {
  theme: WorkspaceTheme;
  run?: AgentWorkspaceRun;
  agentName?: string;
  evidenceScopeLabel?: string;
  onSubmitPrompt?: (
    payload: WorkspacePromptSubmitPayload,
  ) => boolean | Promise<boolean>;
  onAttach?: () => void;
  onSelectEvidenceScope?: () => void;
  onSelectAgent?: () => void;
};

export function WorkspacePromptInput({
  theme,
  run,
  agentName,
  evidenceScopeLabel: evidenceScopeLabelProp,
  onSubmitPrompt,
  onAttach,
  onSelectEvidenceScope,
  onSelectAgent,
}: WorkspacePromptInputProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [prompt, setPrompt] = useState("");
  const [pendingFiles, setPendingFiles] = useState<WorkspacePromptFileChip[]>(
    [],
  );

  const defaultEvidenceScopeId = useMemo(
    () =>
      evidenceScopeLabelProp ?? run?.evidence.warehouse ?? "finance_curated",
    [evidenceScopeLabelProp, run?.evidence.warehouse],
  );
  const defaultAgentName = useMemo(
    () => agentName ?? run?.agentName ?? "agent",
    [agentName, run?.agentName],
  );
  const [selectedEvidenceScopeId, setSelectedEvidenceScopeId] = useState(
    defaultEvidenceScopeId,
  );
  const [selectedAgentName, setSelectedAgentName] = useState(defaultAgentName);

  useEffect(() => {
    setSelectedEvidenceScopeId(defaultEvidenceScopeId);
  }, [defaultEvidenceScopeId]);

  useEffect(() => {
    setSelectedAgentName(defaultAgentName);
  }, [defaultAgentName]);

  const handleSubmit = async (event?: FormEvent) => {
    event?.preventDefault();

    const payload: WorkspacePromptSubmitPayload = {
      text: prompt,
      files: pendingFiles,
      // First-run limitation: evidenceScopeId and agentName are UI state only
      // until a workspace run exists because create-run does not accept these
      // fields yet. Follow-up run messages can still carry this structured
      // composer state through this payload shape.
      evidenceScopeId: selectedEvidenceScopeId,
      agentName: selectedAgentName,
    };

    if (onSubmitPrompt) {
      try {
        const shouldClearComposer = await onSubmitPrompt(payload);
        if (shouldClearComposer) {
          setPrompt("");
          setPendingFiles([]);
        }
      } catch {
        // Preserve composer text and pending file chips so users can retry.
      }
      return;
    }

    // TODO: wire prompt submission to run continuation endpoint.
  };

  const handleKeyboardSubmit = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key !== "Enter") {
      return;
    }

    const isShortcutPressed = event.metaKey || event.ctrlKey;
    if (!isShortcutPressed) {
      return;
    }

    event.preventDefault();
    handleSubmit();
  };

  const handleAttachClick = () => {
    if (onAttach) {
      onAttach();
      return;
    }

    fileInputRef.current?.click();
  };

  const handleFileInputChange = (event: ChangeEvent<HTMLInputElement>) => {
    const selectedFiles = Array.from(event.target.files ?? []);
    if (selectedFiles.length === 0) {
      return;
    }

    setPendingFiles((currentFiles) => [
      ...currentFiles,
      ...selectedFiles.map((file, index) => ({
        id: `${file.name}-${file.size}-${file.lastModified}-${currentFiles.length + index}`,
        name: file.name,
        size: file.size,
        type: file.type,
        status: "pending" as const,
        file,
      })),
    ]);
    event.target.value = "";
  };

  const handleRemovePendingFile = (fileId: string) => {
    setPendingFiles((currentFiles) =>
      currentFiles.filter((file) => file.id !== fileId),
    );
  };

  const handleSelectEvidenceScopeClick = () => {
    setSelectedEvidenceScopeId(defaultEvidenceScopeId);

    if (onSelectEvidenceScope) {
      onSelectEvidenceScope();
      return;
    }

    // TODO: wire evidence scope picker workflow.
  };

  const handleSelectAgentClick = () => {
    setSelectedAgentName(defaultAgentName);

    if (onSelectAgent) {
      onSelectAgent();
      return;
    }

    // TODO: wire agent picker workflow.
  };

  return (
    <div
      className="h-full border-t px-4 py-2"
      style={{ borderColor: theme.panelBorder }}
    >
      <div
        className="mx-auto h-full w-full max-w-[760px]"
        data-testid="workspace-composer-centered-wrapper"
      >
        <form
          className="flex h-full min-h-0 flex-col rounded-[10px] border px-3 py-2"
          style={{
            borderColor: theme.panelBorder,
            backgroundColor: theme.surface,
          }}
          onSubmit={handleSubmit}
        >
          <textarea
            aria-label="Continue run prompt"
            data-testid="workspace-prompt-input"
            className="min-h-0 flex-1 w-full resize-none bg-transparent text-sm leading-[1.35] outline-none"
            style={{ color: theme.textPrimary }}
            placeholder="Ask the agent, refine the analysis, or paste a URL…"
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            onKeyDown={handleKeyboardSubmit}
          />
          <div
            className="mt-auto flex items-center justify-between gap-2 text-xs"
            style={{ color: theme.textTertiary }}
          >
            <div className="flex min-w-0 flex-1 gap-2 overflow-x-auto pb-1">
              <input
                ref={fileInputRef}
                className="hidden"
                data-testid="workspace-prompt-file-input"
                multiple
                type="file"
                onChange={handleFileInputChange}
              />
              <button
                className="rounded-[8px] border px-3 py-1.5 text-[12px]"
                style={{
                  borderColor: theme.panelBorder,
                  backgroundColor: theme.surfaceMuted,
                  color: theme.textSecondary,
                }}
                type="button"
                onClick={handleAttachClick}
              >
                📎 Attach
              </button>
              <button
                className="rounded-[8px] border px-3 py-1.5 text-[12px]"
                style={{
                  borderColor: theme.panelBorder,
                  backgroundColor: theme.surfaceMuted,
                  color: theme.textSecondary,
                }}
                type="button"
                onClick={handleSelectEvidenceScopeClick}
              >
                ⊞ {selectedEvidenceScopeId}
              </button>
              <button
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
              {pendingFiles.map((file) => (
                <button
                  key={file.id}
                  aria-label={`Remove ${file.name}`}
                  className="rounded-[8px] border px-2 py-1 text-[12px]"
                  style={{
                    borderColor: theme.panelBorder,
                    backgroundColor: theme.surfaceMuted,
                    color: theme.textSecondary,
                  }}
                  type="button"
                  onClick={() => handleRemovePendingFile(file.id)}
                >
                  📄 {file.name} ×
                </button>
              ))}
            </div>
            <div className="flex shrink-0 items-center gap-3">
              <span>⌘↵ to send</span>
              <button
                className="rounded px-3 py-1.5 text-[12px]"
                data-testid="workspace-prompt-send"
                style={{ backgroundColor: theme.primary, color: theme.surface }}
                type="submit"
              >
                ↗ Send
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
